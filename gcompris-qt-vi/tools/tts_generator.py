#!/usr/bin/env python3
"""
tools/tts_generator.py
Synthesizes Vietnamese preschool voice prompts using VieNeu-TTS (Trúc Ly, v3turbo ONNX fp32)
and transcodes to GCompris-compliant 44.1 kHz mono Ogg Vorbis audio.

Target: GCompris Qt 6 Android (Milestone M3)
Total Prompts: 211 educational prompts in PROMPTS_MANIFEST (+ 60 intro prompts = 271 total).
"""

import argparse
import array
import gc
import hashlib
import json
import logging
import math
import os
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import wave
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import imageio_ffmpeg
import mutagen.oggvorbis
import numpy as np
import psutil

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.generate_content_vi_data import CONTENT_VI_MAP
from tools.build_datasets import EXTRAS_145

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger("TTS_Generator")

ENGINE = "vieneu-tts"
MODEL_MODE = "v3turbo"
BACKEND = "onnx"
PRECISION = "fp32"
THREADS = 2
DEFAULT_VOICE = "Trúc Ly"
APPLY_WATERMARK = False
CONCURRENCY_LIMIT = 1
MIN_PCM_PEAK = 32
MIN_DURATION_DEFAULT_S = 0.28
MIN_DURATION_INTRO_S = 0.55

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
    {"category": "alphabet", "path": "alphabet/U0064.ogg", "char": "d", "prompt": "chữ dờ", "rate": "-8%", "pitch": "+2Hz"},
    {"category": "alphabet", "path": "alphabet/U0111.ogg", "char": "đ", "prompt": "chữ đờ", "rate": "-8%", "pitch": "+2Hz"},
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


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def atomic_write_json(path: Path, data: Any) -> None:
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def clean_vocoder_tail(audio: np.ndarray, sample_rate: int, min_duration_s: float) -> np.ndarray:
    """Strip post-silence vocoder tail transients, apply 20ms cosine fade-out, and append >=180ms silence."""
    arr = np.asarray(audio, dtype=np.float32).reshape(-1)
    if len(arr) == 0:
        return np.zeros(int(math.ceil(max(min_duration_s, 0.180) * sample_rate)), dtype=np.float32)

    win = max(1, int(round(0.010 * sample_rate)))
    n_frames = (len(arr) + win - 1) // win
    frame_peaks = [
        float(np.max(np.abs(arr[i * win : min(len(arr), (i + 1) * win)])))
        for i in range(n_frames)
    ]
    if n_frames >= 20:
        idx = n_frames - 1
        while idx >= 0 and frame_peaks[idx] < 0.0025:
            idx -= 1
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
                arr = arr[: (gap_start + 1) * win]

    nz = np.where(np.abs(arr) > 0.0015)[0]
    if len(nz) > 0:
        keep_end = min(len(arr), int(nz[-1]) + int(round(0.010 * sample_rate)))
        arr = arr[:keep_end].copy()

    fade_len = min(len(arr), int(round(0.020 * sample_rate)))
    if fade_len > 1:
        fade = 0.5 * (1.0 + np.cos(np.linspace(0.0, math.pi, fade_len, dtype=np.float32)))
        arr[-fade_len:] = arr[-fade_len:] * fade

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


