#!/usr/bin/env python3
"""
tools/tts_generator.py
Synthesizes Southern Vietnamese preschool voice prompts using Edge-TTS (vi-VN-HoaiMyNeural)
and transcodes to GCompris-compliant 44.1 kHz mono Ogg Vorbis audio.

Target: GCompris Qt 6 Android (Milestone M2)
Total Prompts: 211 educational prompts in PROMPTS_MANIFEST (+ 60 intro prompts = 271 total).
"""

import argparse
import asyncio
import json
import logging
import os
import random
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Optional

import edge_tts
import imageio_ffmpeg
import mutagen.oggvorbis

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.generate_content_vi_data import CONTENT_VI_MAP
from tools.build_datasets import EXTRAS_145

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)]
)
logger = logging.getLogger("TTS_Generator")

DEFAULT_VOICE = "vi-VN-HoaiMyNeural"
CONCURRENCY_LIMIT = 1
MAX_RETRIES = 7
INITIAL_BACKOFF = 1.5

# ---------------------------------------------------------------------------
# Authoritative Manifest of 211 Preschool Voice Prompts (+ 60 Intro = 271)
# ---------------------------------------------------------------------------
PROMPTS_MANIFEST: List[Dict[str, Any]] = [
    # -----------------------------------------------------------------------
    # Category 1: 29 Vietnamese Alphabet Letters (alphabet/U0061.ogg .. U0079.ogg)
    # -----------------------------------------------------------------------
    {"category": "alphabet", "path": "alphabet/U0061.ogg", "char": "a", "prompt": "a", "rate": "-8%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/U0103.ogg", "char": "ă", "prompt": "á", "rate": "-8%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/U00E2.ogg", "char": "â", "prompt": "chữ ớ", "rate": "-8%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/U0062.ogg", "char": "b", "prompt": "bờ", "rate": "-8%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/U0063.ogg", "char": "c", "prompt": "cờ", "rate": "-8%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/U0064.ogg", "char": "d", "prompt": "dờ", "rate": "-8%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/U0111.ogg", "char": "đ", "prompt": "đờ", "rate": "-8%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/U0065.ogg", "char": "e", "prompt": "e", "rate": "-8%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/U00EA.ogg", "char": "ê", "prompt": "chữ ê", "rate": "-8%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/U0067.ogg", "char": "g", "prompt": "gờ", "rate": "-8%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/U0068.ogg", "char": "h", "prompt": "hát", "rate": "-8%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/U0069.ogg", "char": "i", "prompt": "i", "rate": "-8%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/U006B.ogg", "char": "k", "prompt": "ca", "rate": "-8%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/U006C.ogg", "char": "l", "prompt": "lờ", "rate": "-8%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/U006D.ogg", "char": "m", "prompt": "mờ", "rate": "-8%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/U006E.ogg", "char": "n", "prompt": "nờ", "rate": "-8%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/U006F.ogg", "char": "o", "prompt": "chữ o", "rate": "-8%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/U00F4.ogg", "char": "ô", "prompt": "ô", "rate": "-8%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/U01A1.ogg", "char": "ơ", "prompt": "ơ", "rate": "-8%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/U0070.ogg", "char": "p", "prompt": "pê", "rate": "-8%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/U0071.ogg", "char": "q", "prompt": "cu", "rate": "-8%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/U0072.ogg", "char": "r", "prompt": "rờ", "rate": "-8%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/U0073.ogg", "char": "s", "prompt": "ét sì", "rate": "-8%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/U0074.ogg", "char": "t", "prompt": "tờ", "rate": "-8%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/U0075.ogg", "char": "u", "prompt": "u", "rate": "-8%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/U01B0.ogg", "char": "ư", "prompt": "ư", "rate": "-8%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/U0076.ogg", "char": "v", "prompt": "vờ", "rate": "-8%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/U0078.ogg", "char": "x", "prompt": "ích xì", "rate": "-8%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/U0079.ogg", "char": "y", "prompt": "i dài", "rate": "-8%", "pitch": "+2Hz"},

    # -----------------------------------------------------------------------
    # Category 1b: 4 ASCII Latin Fallback Letters (f, j, w, z)
    # -----------------------------------------------------------------------
    {"category": "alphabet", "path": "alphabet/U0066.ogg", "char": "f", "prompt": "ép", "rate": "-8%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/U006A.ogg", "char": "j", "prompt": "ji", "rate": "-8%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/U0077.ogg", "char": "w", "prompt": "vê kép", "rate": "-8%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/U007A.ogg", "char": "z", "prompt": "dét", "rate": "-8%", "pitch": "+2Hz"},

    # -----------------------------------------------------------------------
    # Category 2: 10 Preschool Digits 0–9 (alphabet/U0030.ogg .. U0039.ogg)
    # -----------------------------------------------------------------------
    {"category": "alphabet", "path": "alphabet/U0030.ogg", "char": "0", "prompt": "không", "rate": "-8%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/U0031.ogg", "char": "1", "prompt": "một", "rate": "-8%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/U0032.ogg", "char": "2", "prompt": "hai", "rate": "-8%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/U0033.ogg", "char": "3", "prompt": "ba", "rate": "-8%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/U0034.ogg", "char": "4", "prompt": "bốn", "rate": "-8%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/U0035.ogg", "char": "5", "prompt": "năm", "rate": "-8%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/U0036.ogg", "char": "6", "prompt": "sáu", "rate": "-8%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/U0037.ogg", "char": "7", "prompt": "bảy", "rate": "-8%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/U0038.ogg", "char": "8", "prompt": "tám", "rate": "-8%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/U0039.ogg", "char": "9", "prompt": "chín", "rate": "-8%", "pitch": "+2Hz"},

    # -----------------------------------------------------------------------
    # Category 3: 11 Preschool Numbers 10–20 (alphabet/10.ogg .. 20.ogg)
    # -----------------------------------------------------------------------
    {"category": "alphabet", "path": "alphabet/10.ogg", "number": 10, "prompt": "mười", "rate": "-5%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/11.ogg", "number": 11, "prompt": "mười một", "rate": "-5%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/12.ogg", "number": 12, "prompt": "mười hai", "rate": "-5%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/13.ogg", "number": 13, "prompt": "mười ba", "rate": "-5%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/14.ogg", "number": 14, "prompt": "mười bốn", "rate": "-5%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/15.ogg", "number": 15, "prompt": "mười lăm", "rate": "-5%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/16.ogg", "number": 16, "prompt": "mười sáu", "rate": "-5%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/17.ogg", "number": 17, "prompt": "mười bảy", "rate": "-5%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/18.ogg", "number": 18, "prompt": "mười tám", "rate": "-5%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/19.ogg", "number": 19, "prompt": "mười chín", "rate": "-5%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/20.ogg", "number": 20, "prompt": "hai mươi", "rate": "-5%", "pitch": "+2Hz"},

    # -----------------------------------------------------------------------
    # Category 4: 11 Colors (colors/black.ogg .. yellow.ogg)
    # -----------------------------------------------------------------------
    {"category": "colors", "path": "colors/black.ogg", "key": "black", "prompt": "màu đen", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "colors", "path": "colors/blue.ogg", "key": "blue", "prompt": "màu xanh dương", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "colors", "path": "colors/brown.ogg", "key": "brown", "prompt": "màu nâu", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "colors", "path": "colors/green.ogg", "key": "green", "prompt": "màu xanh lá", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "colors", "path": "colors/grey.ogg", "key": "grey", "prompt": "màu xám", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "colors", "path": "colors/orange.ogg", "key": "orange", "prompt": "màu cam", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "colors", "path": "colors/pink.ogg", "key": "pink", "prompt": "màu hồng", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "colors", "path": "colors/purple.ogg", "key": "purple", "prompt": "màu tím", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "colors", "path": "colors/red.ogg", "key": "red", "prompt": "màu đỏ", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "colors", "path": "colors/white.ogg", "key": "white", "prompt": "màu trắng", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "colors", "path": "colors/yellow.ogg", "key": "yellow", "prompt": "màu vàng", "rate": "-6%", "pitch": "+2Hz"},

    # -----------------------------------------------------------------------
    # Category 5: 12 Navigation, Instructions & Encouragement (misc/)
    # -----------------------------------------------------------------------
    {"category": "misc", "path": "misc/welcome.ogg", "key": "welcome", "prompt": "Chào mừng bé đến với Gờ-Com-Pờ-Ri!", "rate": "-5%", "pitch": "+2Hz"},
    {"category": "misc", "path": "misc/click_on_letter.ogg", "key": "click_on_letter", "prompt": "Chạm vào chữ cái", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "misc", "path": "misc/check_answer.ogg", "key": "check_answer", "prompt": "Kiểm tra câu trả lời", "rate": "-5%", "pitch": "+2Hz"},
    {"category": "misc", "path": "misc/try_again.ogg", "key": "try_again", "prompt": "Bé hãy thử lại nhé!", "rate": "-5%", "pitch": "+2Hz"},
    {"category": "misc", "path": "misc/good.ogg", "key": "good", "prompt": "Tốt lắm!", "rate": "+0%", "pitch": "+3Hz"},
    {"category": "misc", "path": "misc/great.ogg", "key": "great", "prompt": "Rất tốt!", "rate": "+0%", "pitch": "+3Hz"},
    {"category": "misc", "path": "misc/awesome.ogg", "key": "awesome", "prompt": "Tuyệt vời!", "rate": "+0%", "pitch": "+3Hz"},
    {"category": "misc", "path": "misc/super.ogg", "key": "super", "prompt": "Siêu quá!", "rate": "+0%", "pitch": "+3Hz"},
    {"category": "misc", "path": "misc/perfect.ogg", "key": "perfect", "prompt": "Hoàn hảo!", "rate": "+0%", "pitch": "+3Hz"},
    {"category": "misc", "path": "misc/fantastic.ogg", "key": "fantastic", "prompt": "Thật xuất sắc!", "rate": "+0%", "pitch": "+3Hz"},
    {"category": "misc", "path": "misc/congratulation.ogg", "key": "congratulation", "prompt": "Chúc mừng bé đã hoàn thành!", "rate": "-3%", "pitch": "+2Hz"},
    {"category": "misc", "path": "misc/waytogo.ogg", "key": "waytogo", "prompt": "Bé giỏi lắm!", "rate": "+0%", "pitch": "+3Hz"},

    # -----------------------------------------------------------------------
    # Category 6: 8 Geometric Shapes (words/)
    # -----------------------------------------------------------------------
    {"category": "words", "path": "words/circle.ogg", "key": "circle", "prompt": "hình tròn", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "words", "path": "words/square.ogg", "key": "square", "prompt": "hình vuông", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "words", "path": "words/triangle.ogg", "key": "triangle", "prompt": "hình tam giác", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "words", "path": "words/rectangle.ogg", "key": "rectangle", "prompt": "hình chữ nhật", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "words", "path": "words/star.ogg", "key": "star", "prompt": "ngôi sao", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "words", "path": "words/diamond.ogg", "key": "diamond", "prompt": "kim cương", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "words", "path": "words/oval.ogg", "key": "oval", "prompt": "hình bầu dục", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "words", "path": "words/round.ogg", "key": "round", "prompt": "tròn xoe", "rate": "-6%", "pitch": "+2Hz"},

    # -----------------------------------------------------------------------
    # Category 7: 40 Early Preschool Core Vocabulary Items (words/)
    # -----------------------------------------------------------------------
    {"category": "words", "path": "words/sun.ogg", "key": "sun", "prompt": "mặt trời", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "words", "path": "words/moon.ogg", "key": "moon", "prompt": "mặt trăng", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "words", "path": "words/duck.ogg", "key": "duck", "prompt": "con vịt", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "words", "path": "words/cat.ogg", "key": "cat", "prompt": "con mèo", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "words", "path": "words/dog.ogg", "key": "dog", "prompt": "con chó", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "words", "path": "words/fish.ogg", "key": "fish", "prompt": "con cá", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "words", "path": "words/apple.ogg", "key": "apple", "prompt": "trái táo", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "words", "path": "words/ball.ogg", "key": "ball", "prompt": "trái banh", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "words", "path": "words/car.ogg", "key": "car", "prompt": "xe hơi", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "words", "path": "words/flower.ogg", "key": "flower", "prompt": "bông hoa", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "words", "path": "words/bird.ogg", "key": "bird", "prompt": "con chim", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "words", "path": "words/cow.ogg", "key": "cow", "prompt": "con bò", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "words", "path": "words/chicken.ogg", "key": "chicken", "prompt": "con gà", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "words", "path": "words/pig.ogg", "key": "pig", "prompt": "con heo", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "words", "path": "words/horse.ogg", "key": "horse", "prompt": "con ngựa", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "words", "path": "words/bear.ogg", "key": "bear", "prompt": "con gấu", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "words", "path": "words/rabbit.ogg", "key": "rabbit", "prompt": "con thỏ", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "words", "path": "words/frog.ogg", "key": "frog", "prompt": "con ếch", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "words", "path": "words/turtle.ogg", "key": "turtle", "prompt": "con rùa", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "words", "path": "words/bee.ogg", "key": "bee", "prompt": "con ong", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "words", "path": "words/butterfly.ogg", "key": "butterfly", "prompt": "con bướm", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "words", "path": "words/goat.ogg", "key": "goat", "prompt": "con dê", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "words", "path": "words/tree.ogg", "key": "tree", "prompt": "cây xanh", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "words", "path": "words/house.ogg", "key": "house", "prompt": "ngôi nhà", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "words", "path": "words/book.ogg", "key": "book", "prompt": "quyển sách", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "words", "path": "words/pen.ogg", "key": "pen", "prompt": "cây bút mực", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "words", "path": "words/table.ogg", "key": "table", "prompt": "cái bàn", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "words", "path": "words/chair.ogg", "key": "chair", "prompt": "cái ghế", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "words", "path": "words/bed.ogg", "key": "bed", "prompt": "cái giường", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "words", "path": "words/door.ogg", "key": "door", "prompt": "cửa ra vào", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "words", "path": "words/window.ogg", "key": "window", "prompt": "cửa sổ", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "words", "path": "words/clock.ogg", "key": "clock", "prompt": "đồng hồ", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "words", "path": "words/boat.ogg", "key": "boat", "prompt": "con thuyền", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "words", "path": "words/train.ogg", "key": "train", "prompt": "tàu hỏa", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "words", "path": "words/plane.ogg", "key": "plane", "prompt": "máy bay", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "words", "path": "words/bike.ogg", "key": "bike", "prompt": "xe đạp", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "words", "path": "words/bus.ogg", "key": "bus", "prompt": "xe buýt", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "words", "path": "words/milk.ogg", "key": "milk", "prompt": "sữa tươi", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "words", "path": "words/water.ogg", "key": "water", "prompt": "nước uống", "rate": "-6%", "pitch": "+2Hz"},
    {"category": "words", "path": "words/bread.ogg", "key": "bread", "prompt": "bánh mì", "rate": "-6%", "pitch": "+2Hz"},
]

