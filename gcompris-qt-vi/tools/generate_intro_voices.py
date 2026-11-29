#!/usr/bin/env python3
"""
tools/generate_intro_voices.py
Synthesizes Vietnamese spoken introductory instructions (intro/<activity>.ogg)
for 60 preschool & early-logic GCompris activities using VieNeu-TTS (Trúc Ly,
v3turbo ONNX fp32) at 44.1 kHz mono Ogg Vorbis, then packs ALL audio prompts
in build/audio/vi/ into voices-vi.rcc under virtual prefix gcompris/data/voices-ogg/vi/
with uncompressed raw Vorbis payloads (flags=0x0000).
"""

import argparse
import gc
import logging
import os
import sys
import tempfile
import unicodedata
from pathlib import Path
from typing import Any, Dict, List

import imageio_ffmpeg
import mutagen.oggvorbis

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from tools.tts_generator import (
    APPLY_WATERMARK,
    BACKEND,
    DEFAULT_VOICE,
    MIN_DURATION_INTRO_S,
    MODEL_MODE,
    PRECISION,
    THREADS,
    transcode_to_ogg,
    validate_ogg,
    write_pcm16_wav,
)
from tools.rcc_packer import RCCBuilder, RCCValidator
from tests.binary_parsers import RccV2Parser, OggVorbisParser

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger("IntroVoices")