def transcode_to_ogg(in_wav: Path, out_ogg: Path, ffmpeg_exe: str) -> None:
    """
    Transcodes WAV to GCompris-compliant 44.1kHz Mono Ogg Vorbis.
    Strictly applies -threads 1, -vn and -map_metadata -1.
    """
    cmd = [
        ffmpeg_exe,
        "-y",
        "-v",
        "error",
        "-threads",
        "1",
        "-i",
        str(in_wav),
        "-vn",
        "-acodec",
        "libvorbis",
        "-ar",
        "44100",
        "-ac",
        "1",
        "-b:a",
        "96k",
        "-map_metadata",
        "-1",
        str(out_ogg),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg transcode error: {res.stderr}")


def validate_ogg(
    ogg_path: Path,
    ffmpeg_exe: Optional[str] = None,
    min_duration_s: float = 0.25,
) -> Dict[str, Any]:
    """
    Validates target OGG audio with mutagen.oggvorbis + optional ffmpeg PCM check:
      - Exists, OggS header, Size >= 1024 bytes
      - Sample rate == 44,100 Hz, Channels == 1 (mono)
      - Duration between min_duration_s and 15.0s
      - Non-silent PCM (peak >= MIN_PCM_PEAK) when ffmpeg_exe is provided
    """
    if not ogg_path.exists():
        raise ValueError(f"File missing: {ogg_path}")
    data = ogg_path.read_bytes()
    size = len(data)
    if size < 1024 or not data.startswith(b"OggS"):
        raise ValueError(f"Invalid size/header ({size} bytes): {ogg_path}")

    audio = mutagen.oggvorbis.OggVorbis(str(ogg_path))
    if audio.info.sample_rate != 44100:
        raise ValueError(f"Sample rate mismatch: {audio.info.sample_rate} != 44100")
    if audio.info.channels != 1:
        raise ValueError(f"Channel mismatch: {audio.info.channels} != 1 (mono)")
    if not (min_duration_s <= audio.info.length <= 15.0):
        raise ValueError(f"Abnormal duration: {audio.info.length:.3f}s (min={min_duration_s}s)")

    rms_val: Optional[float] = None
    peak_val: Optional[int] = None
    if ffmpeg_exe is not None:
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
                "44100",
                "pipe:1",
            ],
            capture_output=True,
            timeout=30,
        )
        err = dec.stderr.decode("utf-8", errors="replace").strip()
        if dec.returncode != 0 or err:
            raise ValueError(f"FFmpeg decode error for {ogg_path.name}: {err}")
        pcm = dec.stdout
        even_len = len(pcm) - (len(pcm) % 2)
        if even_len == 0:
            raise ValueError(f"Empty PCM stream for {ogg_path.name}")
        samples = array.array("h")
        samples.frombytes(pcm[:even_len])
        if sys.byteorder != "little":
            samples.byteswap()
        peak_val = max(abs(min(samples)), abs(max(samples)))
        if peak_val < MIN_PCM_PEAK:
            raise ValueError(f"Silent audio peak={peak_val} < {MIN_PCM_PEAK}: {ogg_path}")
        rms_val = round(math.sqrt(sum(s * s for s in samples) / len(samples)) / 32768.0, 6)

    out: Dict[str, Any] = {
        "path": str(ogg_path),
        "sha256": hashlib.sha256(data).hexdigest(),
        "size_bytes": size,
        "sample_rate": audio.info.sample_rate,
        "channels": audio.info.channels,
        "length_seconds": round(audio.info.length, 3),
        "duration_s": round(audio.info.length, 3),
        "bitrate": getattr(audio.info, "bitrate", 96000),
    }
    if rms_val is not None:
        out["rms"] = rms_val
    if peak_val is not None:
        out["peak"] = peak_val
    return out


def _prompt_cache_key(prompt_nfc: str, voice: str, min_dur_s: float) -> str:
    payload = f"{ENGINE}|{MODEL_MODE}|{PRECISION}|{voice}|{min_dur_s:.2f}|{prompt_nfc}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]


def _load_checkpoint(ckpt_path: Path, voice: str) -> Dict[str, Dict[str, Any]]:
    records: Dict[str, Dict[str, Any]] = {}
    if not ckpt_path.is_file():
        return records
    voice_nfc = unicodedata.normalize("NFC", voice)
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
            and unicodedata.normalize("NFC", str(rec.get("voice", ""))) == voice_nfc
            and rec.get("path")
            and rec.get("sha256")
        ):
            records[rec["path"]] = rec
    return records


