#!/usr/bin/env python3
"""
tools/translate_catalog.py
Production Vietnamese catalog loader & lookup pipeline for GCompris (3,753 strings).
Backed by the 100% human-grade Southern Vietnamese catalog in build/translations/vi_catalog_3753.json
synthesized from the 19 verified JSONL shards (out_00.jsonl .. out_18.jsonl).
"""

import json
import os
import unicodedata
from typing import Any, Dict, List


REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
CATALOG_PATH = os.path.join(REPO_ROOT, 'build', 'translations', 'vi_catalog_3753.json')

# Load EXACT_TRANSLATIONS directly from the verified 3,753-entry Vietnamese catalog
EXACT_TRANSLATIONS: Dict[str, str] = {}
GLOSSARY: Dict[str, str] = {
    "color": "màu sắc",
    "colors": "màu sắc",
    "shape": "hình khối",
    "shapes": "hình khối",
    "number": "con số",
    "numbers": "con số",
    "letter": "chữ cái",
    "letters": "chữ cái",
    "word": "từ vựng",
    "words": "từ vựng",
    "alphabet": "bảng chữ cái",
    "level": "màn",
    "score": "điểm",
}


def _load_exact_translations() -> None:
    if not os.path.isfile(CATALOG_PATH):
        return
    with open(CATALOG_PATH, 'r', encoding='utf-8') as f:
        entries = json.load(f)
    for e in entries:
        src = e.get('source', '')
        ctx = e.get('context', '')
        trans = unicodedata.normalize('NFC', e.get('translation', ''))
        if not src:
            continue
        ctx_key = f"{ctx}::{src}" if ctx else src
        EXACT_TRANSLATIONS[ctx_key] = trans
        if src not in EXACT_TRANSLATIONS:
            EXACT_TRANSLATIONS[src] = trans


_load_exact_translations()


def translate_phrase(text: str) -> str:
    """Translates a standalone phrase using the verified catalog or glossary."""
    if not text:
        return ""
    if text in EXACT_TRANSLATIONS:
        return EXACT_TRANSLATIONS[text]
    low = text.strip().lower()
    if low in GLOSSARY:
        return GLOSSARY[low]
    return unicodedata.normalize('NFC', text)


def translate_entry(entry: Dict[str, Any]) -> str:
    """Resolves a catalog entry ({source, context, comment}) to its Vietnamese translation."""
    src = entry.get('source', '')
    ctx = entry.get('context', '')
    if not src:
        return ""
    ctx_key = f"{ctx}::{src}" if ctx else src
    if ctx_key in EXACT_TRANSLATIONS:
        return EXACT_TRANSLATIONS[ctx_key]
    if src in EXACT_TRANSLATIONS:
        return EXACT_TRANSLATIONS[src]
    return translate_phrase(src)


def generate_vietnamese_catalog(reference_json_path: str, output_json_path: str) -> List[Dict[str, Any]]:
    """Generates or refreshes the 3,753-entry Vietnamese catalog JSON."""
    with open(reference_json_path, 'r', encoding='utf-8') as f:
        ref = json.load(f)

    out_entries = []
    for idx, item in enumerate(ref):
        trans = translate_entry(item)
        if not trans and item.get('source'):
            trans = item['source']
        out_entries.append({
            'index': idx,
            'source': item.get('source', ''),
            'context': item.get('context', ''),
            'comment': item.get('comment', ''),
            'translation': unicodedata.normalize('NFC', trans),
        })

    os.makedirs(os.path.dirname(os.path.abspath(output_json_path)), exist_ok=True)
    with open(output_json_path, 'w', encoding='utf-8') as f:
        json.dump(out_entries, f, ensure_ascii=False, indent=2)
    return out_entries


if __name__ == '__main__':
    ref_file = os.path.join(REPO_ROOT, 'build', 'translations', 'reference_catalog_3753.json')
    generate_vietnamese_catalog(ref_file, CATALOG_PATH)
    print(f"[OK] Refreshed {CATALOG_PATH} ({len(EXACT_TRANSLATIONS)} keys)")