# 60 warm Southern Vietnamese spoken introductory prompts for preschool & logic games (age 4)
INTRO_PROMPTS: List[Dict[str, str]] = [
    {"name": "colors", "prompt": "Bé hãy lắng nghe tên màu sắc rồi chạm vào chú vịt có màu đúng nhé!"},
    {"name": "advanced_colors", "prompt": "Bé hãy lắng nghe rồi chạm vào chú bướm có màu sắc đúng nhé!"},
    {"name": "color_mix", "prompt": "Bé hãy pha các màu sơn với nhau để tạo ra màu sắc giống hình mẫu nhé!"},
    {"name": "color_mix_light", "prompt": "Bé hãy điều chỉnh ánh sáng màu để tạo ra màu sắc giống hình mẫu nhé!"},
    {"name": "babyshapes", "prompt": "Bé hãy kéo từng mảnh ghép đặt vào đúng bóng của nó nhé!"},
    {"name": "babymatch", "prompt": "Bé hãy kéo các hình ảnh đặt vào đúng vị trí tương ứng nhé!"},
    {"name": "baby_tangram", "prompt": "Bé hãy xoay và ghép các mảnh hình để tạo thành bức tranh hoàn chỉnh nhé!"},
    {"name": "tangram", "prompt": "Bé hãy sắp xếp bảy mảnh ghép hình học để tạo thành hình mẫu nhé!"},
    {"name": "baby_mouse", "prompt": "Bé hãy chạm vào màn hình hoặc di chuyển để khám phá các điều thú vị nhé!"},
    {"name": "baby_keyboard", "prompt": "Bé hãy bấm một phím bất kỳ để nghe đọc chữ cái và xem hình vui nhộn nhé!"},
    {"name": "erase", "prompt": "Bé hãy vuốt nhẹ lên màn hình để lau sạch các đám mây và xem bức tranh bên dưới nhé!"},
    {"name": "erase_clic", "prompt": "Bé hãy chạm vào từng ô để mở bức tranh bí mật bên dưới nhé!"},
    {"name": "erase_2clic", "prompt": "Bé hãy chạm hai lần liên tiếp vào từng ô để khám phá bức tranh bên dưới nhé!"},
    {"name": "clickgame", "prompt": "Bé hãy chạm nhanh vào những chú cá đang bơi trước khi chúng bơi đi mất nhé!"},
    {"name": "click_on_letter", "prompt": "Bé hãy lắng nghe tên chữ cái rồi chạm vào toa tàu có chữ cái thường đúng nhé!"},
    {"name": "click_on_letter_up", "prompt": "Bé hãy lắng nghe tên chữ cái rồi chạm vào toa tàu có chữ cái in hoa đúng nhé!"},
    {"name": "gletters", "prompt": "Bé hãy gõ các chữ cái đang rơi xuống trước khi chúng chạm đất nhé!"},
    {"name": "wordsgame", "prompt": "Bé hãy gõ đầy đủ các từ đang rơi xuống trước khi chúng chạm đất nhé!"},
    {"name": "alphabet-sequence", "prompt": "Bé hãy chạm vào các chữ cái theo đúng thứ tự bảng chữ cái nhé!"},
    {"name": "missing-letter", "prompt": "Bé hãy nhìn hình rồi chọn chữ cái còn thiếu để hoàn thành từ nhé!"},
    {"name": "smallnumbers", "prompt": "Bé hãy đếm số chấm trên xúc xắc rồi chạm vào số tương ứng nhé!"},
    {"name": "smallnumbers2", "prompt": "Bé hãy đếm tổng số chấm trên các quân đô mi nô rồi chọn con số đúng nhé!"},
    {"name": "enumerate", "prompt": "Bé hãy đếm xem mỗi loại trái cây có bao nhiêu trái rồi chọn số đúng nhé!"},
    {"name": "numbers-odd-even", "prompt": "Bé hãy điều khiển máy bay chạm vào các đám mây mang số chẵn hoặc số lẻ đúng yêu cầu nhé!"},
    {"name": "reversecount", "prompt": "Bé hãy đếm số ô băng để giúp chú chim cánh cụt nhảy tới chỗ chú cá nhé!"},
    {"name": "learn_digits", "prompt": "Bé hãy lắng nghe con số rồi chạm vào đúng số chấm tròn tương ứng nhé!"},
    {"name": "learn_quantities", "prompt": "Bé hãy chọn đúng số lượng trái cam theo con số được yêu cầu nhé!"},
    {"name": "learn_additions", "prompt": "Bé hãy tính nhẩm phép cộng rồi chạm vào số chấm tròn đúng kết quả nhé!"},
    {"name": "learn_subtractions", "prompt": "Bé hãy tính nhẩm phép trừ rồi chọn kết quả đúng nhé!"},
    {"name": "magic-hat-plus", "prompt": "Bé hãy quan sát xem có bao nhiêu ngôi sao bay vào dưới chiếc nón phép thuật nhé!"},
    {"name": "magic-hat-minus", "prompt": "Bé hãy đếm xem còn lại bao nhiêu ngôi sao dưới chiếc nón phép thuật nhé!"},
    {"name": "memory", "prompt": "Bé hãy lật các tấm thẻ để tìm hai hình giống hệt nhau nhé!"},
    {"name": "memory-enumerate", "prompt": "Bé hãy lật thẻ để ghép con số với tấm thẻ có đúng số con bướm nhé!"},
    {"name": "memory-sound", "prompt": "Bé hãy lắng nghe và ghép đôi hai chú chim cánh cụt phát ra âm thanh giống nhau nhé!"},
    {"name": "maze", "prompt": "Bé hãy dẫn đường cho chú chim cánh cụt đi qua mê cung để về tới cửa nhé!"},
    {"name": "mazeinvisible", "prompt": "Bé hãy ghi nhớ bản đồ và dẫn đường cho chú chim cánh cụt vượt qua mê cung tàng hình nhé!"},
    {"name": "mazerelative", "prompt": "Bé hãy chỉ đường rẽ trái, rẽ phải cho chú chim cánh cụt thoát khỏi mê cung nhé!"},
    {"name": "programmingMaze", "prompt": "Bé hãy xếp các lệnh di chuyển để lập trình giúp chú chim cánh cụt đi ăn cá nhé!"},
    {"name": "algorithm", "prompt": "Bé hãy quan sát quy luật của dãy hình bên trên rồi chọn hình tiếp theo còn thiếu nhé!"},
    {"name": "frieze", "prompt": "Bé hãy quan sát quy luật màu sắc và hình khối để xếp lại dãy hình cho đúng nhé!"},
    {"name": "mosaic", "prompt": "Bé hãy chọn các viên đá màu sắc để xếp lại bức tranh giống hệt khung mẫu nhé!"},
    {"name": "redraw", "prompt": "Bé hãy vẽ lại bức tranh vào lưới bên cạnh sao cho giống hệt hình mẫu nhé!"},
    {"name": "redraw_symmetrical", "prompt": "Bé hãy tô các ô bên phải đối xứng qua trục giữa với hình mẫu bên trái nhé!"},
    {"name": "sudoku", "prompt": "Bé hãy đặt các hình vào ô trống sao cho mỗi hàng và mỗi cột không có hai hình trùng nhau nhé!"},
    {"name": "superbrain", "prompt": "Bé hãy suy luận dựa trên gợi ý để tìm ra dãy màu bí mật nhé!"},
    {"name": "scalesboard", "prompt": "Bé hãy đặt các quả cân lên đĩa cân để hai bên thăng bằng nhau nhé!"},
    {"name": "positions", "prompt": "Bé hãy quan sát vị trí của cậu bé so với chiếc hộp rồi chọn đáp án đúng nhé!"},
    {"name": "photo_hunter", "prompt": "Bé hãy tinh mắt tìm và chạm vào các điểm khác biệt giữa hai bức tranh nhé!"},
    {"name": "details", "prompt": "Bé hãy quan sát kỹ rồi ghép các chi tiết nhỏ vào đúng vị trí trên bức tranh lớn nhé!"},
    {"name": "categorization", "prompt": "Bé hãy xếp các hình ảnh vào nhóm đúng hoặc nhóm còn lại nhé!"},
    {"name": "chronos", "prompt": "Bé hãy sắp xếp các bức tranh theo đúng trình tự thời gian câu chuyện nhé!"},
    {"name": "hanoi_real", "prompt": "Bé hãy di chuyển toàn bộ tháp đĩa sang cọc bên phải, nhớ không đặt đĩa lớn lên trên đĩa nhỏ nhé!"},
    {"name": "tic_tac_toe", "prompt": "Bé hãy đánh dấu sao cho tạo thành một hàng ba ô liên tiếp trước nhé!"},
    {"name": "align4", "prompt": "Bé hãy thả các quân cờ để xếp được bốn quân cùng màu thẳng hàng nhé!"},
    {"name": "graph-coloring", "prompt": "Bé hãy tô màu các vùng sao cho hai vùng cạnh nhau không trùng màu nhé!"},
    {"name": "lightsoff", "prompt": "Bé hãy chạm vào các ô cửa sổ để tắt hết toàn bộ ánh đèn trong ngôi nhà nhé!"},
    {"name": "followline", "prompt": "Bé hãy di chuyển ngón tay khéo léo dọc theo ống nước để tưới hoa nhé!"},
    {"name": "railroad", "prompt": "Bé hãy ghi nhớ thứ tự các toa tàu vừa chạy qua rồi xếp lại đoàn tàu giống hệt nhé!"},
    {"name": "clockgame", "prompt": "Bé hãy xoay kim giờ và kim phút trên mặt đồng hồ cho đúng giờ được yêu cầu nhé!"},
    {"name": "lang", "prompt": "Bé hãy lắng nghe và cùng học các từ vựng tiếng Việt qua hình ảnh sinh động nhé!"},
]


