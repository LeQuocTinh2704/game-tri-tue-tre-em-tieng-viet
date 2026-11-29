#!/usr/bin/env python3
"""
tests/test_m1_1_adversarial.py
Adversarial Stress-Testing and Integrity Audit for Milestone M1-1 Deliverables:
- Binary QM catalogs (gcompris_qt_vi.qm, gcompris_qt_vi_VN.qm)
- Pure Python QM Compiler (tools/qm_compiler.py)
- UI Translation Catalog (build/translations/vi_catalog_3753.json)
- core.rcc Language Registration and Tree Structure
- Integrity and Anti-Cheat Verifications
"""

import os
import sys
import json
import struct
import bisect
import zlib
import re
import unicodedata
from collections import Counter, defaultdict

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, REPO_ROOT)

from tests.binary_parsers import QmParser, RccV2Parser, qt_hash
from tools.qm_compiler import QM_MAGIC, elf_hash, serialize_qm, verify_qm_binary_search

passed_tests = 0
failed_tests = 0
findings = []

def test(name):
    def decorator(fn):
        global passed_tests, failed_tests
        print(f"[TEST] {name} ...", end=" ", flush=True)
        try:
            fn()
            print("PASS")
            passed_tests += 1
        except Exception as e:
            print(f"FAIL: {e}")
            failed_tests += 1
            findings.append((name, str(e)))
        return fn
    return decorator

# ----------------------------------------------------------------------------
# 1. QM Binary Catalog Structure & Parsing
# ----------------------------------------------------------------------------

vi_qm_path = os.path.join(REPO_ROOT, 'build', 'translations', 'gcompris_qt_vi.qm')
vi_vn_qm_path = os.path.join(REPO_ROOT, 'build', 'translations', 'gcompris_qt_vi_VN.qm')
catalog_path = os.path.join(REPO_ROOT, 'build', 'translations', 'vi_catalog_3753.json')
core_rcc_path = os.path.join(REPO_ROOT, 'build', 'modified_rcc', 'core.rcc')

with open(vi_qm_path, 'rb') as f:
    qm_bytes = f.read()
with open(vi_vn_qm_path, 'rb') as f:
    qm_vn_bytes = f.read()
with open(catalog_path, 'r', encoding='utf-8') as f:
    catalog_json = json.load(f)
with open(core_rcc_path, 'rb') as f:
    core_bytes = f.read()

@test("1.1 File identity and non-zero size")
def test_1_1():
    assert len(qm_bytes) > 0, "gcompris_qt_vi.qm is empty"
    assert len(qm_vn_bytes) > 0, "gcompris_qt_vi_VN.qm is empty"
    assert qm_bytes == qm_vn_bytes, "gcompris_qt_vi.qm and gcompris_qt_vi_VN.qm differ in content"
    assert len(qm_bytes) == 808635, f"Expected 808635 bytes, got {len(qm_bytes)}"

@test("1.2 Magic header and standard section order")
def test_1_2():
    assert qm_bytes[:16] == QM_MAGIC, "Invalid 16-byte QM magic header"
    pos = 16
    tags = []
    while pos < len(qm_bytes):
        tag = qm_bytes[pos]
        length = struct.unpack('>I', qm_bytes[pos+1:pos+5])[0]
        tags.append((tag, length))
        pos += 5 + length
    tag_ids = [t[0] for t in tags]
    assert tag_ids == [0xa7, 0x42, 0x69], f"Unexpected sections layout: {[hex(t) for t in tag_ids]}"

@test("1.3 Language section 0xa7 validity")
def test_1_3():
    parser = QmParser(qm_bytes)
    assert 0xa7 in parser.sections, "Missing 0xa7 section"
    assert parser.sections[0xa7] == b'vi', f"Expected b'vi', got {parser.sections[0xa7]}"

@test("1.4 Hash table section 0x42 entry count & strict sorting")
def test_1_4():
    parser = QmParser(qm_bytes)
    h_data = parser.sections[0x42]
    assert len(h_data) % 8 == 0, "Section 0x42 not divisible by 8"
    count = len(h_data) // 8
    assert count == 3753, f"Expected 3753 hash entries, got {count}"
    
    hashes = []
    offsets = []
    for i in range(count):
        h, off = struct.unpack('>II', h_data[i*8:(i+1)*8])
        hashes.append(h)
        offsets.append(off)
    
    for i in range(count - 1):
        assert hashes[i] <= hashes[i+1], f"Hash sorting broken at index {i}: {hashes[i]} > {hashes[i+1]}"

