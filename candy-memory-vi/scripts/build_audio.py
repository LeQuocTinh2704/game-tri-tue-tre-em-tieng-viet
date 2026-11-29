import argparse
import array
import gc
import hashlib
import json
import math
import os
import subprocess
import sys
import tempfile
import unicodedata
import wave
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import imageio_ffmpeg
import numpy as np
import psutil
from mutagen.oggvorbis import OggVorbis

ENGINE = "vieneu-tts"
MODEL_MODE = "v3turbo"
BACKEND = "onnx"
PRECISION = "fp32"
THREADS = 2
VOICE_NAME = "Trúc Ly"
APPLY_WATERMARK = False
CONCURRENCY_LIMIT = 1

EXPECTED_SR = 44100
EXPECTED_CH = 1
MIN_BYTES = 1024
MIN_DURATION_S = 0.28
MIN_PCM_PEAK = 32

ROOT = Path(__file__).resolve().parent.parent
SOUND_DIR = ROOT / "android" / "assets" / "sound"
MANIFEST_PATH = ROOT / "audio_manifest.json"

CLIPS: Dict[str, str] = {
    "talk_on.ogg": "Bật âm thanh",
    "talk_off.ogg": "Tắt âm thanh",
    "talk_hardness0.ogg": "Mức dễ",
    "talk_hardness1.ogg": "Mức vừa",
    "talk_hardness2.ogg": "Mức khó",
    "guide_intro.ogg": "Con hãy chọn hai ô có viên kẹo giống nhau nhé!",
    "guide_mismatch0.ogg": "Hai hộp này có viên kẹo khác nhau rồi, con thử tìm lại nhé!",
    "guide_mismatch1.ogg": "Chưa giống nhau rồi, con nhớ vị trí viên kẹo vừa mở nhé!",
    "guide_almost.ogg": "Chỉ còn một cặp kẹo nữa thôi, cố lên con nhé!",
    "guide_win0.ogg": "Giỏi quá! Con tìm được hết kẹo rồi!",
    "guide_win1.ogg": "Hoan hô! Con giỏi lắm, mình chơi tiếp nha!",
    "guide_tier_normal.ogg": "Tuyệt vời! Thắng ba ván rồi, mình lên mức vừa nhé!",
    "guide_tier_hard.ogg": "Siêu quá! Thắng ba ván liên tiếp rồi, thử mức khó nhé!",
}

SFX_FILES = [
    "end.ogg",
    "hit0.ogg",
    "hit1.ogg",
    "no0.ogg",
    "no1.ogg",
    "no2.ogg",
    "start.ogg",
    "yes0.ogg",
    "yes1.ogg",
    "yes2.ogg",
]


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def atomic_write_json(path: Path, data: Dict[str, Any]) -> None:
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def validate_ogg_full(ogg_path: Path, ffmpeg_exe: str) -> Tuple[bool, str, Dict[str, Any]]:
    meta: Dict[str, Any] = {}
    if not ogg_path.exists():
        return False, "missing", meta
    data = ogg_path.read_bytes()
    meta["size_bytes"] = len(data)
    if len(data) < MIN_BYTES or not data.startswith(b"OggS"):
        return False, f"invalid size/OggS header ({len(data)} B)", meta

    try:
        info = OggVorbis(str(ogg_path)).info
        meta["sample_rate"] = info.sample_rate
        meta["channels"] = info.channels
        meta["duration_s"] = round(float(info.length), 3)
        if info.sample_rate != EXPECTED_SR or info.channels != EXPECTED_CH:
            return False, f"unexpected format {info.sample_rate}Hz ch={info.channels}", meta
        if not (0.25 <= info.length <= 20.0):
            return False, f"duration {info.length:.3f}s out of [0.25, 20.0]", meta
    except Exception as exc:
        return False, f"mutagen error: {exc}", meta

    dec = subprocess.run(
        [
            ffmpeg_exe,
            "-v",
            "error",
            "-i",
            str(ogg_path),
            "-f",
            "s16le",
            "-ac",
            "1",
            "-ar",
            str(EXPECTED_SR),
            "pipe:1",
        ],
        capture_output=True,
        timeout=30,
    )
    err = dec.stderr.decode("utf-8", errors="replace").strip()
    if dec.returncode != 0 or err:
        return False, f"ffmpeg decode error: {err}", meta

    pcm = dec.stdout
    even_len = len(pcm) - (len(pcm) % 2)
    if even_len == 0:
        return False, "empty PCM", meta

    samples = array.array("h")
    samples.frombytes(pcm[:even_len])
    if sys.byteorder != "little":
        samples.byteswap()
    peak = max(abs(min(samples)), abs(max(samples)))
    sq_sum = sum(s * s for s in samples)
    rms = math.sqrt(sq_sum / len(samples)) / 32768.0
    meta["peak"] = peak
    meta["rms"] = round(rms, 6)
    if peak < MIN_PCM_PEAK:
        return False, f"silent PCM peak={peak} < {MIN_PCM_PEAK}", meta
    return True, "OK", meta


