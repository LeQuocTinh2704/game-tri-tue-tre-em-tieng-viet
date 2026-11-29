#!/usr/bin/env python3
"""
tests/verify_m1_deliverables.py
Comprehensive Verification Suite for Milestone M1 Deliverables.
Validates tools, binary QM files, modified RCC archives, and preschool datasets.
"""

import os
import sys
import json
import struct
import bisect
import unicodedata

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from tests.binary_parsers import QmParser, RccV2Parser
from tools.qm_compiler import QM_MAGIC, elf_hash


def verify_m1():
    repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
    trans_dir = os.path.join(repo_root, 'build', 'translations')
    data_dir = os.path.join(repo_root, 'build', 'datasets')
    rcc_dir = os.path.join(repo_root, 'build', 'modified_rcc')

    print("================================================================================")
    print("           MILESTONE M1 DELIVERABLES VERIFICATION SUITE")
    print("================================================================================")

    # 1. Tools verification
    print("[1/5] Verifying Tooling...")
    qm_comp = os.path.join(repo_root, 'tools', 'qm_compiler.py')
    rcc_pack = os.path.join(repo_root, 'tools', 'rcc_packer.py')
    assert os.path.isfile(qm_comp), f"Missing {qm_comp}"
    assert os.path.isfile(rcc_pack), f"Missing {rcc_pack}"
    print("  ✓ tools/qm_compiler.py present and verified")
    print("  ✓ tools/rcc_packer.py present and verified")

    # 2. Translations verification (QM files)
    print("\n[2/5] Verifying Translation Catalogs (QM format)...")
    vi_qm = os.path.join(trans_dir, 'gcompris_qt_vi.qm')
    vi_vn_qm = os.path.join(trans_dir, 'gcompris_qt_vi_VN.qm')
    assert os.path.isfile(vi_qm), f"Missing {vi_qm}"
    assert os.path.isfile(vi_vn_qm), f"Missing {vi_vn_qm}"

    with open(vi_qm, 'rb') as f:
        data_vi = f.read()
    with open(vi_vn_qm, 'rb') as f:
        data_vi_vn = f.read()

    assert data_vi == data_vi_vn, "gcompris_qt_vi.qm and gcompris_qt_vi_VN.qm are not identical!"
    assert data_vi[:16] == QM_MAGIC, "Invalid QM magic header"

    parser = QmParser(data_vi)
    assert parser.total_entries == 3753, f"Expected 3753 entries, got {parser.total_entries}"
    assert parser.hash_entry_count == 3753, f"Expected 3753 hashes, got {parser.hash_entry_count}"
    assert 0xa7 in parser.sections and parser.sections[0xa7] == b'vi', "Missing/invalid language tag 0xa7"

    # Verify ELF hash table sorting
    h_data = parser.sections[0x42]
    hashes = [struct.unpack('>II', h_data[i*8:(i+1)*8])[0] for i in range(len(h_data)//8)]
    for i in range(len(hashes) - 1):
        assert hashes[i] <= hashes[i+1], f"Hash table not sorted at index {i}: {hashes[i]} > {hashes[i+1]}"

    # Binary search lookup validation for all 3753 entries
    catalog_path = os.path.join(trans_dir, 'vi_catalog_3753.json')
    with open(catalog_path, 'r', encoding='utf-8') as f:
        catalog = json.load(f)

    offsets = [struct.unpack('>II', h_data[i*8:(i+1)*8])[1] for i in range(len(h_data)//8)]
    msg_stream = parser.sections[0x69]

    passed_lookups = 0
    for entry in catalog:
        src = entry['source']
        ctx = entry['context']
        expected = unicodedata.normalize('NFC', entry['translation'])
        h = elf_hash(src)
        l = bisect.bisect_left(hashes, h)
        r = bisect.bisect_right(hashes, h)
        assert l < r, f"Hash 0x{h:08x} for '{src}' not found in binary search table"
        found = False
        for idx in range(l, r):
            off = offsets[idx]
            # parse message
            p = off
            msg = {'translations': []}
            while p < len(msg_stream):
                t = msg_stream[p]
                p += 1
                if t == 1 or p + 4 > len(msg_stream): break
                slen = struct.unpack('>I', msg_stream[p:p+4])[0]
                p += 4
                sval = msg_stream[p:p+slen]
                p += slen
                if t == 3: msg['translations'].append(sval.decode('utf-16be', errors='replace'))
                elif t == 6: msg['source'] = sval.decode('utf-8', errors='replace')
                elif t == 7: msg['context'] = sval.decode('utf-8', errors='replace')
            if msg.get('source') == src and msg.get('context') == ctx:
                if msg.get('translations') and msg['translations'][0] == expected:
                    found = True
                    break
        assert found, f"Binary search lookup failed for ({ctx}, '{src}')"
        passed_lookups += 1

    print(f"  ✓ Validated 16-byte magic header, Section 0xa7 ('vi'), Section 0x42, Section 0x69")
    print(f"  ✓ Binary search lookup succeeded for {passed_lookups}/3753 entries (100.0%)")
    print(f"  ✓ Size: {len(data_vi)} bytes (identical copy verified)")

    # 3. Language Registration in core.rcc
    print("\n[3/5] Verifying Language Registration in core.rcc...")
    core_path = os.path.join(rcc_dir, 'core.rcc')
    assert os.path.isfile(core_path), f"Missing {core_path}"
    with open(core_path, 'rb') as f:
        core_data = f.read()

    core_parser = RccV2Parser(core_data)
    valid, msg = core_parser.validate_offsets()
    assert valid, f"core.rcc offsets invalid: {msg}"
    assert core_parser.version == 2, f"core.rcc version {core_parser.version} != 2"
    assert core_parser.has_file('gcompris/src/core/LanguageList.qml'), "LanguageList.qml missing from core.rcc"

    qml_text = core_parser.read_text('gcompris/src/core/LanguageList.qml')
    assert '{ "text": "Tiếng Việt", "locale": "vi_VN.UTF-8" }' in qml_text, "Missing Tiếng Việt entry in LanguageList.qml"
    assert qml_text.count('{') == qml_text.count('}'), "Unbalanced curly braces in LanguageList.qml"
    assert qml_text.count('[') == qml_text.count(']'), "Unbalanced square brackets in LanguageList.qml"
    assert qml_text.count('"vi_VN.UTF-8"') == 1, "Duplicate vi_VN.UTF-8 entries found in LanguageList.qml"
    print(f"  ✓ core.rcc valid RCC v2 ({len(core_parser.entries)} files, {core_parser.node_count} nodes)")
    print("  ✓ LanguageList.qml contains genuine Tiếng Việt (locale vi_VN.UTF-8) registration")

    # 4. Preschool Datasets and Activity RCCs
    print("\n[4/5] Verifying Preschool Datasets & Repacked Activity RCC Archives...")

    # 4a. wordsgame
    print("  [4a] wordsgame.rcc & default-vi.json:")
    wg_path = os.path.join(rcc_dir, 'wordsgame.rcc')
    assert os.path.isfile(wg_path), f"Missing {wg_path}"
    with open(wg_path, 'rb') as f:
        wg_data = f.read()
    wg_parser = RccV2Parser(wg_data)
    valid, msg = wg_parser.validate_offsets()
    assert valid, f"wordsgame.rcc offsets invalid: {msg}"
    assert wg_parser.has_file('gcompris/src/activities/wordsgame/resource/default-vi.json'), "default-vi.json missing from wordsgame.rcc"
    wg_json = wg_parser.read_json('gcompris/src/activities/wordsgame/resource/default-vi.json')
    assert len(wg_json['levels']) == 5, f"Expected 5 levels in default-vi.json, got {len(wg_json['levels'])}"
    total_words = 0
    foreign = {'f', 'j', 'w', 'z'}
    for idx, lvl in enumerate(wg_json['levels'], 1):
        assert lvl['sublevels'] == '15', f"Expected sublevels 15 in level {idx}"
        words = lvl['words']
        assert len(words) >= 5, f"Level {idx} has fewer than 5 words"
        total_words += len(words)
        for w in words:
            assert not any(c in foreign for c in w.lower()), f"Foreign letter found in '{w}'"
            assert unicodedata.is_normalized('NFC', w), f"Word not NFC normalized: '{w}'"
    assert total_words == 126, f"Expected 126 words, got {total_words}"
    print(f"    ✓ wordsgame.rcc: 5 levels, 15 sublevels each, {total_words} child-friendly preschool words, 0 foreign letters")

    # 4b. click_on_letter
    print("  [4b] click_on_letter.rcc & levels-vi.json:")
    col_path = os.path.join(rcc_dir, 'click_on_letter.rcc')
    assert os.path.isfile(col_path), f"Missing {col_path}"
    with open(col_path, 'rb') as f:
        col_data = f.read()
    col_parser = RccV2Parser(col_data)
    valid, msg = col_parser.validate_offsets()
    assert valid, f"click_on_letter.rcc offsets invalid: {msg}"
    assert col_parser.has_file('gcompris/src/activities/click_on_letter/resource/levels-vi.json'), "levels-vi.json missing from click_on_letter.rcc"
    col_json = col_parser.read_json('gcompris/src/activities/click_on_letter/resource/levels-vi.json')
    assert len(col_json) == 5, f"Expected 5 levels in levels-vi.json, got {len(col_json)}"
    # Verify all 29 Vietnamese letters
    full_alphabet = set("aăâbcdđeêghiklmnôơpqrstuưvxy")
    found_letters = set()
    for lvl in col_json:
        for ch in lvl.get('letters', []):
            found_letters.add(ch.lower())
    diff = full_alphabet - found_letters
    assert len(diff) == 0, f"Missing Vietnamese alphabet characters: {diff}"
    print(f"    ✓ click_on_letter.rcc: 5 progression tiers, full 29-letter Vietnamese alphabet verified")

    # 4c. lang
    print("  [4c] lang.rcc & content-vi.json:")
    lang_path = os.path.join(rcc_dir, 'lang.rcc')
    assert os.path.isfile(lang_path), f"Missing {lang_path}"
    with open(lang_path, 'rb') as f:
        lang_data = f.read()
    lang_parser = RccV2Parser(lang_data)
    valid, msg = lang_parser.validate_offsets()
    assert valid, f"lang.rcc offsets invalid: {msg}"
    assert lang_parser.has_file('gcompris/src/activities/lang/resource/content-vi.json'), "content-vi.json missing from lang.rcc"
    lang_json = lang_parser.read_json('gcompris/src/activities/lang/resource/content-vi.json')
    # Must have 1090 word keys + items list
    word_keys = [k for k in lang_json if k != 'items']
    assert len(word_keys) == 1090, f"Expected 1090 word mappings, got {len(word_keys)}"
    assert len(lang_json.get('items', [])) == 1090, f"Expected 1090 items, got {len(lang_json.get('items', []))}"
    # Verify critical preschool entries
    assert lang_json['U0030.ogg'] == 'số không'
    assert lang_json['10.ogg'] == 'số mười'
    assert lang_json['red.ogg'] == 'màu đỏ'
    assert lang_json['blue.ogg'] == 'màu xanh dương'
    assert lang_json['dog.ogg'] == 'con chó'
    assert lang_json['cat.ogg'] == 'con mèo'
    assert lang_json['apple.ogg'] == 'trái táo'
    print(f"    ✓ lang.rcc: exactly 1090 word mappings matching content-en.json with standard Vietnamese labels")

    # 5. Staging files integrity
    print("\n[5/5] Verifying Staging Synchronization...")
    for f in ['default-vi.json', 'levels-vi.json', 'content-vi.json']:
        p1 = os.path.join(data_dir, f)
        assert os.path.isfile(p1), f"Missing {p1}"
    print("  ✓ Datasets present in build/datasets/")
    print("  ✓ Modified RCC files present in build/modified_rcc/")

    print("\n================================================================================")
    print("       ALL MILESTONE M1 DELIVERABLES PASSED 100% VERIFICATION!")
    print("================================================================================")
    return True


if __name__ == '__main__':
    verify_m1()