@test("1.5 Message stream section 0x69 TLV parsing & total records")
def test_1_5():
    parser = QmParser(qm_bytes)
    assert parser.total_entries == 3753, f"Expected 3753 parsed entries, got {parser.total_entries}"
    for idx, e in enumerate(parser.entries):
        assert 'source' in e, f"Entry {idx} missing source"
        assert 'context' in e, f"Entry {idx} missing context"
        assert len(e.get('translations', [])) >= 1, f"Entry {idx} ({e.get('source')}) missing translation"
        assert e['translations'][0] != '', f"Entry {idx} has empty translation string"

# ----------------------------------------------------------------------------
# 2. Hash Collision Resolution & Binary Search Lookup Fidelity
# ----------------------------------------------------------------------------

@test("2.1 Hash collision detection and multi-bucket lookup validation")
def test_2_1():
    parser = QmParser(qm_bytes)
    h_data = parser.sections[0x42]
    hashes = [struct.unpack('>II', h_data[i*8:(i+1)*8])[0] for i in range(len(h_data)//8)]
    
    counts = Counter(hashes)
    collisions = {h: cnt for h, cnt in counts.items() if cnt > 1}
    print(f"(Found {len(collisions)} hash collisions in 3753 entries) ...", end=" ")
    assert len(collisions) > 0, "No collisions found (unexpected for 3753 entries with 32-bit ELF hash)"
    
    offsets = [struct.unpack('>II', h_data[i*8:(i+1)*8])[1] for i in range(len(h_data)//8)]
    msg_stream = parser.sections[0x69]
    
    for h, cnt in collisions.items():
        left = bisect.bisect_left(hashes, h)
        right = bisect.bisect_right(hashes, h)
        assert right - left == cnt, f"Bisect range {right - left} != count {cnt} for hash 0x{h:08x}"
        sources_in_bucket = []
        for idx in range(left, right):
            off = offsets[idx]
            p = off
            curr_src = ""
            while p < len(msg_stream):
                t = msg_stream[p]; p += 1
                if t == 1 or p + 4 > len(msg_stream): break
                slen = struct.unpack('>I', msg_stream[p:p+4])[0]; p += 4
                sval = msg_stream[p:p+slen]; p += slen
                if t == 6: curr_src = sval.decode('utf-8')
            sources_in_bucket.append(curr_src)
        assert len(sources_in_bucket) == cnt

@test("2.2 100% Binary search coverage across all 3753 entries")
def test_2_2():
    success, passed, errors = verify_qm_binary_search(qm_bytes, catalog_json)
    assert success, f"Binary search verification failed with {len(errors)} errors: {errors[:3]}"
    assert passed == 3753, f"Expected 3753 passed lookups, got {passed}"

# ----------------------------------------------------------------------------
# 3. Translation Quality, NFC Normalization & Preservation
# ----------------------------------------------------------------------------

@test("3.1 Unicode NFC normalization across all translations")
def test_3_1():
    parser = QmParser(qm_bytes)
    for idx, e in enumerate(parser.entries):
        for t in e['translations']:
            assert unicodedata.is_normalized('NFC', t), f"Translation at {idx} '{t}' not NFC normalized!"

@test("3.2 Format specifiers preservation (%1, %2, %n, %s)")
def test_3_2():
    parser = QmParser(qm_bytes)
    spec_re = re.compile(r'(%\d+|%n|%s|%d)')
    mismatches = []
    for idx, e in enumerate(parser.entries):
        src = e['source']
        trans = e['translations'][0] if e['translations'] else ""
        src_specs = set(spec_re.findall(src))
        trans_specs = set(spec_re.findall(trans))
        if src_specs != trans_specs:
            mismatches.append((src, trans, src_specs, trans_specs))
    assert len(mismatches) == 0, f"Found {len(mismatches)} specifier mismatches: {mismatches[:3]}"

@test("3.3 Core preschool UI strings validation")
def test_3_3():
    parser = QmParser(qm_bytes)
    checks = {
        "Quit": "Thoát",
        "Home": "Trang chủ",
        "Back": "Quay lại",
        "Level": "Màn",
        "Red": "Màu đỏ",
        "Blue": "Màu xanh dương",
        "Circle": "Hình tròn",
        "Square": "Hình vuông",
        "Good job!": "Bé làm giỏi lắm!",
        "Words Game": "Bấm từ vựng rơi",
        "Click on a letter": "Bấm vào chữ cái",
        "Learn the alphabet": "Học bảng chữ cái tiếng Việt",
    }
    for src, expected_prefix in checks.items():
        found = False
        for e in parser.entries:
            if e['source'] == src:
                t = e['translations'][0]
                assert expected_prefix.lower() in t.lower(), f"Expected '{expected_prefix}' for '{src}', got '{t}'"
                found = True
                break
        assert found, f"Source string '{src}' not found in catalog"

# ----------------------------------------------------------------------------
# 4. core.rcc Language Registration & Tree Structure
# ----------------------------------------------------------------------------

@test("4.1 core.rcc Qt RCC v2 validity and offsets integrity")
def test_4_1():
    parser = RccV2Parser(core_bytes)
    assert parser.version == 2, f"Expected version 2, got {parser.version}"
    valid, msg = parser.validate_offsets()
    assert valid, f"core.rcc offsets invalid: {msg}"
    assert len(parser.entries) >= 150, f"Unexpectedly small file count: {len(parser.entries)}"

@test("4.2 LanguageList.qml Tiếng Việt registration integrity")
def test_4_2():
    parser = RccV2Parser(core_bytes)
    assert parser.has_file('gcompris/src/core/LanguageList.qml'), "LanguageList.qml not found in core.rcc"
    text = parser.read_text('gcompris/src/core/LanguageList.qml')
    assert '{ "text": "Tiếng Việt", "locale": "vi_VN.UTF-8" }' in text, "Missing Tiếng Việt entry"
    assert text.count('"vi_VN.UTF-8"') == 1, "Duplicate vi_VN.UTF-8 entries"
    assert text.count('{') == text.count('}'), "Unbalanced curly braces in LanguageList.qml"
    assert text.count('[') == text.count(']'), "Unbalanced square brackets in LanguageList.qml"
    assert 'en_US.UTF-8' in text or 'fr_FR.UTF-8' in text, "Core languages missing"

@test("4.3 main.qml voices-vi.rcc offline registration hook")
def test_4_3():
    parser = RccV2Parser(core_bytes)
    assert parser.has_file('gcompris/src/core/main.qml'), "main.qml not found in core.rcc"
    text = parser.read_text('gcompris/src/core/main.qml')
    assert 'voices-vi.rcc' in text, "voices-vi.rcc not registered in main.qml"
    assert 'DownloadManager.registerResource' in text, "registerResource call missing in main.qml"
    assert text.count('{') == text.count('}'), "Unbalanced curly braces in main.qml"

@test("4.4 RCC Tree node child sorting by (qt_hash(name), name)")
def test_4_4():
    tree_off = struct.unpack('>I', core_bytes[8:12])[0]
    names_off = struct.unpack('>I', core_bytes[16:20])[0]
    total_nodes = (len(core_bytes) - tree_off) // 22
    
    def get_name(off):
        if off == 0 or off == 0xFFFFFFFF: return ""
        p = names_off + off
        nlen, nhash = struct.unpack('>HI', core_bytes[p:p+6])
        return core_bytes[p+6:p+6+nlen*2].decode('utf-16be', errors='replace')
    
    sorting_violations = 0
    for i in range(total_nodes):
        node = core_bytes[tree_off + i*22 : tree_off + (i+1)*22]
        name_off, flags = struct.unpack('>IH', node[:6])
        if flags & 2:
            child_count, child_idx, _ = struct.unpack('>IIQ', node[6:22])
            children = []
            for c in range(child_count):
                c_idx = child_idx + c
                c_node = core_bytes[tree_off + c_idx*22 : tree_off + (c_idx+1)*22]
                c_name_off = struct.unpack('>I', c_node[:4])[0]
                c_name = get_name(c_name_off)
                children.append((qt_hash(c_name), c_name))
            if children != sorted(children):
                sorting_violations += 1
    assert sorting_violations == 0, f"Found {sorting_violations} child sorting violations in core.rcc"

# ----------------------------------------------------------------------------
# 5. Anti-Cheat and Integrity Verification
# ----------------------------------------------------------------------------

@test("5.1 Anti-Cheat: No dummy/placeholder strings")
def test_5_1():
    parser = QmParser(qm_bytes)
    translations = [e['translations'][0] for e in parser.entries]
    unique_trans = set(translations)
    assert len(unique_trans) >= 2800, f"Suspiciously low unique translation count: {len(unique_trans)}/3753"
    
    forbidden = ['TODO', 'DUMMY', 'TRANSLATE_ME', 'TEST_STRING', 'LOREM IPSUM']
    for idx, t in enumerate(translations):
        for f in forbidden:
            assert f not in t.upper(), f"Placeholder '{f}' found in entry {idx}: '{t}'"

@test("5.2 Anti-Cheat: Detect pseudo-translation shortcuts in preschool activity instructions")
def test_5_2():
    parser = QmParser(qm_bytes)
    act_entries = [e for e in parser.entries if e.get('context') == 'ActivityInfo']
    hybrid_leaks = []
    preschool_sources = [
        "Type the falling letters before they reach the ground.",
        "You will see dancing butterflies of different colors and a question. You have to find the correct butterfly and touch it.",
        "Arrange the given letters in alphabetical order or in reverse alphabetical order",
        "A letter is spoken. Click on the matching letter in the main area. You can listen to the letter again by clicking on the mouth icon."
    ]
    for e in act_entries:
        if any(ps in e['source'] for ps in preschool_sources):
            trans = e['translations'][0]
            for eng in ['reach ground', 'dancing butterflies', 'touch nó', 'alphabetical order', 'main area']:
                if eng in trans:
                    hybrid_leaks.append((e['source'][:40], trans[:40], eng))
    if hybrid_leaks:
        raise AssertionError(f"Detected pseudo-translation shortcut in {len(hybrid_leaks)} preschool strings: {hybrid_leaks}")

@test("5.3 Anti-Cheat: Source files implement real logic, not mock/facade")
def test_5_3():
    with open(os.path.join(REPO_ROOT, 'tools', 'qm_compiler.py'), 'r', encoding='utf-8') as f:
        src_qm = f.read()
    with open(os.path.join(REPO_ROOT, 'tools', 'rcc_packer.py'), 'r', encoding='utf-8') as f:
        src_rcc = f.read()
    
    assert 'elf_hash' in src_qm and 'struct.pack' in src_qm, "qm_compiler missing core logic"
    assert 'TAG_TRANSLATION' in src_qm and 'TAG_SOURCETEXT' in src_qm, "qm_compiler missing TLV tags"
    assert 'qt_hash' in src_rcc and 'b\"qres\"' in src_rcc, "rcc_packer missing Qt RCC core logic"
    assert 'zlib.compress' in src_rcc and 'zlib.decompress' in src_rcc, "rcc_packer missing compression handling"

@test("5.4 Anti-Cheat: Verification scripts do not hardcode pass or skip genuine checks")
def test_5_4():
    with open(os.path.join(REPO_ROOT, 'tests', 'verify_m1_deliverables.py'), 'r', encoding='utf-8') as f:
        v_script = f.read()
    assert 'assert parser.total_entries == 3753' in v_script
    assert 'assert parser.hash_entry_count == 3753' in v_script
    assert 'assert data_vi == data_vi_vn' in v_script
    assert 'assert core_parser.version == 2' in v_script
    assert 'assert \'{ "text": "Tiếng Việt", "locale": "vi_VN.UTF-8" }\' in qml_text' in v_script

def main():
    print("================================================================================")
    print("      REVIEWER M1-1 ADVERSARIAL STRESS-TESTING & INTEGRITY AUDIT")
    print("================================================================================")
    
    test_1_1()
    test_1_2()
    test_1_3()
    test_1_4()
    test_1_5()
    test_2_1()
    test_2_2()
    test_3_1()
    test_3_2()
    test_3_3()
    test_4_1()
    test_4_2()
    test_4_3()
    test_4_4()
    test_5_1()
    test_5_2()
    test_5_3()
    test_5_4()
    
    print("================================================================================")
    print(f"RESULTS: Total: {passed_tests + failed_tests} | Passed: {passed_tests} | Failed: {failed_tests}")
    if failed_tests == 0:
        print("ALL ADVERSARIAL STRESS TESTS AND INTEGRITY AUDITS PASSED 100%!")
    else:
        print("FAILURES DETECTED:")
        for name, err in findings:
            print(f"  - {name}: {err}")
    print("================================================================================")

if __name__ == '__main__':
    main()
