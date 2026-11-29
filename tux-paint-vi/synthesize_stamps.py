#!/usr/bin/env python3
"""
Crash-resumable, strictly sequential (CONCURRENCY_LIMIT = 1) Vietnamese
VieNeu-TTS (Trúc Ly, v3turbo ONNX fp32) + Ogg Vorbis synthesis & validation
pipeline for Tux Paint UI voices (351) and stamp descriptions (951 + 10 digit copies).
"""

from __future__ import annotations

import argparse
import array
import gc
import hashlib
import io
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unicodedata
import wave
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import imageio_ffmpeg
import mutagen.oggvorbis
import numpy as np
import psutil

ENGINE = "vieneu-tts"
MODEL_MODE = "v3turbo"
BACKEND = "onnx"
PRECISION = "fp32"
THREADS = 2
VOICE_NAME = "Trúc Ly"
APPLY_WATERMARK = False
CONCURRENCY_LIMIT = 1

BASE_DIR = Path(__file__).resolve().parent
ASSETS_DIR = BASE_DIR / "Tuxpaint-Android" / "app" / "src" / "main" / "assets"
DEFAULT_UI_MANIFEST = BASE_DIR / "ui_voices_vi_manifest.json"
DEFAULT_UI_OUT_MANIFEST = BASE_DIR / "voice_manifest.json"
DEFAULT_UI_OGG_DIR = ASSETS_DIR / "data" / "sounds" / "vi"

DEFAULT_MANIFEST = BASE_DIR / "stamps_vi_manifest.json"
DEFAULT_CACHE_DIR = BASE_DIR / "build" / "vieneu_tts_cache"
DEFAULT_OGG_DIR = ASSETS_DIR / "stamps"

EXPECTED_SR = 44100
EXPECTED_CH = 1
MIN_BYTES = 1024
MIN_PAD_DUR = 0.28
MIN_DUR = 0.25
MAX_DUR = 20.0
MIN_PCM_PEAK = 32


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def atomic_write_json(path: Path, obj: Any) -> None:
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def cache_key_for_text(tts_text_nfc: str) -> str:
    payload = f"{ENGINE}|{MODEL_MODE}|{PRECISION}|{VOICE_NAME}|{MIN_PAD_DUR:.2f}|{tts_text_nfc}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]


def clean_vocoder_tail(audio: np.ndarray, sample_rate: int, min_duration_s: float) -> np.ndarray:
    """Strip post-silence vocoder tail transients, apply 20ms cosine fade-out, and append >=180ms silence."""
    arr = np.asarray(audio, dtype=np.float32).reshape(-1)
    if len(arr) == 0:
        return np.zeros(int(math.ceil(max(min_duration_s, 0.180) * sample_rate)), dtype=np.float32)

    # 1. Detect and strip trailing post-silence vocoder bursts:
    #    Find the last >=70ms silent gap (<0.0025 peak) near the tail followed by <=150ms remaining audio.
    win = max(1, int(round(0.010 * sample_rate)))
    n_frames = (len(arr) + win - 1) // win
    frame_peaks = [
        float(np.max(np.abs(arr[i * win : min(len(arr), (i + 1) * win)])))
        for i in range(n_frames)
    ]
    if n_frames >= 20:
        # Walk backward from end while finding non-silent tail burst <= 15 frames (150ms)
        idx = n_frames - 1
        while idx >= 0 and frame_peaks[idx] < 0.0025:
            idx -= 1
        # Now idx is the last frame >= 0.0025; check if there is a >=70ms silent gap right before this tail burst
        burst_end = idx
        burst_start = burst_end
        while burst_start >= 0 and frame_peaks[burst_start] >= 0.0025:
            burst_start -= 1
        burst_len = burst_end - burst_start
        if 0 < burst_len <= 15 and (n_frames - 1 - burst_start) <= 18:
            gap_end = burst_start
            gap_start = gap_end
            while gap_start >= 0 and frame_peaks[gap_start] < 0.0025:
                gap_start -= 1
            gap_len = gap_end - gap_start
            if gap_len >= 7 and gap_start >= 5:
                # Truncate right at the start of the silent gap (stripping gap + trailing pop)
                arr = arr[: (gap_start + 1) * win]

    # 2. Trim trailing digital silence beyond last active sample (+10ms natural decay)
    nz = np.where(np.abs(arr) > 0.0015)[0]
    if len(nz) > 0:
        keep_end = min(len(arr), int(nz[-1]) + int(round(0.010 * sample_rate)))
        arr = arr[:keep_end].copy()

    # 3. Apply 20ms cosine fade-out
    fade_len = min(len(arr), int(round(0.020 * sample_rate)))
    if fade_len > 1:
        fade = 0.5 * (1.0 + np.cos(np.linspace(0.0, math.pi, fade_len, dtype=np.float32)))
        arr[-fade_len:] = arr[-fade_len:] * fade

    # 4. Append >= 180ms clean trailing digital silence (and meet min_duration_s)
    trail_zeros = max(int(round(0.180 * sample_rate)), int(math.ceil(min_duration_s * sample_rate)) - len(arr))
    if trail_zeros > 0:
        arr = np.concatenate([arr, np.zeros(trail_zeros, dtype=np.float32)])
    return arr