def _append_checkpoint(ckpt_path: Path, rec: Dict[str, Any]) -> None:
    ckpt_path.parent.mkdir(parents=True, exist_ok=True)
    with open(ckpt_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def generate_all_voices(
    output_dir: Path,
    voice: str = DEFAULT_VOICE,
    concurrency: int = CONCURRENCY_LIMIT,
    force: bool = False,
) -> Tuple[List[Dict[str, Any]], Dict[str, Optional[str]]]:
    """
    Sequentially synthesizes, transcodes, pads short clips, and validates all 271 prompts
    (211 PROMPTS_MANIFEST + 60 INTRO_PROMPTS) via VieNeu-TTS with NFC prompt deduplication
    and resumable checkpointing.
    """
    if concurrency != 1:
        logger.warning(f"Overriding concurrency={concurrency} -> 1 for hardware safety.")
    output_dir.mkdir(parents=True, exist_ok=True)
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    all_items = get_all_manifest_items()

    cache_dir = output_dir.parent / "vieneu_cache" / "by_hash"
    cache_dir.mkdir(parents=True, exist_ok=True)
    ckpt_path = output_dir.parent / "vieneu_progress.jsonl"
    if force and ckpt_path.exists():
        ckpt_path.unlink()

    ckpt = {} if force else _load_checkpoint(ckpt_path, voice)
    prev_sha_map: Dict[str, Optional[str]] = {}
    pending_items: List[Dict[str, Any]] = []
    results_by_path: Dict[str, Dict[str, Any]] = {}

    for item in all_items:
        rel_path = item["path"]
        target_ogg = output_dir / rel_path
        min_dur = MIN_DURATION_INTRO_S if item.get("category") == "intro" else MIN_DURATION_DEFAULT_S
        prompt_nfc = unicodedata.normalize("NFC", item["prompt"])
        existing_rec = ckpt.get(rel_path)

        if (
            not force
            and existing_rec is not None
            and unicodedata.normalize("NFC", str(existing_rec.get("prompt", ""))) == prompt_nfc
            and target_ogg.is_file()
        ):
            try:
                info = validate_ogg(target_ogg, ffmpeg_exe=ffmpeg_exe, min_duration_s=min_dur)
                if info["sha256"] == existing_rec.get("sha256"):
                    results_by_path[rel_path] = info
                    prev_sha_map[rel_path] = existing_rec.get("prev_sha256")
                    continue
            except Exception:
                pass

        prev_sha_map[rel_path] = (
            existing_rec.get("prev_sha256")
            if existing_rec and existing_rec.get("prev_sha256")
            else (sha256_file(target_ogg) if target_ogg.is_file() else None)
        )
        pending_items.append(item)

    logger.info(
        f"GCompris VieNeu-TTS plan: {len(all_items)} total items, "
        f"{len(results_by_path)} valid checkpoint hits, {len(pending_items)} to process."
    )

    if pending_items:
        from vieneu import Vieneu

        proc = psutil.Process(os.getpid())
        logger.info(
            f"Loading Vieneu(mode={MODEL_MODE!r}, backend={BACKEND!r}, "
            f"precision={PRECISION!r}, threads={THREADS})..."
        )
        tts = Vieneu(mode=MODEL_MODE, backend=BACKEND, precision=PRECISION, threads=THREADS)
        voice_preset = tts.get_preset_voice(voice)
        logger.info(f"Loaded voice '{voice}' | RSS={proc.memory_info().rss / 1048576:.1f} MB")

        synth_count = 0
        with tempfile.TemporaryDirectory(prefix="gc_vieneu_") as tmpdir:
            tmp_dir = Path(tmpdir)
            for idx, item in enumerate(pending_items, 1):
                rel_path = item["path"]
                prompt_nfc = unicodedata.normalize("NFC", item["prompt"])
                min_dur = MIN_DURATION_INTRO_S if item.get("category") == "intro" else MIN_DURATION_DEFAULT_S
                ckey = _prompt_cache_key(prompt_nfc, voice, min_dur)
                cached_ogg = cache_dir / f"{ckey}.ogg"
                target_ogg = output_dir / rel_path
                target_ogg.parent.mkdir(parents=True, exist_ok=True)

                used_cache = False
                if not force and cached_ogg.is_file():
                    try:
                        validate_ogg(cached_ogg, ffmpeg_exe=ffmpeg_exe, min_duration_s=min_dur)
                        used_cache = True
                    except Exception:
                        used_cache = False

                if not used_cache:
                    tmp_wav = tmp_dir / "clip.wav"
                    tmp_ogg = tmp_dir / "clip.ogg"
                    audio = tts.infer(prompt_nfc, voice=voice_preset, apply_watermark=APPLY_WATERMARK)
                    write_pcm16_wav(tmp_wav, audio, tts.sample_rate, min_dur)
                    del audio
                    transcode_to_ogg(tmp_wav, tmp_ogg, ffmpeg_exe)
                    validate_ogg(tmp_ogg, ffmpeg_exe=ffmpeg_exe, min_duration_s=min_dur)
                    stage_cache = cached_ogg.with_suffix(".ogg.tmp")
                    shutil.copyfile(tmp_ogg, stage_cache)
                    os.replace(stage_cache, cached_ogg)
                    if tmp_wav.exists():
                        tmp_wav.unlink()
                    if tmp_ogg.exists():
                        tmp_ogg.unlink()
                    synth_count += 1

                stage_out = target_ogg.with_suffix(".ogg.tmp")
                shutil.copyfile(cached_ogg, stage_out)
                os.replace(stage_out, target_ogg)
                info = validate_ogg(target_ogg, ffmpeg_exe=ffmpeg_exe, min_duration_s=min_dur)
                results_by_path[rel_path] = info

                _append_checkpoint(
                    ckpt_path,
                    {
                        "engine": ENGINE,
                        "voice": voice,
                        "precision": PRECISION,
                        "path": rel_path,
                        "prompt": prompt_nfc,
                        "sha256": info["sha256"],
                        "prev_sha256": prev_sha_map[rel_path],
                        "size_bytes": info["size_bytes"],
                        "duration_s": info["duration_s"],
                        "rms": info.get("rms"),
                        "ts_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    },
                )

                if idx % 10 == 0 or idx == len(pending_items):
                    logger.info(
                        f"[{idx}/{len(pending_items)}] {rel_path} ({info['duration_s']}s, "
                        f"{info['size_bytes']}B, rms={info.get('rms')}, synth={synth_count})"
                    )
                if synth_count > 0 and synth_count % 25 == 0 and not used_cache:
                    gc.collect()
                    logger.info(f"  [GC] synth={synth_count} | RSS={proc.memory_info().rss / 1048576:.1f} MB")

        del tts
        gc.collect()

    ordered_results = [results_by_path[item["path"]] for item in all_items]
    logger.info(f"Successfully processed and verified {len(ordered_results)}/{len(all_items)} audio files.")
    return ordered_results, prev_sha_map


def validate_all_audio_and_consistency(output_dir: Path) -> List[Dict[str, Any]]:
    """
    Validates all 271 tracked .ogg files on disk (211 PROMPTS_MANIFEST + 60 INTRO_PROMPTS),
    ensures 0 untracked .ogg files exist under output_dir, and checks 0 prompt mismatches
    against build/datasets/lang/content-vi.json (when present).
    """
    all_items = get_all_manifest_items()
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    errors = 0
    results: List[Dict[str, Any]] = []

    for item in all_items:
        p = output_dir / item["path"]
        min_dur = 0.5 if item.get("category") == "intro" else 0.25
        try:
            info = validate_ogg(p, ffmpeg_exe=ffmpeg_exe, min_duration_s=min_dur)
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
    prev_sha_map: Optional[Dict[str, Optional[str]]] = None,
    voice: str = DEFAULT_VOICE,
) -> None:
    manifest_out = output_dir.parent / "manifest.json"
    manifest_out.parent.mkdir(parents=True, exist_ok=True)

    ckpt_path = output_dir.parent / "vieneu_progress.jsonl"
    ckpt = _load_checkpoint(ckpt_path, voice)
    res_by_rel: Dict[str, Dict[str, Any]] = {}
    for item, res in zip(all_items, results):
        res_by_rel[item["path"]] = res

    enriched_items: List[Dict[str, Any]] = []
    unique_prompts = set()
    for item in all_items:
        rel = item["path"]
        res = res_by_rel[rel]
        prompt_nfc = unicodedata.normalize("NFC", item["prompt"])
        unique_prompts.add(prompt_nfc)
        prev_sha = None
        if prev_sha_map and rel in prev_sha_map:
            prev_sha = prev_sha_map[rel]
        elif rel in ckpt:
            prev_sha = ckpt[rel].get("prev_sha256")
        entry = dict(item)
        entry["prompt"] = prompt_nfc
        entry["sha256"] = res.get("sha256") or sha256_file(output_dir / rel)
        entry["prev_sha256"] = prev_sha
        entry["size_bytes"] = res.get("size_bytes")
        entry["duration_s"] = res.get("duration_s", res.get("length_seconds"))
        if "rms" in res:
            entry["rms"] = res["rms"]
        enriched_items.append(entry)

    payload = {
        "engine": ENGINE,
        "model": MODEL_MODE,
        "backend": BACKEND,
        "voice": voice,
        "precision": PRECISION,
        "apply_watermark": APPLY_WATERMARK,
        "concurrency_limit": CONCURRENCY_LIMIT,
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "total_prompts": len(enriched_items),
        "unique_prompts": len(unique_prompts),
        "items": enriched_items,
        "results": results,
    }
    atomic_write_json(manifest_out, payload)
    logger.info(f"Saved manifest ({len(enriched_items)} items, {len(results)} results) to {manifest_out}")

    prompts_out = output_dir.parent.parent / "manifest_prompts.json"
    prompts_out.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(prompts_out, enriched_items)
    logger.info(f"Saved prompt list ({len(enriched_items)} items) to {prompts_out}")


def main() -> None:
    parser = argparse.ArgumentParser(description="GCompris Vietnamese Voice Generator (VieNeu-TTS)")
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
        help=f"VieNeu-TTS voice preset name (default: {DEFAULT_VOICE})",
    )
    parser.add_argument(
        "--concurrency",
        type=int,
        default=CONCURRENCY_LIMIT,
        help=f"Concurrent synthesis workers (forced to 1, default: {CONCURRENCY_LIMIT})",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Force re-generation of all 271 files even if valid in checkpoint",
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
        atomic_write_json(args.dump_manifest, all_items)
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
        write_manifests(args.output_dir, all_items, results, voice=args.voice)
        return

    _, prev_sha_map = generate_all_voices(
        output_dir=args.output_dir,
        voice=args.voice,
        concurrency=args.concurrency,
        force=args.force,
    )
    results = validate_all_audio_and_consistency(args.output_dir)
    write_manifests(args.output_dir, all_items, results, prev_sha_map=prev_sha_map, voice=args.voice)


if __name__ == "__main__":
    main()