def write_pcm16_wav(wav_path: Path, audio: np.ndarray, sample_rate: int, min_duration_s: float) -> None:
    arr = np.asarray(audio, dtype=np.float32).reshape(-1)
    min_samples = int(math.ceil(min_duration_s * sample_rate))
    if len(arr) < min_samples:
        pad = np.zeros(min_samples - len(arr), dtype=np.float32)
        arr = np.concatenate([arr, pad])
    clipped = np.clip(arr, -1.0, 1.0)
    pcm16 = (clipped * 32767.0).astype("<i2")
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm16.tobytes())


def transcode_wav_to_ogg(ffmpeg_exe: str, wav_path: Path, ogg_path: Path) -> None:
    cmd = [
        ffmpeg_exe,
        "-y",
        "-v",
        "error",
        "-threads",
        "1",
        "-i",
        str(wav_path),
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
        str(ogg_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {res.stderr}")


def load_existing_ledger() -> Dict[str, Dict[str, Any]]:
    if not MANIFEST_PATH.is_file():
        return {}
    try:
        data = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}
    if (
        data.get("engine") != ENGINE
        or data.get("model") != MODEL_MODE
        or data.get("backend") != BACKEND
        or unicodedata.normalize("NFC", str(data.get("voice", ""))) != unicodedata.normalize("NFC", VOICE_NAME)
        or data.get("precision") != PRECISION
    ):
        return {}
    out: Dict[str, Dict[str, Any]] = {}
    for item in data.get("items", []):
        fn = item.get("filename")
        if fn:
            out[fn] = item
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="Candy Memory VieNeu-TTS audio builder")
    parser.add_argument("--force", action="store_true", help="Re-synthesize all 13 spoken clips")
    parser.add_argument("--validate-only", action="store_true", help="Only validate all 23 .ogg files")
    args = parser.parse_args()

    SOUND_DIR.mkdir(parents=True, exist_ok=True)
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    proc = psutil.Process(os.getpid())

    if args.validate_only:
        spoken_hashes = set()
        for fn in CLIPS:
            p = SOUND_DIR / fn
            ok, reason, meta = validate_ogg_full(p, ffmpeg_exe)
            if not ok:
                raise RuntimeError(f"Validation failed for {fn}: {reason}")
            h = sha256_file(p)
            if h in spoken_hashes:
                raise RuntimeError(f"Duplicate spoken hash for {fn}: {h}")
            spoken_hashes.add(h)
        for fn in SFX_FILES:
            p = SOUND_DIR / fn
            ok, reason, _ = validate_ogg_full(p, ffmpeg_exe)
            if not ok:
                raise RuntimeError(f"SFX validation failed for {fn}: {reason}")
        print(f"Validated {len(CLIPS)} spoken + {len(SFX_FILES)} SFX .ogg files cleanly.")
        return

    existing_items = {} if args.force else load_existing_ledger()
    items_to_synth: List[Tuple[str, str, Optional[str]]] = []
    ledger_map: Dict[str, Dict[str, Any]] = {}

    for fn, raw_text in CLIPS.items():
        text_nfc = unicodedata.normalize("NFC", raw_text)
        out_ogg = SOUND_DIR / fn
        prev_record = existing_items.get(fn)
        current_sha = sha256_file(out_ogg) if out_ogg.is_file() else None
        if (
            not args.force
            and prev_record is not None
            and unicodedata.normalize("NFC", str(prev_record.get("tts_text", ""))) == text_nfc
            and current_sha is not None
            and prev_record.get("sha256") == current_sha
        ):
            ok, _, meta = validate_ogg_full(out_ogg, ffmpeg_exe)
            if ok:
                ledger_map[fn] = prev_record
                print(f"SKIP valid Trúc Ly clip: {fn} ({meta['duration_s']}s, {meta['size_bytes']} B)")
                continue
        items_to_synth.append((fn, text_nfc, current_sha))

    if items_to_synth:
        from vieneu import Vieneu

        print(
            f"Loading Vieneu(mode={MODEL_MODE!r}, backend={BACKEND!r}, "
            f"precision={PRECISION!r}, threads={THREADS})..."
        )
        tts = Vieneu(mode=MODEL_MODE, backend=BACKEND, precision=PRECISION, threads=THREADS)
        voice_preset = tts.get_preset_voice(VOICE_NAME)
        print(f"Loaded voice preset '{VOICE_NAME}' | RSS={proc.memory_info().rss / 1048576:.1f} MB")

        with tempfile.TemporaryDirectory(prefix="candy_vieneu_") as td:
            tmp_dir = Path(td)
            for idx, (fn, text_nfc, prev_sha) in enumerate(items_to_synth, 1):
                tmp_wav = tmp_dir / f"{fn}.wav"
                tmp_ogg = tmp_dir / fn
                out_ogg = SOUND_DIR / fn

                audio = tts.infer(text_nfc, voice=voice_preset, apply_watermark=APPLY_WATERMARK)
                write_pcm16_wav(tmp_wav, audio, tts.sample_rate, MIN_DURATION_S)
                del audio

                transcode_wav_to_ogg(ffmpeg_exe, tmp_wav, tmp_ogg)
                ok, reason, meta = validate_ogg_full(tmp_ogg, ffmpeg_exe)
                if not ok:
                    raise RuntimeError(f"Generated {fn} failed validation: {reason}")

                os.replace(tmp_ogg, out_ogg)
                if tmp_wav.exists():
                    tmp_wav.unlink()

                new_sha = sha256_file(out_ogg)
                ledger_map[fn] = {
                    "filename": fn,
                    "path": f"assets/sound/{fn}",
                    "tts_text": text_nfc,
                    "sha256": new_sha,
                    "prev_sha256": prev_sha,
                    "size_bytes": meta["size_bytes"],
                    "duration_s": meta["duration_s"],
                    "rms": meta["rms"],
                }
                print(
                    f"[{idx}/{len(items_to_synth)}] OK {fn} ({meta['size_bytes']} B, "
                    f"{meta['duration_s']}s, rms={meta['rms']}) <- {text_nfc}"
                )
                if idx % 25 == 0:
                    gc.collect()
                    print(f"  [GC] RSS={proc.memory_info().rss / 1048576:.1f} MB")

        del tts
        gc.collect()

    # Final verification across all 13 spoken + 10 SFX
    ordered_items: List[Dict[str, Any]] = []
    spoken_hashes = set()
    for fn in CLIPS:
        entry = ledger_map[fn]
        if entry["sha256"] in spoken_hashes:
            raise RuntimeError(f"Duplicate spoken SHA-256 detected for {fn}: {entry['sha256']}")
        spoken_hashes.add(entry["sha256"])
        ordered_items.append(entry)

    sfx_untouched: List[Dict[str, Any]] = []
    for fn in SFX_FILES:
        p = SOUND_DIR / fn
        ok, reason, meta = validate_ogg_full(p, ffmpeg_exe)
        if not ok:
            raise RuntimeError(f"Untouched SFX {fn} invalid: {reason}")
        sfx_untouched.append(
            {
                "filename": fn,
                "path": f"assets/sound/{fn}",
                "sha256": sha256_file(p),
                "size_bytes": meta["size_bytes"],
                "duration_s": meta["duration_s"],
            }
        )

    manifest = {
        "engine": ENGINE,
        "model": MODEL_MODE,
        "backend": BACKEND,
        "voice": VOICE_NAME,
        "precision": PRECISION,
        "apply_watermark": APPLY_WATERMARK,
        "concurrency_limit": CONCURRENCY_LIMIT,
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "spoken_count": len(ordered_items),
        "items": ordered_items,
        "sfx_untouched": sfx_untouched,
    }
    atomic_write_json(MANIFEST_PATH, manifest)
    print(
        f"Wrote {MANIFEST_PATH} ({len(ordered_items)} spoken items, "
        f"{len(sfx_untouched)} untouched SFX)."
    )


if __name__ == "__main__":
    main()
