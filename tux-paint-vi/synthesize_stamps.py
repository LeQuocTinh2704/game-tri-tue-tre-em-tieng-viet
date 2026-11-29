#!/usr/bin/env python3
"""
Crash-resumable, strictly sequential (CONCURRENCY_LIMIT = 1) Southern Vietnamese
Edge-TTS + Ogg Vorbis synthesis & validation pipeline for Tux Paint stamps.
"""

from __future__ import annotations

import argparse
import array
import asyncio
import io
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import edge_tts
import imageio_ffmpeg
import mutagen.oggvorbis

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_MANIFEST = BASE_DIR / "stamps_vi_manifest.json"
DEFAULT_CACHE_DIR = BASE_DIR / "build" / "tts_cache"
DEFAULT_OGG_DIR = BASE_DIR / "build" / "stamps_ogg"

CONCURRENCY_LIMIT = 1
MAX_RETRIES = 7
INITIAL_BACKOFF_S = 1.5
EXPECTED_SR = 44100
EXPECTED_CH = 1
MIN_BYTES = 1024
MIN_DUR = 0.2
MAX_DUR = 20.0
MIN_PCM_PEAK = 32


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


def full_validate_ogg(ogg_path: Path, ffmpeg_exe: str) -> Tuple[bool, str, Dict[str, float]]:
    meta: Dict[str, float] = {}
    if not ogg_path.exists():
        return False, "missing", meta
    data = ogg_path.read_bytes()
    meta["size"] = len(data)
    if len(data) < MIN_BYTES or not data.startswith(b"OggS"):
        return False, f"size/header invalid ({len(data)} B)", meta
    try:
        m = mutagen.oggvorbis.OggVorbis(io.BytesIO(data))
        meta["sr"] = m.info.sample_rate
        meta["ch"] = m.info.channels
        meta["dur"] = m.info.length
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
        "8000",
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
    meta["peak"] = peak
    if peak < MIN_PCM_PEAK:
        return False, f"silent PCM peak={peak} < {MIN_PCM_PEAK}", meta
    return True, "OK", meta


def atomic_write_json(path: Path, obj: dict) -> None:
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