def write_pcm16_wav(wav_path: Path, audio: np.ndarray, sample_rate: int, min_duration_s: float) -> None:
    arr = clean_vocoder_tail(audio, sample_rate, min_duration_s)
    clipped = np.clip(arr, -1.0, 1.0)
    pcm16 = (clipped * 32767.0).astype("<i2")
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm16.tobytes())


def quick_ogg_ok(ogg_path: Path) -> Tuple[bool, str]:
    if not ogg_path.exists():
        return False, "missing"
    data = ogg_path.read_bytes()
    if len(data) < MIN_BYTES or not data.startswith(b"OggS"):
        return False, f"bad size/header ({len(data)} B)"
    try:
        m = mutagen.oggvorbis.OggVorbis(io.BytesIO(data))
        if m.info.sample_rate != EXPECTED_SR or m.info.channels != EXPECTED_CH:
            return False, f"sr={m.info.sample_rate}, ch={m.info.channels}"
        if not (MIN_DUR <= m.info.length <= MAX_DUR):
            return False, f"dur={m.info.length:.3f}s"
    except Exception as exc:
        return False, f"mutagen error: {exc}"
    return True, "OK"


def full_validate_ogg(ogg_path: Path, ffmpeg_exe: str) -> Tuple[bool, str, Dict[str, Any]]:
    meta: Dict[str, Any] = {}
    if not ogg_path.exists():
        return False, "missing", meta
    data = ogg_path.read_bytes()
    meta["size"] = len(data)
    meta["sha256"] = sha256_bytes(data)
    if len(data) < MIN_BYTES or not data.startswith(b"OggS"):
        return False, f"size/header invalid ({len(data)} B)", meta
    try:
        m = mutagen.oggvorbis.OggVorbis(io.BytesIO(data))
        meta["sr"] = m.info.sample_rate
        meta["ch"] = m.info.channels
        meta["dur"] = round(float(m.info.length), 3)
        if m.info.sample_rate != EXPECTED_SR or m.info.channels != EXPECTED_CH:
            return False, f"sr={m.info.sample_rate}, ch={m.info.channels}", meta
        if not (MIN_DUR <= m.info.length <= MAX_DUR):
            return False, f"dur={m.info.length:.3f}s out of [{MIN_DUR}, {MAX_DUR}]", meta
    except Exception as exc:
        return False, f"mutagen error: {exc}", meta

    cmd = [
        ffmpeg_exe,
        "-v",
        "error",
        "-f",
        "ogg",
        "-i",
        "pipe:0",
        "-f",
        "s16le",
        "-ac",
        "1",
        "-ar",
        str(EXPECTED_SR),
        "pipe:1",
    ]
    proc = subprocess.run(cmd, input=data, capture_output=True, timeout=30)
    err = proc.stderr.decode("utf-8", errors="replace").strip()
    if proc.returncode != 0 or err:
        return False, f"ffmpeg error (rc={proc.returncode}): {err[:160]}", meta
    pcm = proc.stdout
    even_len = len(pcm) - (len(pcm) % 2)
    if even_len == 0:
        return False, "empty PCM stream", meta
    samples = array.array("h")
    samples.frombytes(pcm[:even_len])
    if sys.byteorder != "little":
        samples.byteswap()
    peak = max(abs(min(samples)), abs(max(samples)))
    rms = round(math.sqrt(sum(s * s for s in samples) / len(samples)) / 32768.0, 6)
    meta["peak"] = peak
    meta["rms"] = rms
    if peak < MIN_PCM_PEAK:
        return False, f"silent PCM peak={peak} < {MIN_PCM_PEAK}", meta
    return True, "OK", meta