# ---------------------------------------------------------------------------
# Category 8: 86 lang_words_sample Vocabulary Words (sourced 1:1 with content-vi)
# ---------------------------------------------------------------------------
LANG_WORDS_SAMPLE_KEYS: List[str] = [
    "animal", "apricot", "arm", "back", "beetle", "black", "blue", "boy",
    "brain", "brother", "brown", "bug", "bull", "camel", "child", "coconut",
    "color", "dad", "dolphin", "dragon", "ear", "eyes", "face", "family",
    "finger", "flies", "foot", "fox", "friend", "fruit", "giraffe", "girl",
    "gorilla", "grandmother", "gray", "green", "hair", "hand", "head",
    "hedgehog", "hippopotamus", "kangaroo", "kiwi", "knee", "leg", "lemon",
    "lizard", "man", "mauve", "melon", "mosquito", "mother", "mouse", "mouth",
    "neck", "nose", "orange-color", "orange", "owl", "panda", "peach", "pear",
    "pink", "plum", "raspberry", "red", "reptile", "rhinoceros", "shark",
    "sheep", "sister", "skin", "snail", "snake", "son", "spider",
    "strawberry", "teeth", "thumb", "tongue", "turkey", "whale", "white",
    "wolf", "woman", "yellow",
]


def _resolve_lang_word_prompt(key: str) -> str:
    ogg_key = f"{key}.ogg"
    if ogg_key in EXTRAS_145:
        return unicodedata.normalize("NFC", EXTRAS_145[ogg_key])
    if ogg_key in CONTENT_VI_MAP:
        return unicodedata.normalize("NFC", CONTENT_VI_MAP[ogg_key])
    raise KeyError(f"Missing Vietnamese word prompt for {ogg_key}")