def validate_intro_ogg(ogg_path: Path) -> Dict[str, Any]:
    if not ogg_path.exists():
        raise ValueError(f"Missing {ogg_path}")
    size = ogg_path.stat().st_size
    if size < 1024:
        raise ValueError(f"File too small ({size} bytes): {ogg_path}")
    audio = mutagen.oggvorbis.OggVorbis(str(ogg_path))
    if audio.info.sample_rate != 44100:
        raise ValueError(f"Sample rate {audio.info.sample_rate} != 44100")
    if audio.info.channels != 1:
        raise ValueError(f"Channels {audio.info.channels} != 1")
    if not (0.5 <= audio.info.length <= 15.0):
        raise ValueError(f"Duration {audio.info.length:.2f}s out of [0.5, 15.0]s bounds")
    return {
        "size": size,
        "length": round(audio.info.length, 3),
    }


def generate_intro_files(audio_vi_dir: Path, concurrency: int = 1, force: bool = False) -> None:
    intro_dir = audio_vi_dir / "intro"
    intro_dir.mkdir(parents=True, exist_ok=True)
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    if concurrency != 1:
        logger.warning(f"Overriding concurrency={concurrency} -> 1 for hardware safety.")

    pending: List[Dict[str, str]] = []
    for item in INTRO_PROMPTS:
        out_ogg = intro_dir / f"{item['name']}.ogg"
        if not force and out_ogg.exists() and out_ogg.stat().st_size >= 1024:
            try:
                info = validate_intro_ogg(out_ogg)
                logger.info(f"Existing valid: intro/{item['name']}.ogg ({info['length']}s, {info['size']}B)")
                continue
            except Exception:
                pass
        pending.append(item)

    if pending:
        from vieneu import Vieneu

        tts = Vieneu(mode=MODEL_MODE, backend=BACKEND, precision=PRECISION, threads=THREADS)
        voice_preset = tts.get_preset_voice(DEFAULT_VOICE)
        with tempfile.TemporaryDirectory(prefix="gc_intro_vieneu_") as tmpdir:
            tmp_dir = Path(tmpdir)
            for idx, item in enumerate(pending, 1):
                out_ogg = intro_dir / f"{item['name']}.ogg"
                tmp_wav = tmp_dir / "in.wav"
                tmp_ogg = tmp_dir / "out.ogg"
                prompt_nfc = unicodedata.normalize("NFC", item["prompt"])
                audio = tts.infer(prompt_nfc, voice=voice_preset, apply_watermark=APPLY_WATERMARK)
                write_pcm16_wav(tmp_wav, audio, tts.sample_rate, MIN_DURATION_INTRO_S)
                del audio
                transcode_to_ogg(tmp_wav, tmp_ogg, ffmpeg_exe)
                info = validate_intro_ogg(tmp_ogg)
                validate_ogg(tmp_ogg, ffmpeg_exe=ffmpeg_exe, min_duration_s=0.5)
                tmp_ogg.replace(out_ogg)
                if tmp_wav.exists():
                    tmp_wav.unlink()
                logger.info(f"GENERATED [{idx}/{len(pending)}]: intro/{item['name']}.ogg ({info['length']}s, {info['size']}B)")
                if idx % 25 == 0:
                    gc.collect()
        del tts
        gc.collect()


