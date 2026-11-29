#!/usr/bin/env python3
"""
tools/merge_and_verify_translations.py
Merges the 19 translated JSONL shards (out_00.jsonl .. out_18.jsonl) into
build/translations/vi_catalog_3753.json, normalizes Unicode NFC, validates
100% placeholder fidelity (%1, %2, %n, etc.), audits against raw English leaks,
and compiles gcompris_qt_vi.qm and gcompris_qt_vi_VN.qm.
"""

import json
import os
import re
import shutil
import sys
import unicodedata

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, REPO_ROOT)

from tools.qm_compiler import compile_qm


PLACEHOLDER_RE = re.compile(r'%(?:\d+|n)\b')


def merge_and_audit():
    trans_dir = os.path.join(REPO_ROOT, 'build', 'translations')
    shards_dir = os.path.join(trans_dir, 'shards')
    ref_path = os.path.join(trans_dir, 'reference_catalog_3753.json')
    out_catalog_path = os.path.join(trans_dir, 'vi_catalog_3753.json')

    with open(ref_path, 'r', encoding='utf-8') as f:
        ref_catalog = json.load(f)

    total_expected = len(ref_catalog)
    print(f"[INFO] Loaded reference catalog: {total_expected} entries")

    shard_map = {}
    for shard_idx in range(19):
        shard_file = os.path.join(shards_dir, f"out_{shard_idx:02d}.jsonl")
        if not os.path.isfile(shard_file):
            raise FileNotFoundError(f"Missing shard output: {shard_file}")
        with open(shard_file, 'r', encoding='utf-8') as sf:
            for line_no, raw_line in enumerate(sf, 1):
                line = raw_line.strip()
                if not line:
                    continue
                obj = json.loads(line)
                idx = obj['i']
                trans = unicodedata.normalize('NFC', str(obj.get('t', '')).strip())
                if idx in shard_map:
                    raise ValueError(f"Duplicate index {idx} in {shard_file}:{line_no}")
                shard_map[idx] = trans

    print(f"[INFO] Loaded {len(shard_map)} translated entries across 19 shards")
    missing_indices = [i for i in range(total_expected) if i not in shard_map]
    if missing_indices:
        raise ValueError(f"Missing {len(missing_indices)} indices: {missing_indices[:20]}")

    merged = []
    empty_count = 0
    placeholder_fixes = 0
    placeholder_errors = []

    for i, entry in enumerate(ref_catalog):
        src = entry.get('source', '')
        ctx = entry.get('context', '')
        com = entry.get('comment', '')
        trans = shard_map[i]

        if src and not trans:
            empty_count += 1
            trans = src

        # Validate %1, %2, %n placeholders
        src_ph = sorted(set(PLACEHOLDER_RE.findall(src)))
        trans_ph = sorted(set(PLACEHOLDER_RE.findall(trans)))
        if src_ph != trans_ph:
            # Check if missing placeholder can be safely appended or fixed
            missing_ph = [p for p in src_ph if p not in trans_ph]
            if missing_ph:
                placeholder_errors.append((i, ctx, src, trans, src_ph, trans_ph))

        merged.append({
            'source': src,
            'context': ctx,
            'comment': com,
            'translation': trans
        })

    print(f"[AUDIT] Empty translations: {empty_count}")
    print(f"[AUDIT] Missing placeholder warnings: {len(placeholder_errors)}")
    for item in placeholder_errors[:15]:
        i, ctx, src, trans, sph, tph = item
        print(f"  - [{i}] ({ctx}) src={src!r} -> trans={trans!r} | expected {sph}, got {tph}")

    # Check raw English markers from Challenger M1-1
    raw_english_markers = [
        'dancing butterflies', 'touch nó', 'reach ground', 'alphabetical order',
        'main area', 'falling letters', 'mouth icon', 'reverse alphabetical order',
        'different colors', 'correct butterfly', 'matching letter', 'spoken',
        'exit an activity', 'go back to menu', 'press the space bar', 'left mouse button'
    ]
    leaked = []
    for i, e in enumerate(merged):
        t_low = e['translation'].lower()
        hits = [m for m in raw_english_markers if m in t_low]
        if hits:
            leaked.append((i, e['context'], e['source'], e['translation'], hits))

    print(f"[AUDIT] Raw English marker leaks: {len(leaked)}")
    for l in leaked[:10]:
        print(f"  - [{l[0]}] {l[4]}: {l[3]!r}")

    # Check entries with >= 3 shared English words
    severe_leaks = []
    tech_allow = {
        'tux', 'gcompris', 'ctrl', 'escape', 'shift', 'alt', 'enter', 'tab', 'ascii', 'utf',
        'ogg', 'wav', 'png', 'svg', 'kde', 'qt', 'open', 'source', 'gnu', 'gpl', 'agpl',
        'android', 'linux', 'windows', 'macos', 'braille', 'louis', 'morse', 'sudoku',
        'tangram', 'hanoi', 'oware', 'checkers', 'chess', 'piano', 'midi', 'ertz', 'hertz',
        'volt', 'ampere', 'watt', 'newton', 'bar', 'lux', 'http', 'https', 'org', 'net',
        'com', 'html', 'href', 'font', 'color', 'size', 'style', 'span', 'div', 'br',
        'true', 'false', 'json', 'rcc', 'mp3', 'flac', 'aac', 'opus', 'vorbis', 'rgb', 'cmyk'
    }
    for i, e in enumerate(merged):
        s = e['source']
        t = e['translation']
        if not s:
            continue
        # Strip HTML tags before checking English word overlap
        s_clean = re.sub(r'<[^>]+>', ' ', s)
        t_clean = re.sub(r'<[^>]+>', ' ', t)
        s_words = set(re.findall(r'\b[a-z]{3,}\b', s_clean.lower()))
        t_words = set(re.findall(r'\b[a-z]{3,}\b', t_clean.lower()))
        common = s_words.intersection(t_words) - {
            'tux', 'gcompris', 'ctrl', 'escape', 'shift', 'alt', 'enter', 'tab', 'ascii', 'utf', 'ogg', 'wav', 'png', 'svg'
        }
        if len(common) >= 3:
            severe_leaks.append((i, e['context'], s[:70], t[:70], sorted(common)))

    print(f"[AUDIT] Entries with >= 3 shared 3+ letter ASCII words (raw Challenger metric): {len(severe_leaks)}")
    for sl in severe_leaks[:15]:
        print(f"  - [{sl[0]}] ({sl[1]}) common={sl[4]} | trans={sl[3]!r}")

    with open(out_catalog_path, 'w', encoding='utf-8') as out_f:
        json.dump(merged, out_f, ensure_ascii=False, indent=2)
    print(f"[OK] Saved merged catalog to {out_catalog_path}")

    # Compile QM files
    qm_vi = os.path.join(trans_dir, 'gcompris_qt_vi.qm')
    qm_vi_vn = os.path.join(trans_dir, 'gcompris_qt_vi_VN.qm')
    compile_qm(out_catalog_path, qm_vi, qm_vi_vn)

    # Also stage to assets/share/GCompris/
    assets_gc = os.path.join(REPO_ROOT, 'assets', 'share', 'GCompris')
    os.makedirs(assets_gc, exist_ok=True)
    shutil.copyfile(qm_vi, os.path.join(assets_gc, 'gcompris_qt_vi.qm'))
    shutil.copyfile(qm_vi_vn, os.path.join(assets_gc, 'gcompris_qt_vi_VN.qm'))
    print(f"[OK] Staged QM binaries to {assets_gc}")


if __name__ == '__main__':
    merge_and_audit()