def synthesize_one_clip(
    tts: Any,
    voice_preset: Dict[str, Any],
    tts_text: str,
    dest_cache_ogg: Path,
    ffmpeg_exe: str,
) -> Dict[str, Any]:
    dest_cache_ogg.parent.mkdir(parents=True, exist_ok=True)
    text_nfc = unicodedata.normalize("NFC", tts_text)
    with tempfile.TemporaryDirectory(prefix="tp_vieneu_") as tmpdir:
        tmp_wav = Path(tmpdir) / "speech.wav"
        tmp_ogg = Path(tmpdir) / "speech.ogg"

        audio = tts.infer(text_nfc, voice=voice_preset, apply_watermark=APPLY_WATERMARK)
        write_pcm16_wav(tmp_wav, audio, tts.sample_rate, MIN_PAD_DUR)
        del audio

        cmd = [
            ffmpeg_exe,
            "-v",
            "error",
            "-y",
            "-threads",
            "1",
            "-i",
            str(tmp_wav),
            "-vn",
            "-acodec",
            "libvorbis",
            "-ar",
            str(EXPECTED_SR),
            "-ac",
            str(EXPECTED_CH),
            "-b:a",
            "96k",
            "-map_metadata",
            "-1",
            str(tmp_ogg),
        ]
        proc = subprocess.run(cmd, capture_output=True, timeout=60)
        if proc.returncode != 0:
            raise RuntimeError(
                f"ffmpeg rc={proc.returncode}: {proc.stderr.decode('utf-8', errors='replace')}"
            )
        ok, reason, meta = full_validate_ogg(tmp_ogg, ffmpeg_exe)
        if not ok:
            raise RuntimeError(f"transcoded ogg failed validation: {reason}")

        stage_ogg = dest_cache_ogg.with_suffix(".ogg.tmp")
        shutil.copyfile(tmp_ogg, stage_ogg)
        os.replace(stage_ogg, dest_cache_ogg)
        return meta


def copy_digits_vi_sfx(ogg_dir: Path) -> int:
    """Copy 027_0..9_desc_vi.ogg -> 027_0..9_vi.ogg for spoken digit placement."""
    copied = 0
    for d in range(10):
        src = ogg_dir / "symbols" / f"027_{d}_desc_vi.ogg"
        dst = ogg_dir / "symbols" / f"027_{d}_vi.ogg"
        if src.exists():
            tmp = dst.with_suffix(".ogg.tmp")
            shutil.copyfile(src, tmp)
            os.replace(tmp, dst)
            copied += 1
    return copied


def _load_progress_ckpt(ckpt_path: Path) -> Dict[str, Dict[str, Any]]:
    records: Dict[str, Dict[str, Any]] = {}
    if not ckpt_path.is_file():
        return records
    for line in ckpt_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except Exception:
            continue
        if (
            rec.get("engine") == ENGINE
            and rec.get("precision") == PRECISION
            and unicodedata.normalize("NFC", str(rec.get("voice", ""))) == unicodedata.normalize("NFC", VOICE_NAME)
            and rec.get("target_key")
            and rec.get("sha256")
        ):
            records[rec["target_key"]] = rec
    return records