def pack_voices_vi_rcc(audio_vi_dir: Path) -> None:
    builder = RCCBuilder()
    ogg_files = sorted(audio_vi_dir.glob("**/*.ogg"))
    logger.info(f"Packing {len(ogg_files)} Ogg Vorbis files into voices-vi.rcc...")

    for ogg_path in ogg_files:
        rel_posix = ogg_path.relative_to(audio_vi_dir).as_posix()
        virt_path = f"gcompris/data/voices-ogg/vi/{rel_posix}"
        raw_bytes = ogg_path.read_bytes()
        # Uncompressed flags=0x0000 for instant mobile audio seek/playback
        builder.add_file(virt_path, raw_bytes, compress=False)

    rcc_bytes = builder.build()

    # Validate with RCCValidator and RccV2Parser
    val_stats = RCCValidator(rcc_bytes).validate()
    if val_stats["errors"]:
        raise RuntimeError(f"RCCValidator errors: {val_stats['errors']}")

    parser = RccV2Parser(rcc_bytes)
    ok, msg = parser.validate_offsets()
    if not ok:
        raise RuntimeError(f"RccV2Parser offset check failed: {msg}")

    if len(rcc_bytes) < 2_000_000:
        raise RuntimeError(f"voices-vi.rcc size ({len(rcc_bytes)} bytes) is under 2,000,000 bytes!")

    targets = [
        REPO_ROOT / "assets/share/GCompris/rcc/voices-vi.rcc",
        REPO_ROOT / "build/audio/voices-vi.rcc",
        REPO_ROOT / "build/modified_rcc/voices-vi.rcc",
    ]
    for tgt in targets:
        tgt.parent.mkdir(parents=True, exist_ok=True)
        tgt.write_bytes(rcc_bytes)
        logger.info(f"Wrote {tgt} ({len(rcc_bytes):,} bytes, {len(ogg_files)} entries)")


def main() -> None:
    parser = argparse.ArgumentParser(description="GCompris Southern Vietnamese Intro Voice Generator")
    parser.add_argument(
        "--concurrency",
        type=int,
        default=1,
        help="Concurrent synthesis workers (default: 1)",
    )
    parser.add_argument(
        "--no-pack",
        action="store_true",
        help="Only generate missing intro/*.ogg files without packing voices-vi.rcc",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Force regeneration of all intro/*.ogg files",
    )
    args = parser.parse_args()

    audio_vi_dir = REPO_ROOT / "build/audio/vi"
    generate_intro_files(audio_vi_dir, concurrency=args.concurrency, force=args.force)
    if not args.no_pack:
        pack_voices_vi_rcc(audio_vi_dir)


if __name__ == "__main__":
    main()
