#!/usr/bin/env python3
"""
tests/forensic_investigation.py
Forensic Integrity Audit Script for Milestone M1-1
"""

import os
import sys
import json
import struct
import bisect
import unicodedata
import re

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, REPO_ROOT)

from tests.binary_parsers import QmParser, RccV2Parser, qt_hash
from tools.qm_compiler import QM_MAGIC, elf_hash

def run_investigation():
    print("=================================================================")
    print("         FORENSIC INTEGRITY AUDIT INVESTIGATION")
    print("=================================================================")

    # 1. Inspect EXACT_TRANSLATIONS vs Reference Catalog
    from tools.translate_catalog import EXACT_TRANSLATIONS, GLOSSARY

    ref_path = os.path.join(REPO_ROOT, 'build', 'translations', 'reference_catalog_3753.json')
    with open(ref_path, 'r', encoding='utf-8') as f:
        ref_cat = json.load(f)

    ref_sources = {e['source']: e for e in ref_cat}
    ref_ctx_sources = {f"{e.get('context')}::{e.get('source')}": e for e in ref_cat}

    matched_exact = 0
    unmatched_exact = []
    for k in EXACT_TRANSLATIONS:
        if k in ref_sources or k in ref_ctx_sources:
            matched_exact += 1
        else:
            unmatched_exact.append(k)

    print(f"\n[PHASE 1.1] EXACT_TRANSLATIONS analysis:")
    print(f"Total entries in EXACT_TRANSLATIONS: {len(EXACT_TRANSLATIONS)}")
    print(f"Keys matching reference catalog: {matched_exact}")
    print(f"Keys UNMATCHED in reference catalog: {len(unmatched_exact)} ({len(unmatched_exact)/len(EXACT_TRANSLATIONS)*100:.1f}%)")

    # Sample unmatched
    print(f"Sample unmatched keys (first 10): {unmatched_exact[:10]}")

    # Why unmatched? Check if stripping punctuation matches
    matched_if_stripped = 0
    for k in unmatched_exact:
        k_clean = k.rstrip('.!?:;, ')
        if any(e['source'].rstrip('.!?:;, ') == k_clean for e in ref_cat):
            matched_if_stripped += 1
    print(f"Unmatched keys that would match if punctuation was stripped: {matched_if_stripped}")

    # Check 'Home'
    homes = [e for e in ref_cat if 'home' in e['source'].lower()]
    print(f"Entries containing 'home' in reference catalog ({len(homes)}):")
    for h in homes:
        print(f"  - [{h.get('context')}] {h.get('source')!r}")

    # 2. Inspect vi_catalog_3753.json translations
    vi_cat_path = os.path.join(REPO_ROOT, 'build', 'translations', 'vi_catalog_3753.json')
    with open(vi_cat_path, 'r', encoding='utf-8') as f:
        vi_cat = json.load(f)

    # Count how many entries are exact matches vs fallback glossary
    exact_used = 0
    pattern_used = 0
    glossary_fallback_used = 0
    english_leaks = 0

    # Pattern check
    common_english = {
        'the', 'and', 'to', 'of', 'in', 'is', 'you', 'that', 'it', 'he', 'was', 'for', 'on', 'are',
        'as', 'with', 'they', 'at', 'be', 'this', 'have', 'from', 'or', 'by', 'word', 'but', 'not',
        'what', 'all', 'were', 'we', 'when', 'your', 'can', 'said', 'there', 'use', 'an', 'each',
        'which', 'she', 'do', 'how', 'their', 'if', 'will', 'up', 'other', 'about', 'out', 'many',
        'then', 'them', 'these', 'so', 'some', 'would', 'make', 'like', 'into', 'time', 'has', 'look',
        'two', 'more', 'write', 'go', 'see', 'number', 'no', 'way', 'could', 'people', 'my', 'than',
        'first', 'water', 'been', 'call', 'who', 'oil', 'its', 'now', 'find', 'long', 'down', 'day',
        'did', 'get', 'come', 'made', 'may', 'part', 'reach', 'ground', 'dancing', 'touch', 'butterflies',
        'alphabetical', 'order', 'area', 'drag', 'drop', 'press', 'click', 'spoken', 'matching', 'screen'
    }

    hybrid_entries = []
    for idx, e in enumerate(vi_cat):
        src = e['source']
        trans = e['translation']
        ctx = e['context']

        # check if it matched EXACT_TRANSLATIONS directly
        if src in EXACT_TRANSLATIONS or f"{ctx}::{src}" in EXACT_TRANSLATIONS:
            exact_used += 1
        else:
            # check for English word tokens in translation
            tokens = re.findall(r'[a-zA-Z]{3,}', trans)
            eng_tokens = [tok for tok in tokens if tok.lower() in common_english and tok not in {'Tux', 'Ctrl', 'Shift', 'Alt', 'GCompris', 'UTF', 'JSON', 'RCC', 'XML', 'HTML'}]
            if eng_tokens:
                english_leaks += 1
                if len(hybrid_entries) < 20:
                    hybrid_entries.append((src, trans, eng_tokens))

    print(f"\n[PHASE 1.2] Translation Content Analysis (3,753 entries):")
    print(f"Direct EXACT_TRANSLATIONS matches used: {exact_used} ({exact_used/len(vi_cat)*100:.1f}%)")
    print(f"Entries containing raw untranslated English words in translation: {english_leaks} / {len(vi_cat)} ({english_leaks/len(vi_cat)*100:.1f}%)")
    print("\nSample hybrid/corrupted translations:")
    for src, trans, eng in hybrid_entries[:8]:
        print(f"  SOURCE:      {src!r}")
        print(f"  TRANSLATION: {trans!r}")
        print(f"  ENGLISH TOKENS: {eng}\n")

    # 3. Preschool-specific instructions analysis
    preschool_keywords = ['alphabet', 'letter', 'number', 'color', 'shape', 'maze', 'memory', 'wordsgame', 'baby']
    preschool_entries = [e for e in vi_cat if e.get('context') == 'ActivityInfo' and any(k in e.get('source', '').lower() for k in preschool_keywords)]
    preschool_hybrid = 0
    for pe in preschool_entries:
        tokens = re.findall(r'[a-zA-Z]{3,}', pe['translation'])
        eng_tokens = [tok for tok in tokens if tok.lower() in common_english and tok not in {'Tux', 'Ctrl', 'Shift', 'Alt', 'GCompris'}]
        if eng_tokens:
            preschool_hybrid += 1

    print(f"\n[PHASE 1.3] Preschool ActivityInfo Translations ({len(preschool_entries)} entries):")
    print(f"Preschool instructions with untranslated English words: {preschool_hybrid} / {len(preschool_entries)} ({preschool_hybrid/len(preschool_entries)*100:.1f}%)")

    # 4. Runtime tracing of tools/qm_compiler.py and tools/rcc_packer.py
    print("\n[PHASE 1.4] Binary Tooling Runtime Tracing:")
    from tools import qm_compiler, rcc_packer

    # Trace qm_compiler
    print("Testing qm_compiler serialization...")
    sample_msgs = [
        {"source": "Hello", "context": "Test", "comment": "", "translation": "Xin chào"},
        {"source": "Goodbye", "context": "Test", "comment": "", "translation": "Tạm biệt"},
        {"source": "Cat", "context": "Animal", "comment": "", "translation": "Con mèo"}
    ]
    compiled_qm = qm_compiler.serialize_qm(sample_msgs, lang_code="vi")
    assert compiled_qm[:16] == QM_MAGIC
    p_qm = QmParser(compiled_qm)
    assert p_qm.total_entries == 3
    assert p_qm.sections[0xa7] == b'vi'
    print(f"  ✓ qm_compiler: produced valid {len(compiled_qm)} bytes QM binary with 3 entries")

    # Trace rcc_packer
    print("Testing rcc_packer serialization...")
    sample_files = {
        ('test', 'hello.txt'): {
            'flags': 0, 'country': 0, 'lang': 1, 'ts': 0,
            'raw_payload': b"Hello world",
            'uncompressed_data': b"Hello world"
        },
        ('test', 'sub', 'data.json'): {
            'flags': 0, 'country': 0, 'lang': 1, 'ts': 0,
            'raw_payload': b'{"key": "value"}',
            'uncompressed_data': b'{"key": "value"}'
        }
    }
    compiled_rcc = rcc_packer.build_rcc(sample_files)
    p_rcc = RccV2Parser(compiled_rcc)
    valid, msg = p_rcc.validate_offsets()
    assert valid, f"RCC invalid: {msg}"
    assert p_rcc.version == 2
    assert p_rcc.has_file("test/hello.txt")
    assert p_rcc.read_bytes("test/hello.txt") == b"Hello world"
    assert p_rcc.read_bytes("test/sub/data.json") == b'{"key": "value"}'
    print(f"  ✓ rcc_packer: produced valid {len(compiled_rcc)} bytes RCC v2 binary with 2 entries")

    # 5. Check Test Suites Blind Spots
    print("\n[PHASE 1.5] Test Suite Blind Spot Audit:")
    with open(os.path.join(REPO_ROOT, 'tests', 'run_e2e_tests.py'), 'r', encoding='utf-8') as f:
        e2e_src = f.read()

    # Look at test_t1_f1_05_qm_activity_instruction_strings
    m = re.search(r"def test_t1_f1_05_qm_activity_instruction_strings\(.*?\n(.*?)(?=\ndef |\Z)", e2e_src, re.DOTALL)
    if m:
        body = m.group(1)
        print("Body of test_t1_f1_05_qm_activity_instruction_strings:")
        print("--------------------------------------------------")
        print(body.strip())
        print("--------------------------------------------------")
        # Check assertions
        has_english_check = 'english' in body.lower() or 'vietnamese' in body.lower() or 'corrupt' in body.lower()
        print(f"Does test check for English token leakage? {has_english_check}")
        print(f"Does test check for non-empty only? {'non_empty' in body and 'len(non_empty) >= 5' in body}")

    # Look at verify_m1_deliverables.py
    with open(os.path.join(REPO_ROOT, 'tests', 'verify_m1_deliverables.py'), 'r', encoding='utf-8') as f:
        v_src = f.read()
    print(f"verify_m1_deliverables checks compiled QM against: {'vi_catalog_3753.json' in v_src} (Self-certifying)")

if __name__ == '__main__':
    run_investigation()