def _append_progress_ckpt(ckpt_path: Path, rec: Dict[str, Any]) -> None:
    ckpt_path.parent.mkdir(parents=True, exist_ok=True)
    with open(ckpt_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def run_synthesis(
    mode: str,
    ui_manifest_path: Path,
    ui_out_manifest_path: Path,
    ui_ogg_dir: Path,
    stamps_manifest_path: Path,
    cache_dir: Path,
    stamps_ogg_dir: Path,
    category: Optional[str],
    limit: Optional[int],
    prepare_only: bool,
    resume: bool,
    progress_log: Optional[Path],
    only_targets: Optional[List[str]] = None,
) -> Dict[str, Any]:
    do_ui = mode in ("ui", "all")
    do_stamps = mode in ("stamps", "all")
    only_set = set(only_targets) if only_targets else None

    ui_manifest = json.loads(ui_manifest_path.read_text(encoding="utf-8")) if do_ui else None
    stamps_manifest = json.loads(stamps_manifest_path.read_text(encoding="utf-8")) if do_stamps else None

    tasks: List[Dict[str, Any]] = []
    if do_ui and ui_manifest is not None:
        ui_entries = ui_manifest["entries"]
        if category:
            ui_entries = [e for e in ui_entries if e.get("category") == category]
        for e in ui_entries:
            rel_path = e["rel_path"]
            tkey = f"ui:{rel_path}"
            if only_set is not None and tkey not in only_set and rel_path not in only_set:
                continue
            tasks.append(
                {
                    "kind": "ui",
                    "target_key": tkey,
                    "apk_entry": f"assets/data/sounds/vi/{rel_path}",
                    "target_ogg": ui_ogg_dir / rel_path,
                    "tts_text": unicodedata.normalize("NFC", e["tts_text"]),
                    "entry": e,
                }
            )

    if do_stamps and stamps_manifest is not None:
        st_entries = [
            e
            for e in stamps_manifest["entries"]
            if e.get("synthesize") and e.get("kind") != "digit_voice_copy"
        ]
        if category:
            st_entries = [e for e in st_entries if e.get("category") == category]
        for e in st_entries:
            rel_base = e["rel_base"]
            tkey = f"stamp:{rel_base}_desc_vi.ogg"
            if (
                only_set is not None
                and tkey not in only_set
                and f"{rel_base}_desc_vi.ogg" not in only_set
                and rel_base not in only_set
            ):
                continue
            tasks.append(
                {
                    "kind": "stamp",
                    "target_key": tkey,
                    "apk_entry": f"assets/stamps/{rel_base}_desc_vi.ogg",
                    "target_ogg": stamps_ogg_dir / f"{rel_base}_desc_vi.ogg",
                    "tts_text": unicodedata.normalize("NFC", e["tts_text"]),
                    "entry": e,
                }
            )

    if limit is not None:
        tasks = tasks[:limit]

    by_hash_dir = cache_dir / "by_hash"
    by_hash_dir.mkdir(parents=True, exist_ok=True)
    index_path = cache_dir / "cache_index.json"
    cache_index = json.loads(index_path.read_text(encoding="utf-8")) if (resume and index_path.is_file()) else {}

    ckpt_path = cache_dir / "vieneu_progress.jsonl"
    if not resume and ckpt_path.exists():
        ckpt_path.unlink()
    ckpt = _load_progress_ckpt(ckpt_path) if resume else {}

    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    proc = psutil.Process(os.getpid())

    # Pre-capture digit prev_sha256 before overwriting symbols/027_*_vi.ogg
    digit_prev_sha: Dict[int, Optional[str]] = {}
    if do_stamps and limit is None and not category and only_set is None:
        for d in range(10):
            dp = stamps_ogg_dir / "symbols" / f"027_{d}_vi.ogg"
            d_key = f"digit:symbols/027_{d}_vi.ogg"
            if d_key in ckpt and ckpt[d_key].get("prev_sha256"):
                digit_prev_sha[d] = ckpt[d_key]["prev_sha256"]
            else:
                digit_prev_sha[d] = sha256_file(dp) if dp.is_file() else None

    tts = None
    voice_preset = None
    synthesized = 0
    cache_hits = 0
    ckpt_hits = 0
    skipped = 0
    t0 = time.monotonic()

    results_by_key: Dict[str, Dict[str, Any]] = {}

    for idx, t in enumerate(tasks, 1):
        tkey = t["target_key"]
        tts_text = t["tts_text"]
        target_ogg: Path = t["target_ogg"]
        target_ogg.parent.mkdir(parents=True, exist_ok=True)

        existing_ckpt = ckpt.get(tkey)
        if (
            only_set is None
            and resume
            and existing_ckpt is not None
            and unicodedata.normalize("NFC", str(existing_ckpt.get("tts_text", ""))) == tts_text
            and target_ogg.is_file()
        ):
            ok_disk, _, meta_disk = full_validate_ogg(target_ogg, ffmpeg_exe)
            if ok_disk and meta_disk["sha256"] == existing_ckpt.get("sha256"):
                results_by_key[tkey] = {
                    "sha256": meta_disk["sha256"],
                    "prev_sha256": existing_ckpt.get("prev_sha256"),
                    "size_bytes": meta_disk["size"],
                    "duration_s": meta_disk["dur"],
                    "rms": meta_disk["rms"],
                }
                ckpt_hits += 1
                continue

        prev_sha = (
            existing_ckpt.get("prev_sha256")
            if existing_ckpt and existing_ckpt.get("prev_sha256")
            else (sha256_file(target_ogg) if target_ogg.is_file() else None)
        )

        ckey = cache_key_for_text(tts_text)
        cached_ogg = by_hash_dir / f"{ckey}.ogg"
        ok_cache, _, meta_cache = (
            full_validate_ogg(cached_ogg, ffmpeg_exe)
            if (only_set is None and resume and cached_ogg.is_file())
            else (False, "miss", {})
        )

        if ok_cache:
            cache_hits += 1
            meta = meta_cache
        elif prepare_only:
            skipped += 1
            continue
        else:
            if tts is None:
                from vieneu import Vieneu

                print(
                    f"Loading Vieneu(mode={MODEL_MODE!r}, backend={BACKEND!r}, "
                    f"precision={PRECISION!r}, threads={THREADS})...",
                    flush=True,
                )
                tts = Vieneu(mode=MODEL_MODE, backend=BACKEND, precision=PRECISION, threads=THREADS)
                voice_preset = tts.get_preset_voice(VOICE_NAME)
                print(
                    f"Loaded voice preset '{VOICE_NAME}' | RSS={proc.memory_info().rss / 1048576:.1f} MB",
                    flush=True,
                )

            meta = synthesize_one_clip(tts, voice_preset, tts_text, cached_ogg, ffmpeg_exe)
            synthesized += 1
            cache_index[ckey] = {
                "tts_text": tts_text,
                "engine": ENGINE,
                "voice": VOICE_NAME,
                "precision": PRECISION,
                "bytes": meta["size"],
                "sha256": meta["sha256"],
                "duration_s": meta["dur"],
                "rms": meta["rms"],
            }
            if synthesized % 25 == 0:
                atomic_write_json(index_path, cache_index)
                gc.collect()
                print(
                    f"  [GC] synth={synthesized} | RSS={proc.memory_info().rss / 1048576:.1f} MB",
                    flush=True,
                )

        tmp_out = target_ogg.with_suffix(".ogg.tmp")
        shutil.copyfile(cached_ogg, tmp_out)
        os.replace(tmp_out, target_ogg)

        rec = {
            "engine": ENGINE,
            "voice": VOICE_NAME,
            "precision": PRECISION,
            "target_key": tkey,
            "apk_entry": t["apk_entry"],
            "tts_text": tts_text,
            "sha256": meta["sha256"],
            "prev_sha256": prev_sha,
            "size_bytes": meta["size"],
            "duration_s": meta["dur"],
            "rms": meta["rms"],
            "ts_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        _append_progress_ckpt(ckpt_path, rec)
        results_by_key[tkey] = {
            "sha256": meta["sha256"],
            "prev_sha256": prev_sha,
            "size_bytes": meta["size"],
            "duration_s": meta["dur"],
            "rms": meta["rms"],
        }

        if idx % 25 == 0 or idx == len(tasks):
            elapsed = time.monotonic() - t0
            msg = (
                f"[{idx}/{len(tasks)}] synth={synthesized} cache_hits={cache_hits} "
                f"ckpt_hits={ckpt_hits} elapsed={elapsed:.1f}s RSS={proc.memory_info().rss / 1048576:.1f}MB"
            )
            print(msg, flush=True)
            if progress_log is not None:
                progress_log.write_text(
                    f"Last updated: {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}\n{msg}\n",
                    encoding="utf-8",
                )

    if cache_index:
        atomic_write_json(index_path, cache_index)

    if tts is not None:
        del tts
        gc.collect()

    digits_copied = 0
    if do_stamps and not prepare_only and only_set is None:
        digits_copied = copy_digits_vi_sfx(stamps_ogg_dir)
        if limit is None and not category:
            for d in range(10):
                dp = stamps_ogg_dir / "symbols" / f"027_{d}_vi.ogg"
                ok_d, reason_d, meta_d = full_validate_ogg(dp, ffmpeg_exe)
                if not ok_d:
                    raise RuntimeError(f"Digit copy 027_{d}_vi.ogg invalid: {reason_d}")
                _append_progress_ckpt(
                    ckpt_path,
                    {
                        "engine": ENGINE,
                        "voice": VOICE_NAME,
                        "precision": PRECISION,
                        "target_key": f"digit:symbols/027_{d}_vi.ogg",
                        "apk_entry": f"assets/stamps/symbols/027_{d}_vi.ogg",
                        "sha256": meta_d["sha256"],
                        "prev_sha256": digit_prev_sha.get(d),
                        "size_bytes": meta_d["size"],
                        "duration_s": meta_d["dur"],
                        "rms": meta_d["rms"],
                        "ts_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    },
                )

    # Emit provenance manifests when full (unfiltered) runs complete, or patch selectively for --only-targets
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if only_set is not None and not prepare_only:
        if do_ui and ui_out_manifest_path.is_file():
            ui_out = json.loads(ui_out_manifest_path.read_text(encoding="utf-8"))
            updated_ui_count = 0
            for e in ui_out.get("entries", []):
                tkey = f"ui:{e['rel_path']}"
                if tkey in results_by_key:
                    res = results_by_key[tkey]
                    e["sha256"] = res["sha256"]
                    if not e.get("prev_sha256") and res.get("prev_sha256"):
                        e["prev_sha256"] = res["prev_sha256"]
                    e["size_bytes"] = res["size_bytes"]
                    e["duration_s"] = res["duration_s"]
                    e["rms"] = res["rms"]
                    updated_ui_count += 1
            if updated_ui_count:
                ui_out["generated_at_utc"] = now_utc
                atomic_write_json(ui_out_manifest_path, ui_out)
                print(f"Patched {ui_out_manifest_path} ({updated_ui_count} UI entries)", flush=True)

        if do_stamps and stamps_manifest_path.is_file():
            st_out = json.loads(stamps_manifest_path.read_text(encoding="utf-8"))
            updated_st_count = 0
            for e in st_out.get("entries", []):
                if e.get("synthesize"):
                    tkey = f"stamp:{e['rel_base']}_desc_vi.ogg"
                    if tkey in results_by_key:
                        res = results_by_key[tkey]
                        e["sha256"] = res["sha256"]
                        if not e.get("prev_sha256") and res.get("prev_sha256"):
                            e["prev_sha256"] = res["prev_sha256"]
                        e["size_bytes"] = res["size_bytes"]
                        e["duration_s"] = res["duration_s"]
                        e["rms"] = res["rms"]
                        updated_st_count += 1
            if updated_st_count:
                st_out["generated_at_utc"] = now_utc
                atomic_write_json(stamps_manifest_path, st_out)
                print(f"Patched {stamps_manifest_path} ({updated_st_count} stamp entries)", flush=True)

    if do_ui and ui_manifest is not None and limit is None and not category and not prepare_only and only_set is None:
        ui_out_entries: List[Dict[str, Any]] = []
        for e in ui_manifest["entries"]:
            rel_path = e["rel_path"]
            tkey = f"ui:{rel_path}"
            res = results_by_key[tkey]
            ui_out_entries.append(
                {
                    "rel_path": rel_path,
                    "apk_entry": f"assets/data/sounds/vi/{rel_path}",
                    "category": e.get("category"),
                    "key": e.get("key"),
                    "vi_text": e.get("vi_text"),
                    "tts_text": unicodedata.normalize("NFC", e["tts_text"]),
                    "sha256": res["sha256"],
                    "prev_sha256": res.get("prev_sha256"),
                    "size_bytes": res["size_bytes"],
                    "duration_s": res["duration_s"],
                    "rms": res["rms"],
                }
            )
        ui_out = {
            "schema_version": ui_manifest.get("schema_version", 1),
            "engine": ENGINE,
            "model": MODEL_MODE,
            "backend": BACKEND,
            "voice": VOICE_NAME,
            "precision": PRECISION,
            "apply_watermark": APPLY_WATERMARK,
            "concurrency_limit": CONCURRENCY_LIMIT,
            "generated_at_utc": now_utc,
            "audio_prefix": "assets/data/sounds/vi/",
            "total_entries": len(ui_out_entries),
            "entries": ui_out_entries,
        }
        atomic_write_json(ui_out_manifest_path, ui_out)
        print(f"Wrote {ui_out_manifest_path} ({len(ui_out_entries)} UI entries)", flush=True)

    if do_stamps and stamps_manifest is not None and limit is None and not category and not prepare_only and only_set is None:
        base_entries = [
            e for e in stamps_manifest["entries"] if e.get("kind") != "digit_voice_copy"
        ]
        updated_entries: List[Dict[str, Any]] = []
        digit_meta_by_num: Dict[int, Dict[str, Any]] = {}

        for e in base_entries:
            new_e = dict(e)
            if new_e.get("synthesize"):
                rel_base = new_e["rel_base"]
                tkey = f"stamp:{rel_base}_desc_vi.ogg"
                res = results_by_key[tkey]
                new_e["ogg_entry"] = f"assets/stamps/{rel_base}_desc_vi.ogg"
                new_e["sha256"] = res["sha256"]
                new_e["prev_sha256"] = res.get("prev_sha256")
                new_e["size_bytes"] = res["size_bytes"]
                new_e["duration_s"] = res["duration_s"]
                new_e["rms"] = res["rms"]
                for d in range(10):
                    if rel_base == f"symbols/027_{d}":
                        digit_meta_by_num[d] = {
                            "tts_text": new_e.get("tts_text"),
                            "vi_text": new_e.get("vi_text"),
                            "en_text": new_e.get("en_text"),
                        }
            updated_entries.append(new_e)

        for d in range(10):
            dp = stamps_ogg_dir / "symbols" / f"027_{d}_vi.ogg"
            ok_d, reason_d, meta_d = full_validate_ogg(dp, ffmpeg_exe)
            if not ok_d:
                raise RuntimeError(f"Digit copy 027_{d}_vi.ogg invalid: {reason_d}")
            d_info = digit_meta_by_num.get(d, {})
            updated_entries.append(
                {
                    "rel_base": f"symbols/027_{d}",
                    "category": "symbols",
                    "has_png": True,
                    "synthesize": False,
                    "kind": "digit_voice_copy",
                    "ogg_entry": f"assets/stamps/symbols/027_{d}_vi.ogg",
                    "source_ogg_entry": f"assets/stamps/symbols/027_{d}_desc_vi.ogg",
                    "en_text": d_info.get("en_text"),
                    "vi_text": d_info.get("vi_text"),
                    "tts_text": d_info.get("tts_text"),
                    "sha256": meta_d["sha256"],
                    "prev_sha256": digit_prev_sha.get(d),
                    "size_bytes": meta_d["size"],
                    "duration_s": meta_d["dur"],
                    "rms": meta_d["rms"],
                }
            )

        updated_stamps = {
            "engine": ENGINE,
            "model": MODEL_MODE,
            "backend": BACKEND,
            "voice": VOICE_NAME,
            "precision": PRECISION,
            "apply_watermark": APPLY_WATERMARK,
            "concurrency_limit": CONCURRENCY_LIMIT,
            "generated_at_utc": now_utc,
            "total_txt": stamps_manifest.get("total_txt", 953),
            "synthesis_targets": sum(1 for e in updated_entries if e.get("synthesize")),
            "digit_voice_copies": 10,
            "unique_tts_clips": len(
                {e["tts_text"] for e in updated_entries if e.get("synthesize")}
            ),
            "missing_vi_filled": stamps_manifest.get("missing_vi_filled", 57),
            "entries": updated_entries,
        }
        atomic_write_json(stamps_manifest_path, updated_stamps)
        print(
            f"Wrote {stamps_manifest_path} "
            f"({updated_stamps['synthesis_targets']} synth + 10 digit copies = "
            f"{sum(1 for e in updated_entries if e.get('sha256'))} SHA-256 entries)",
            flush=True,
        )

    return {
        "mode": mode,
        "targets": len(tasks),
        "synthesized": synthesized,
        "cache_hits": cache_hits,
        "ckpt_hits": ckpt_hits,
        "skipped": skipped,
        "digits_vi_copied": digits_copied,
    }


def validate_all_oggs(
    mode: str,
    ui_manifest_path: Path,
    ui_ogg_dir: Path,
    stamps_manifest_path: Path,
    stamps_ogg_dir: Path,
) -> Dict[str, Any]:
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    failures: List[str] = []
    min_size = 10**9
    max_size = 0
    total_bytes = 0
    checked = 0
    digit_ok = 0

    if mode in ("ui", "all"):
        ui_manifest = json.loads(ui_manifest_path.read_text(encoding="utf-8"))
        for e in ui_manifest["entries"]:
            p = ui_ogg_dir / e["rel_path"]
            ok, reason, meta = full_validate_ogg(p, ffmpeg_exe)
            checked += 1
            if not ok:
                failures.append(f"ui/{e['rel_path']}: {reason}")
            else:
                sz = int(meta["size"])
                min_size = min(min_size, sz)
                max_size = max(max_size, sz)
                total_bytes += sz

    if mode in ("stamps", "all"):
        st_manifest = json.loads(stamps_manifest_path.read_text(encoding="utf-8"))
        targets = [e for e in st_manifest["entries"] if e.get("synthesize")]
        for entry in targets:
            p = stamps_ogg_dir / f"{entry['rel_base']}_desc_vi.ogg"
            ok, reason, meta = full_validate_ogg(p, ffmpeg_exe)
            checked += 1
            if not ok:
                failures.append(f"{entry['rel_base']}_desc_vi.ogg: {reason}")
            else:
                sz = int(meta["size"])
                min_size = min(min_size, sz)
                max_size = max(max_size, sz)
                total_bytes += sz

        for d in range(10):
            dp = stamps_ogg_dir / "symbols" / f"027_{d}_vi.ogg"
            ok, reason, meta = full_validate_ogg(dp, ffmpeg_exe)
            if not ok:
                failures.append(f"symbols/027_{d}_vi.ogg: {reason}")
            else:
                digit_ok += 1

    return {
        "mode": mode,
        "validated": checked - len(failures),
        "expected": checked,
        "digits_vi_validated": digit_ok,
        "failures": failures[:10],
        "failure_count": len(failures),
        "total_bytes": total_bytes,
        "min_bytes": min_size if total_bytes else 0,
        "max_bytes": max_size,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Synthesize and validate Tux Paint Vietnamese UI + stamp OGGs via VieNeu-TTS"
    )
    parser.add_argument("--mode", choices=["ui", "stamps", "all"], default="stamps")
    parser.add_argument("--ui-manifest", type=Path, default=DEFAULT_UI_MANIFEST)
    parser.add_argument("--ui-out-manifest", type=Path, default=DEFAULT_UI_OUT_MANIFEST)
    parser.add_argument("--ui-ogg-dir", type=Path, default=DEFAULT_UI_OGG_DIR)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR)
    parser.add_argument("--ogg-dir", type=Path, default=DEFAULT_OGG_DIR)
    parser.add_argument("--category", type=str, default=None)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--prepare-only", action="store_true")
    parser.add_argument("--validate-only", action="store_true")
    parser.add_argument("--no-resume", action="store_true")
    parser.add_argument("--progress-log", type=Path, default=None)
    parser.add_argument("--only-targets", nargs="+", default=None)
    args = parser.parse_args()

    if args.validate_only:
        res = validate_all_oggs(
            args.mode,
            args.ui_manifest,
            args.ui_ogg_dir,
            args.manifest,
            args.ogg_dir,
        )
        print(json.dumps(res, ensure_ascii=False))
        sys.exit(0 if res["failure_count"] == 0 else 1)

    res = run_synthesis(
        mode=args.mode,
        ui_manifest_path=args.ui_manifest,
        ui_out_manifest_path=args.ui_out_manifest,
        ui_ogg_dir=args.ui_ogg_dir,
        stamps_manifest_path=args.manifest,
        cache_dir=args.cache_dir,
        stamps_ogg_dir=args.ogg_dir,
        category=args.category,
        limit=args.limit,
        prepare_only=args.prepare_only,
        resume=not args.no_resume,
        progress_log=args.progress_log,
        only_targets=args.only_targets,
    )
    print(json.dumps(res, ensure_ascii=False))


if __name__ == "__main__":
    main()
