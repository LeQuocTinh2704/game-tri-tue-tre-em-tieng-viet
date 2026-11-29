import asyncio
import hashlib
import os
import subprocess
import tempfile
import unicodedata
from pathlib import Path

import edge_tts
import imageio_ffmpeg
from mutagen.oggvorbis import OggVorbis

VOICE = "vi-VN-HoaiMyNeural"
RATE = "-6%"
PITCH = "+2Hz"
CONCURRENCY_LIMIT = 1
MAX_RETRIES = 5

SOUND_DIR = Path(__file__).resolve().parent.parent / "android" / "assets" / "sound"

CLIPS = {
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


async def synth_one(ffmpeg_exe: str, sem: asyncio.Semaphore, tmp_dir: Path, filename: str, text: str) -> None:
    text_nfc = unicodedata.normalize("NFC", text)
    mp3_path = tmp_dir / f"{filename}.mp3"
    tmp_ogg = tmp_dir / filename
    out_ogg = SOUND_DIR / filename

    async with sem:
        for attempt in range(1, MAX_RETRIES + 1):
            try:
                comm = edge_tts.Communicate(text_nfc, VOICE, rate=RATE, pitch=PITCH)
                await comm.save(str(mp3_path))
                if mp3_path.stat().st_size < 256:
                    raise RuntimeError(f"Empty TTS mp3 for {filename}")
                break
            except Exception as exc:
                if attempt == MAX_RETRIES:
                    raise RuntimeError(f"TTS failed for {filename}: {exc}") from exc
                await asyncio.sleep(1.5 * attempt)

        cmd = [
            ffmpeg_exe,
            "-y",
            "-v",
            "error",
            "-i",
            str(mp3_path),
            "-vn",
            "-ar",
            "44100",
            "-ac",
            "1",
            "-c:a",
            "libvorbis",
            "-b:a",
            "96k",
            "-map_metadata",
            "-1",
            str(tmp_ogg),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"ffmpeg failed for {filename}: {res.stderr}")

        tmp_ogg.replace(out_ogg)
        if mp3_path.exists():
            mp3_path.unlink()
        print(f"OK {filename} ({out_ogg.stat().st_size} B) <- {text_nfc}")


def verify_all_oggs(ffmpeg_exe: str) -> None:
    oggs = sorted(SOUND_DIR.glob("*.ogg"))
    guide_hashes = {}
    for p in oggs:
        info = OggVorbis(str(p)).info
        if info.sample_rate != 44100 or info.channels != 1:
            raise RuntimeError(f"{p.name}: unexpected format {info.sample_rate}Hz ch={info.channels}")
        dec = subprocess.run(
            [ffmpeg_exe, "-v", "error", "-i", str(p), "-f", "null", "-"],
            capture_output=True,
            text=True,
        )
        if dec.returncode != 0 or dec.stderr.strip():
            raise RuntimeError(f"{p.name}: ffmpeg decode error: {dec.stderr}")
        if p.name.startswith("guide_"):
            h = hashlib.sha256(p.read_bytes()).hexdigest()
            if h in guide_hashes.values():
                raise RuntimeError(f"{p.name}: duplicate guidance hash {h}")
            guide_hashes[p.name] = h
    print(f"Verified {len(oggs)} .ogg files (44100Hz mono, 0 decode errors, {len(guide_hashes)} unique guide_* hashes).")


async def main() -> None:
    SOUND_DIR.mkdir(parents=True, exist_ok=True)
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    sem = asyncio.Semaphore(CONCURRENCY_LIMIT)
    with tempfile.TemporaryDirectory() as td:
        tmp_dir = Path(td)
        for filename, text in CLIPS.items():
            await synth_one(ffmpeg_exe, sem, tmp_dir, filename, text)
    verify_all_oggs(ffmpeg_exe)


if __name__ == "__main__":
    asyncio.run(main())