for _wkey in LANG_WORDS_SAMPLE_KEYS:
    PROMPTS_MANIFEST.append({
        "category": "words",
        "path": f"words/{_wkey}.ogg",
        "key": _wkey,
        "prompt": _resolve_lang_word_prompt(_wkey),
        "rate": "-6%",
        "pitch": "+2Hz",
    })


def get_all_manifest_items() -> List[Dict[str, Any]]:
    """
    Returns all 271 tracked voice prompts: 211 from PROMPTS_MANIFEST + 60 INTRO_PROMPTS.
    Uses lazy import of tools.generate_intro_voices to avoid circular import.
    """
    from tools.generate_intro_voices import INTRO_PROMPTS

    intro_items = [
        {
            "category": "intro",
            "path": f"intro/{it['name']}.ogg",
            "key": it["name"],
            "prompt": unicodedata.normalize("NFC", it["prompt"]),
            "rate": "-6%",
            "pitch": "+2Hz",
        }
        for it in INTRO_PROMPTS
    ]
    return list(PROMPTS_MANIFEST) + intro_items


async def synthesize_prompt(
    text: str,
    out_mp3: Path,
    voice: str = DEFAULT_VOICE,
    rate: str = "-5%",
    pitch: str = "+2Hz",
    volume: str = "+0%",
    retries: int = MAX_RETRIES,
) -> None:
    """Synthesizes text to MP3 using edge-tts with exponential backoff and jitter."""
    last_exception: Optional[Exception] = None
    for attempt in range(1, retries + 1):
        try:
            communicate = edge_tts.Communicate(
                text=text,
                voice=voice,
                rate=rate,
                pitch=pitch,
                volume=volume,
                connect_timeout=20,
                receive_timeout=40,
            )
            await communicate.save(str(out_mp3))
            if out_mp3.exists() and out_mp3.stat().st_size > 500:
                return
            raise IOError(f"Generated MP3 is too small or missing: {out_mp3}")
        except Exception as e:
            last_exception = e
            if attempt == retries:
                logger.error(f"FATAL: Synthesis failed after {retries} attempts for '{text}': {e}")
                raise
            delay = INITIAL_BACKOFF * (1.8 ** (attempt - 1)) + random.uniform(0.3, 0.8)
            logger.warning(
                f"Retry {attempt}/{retries} for '{text}' after {delay:.2f}s due to: "
                f"{type(e).__name__} ({e})"
            )
            await asyncio.sleep(delay)
    if last_exception:
        raise last_exception