async def synthesize_one_clip(
    tts_text: str,
    voice: str,
    rate: str,
    pitch: str,
    dest_cache_ogg: Path,
    ffmpeg_exe: str,
) -> None:
    dest_cache_ogg.parent.mkdir(parents=True, exist_ok=True)
    last_err: Optional[Exception] = None
    for attempt in range(MAX_RETRIES):
        try:
            with tempfile.TemporaryDirectory(prefix="tp_tts_") as tmpdir:
                tmp_mp3 = Path(tmpdir) / "speech.mp3"
                tmp_ogg = Path(tmpdir) / "speech.ogg"
                comm = edge_tts.Communicate(tts_text, voice=voice, rate=rate, pitch=pitch)
                await comm.save(str(tmp_mp3))
                if not tmp_mp3.exists() or tmp_mp3.stat().st_size < 256:
                    raise RuntimeError("edge-tts produced empty mp3")

                cmd = [
                    ffmpeg_exe,
                    "-v",
                    "error",
                    "-y",
                    "-i",
                    str(tmp_mp3),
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
                ok, reason, _ = full_validate_ogg(tmp_ogg, ffmpeg_exe)
                if not ok:
                    raise RuntimeError(f"transcoded ogg failed validation: {reason}")

                stage_ogg = dest_cache_ogg.with_suffix(".ogg.tmp")
                shutil.copyfile(tmp_ogg, stage_ogg)
                os.replace(stage_ogg, dest_cache_ogg)
                return
        except Exception as exc:
            last_err = exc
            delay = INITIAL_BACKOFF_S * (2 ** attempt) + random.uniform(0.0, 0.5)
            await asyncio.sleep(delay)
    raise RuntimeError(f"Failed after {MAX_RETRIES} retries for {tts_text!r}: {last_err}")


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


async def run_synthesis(
    manifest_path: Path,
    cache_dir: Path,
    ogg_dir: Path,
    category: Optional[str],
    limit: Optional[int],
    prepare_only: bool,
    resume: bool,
    progress_log: Optional[Path],
) -> Dict[str, int]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    voice = manifest["voice"]
    rate = manifest["rate"]
    pitch = manifest["pitch"]
    targets = [e for e in manifest["entries"] if e.get("synthesize")]
    if category:
        targets = [e for e in targets if e["category"] == category]
    if limit is not None:
        targets = targets[:limit]

    by_hash_dir = cache_dir / "by_hash"
    by_hash_dir.mkdir(parents=True, exist_ok=True)
    index_path = cache_dir / "cache_index.json"
    if index_path.exists():
        cache_index = json.loads(index_path.read_text(encoding="utf-8"))
    else:
        cache_index = {}

    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    sem = asyncio.Semaphore(CONCURRENCY_LIMIT)
    synthesized = 0
    cache_hits = 0
    skipped = 0
    t0 = time.monotonic()

    for idx, entry in enumerate(targets, 1):
        ckey = entry["cache_key"]
        tts_text = entry["tts_text"]
        rel_base = entry["rel_base"]
        cached_ogg = by_hash_dir / f"{ckey}.ogg"
        target_ogg = ogg_dir / f"{rel_base}_desc_vi.ogg"
        target_ogg.parent.mkdir(parents=True, exist_ok=True)

        async with sem:
            ok_cache, _ = quick_ogg_ok(cached_ogg) if resume else (False, "no-resume")
            if ok_cache:
                cache_hits += 1
            elif prepare_only:
                skipped += 1
                continue
            else:
                await synthesize_one_clip(tts_text, voice, rate, pitch, cached_ogg, ffmpeg_exe)
                synthesized += 1
                cache_index[ckey] = {
                    "tts_text": tts_text,
                    "voice": voice,
                    "rate": rate,
                    "pitch": pitch,
                    "bytes": cached_ogg.stat().st_size,
                }
                atomic_write_json(index_path, cache_index)

        # Copy verified cached clip to per-stamp output path
        need_copy = True
        if resume and target_ogg.exists() and target_ogg.stat().st_size == cached_ogg.stat().st_size:
            need_copy = False
        if need_copy:
            tmp_out = target_ogg.with_suffix(".ogg.tmp")
            shutil.copyfile(cached_ogg, tmp_out)
            os.replace(tmp_out, target_ogg)

        if idx % 50 == 0 or idx == len(targets):
            elapsed = time.monotonic() - t0
            msg = (
                f"[{idx}/{len(targets)}] synth={synthesized} cache_hits={cache_hits} "
                f"elapsed={elapsed:.1f}s"
            )
            print(msg, flush=True)
            if progress_log is not None:
                progress_log.write_text(
                    f"Last updated: {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}\n{msg}\n",
                    encoding="utf-8",
                )

    digits_copied = copy_digits_vi_sfx(ogg_dir)
    return {
        "targets": len(targets),
        "synthesized": synthesized,
        "cache_hits": cache_hits,
        "skipped": skipped,
        "digits_vi_copied": digits_copied,
    }


def validate_all_oggs(manifest_path: Path, ogg_dir: Path) -> Dict[str, object]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    targets = [e for e in manifest["entries"] if e.get("synthesize")]
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    failures: List[str] = []
    min_size = 10**9
    max_size = 0
    total_bytes = 0

    for entry in targets:
        p = ogg_dir / f"{entry['rel_base']}_desc_vi.ogg"
        ok, reason, meta = full_validate_ogg(p, ffmpeg_exe)
        if not ok:
            failures.append(f"{entry['rel_base']}_desc_vi.ogg: {reason}")
        else:
            sz = int(meta["size"])
            min_size = min(min_size, sz)
            max_size = max(max_size, sz)
            total_bytes += sz

    digit_ok = 0
    for d in range(10):
        dp = ogg_dir / "symbols" / f"027_{d}_vi.ogg"
        if dp.exists():
            ok, reason, _ = full_validate_ogg(dp, ffmpeg_exe)
            if not ok:
                failures.append(f"symbols/027_{d}_vi.ogg: {reason}")
            else:
                digit_ok += 1

    return {
        "validated": len(targets) - len(failures),
        "expected": len(targets),
        "digits_vi_validated": digit_ok,
        "failures": failures[:10],
        "failure_count": len(failures),
        "total_bytes": total_bytes,
        "min_bytes": min_size if total_bytes else 0,
        "max_bytes": max_size,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Synthesize and validate Tux Paint stamp Vietnamese OGGs")
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR)
    parser.add_argument("--ogg-dir", type=Path, default=DEFAULT_OGG_DIR)
    parser.add_argument("--category", type=str, default=None)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--prepare-only", action="store_true")
    parser.add_argument("--validate-only", action="store_true")
    parser.add_argument("--no-resume", action="store_true")
    parser.add_argument("--progress-log", type=Path, default=None)
    args = parser.parse_args()

    if args.validate_only:
        res = validate_all_oggs(args.manifest, args.ogg_dir)
        print(json.dumps(res, ensure_ascii=False))
        sys.exit(0 if res["failure_count"] == 0 else 1)

    res = asyncio.run(
        run_synthesis(
            manifest_path=args.manifest,
            cache_dir=args.cache_dir,
            ogg_dir=args.ogg_dir,
            category=args.category,
            limit=args.limit,
            prepare_only=args.prepare_only,
            resume=not args.no_resume,
            progress_log=args.progress_log,
        )
    )
    print(json.dumps(res, ensure_ascii=False))


if __name__ == "__main__":
    main()