def transcode_to_ogg(in_mp3: Path, out_ogg: Path, ffmpeg_exe: str) -> None:
    """
    Transcodes MP3 to GCompris-compliant 44.1kHz Mono Ogg Vorbis.
    Strictly applies -vn and -map_metadata -1 to prevent embedded artwork / foreign tags.
    """
    cmd = [
        ffmpeg_exe,
        "-y",
        "-i", str(in_mp3),
        "-vn",
        "-acodec", "libvorbis",
        "-ar", "44100",
        "-ac", "1",
        "-b:a", "96k",
        "-map_metadata", "-1",
        str(out_ogg),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg transcode error: {res.stderr}")


def validate_ogg(ogg_path: Path) -> Dict[str, Any]:
    """
    Validates target OGG audio with mutagen.oggvorbis against all GCompris specifications.
    Asserts:
      - Size >= 1024 bytes
      - Sample rate == 44,100 Hz
      - Channels == 1 (mono)
      - Duration between 0.1s and 15.0s
    """
    if not ogg_path.exists():
        raise ValueError(f"File missing: {ogg_path}")
    size = ogg_path.stat().st_size
    if size < 1024:
        raise ValueError(f"File below minimum 1024 bytes ({size} bytes): {ogg_path}")

    audio = mutagen.oggvorbis.OggVorbis(str(ogg_path))
    if audio.info.sample_rate != 44100:
        raise ValueError(f"Sample rate mismatch: {audio.info.sample_rate} != 44100")
    if audio.info.channels != 1:
        raise ValueError(f"Channel mismatch: {audio.info.channels} != 1 (mono)")
    if not (0.1 <= audio.info.length <= 15.0):
        raise ValueError(f"Abnormal duration: {audio.info.length:.2f}s")

    return {
        "path": str(ogg_path),
        "size_bytes": size,
        "sample_rate": audio.info.sample_rate,
        "channels": audio.info.channels,
        "length_seconds": round(audio.info.length, 3),
        "bitrate": getattr(audio.info, "bitrate", 96000),
    }


async def process_prompt_item(
    item: Dict[str, Any],
    output_root: Path,
    sem: asyncio.Semaphore,
    ffmpeg_exe: str,
    voice: str,
    force: bool = False,
) -> Dict[str, Any]:
    """Processes a single prompt: synthesize -> transcode -> validate -> atomic move."""
    rel_path = item["path"]
    prompt_text = item["prompt"]
    rate = item.get("rate", "-5%")
    pitch = item.get("pitch", "+2Hz")
    volume = item.get("volume", "+0%")

    target_ogg = output_root / rel_path

    # Check existing valid file
    if not force and target_ogg.exists() and target_ogg.stat().st_size >= 1024:
        try:
            info = validate_ogg(target_ogg)
            logger.info(f"Skipping valid existing: {rel_path} ({info['length_seconds']}s, {info['size_bytes']}B)")
            return info
        except Exception:
            logger.warning(f"Re-generating invalid existing file: {rel_path}")

    target_ogg.parent.mkdir(parents=True, exist_ok=True)

    async with sem:
        # Pacing jitter to prevent bursting
        await asyncio.sleep(random.uniform(0.15, 0.35))

        with tempfile.TemporaryDirectory() as tmpdir:
            temp_mp3 = Path(tmpdir) / "temp_input.mp3"
            temp_ogg = Path(tmpdir) / "temp_output.ogg"

            await synthesize_prompt(
                text=prompt_text,
                out_mp3=temp_mp3,
                voice=voice,
                rate=rate,
                pitch=pitch,
                volume=volume,
            )

            transcode_to_ogg(temp_mp3, temp_ogg, ffmpeg_exe)

            # Atomic move / replace before recording final path
            temp_ogg.replace(target_ogg)
            info = validate_ogg(target_ogg)
            logger.info(
                f"GENERATED: {rel_path} -> '{prompt_text}' | "
                f"{info['length_seconds']}s, {info['size_bytes']}B, {info['sample_rate']}Hz, ch={info['channels']}"
            )
            return info


async def generate_all_voices(
    output_dir: Path,
    voice: str = DEFAULT_VOICE,
    concurrency: int = CONCURRENCY_LIMIT,
    force: bool = False,
) -> List[Dict[str, Any]]:
    """Synthesizes, transcodes, and validates all 211 non-intro voice prompts."""
    output_dir.mkdir(parents=True, exist_ok=True)
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    sem = asyncio.Semaphore(concurrency)

    logger.info(f"Starting voice generation: {len(PROMPTS_MANIFEST)} prompts to {output_dir}")
    logger.info(f"Voice: {voice}, Concurrency: {concurrency}, Force: {force}")

    tasks = [
        process_prompt_item(item, output_dir, sem, ffmpeg_exe, voice, force)
        for item in PROMPTS_MANIFEST
    ]

    results = await asyncio.gather(*tasks)
    logger.info(f"Successfully processed and verified {len(results)}/{len(PROMPTS_MANIFEST)} audio files.")
    return results


def validate_all_audio_and_consistency(output_dir: Path) -> List[Dict[str, Any]]:
    """
    Validates all 271 tracked .ogg files on disk (211 PROMPTS_MANIFEST + 60 INTRO_PROMPTS),
    ensures 0 untracked .ogg files exist under output_dir, and checks 0 prompt mismatches
    against build/datasets/lang/content-vi.json (when present).
    """
    all_items = get_all_manifest_items()
    errors = 0
    results: List[Dict[str, Any]] = []

    for item in all_items:
        p = output_dir / item["path"]
        try:
            info = validate_ogg(p)
            results.append(info)
        except Exception as e:
            logger.error(f"FAIL: {item['path']}: {e}")
            errors += 1

    # Check untracked files on disk
    disk_rel = {p.relative_to(output_dir).as_posix() for p in output_dir.rglob("*.ogg")}
    tracked_rel = {item["path"] for item in all_items}
    untracked = sorted(disk_rel - tracked_rel)
    missing = sorted(tracked_rel - disk_rel)

    if untracked:
        logger.error(f"UNTRACKED .ogg files on disk ({len(untracked)}): {untracked[:10]}")
        errors += len(untracked)
    if missing:
        logger.error(f"MISSING tracked .ogg files on disk ({len(missing)}): {missing[:10]}")
        errors += len(missing)

    # Check words/*.ogg prompt alignment with build/datasets/lang/content-vi.json
    content_vi_path = REPO_ROOT / "build" / "datasets" / "lang" / "content-vi.json"
    if content_vi_path.is_file():
        with open(content_vi_path, "r", encoding="utf-8") as f:
            content_vi = json.load(f)
        word_mismatches = []
        for item in PROMPTS_MANIFEST:
            if item.get("category") == "words":
                ogg_key = f"{item['key']}.ogg"
                if ogg_key in content_vi and item["prompt"] != content_vi[ogg_key]:
                    word_mismatches.append((ogg_key, item["prompt"], content_vi[ogg_key]))
        if word_mismatches:
            for k, p_tts, p_ds in word_mismatches:
                logger.error(f"WORD PROMPT MISMATCH: {k}: tts={p_tts!r} != content-vi={p_ds!r}")
            errors += len(word_mismatches)

    if errors > 0:
        raise RuntimeError(f"Validation FAILED with {errors} error(s) across {len(all_items)} tracked prompts")

    logger.info(
        f"Validation PASSED: {len(results)}/{len(all_items)} .ogg files valid, "
        f"0 untracked files, 0 word mismatches!"
    )
    return results


def write_manifests(
    output_dir: Path,
    all_items: List[Dict[str, Any]],
    results: List[Dict[str, Any]],
) -> None:
    manifest_out = output_dir.parent / "manifest.json"
    manifest_out.parent.mkdir(parents=True, exist_ok=True)
    with open(manifest_out, "w", encoding="utf-8") as f:
        json.dump(
            {"total_prompts": len(all_items), "items": all_items, "results": results},
            f,
            ensure_ascii=False,
            indent=2,
        )
    logger.info(f"Saved manifest ({len(all_items)} items, {len(results)} results) to {manifest_out}")

    prompts_out = output_dir.parent.parent / "manifest_prompts.json"
    prompts_out.parent.mkdir(parents=True, exist_ok=True)
    with open(prompts_out, "w", encoding="utf-8") as f:
        json.dump(all_items, f, ensure_ascii=False, indent=2)
    logger.info(f"Saved prompt list ({len(all_items)} items) to {prompts_out}")


def main() -> None:
    parser = argparse.ArgumentParser(description="GCompris Southern Vietnamese Voice Generator")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("build/audio/vi"),
        help="Target output directory for .ogg files (default: build/audio/vi)",
    )
    parser.add_argument(
        "--voice",
        type=str,
        default=DEFAULT_VOICE,
        help=f"Edge-TTS voice name (default: {DEFAULT_VOICE})",
    )
    parser.add_argument(
        "--concurrency",
        type=int,
        default=CONCURRENCY_LIMIT,
        help=f"Concurrent synthesis workers (default: {CONCURRENCY_LIMIT})",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Force re-generation of all files even if already valid",
    )
    parser.add_argument(
        "--dump-manifest",
        type=Path,
        default=None,
        help="Optional path to dump all 271 prompt manifest items JSON and exit",
    )
    parser.add_argument(
        "--refresh-manifest",
        action="store_true",
        help="Validate existing .ogg files on disk and rewrite manifest.json & manifest_prompts.json without calling TTS",
    )
    parser.add_argument(
        "--validate-only",
        action="store_true",
        help="Only validate existing generated files without synthesizing",
    )

    args = parser.parse_args()
    all_items = get_all_manifest_items()

    if args.dump_manifest:
        args.dump_manifest.parent.mkdir(parents=True, exist_ok=True)
        with open(args.dump_manifest, "w", encoding="utf-8") as f:
            json.dump(all_items, f, ensure_ascii=False, indent=2)
        logger.info(f"Wrote manifest ({len(all_items)} items) to {args.dump_manifest}")
        return

    if args.validate_only:
        logger.info(f"Validating existing files in {args.output_dir} ({len(all_items)} expected)...")
        try:
            validate_all_audio_and_consistency(args.output_dir)
        except Exception as e:
            logger.error(str(e))
            sys.exit(1)
        return

    if args.refresh_manifest:
        logger.info(f"Refreshing manifests from existing files in {args.output_dir} (NO TTS calls)...")
        try:
            results = validate_all_audio_and_consistency(args.output_dir)
        except Exception as e:
            logger.error(str(e))
            sys.exit(1)
        write_manifests(args.output_dir, all_items, results)
        return

    # Execute batch generation for PROMPTS_MANIFEST, then validate & record all 271 items
    asyncio.run(
        generate_all_voices(
            output_dir=args.output_dir,
            voice=args.voice,
            concurrency=args.concurrency,
            force=args.force,
        )
    )
    results = validate_all_audio_and_consistency(args.output_dir)
    write_manifests(args.output_dir, all_items, results)


if __name__ == "__main__":
    main()
