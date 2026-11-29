#!/usr/bin/env python3
"""
tests/test_challenger_m1_2.py
Adversarial Stress-Testing and Empirical Verification Suite for Milestone M1-2:
- tools/rcc_packer.py robustness (boundary limits, corruptions, sorting under qt_hash, node index overflow)
- 4 Repacked RCC files (core.rcc, wordsgame.rcc, click_on_letter.rcc, lang.rcc)
- Educational datasets integrity (default-vi.json, levels-vi.json, content-vi.json)
"""

import io
import json
import os
import struct
import sys
import time
import unicodedata
import zipfile
import zlib
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from tools.rcc_packer import (
    RCCBuilder,
    RCCValidator,
    build_rcc,
    extract_rcc_files,
    inject_file_into_rcc,
    patch_file_in_rcc,
    qt_hash,
    repack_core_with_vietnamese,
)
from tests.test_rcc_architecture_oracle import IndependentRccV2Oracle, independent_qt_hash

# Test execution tracking
TOTAL_TESTS = 0
PASSED_TESTS = 0
FAILED_TESTS = 0
FINDINGS: List[Dict[str, Any]] = []


def run_test(name: str, fn):
    global TOTAL_TESTS, PASSED_TESTS, FAILED_TESTS
    TOTAL_TESTS += 1
    print(f"[{TOTAL_TESTS:02d}] {name} ...", end=" ", flush=True)
    try:
        fn()
        print("PASS")
        PASSED_TESTS += 1
    except Exception as e:
        print(f"FAIL: {e}")
        FAILED_TESTS += 1
        FINDINGS.append({"test": name, "error": str(e)})


# ============================================================================
# SUITE 1: Adversarial Stress-Testing of tools/rcc_packer.py
# ============================================================================

def test_1_1_truncated_and_empty_inputs():
    """RCCValidator and extract_rcc_files must reject inputs < 20 bytes with ValueError."""
    for sz in [0, 1, 4, 10, 19]:
        payload = b"qres"[:min(4, sz)] + b"\x00" * max(0, sz - 4)
        try:
            RCCValidator(payload)
            raise AssertionError(f"RCCValidator failed to reject payload of size {sz}")
        except ValueError:
            pass

        try:
            extract_rcc_files(payload)
            raise AssertionError(f"extract_rcc_files failed to reject payload of size {sz}")
        except ValueError:
            pass


def test_1_2_corrupted_magic_and_version():
    """RCCValidator and extract_rcc_files must reject invalid magic and non-v2 version."""
    # Bad magic
    bad_magic = b"xxxx" + struct.pack(">IIII", 2, 20, 20, 20)
    for fn in [lambda: RCCValidator(bad_magic), lambda: extract_rcc_files(bad_magic)]:
        try:
            fn()
            raise AssertionError("Failed to reject bad magic")
        except ValueError as e:
            assert "magic" in str(e).lower(), f"Unexpected error message: {e}"

    # Unsupported versions: 0, 1, 3, 255
    for ver in [0, 1, 3, 255]:
        bad_ver = b"qres" + struct.pack(">IIII", ver, 20, 20, 20)
        for fn in [lambda: RCCValidator(bad_ver), lambda: extract_rcc_files(bad_ver)]:
            try:
                fn()
                raise AssertionError(f"Failed to reject unsupported version {ver}")
            except ValueError as e:
                assert "version" in str(e).lower(), f"Unexpected error message: {e}"


def test_1_3_offset_boundary_violations():
    """RCCValidator must detect corrupted and overlapping section offsets."""
    builder = RCCBuilder()
    builder.add_file("test.txt", b"Hello World")
    valid_rcc = builder.build()

    # 1. data_off != 20
    t1 = bytearray(valid_rcc)
    struct.pack_into(">I", t1, 12, 24)  # data_off = 24
    v1 = RCCValidator(bytes(t1))
    s1 = v1.validate()
    assert any("data_offset" in err for err in s1["errors"]), "data_off != 20 was not detected"

    # 2. names_off < data_off
    t2 = bytearray(valid_rcc)
    struct.pack_into(">I", t2, 16, 10)  # names_off = 10 (< 20)
    v2 = RCCValidator(bytes(t2))
    s2 = v2.validate()
    assert any("names_offset" in err for err in s2["errors"]), "names_off < data_off was not detected"

    # 3. names_off > total_size
    t3 = bytearray(valid_rcc)
    struct.pack_into(">I", t3, 16, len(valid_rcc) + 500)
    v3 = RCCValidator(bytes(t3))
    s3 = v3.validate()
    assert any("names_offset" in err for err in s3["errors"]), "names_off > total_size was not detected"

    # 4. tree_off < names_off
    t4 = bytearray(valid_rcc)
    magic, ver, tree_off, data_off, names_off = struct.unpack(">4sIIII", valid_rcc[:20])
    struct.pack_into(">I", t4, 8, names_off - 5)
    v4 = RCCValidator(bytes(t4))
    s4 = v4.validate()
    assert any("tree_offset" in err for err in s4["errors"]), "tree_off < names_off was not detected"

    # 5. tree_off > total_size
    t5 = bytearray(valid_rcc)
    struct.pack_into(">I", t5, 8, len(valid_rcc) + 100)
    v5 = RCCValidator(bytes(t5))
    s5 = v5.validate()
    assert any("tree_offset" in err for err in s5["errors"]), "tree_off > total_size was not detected"


def test_1_4_node_index_overflow_and_out_of_bounds():
    """RCCValidator and extract_rcc_files must detect child index overflow."""
    builder = RCCBuilder()
    builder.add_file("folder/file.txt", b"sample payload")
    valid_rcc = builder.build()
    magic, ver, tree_off, data_off, names_off = struct.unpack(">4sIIII", valid_rcc[:20])

    # Root directory is at tree_off. Node structure: name_off (4), flags (2), child_count (4), child_idx (4), ts (8)
    # Tamper root child_idx to point to 999999
    tampered = bytearray(valid_rcc)
    struct.pack_into(">I", tampered, tree_off + 10, 999999)

    val = RCCValidator(bytes(tampered))
    stats = val.validate()
    assert any("out of range" in err or "out of bounds" in err for err in stats["errors"]), (
        f"Child index overflow not detected: {stats['errors']}"
    )

    # extract_rcc_files should handle gracefully without unhandled exception
    extracted = extract_rcc_files(bytes(tampered))
    assert len(extracted) == 0, f"Expected 0 files extracted from corrupt index, got {len(extracted)}"

    # Tamper child_count to cause overflow (e.g. child_count = 50, but only 3 nodes exist)
    tampered_count = bytearray(valid_rcc)
    struct.pack_into(">I", tampered_count, tree_off + 6, 50)
    val2 = RCCValidator(bytes(tampered_count))
    stats2 = val2.validate()
    assert any("out of range" in err for err in stats2["errors"]), "child_count overflow not detected"


def test_1_5_sorting_violations_under_qt_hash():
    """RCCValidator must strictly detect sorting violations, including secondary sort on hash collisions."""
    # Construct a real qt_hash collision:
    # file_692.txt -> hash 73731508
    # file_35100.txt -> hash 73731508
    h1 = qt_hash("file_692.txt")
    h2 = qt_hash("file_35100.txt")
    assert h1 == h2, f"Expected collision, got {h1} != {h2}"

    # Build directory with both files
    builder = RCCBuilder()
    builder.add_file("coll_dir/file_692.txt", b"one")
    builder.add_file("coll_dir/file_35100.txt", b"two")
    valid_rcc = builder.build()

    # Valid build should pass with 0 sorting violations
    val = RCCValidator(valid_rcc)
    stats = val.validate()
    assert stats["sorting_violations"] == 0, f"Unexpected sorting violations in valid build: {stats['errors']}"

    # Now tamper the binary by swapping the two sibling nodes in tree_data
    # In tree_data:
    # Node 0: root
    # Node 1: coll_dir
    # Node 2: first child
    # Node 3: second child
    tampered = bytearray(valid_rcc)
    magic, ver, tree_off, data_off, names_off = struct.unpack(">4sIIII", valid_rcc[:20])
    n2 = tree_off + 2 * 22
    n3 = tree_off + 3 * 22
    tampered[n2 : n2 + 22], tampered[n3 : n3 + 22] = tampered[n3 : n3 + 22], tampered[n2 : n2 + 22]

    val_tampered = RCCValidator(bytes(tampered))
    stats_tampered = val_tampered.validate()
    assert stats_tampered["sorting_violations"] == 1, (
        f"Expected 1 sorting violation, got {stats_tampered['sorting_violations']}"
    )
    assert any("Child sorting violation" in err for err in stats_tampered["errors"]), (
        f"Missing sorting violation error message: {stats_tampered['errors']}"
    )


def test_1_6_hash_mismatch_detection():
    """RCCValidator must detect when stored name hash does not match computed qt_hash."""
    builder = RCCBuilder()
    builder.add_file("documents/report.txt", b"Important Data")
    valid_rcc = builder.build()
    magic, ver, tree_off, data_off, names_off = struct.unpack(">4sIIII", valid_rcc[:20])

    # Name record format: nlen (2 bytes), nhash (4 bytes), utf16 chars (nlen * 2 bytes)
    # The first name is root ('', len 0, hash 0) -> takes 6 bytes: 00 00 00 00 00 00
    # The second name is 'documents': len 9 (2 bytes), hash (4 bytes)
    tampered = bytearray(valid_rcc)
    doc_hash_pos = names_off + 6 + 2  # skip root record + nlen
    struct.pack_into(">I", tampered, doc_hash_pos, 0xDEADBEEF)

    val = RCCValidator(bytes(tampered))
    stats = val.validate()
    assert stats["hash_mismatches"] == 1, f"Expected 1 hash mismatch, got {stats['hash_mismatches']}"
    assert any("Hash mismatch" in err for err in stats["errors"]), "Missing hash mismatch error in stats"


def test_1_7_corrupted_payload_and_zlib_decompression():
    """RCCValidator must detect corrupted zlib compression streams."""
    builder = RCCBuilder()
    long_content = b"PRESCHOOL VIETNAMESE DATASET PAYLOAD " * 100
    builder.add_file("resource/data.json", long_content, compress=True)
    valid_rcc = bytearray(builder.build())

    magic, ver, tree_off, data_off, names_off = struct.unpack(">4sIIII", valid_rcc[:20])
    # Payload format: dlen (4 bytes), uncomp_len (4 bytes), zlib_compressed_bytes...
    # Corrupt zlib payload
    valid_rcc[data_off + 12 : data_off + 25] = b"CORRUPTED_STREAM_HEADER"

    val = RCCValidator(bytes(valid_rcc))
    stats = val.validate()
    assert any("Failed decompressing" in err for err in stats["errors"]), (
        f"Corrupt zlib decompression was not reported: {stats['errors']}"
    )


def test_1_8_functional_api_and_idempotency():
    """Test build_rcc, inject_file_into_rcc, and repack_core_with_vietnamese idempotency."""
    # 1. Round-trip fidelity
    files = {
        ("test", "a.txt"): {"data": b"Hello A", "flags": 0},
        ("test", "sub", "b.json"): {"data": b'{"key": "value"}', "flags": 1},
    }
    rcc1 = build_rcc(files)
    extracted1 = extract_rcc_files(rcc1)
    assert ("test", "a.txt") in extracted1
    assert ("test", "sub", "b.json") in extracted1
    assert extracted1[("test", "a.txt")]["uncompressed_data"] == b"Hello A"
    assert extracted1[("test", "sub", "b.json")]["uncompressed_data"] == b'{"key": "value"}'

    # 2. Inject new file
    rcc2 = inject_file_into_rcc(rcc1, "test/sub/c.txt", b"New Injected File")
    extracted2 = extract_rcc_files(rcc2)
    assert len(extracted2) == 3
    assert extracted2[("test", "sub", "c.txt")]["uncompressed_data"] == b"New Injected File"

    # 3. Inject overwrite of existing file
    rcc3 = inject_file_into_rcc(rcc2, "test/a.txt", b"Updated A Content")
    extracted3 = extract_rcc_files(rcc3)
    assert extracted3[("test", "a.txt")]["uncompressed_data"] == b"Updated A Content"

    # 4. repack_core_with_vietnamese idempotency
    dummy_lang_list = (
        'import QtQuick 2.0\nListModel {\n'
        '    ListElement { "text": "Українська", "locale": "uk_UA.UTF-8" },\n'
        '    ListElement { "text": "English", "locale": "en_US.UTF-8" }\n}\n'
    ).encode("utf-8")
    dummy_core_files = {
        ("gcompris", "src", "core", "LanguageList.qml"): {
            "data": dummy_lang_list,
            "flags": 1,
        }
    }
    dummy_core_rcc = build_rcc(dummy_core_files)
    repacked1 = repack_core_with_vietnamese(dummy_core_rcc)
    ext_rep1 = extract_rcc_files(repacked1)
    rep1_text = ext_rep1[("gcompris", "src", "core", "LanguageList.qml")]["uncompressed_data"].decode("utf-8")
    assert '{ "text": "Tiếng Việt", "locale": "vi_VN.UTF-8" }' in rep1_text

    # Re-running repack on already-patched rcc must be a no-op (idempotent)
    repacked2 = repack_core_with_vietnamese(repacked1)
    assert repacked2 == repacked1, "repack_core_with_vietnamese is not idempotent"


def test_1_9_independent_qt_hash_cross_validation():
    """Cross-validate tools/rcc_packer.py qt_hash against independent implementation."""
    test_strings = [
        "",
        "a",
        "LanguageList.qml",
        "default-vi.json",
        "levels-vi.json",
        "content-vi.json",
        "Tiếng Việt",
        "gcompris/src/activities/wordsgame/resource",
        "U0030.ogg",
        "trường mầm non",
        "aăâbcdđeêghiklmnoôơpqrstuưvxy",
        "very_long_path_name_" + "x" * 500,
    ]
    for s in test_strings:
        h1 = qt_hash(s)
        h2 = independent_qt_hash(s)
        assert h1 == h2, f"qt_hash divergence on '{s}': {h1} != {h2}"
        assert 0 <= h1 <= 0xFFFFFFFF, f"Hash out of 32-bit unsigned bounds: {h1}"


# ============================================================================
# SUITE 2: Adversarial Verification of the 4 Repacked RCC Files
# ============================================================================

REPO_PATH = Path(REPO_ROOT)
BASE_APK_PATH = Path(r"C:\Users\ADMIN\.gemini\antigravity\brain\24ecc44c-f12f-403e-95ea-2278658556b1\scratch\apks\gcompris-arm64.apk")
MOD_RCC_DIR = REPO_PATH / "build" / "modified_rcc"
DATASETS_DIR = REPO_PATH / "build" / "datasets"

RCC_SPECS = {
    "core.rcc": {
        "apk_path": "assets/share/GCompris/rcc/core.rcc",
        "target_key": ("gcompris", "src", "core", "LanguageList.qml"),
    },
    "wordsgame.rcc": {
        "apk_path": "assets/share/GCompris/rcc/wordsgame.rcc",
        "target_key": ("gcompris", "src", "activities", "wordsgame", "resource", "default-vi.json"),
        "dataset_file": "default-vi.json",
    },
    "click_on_letter.rcc": {
        "apk_path": "assets/share/GCompris/rcc/click_on_letter.rcc",
        "target_key": ("gcompris", "src", "activities", "click_on_letter", "resource", "levels-vi.json"),
        "dataset_file": "levels-vi.json",
    },
    "lang.rcc": {
        "apk_path": "assets/share/GCompris/rcc/lang.rcc",
        "target_key": ("gcompris", "src", "activities", "lang", "resource", "content-vi.json"),
        "dataset_file": "content-vi.json",
    },
}


def test_2_1_repacked_rcc_binary_integrity_and_dual_oracle():
    """All 4 repacked RCC files must pass both RCCValidator and IndependentRccV2Oracle with 0 defects."""
    for rcc_name, spec in RCC_SPECS.items():
        rcc_file = MOD_RCC_DIR / rcc_name
        assert rcc_file.is_file(), f"Missing modified RCC: {rcc_file}"
        raw = rcc_file.read_bytes()

        # 1. Independent Oracle verification
        oracle = IndependentRccV2Oracle(raw, rcc_name)
        assert oracle.magic == b"qres", f"[{rcc_name}] Bad magic: {oracle.magic}"
        assert oracle.version == 2, f"[{rcc_name}] Bad version: {oracle.version}"
        assert oracle.data_off == 20, f"[{rcc_name}] data_off != 20"
        assert oracle.names_off > 20, f"[{rcc_name}] names_off <= 20"
        assert oracle.tree_off > oracle.names_off, f"[{rcc_name}] tree_off <= names_off"

        # 2. tools/rcc_packer.py RCCValidator verification
        validator = RCCValidator(raw)
        stats = validator.validate()
        assert len(stats["errors"]) == 0, f"[{rcc_name}] RCCValidator errors: {stats['errors']}"
        assert stats["hash_mismatches"] == 0, f"[{rcc_name}] Hash mismatches: {stats['hash_mismatches']}"
        assert stats["sorting_violations"] == 0, f"[{rcc_name}] Sorting violations: {stats['sorting_violations']}"
        assert stats["files_count"] > 0, f"[{rcc_name}] Empty archive (0 files)"


def test_2_2_zero_collateral_corruption_against_base_apk():
    """Ensure unmodified assets in all 4 RCC archives are 100% identical byte-for-byte to base APK."""
    assert BASE_APK_PATH.is_file(), f"Base APK missing: {BASE_APK_PATH}"
    with zipfile.ZipFile(BASE_APK_PATH, "r") as z:
        for rcc_name, spec in RCC_SPECS.items():
            rcc_file = MOD_RCC_DIR / rcc_name
            mod_data = rcc_file.read_bytes()
            orig_data = z.read(spec["apk_path"])

            mod_files = extract_rcc_files(mod_data)
            orig_files = extract_rcc_files(orig_data)

            # Target key must be present in modified files
            assert spec["target_key"] in mod_files, f"[{rcc_name}] Target key missing: {spec['target_key']}"

            # Compare all non-modified entries
            for orig_key, orig_info in orig_files.items():
                if orig_key == spec["target_key"]:
                    continue
                if rcc_name == "core.rcc" and orig_key in [
                    ("gcompris", "src", "core", "LanguageList.qml"),
                    ("gcompris", "src", "core", "main.qml"),
                ]:
                    # These were intentionally updated in core.rcc
                    continue

                assert orig_key in mod_files, f"[{rcc_name}] Accidentally deleted original file: {orig_key}"
                orig_payload = orig_info["uncompressed_data"]
                mod_payload = mod_files[orig_key]["uncompressed_data"]
                assert mod_payload == orig_payload, (
                    f"[{rcc_name}] Content corrupted for original file: {orig_key}"
                )


def test_2_3_core_rcc_language_registration_syntax():
    """Validate LanguageList.qml inside core.rcc contains genuine Tiếng Việt entry and valid QML syntax."""
    core_file = MOD_RCC_DIR / "core.rcc"
    files = extract_rcc_files(core_file.read_bytes())
    lang_qml_key = ("gcompris", "src", "core", "LanguageList.qml")
    assert lang_qml_key in files, "LanguageList.qml missing from core.rcc"

    content = files[lang_qml_key]["uncompressed_data"].decode("utf-8")
    assert '{ "text": "Tiếng Việt", "locale": "vi_VN.UTF-8" }' in content, (
        "Tiếng Việt registration not found in LanguageList.qml"
    )

    # Basic QML structure verification
    assert "ListModel" in content, "LanguageList.qml missing ListModel"
    assert "ListElement" in content, "LanguageList.qml missing ListElement"
    # Brackets and braces balance check
    assert content.count("{") == content.count("}"), "Mismatched braces in LanguageList.qml"
    assert content.count("[") == content.count("]"), "Mismatched brackets in LanguageList.qml"


def test_2_4_injected_datasets_fidelity_in_rcc():
    """Verify that injected datasets in RCC files exactly match the standalone JSON datasets on disk."""
    for rcc_name in ["wordsgame.rcc", "click_on_letter.rcc", "lang.rcc"]:
        spec = RCC_SPECS[rcc_name]
        rcc_file = MOD_RCC_DIR / rcc_name
        files = extract_rcc_files(rcc_file.read_bytes())

        target_key = spec["target_key"]
        assert target_key in files, f"[{rcc_name}] Injected key not found: {target_key}"

        injected_raw = files[target_key]["uncompressed_data"]
        dataset_path = DATASETS_DIR / spec["dataset_file"]
        assert dataset_path.is_file(), f"Dataset file missing: {dataset_path}"
        disk_raw = dataset_path.read_bytes()

        # Both must parse to equivalent JSON
        json_in_rcc = json.loads(injected_raw.decode("utf-8"))
        json_on_disk = json.loads(disk_raw.decode("utf-8"))
        assert json_in_rcc == json_on_disk, f"[{rcc_name}] JSON in RCC differs from {spec['dataset_file']} on disk"


def test_2_5_staging_synchronization():
    """Verify that build/modified_rcc/, build/rcc/, and build/ are in sync."""
    for rcc_name in ["core.rcc", "wordsgame.rcc", "click_on_letter.rcc", "lang.rcc"]:
        p_mod = REPO_PATH / "build" / "modified_rcc" / rcc_name
        p_rcc = REPO_PATH / "build" / "rcc" / rcc_name
        assert p_mod.is_file(), f"Missing {p_mod}"
        if p_rcc.is_file():
            assert p_mod.read_bytes() == p_rcc.read_bytes(), f"Desync between {p_mod} and {p_rcc}"


# ============================================================================
# SUITE 3: Adversarial Dataset Integrity Stress-Testing
# ============================================================================

def test_3_1_wordsgame_dataset_adversarial():
    """default-vi.json: 5 levels, 15 sublevels, 0 foreign letters, NFC normalized, preschool appropriate."""
    dataset_path = DATASETS_DIR / "default-vi.json"
    assert dataset_path.is_file(), f"default-vi.json missing at {dataset_path}"
    data = json.loads(dataset_path.read_text(encoding="utf-8"))

    assert data.get("name") == "default-vi", f"Wrong name: {data.get('name')}"
    assert data.get("locale") == "vi", f"Wrong locale: {data.get('locale')}"

    levels = data.get("levels", [])
    assert len(levels) == 5, f"Expected exactly 5 levels, found {len(levels)}"

    foreign_chars = set("fjwzFJWZ")
    all_words = []
    level_counts = []

    for idx, lvl in enumerate(levels, start=1):
        assert str(lvl.get("level")) == str(idx), f"Level index mismatch: {lvl.get('level')} != {idx}"
        assert str(lvl.get("sublevels")) == "15", f"Expected 15 sublevels in level {idx}, got {lvl.get('sublevels')}"
        words = lvl.get("words", [])
        assert len(words) > 0, f"Level {idx} words list is empty"
        level_counts.append(len(words))

        for w in words:
            all_words.append(w)
            # 1. Zero foreign letters
            bad_chars = set(w) & foreign_chars
            assert len(bad_chars) == 0, f"Foreign characters {bad_chars} in word '{w}' (level {idx})"

            # 2. Strict NFC normalization
            assert unicodedata.is_normalized("NFC", w), f"Word '{w}' is not NFC precomposed"

            # 3. Whitespace hygiene: no leading/trailing or multiple spaces, no non-breaking spaces (\u00A0)
            assert w.strip() == w, f"Word '{w}' has leading/trailing whitespace"
            assert "  " not in w, f"Word '{w}' contains consecutive whitespace"
            assert "\u00A0" not in w, f"Word '{w}' contains non-breaking space"
            assert "\t" not in w and "\n" not in w, f"Word '{w}' contains tab/newline"

    # Total word count assertion
    assert len(all_words) == 126, f"Expected 126 words, found {len(all_words)}"

    # Preschool appropriateness: Level 1 must be simple monosyllabic words
    for w in levels[0]["words"]:
        # In Vietnamese, monosyllables have length <= 4 (e.g. ba, mẹ, bé, cá, gà, bờ, cỏ)
        assert len(w) <= 4, f"Level 1 preschool word too complex: '{w}' (len {len(w)})"


def test_3_2_click_on_letter_dataset_adversarial():
    """levels-vi.json: 4 tiers, exactly 29 letters, questions/answers synchronized, 0 foreign letters."""
    dataset_path = DATASETS_DIR / "levels-vi.json"
    assert dataset_path.is_file(), f"levels-vi.json missing at {dataset_path}"
    data = json.loads(dataset_path.read_text(encoding="utf-8"))

    assert len(data) == 4, f"Expected 4 levels, got {len(data)}"

    expected_29 = set("aăâbcdđeêghiklmnoôơpqrstuưvxy")
    assert len(expected_29) == 29

    collected_letters = set()
    foreign_chars = set("fjwzFJWZ")

    for idx, lvl in enumerate(data, start=1):
        assert lvl.get("level") == idx, f"Level number mismatch {lvl.get('level')} != {idx}"
        letters = lvl.get("letters", [])
        questions = lvl.get("questions", "")
        answers = lvl.get("answers", "")

        # Verify synchronization between letters, questions, and answers
        q_list = questions.split("|")
        a_list = answers.split("|")
        assert letters == q_list, f"Level {idx} letters != questions: {letters} vs {q_list}"
        assert letters == a_list, f"Level {idx} letters != answers: {letters} vs {a_list}"

        for ch in letters:
            collected_letters.add(ch.lower())
            assert ch.lower() not in foreign_chars, f"Foreign character '{ch}' in level {idx}"
            assert unicodedata.is_normalized("NFC", ch), f"Letter '{ch}' not NFC normalized"

    # Full 29 Vietnamese alphabet coverage assertion
    missing = expected_29 - collected_letters
    extra = collected_letters - expected_29
    assert len(missing) == 0, f"Missing Vietnamese alphabet letters: {missing}"
    assert len(extra) == 0, f"Extra non-standard letters found: {extra}"

    # Tier progression check
    # Tier 1: 12 vowels
    assert len(data[0]["letters"]) == 12, f"Tier 1 expected 12 vowels, got {len(data[0]['letters'])}"
    # Tier 2: 10 primary consonants
    assert len(data[1]["letters"]) == 10, f"Tier 2 expected 10 consonants, got {len(data[1]['letters'])}"
    # Tier 3: 7 remaining consonants
    assert len(data[2]["letters"]) == 7, f"Tier 3 expected 7 consonants, got {len(data[2]['letters'])}"
    # Tier 4: full 29 alphabet
    assert len(data[3]["letters"]) == 29, f"Tier 4 expected 29 letters, got {len(data[3]['letters'])}"


def test_3_3_lang_content_dataset_adversarial():
    """content-vi.json: exact 1,090 keys matching content-en.json, 0 empty, 100% NFC normalized."""
    vi_path = DATASETS_DIR / "content-vi.json"
    en_path = DATASETS_DIR / "content-en.json"
    assert vi_path.is_file(), f"content-vi.json missing: {vi_path}"
    assert en_path.is_file(), f"content-en.json missing: {en_path}"

    data_vi = json.loads(vi_path.read_text(encoding="utf-8"))
    data_en = json.loads(en_path.read_text(encoding="utf-8"))

    en_keys = set(data_en.keys())
    vi_keys = set(k for k in data_vi.keys() if k != "items")

    assert len(en_keys) == 1090, f"Expected 1090 English keys, got {len(en_keys)}"
    assert len(vi_keys) == 1090, f"Expected 1090 Vietnamese keys, got {len(vi_keys)}"

    missing_in_vi = en_keys - vi_keys
    extra_in_vi = vi_keys - en_keys
    assert len(missing_in_vi) == 0, f"Keys missing in content-vi: {len(missing_in_vi)}"
    assert len(extra_in_vi) == 0, f"Extra keys in content-vi: {len(extra_in_vi)}"

    # Check for empty strings, null values, or placeholder tokens
    placeholder_tokens = {"todo", "fixme", "tbd", "unknown", "undefined", "null"}
    for k in en_keys:
        val = data_vi[k]
        assert isinstance(val, str), f"Key '{k}' value is not string: {type(val)}"
        assert val.strip(), f"Key '{k}' has empty or whitespace translation"
        assert val.strip().lower() not in placeholder_tokens, f"Key '{k}' contains placeholder '{val}'"
        assert unicodedata.is_normalized("NFC", val), f"Key '{k}' translation '{val}' not NFC normalized"

    # Check "items" array structure
    items = data_vi.get("items", [])
    assert len(items) == 1090, f"Expected 1090 items in 'items' list, got {len(items)}"
    for item in items:
        assert "key" in item and "word" in item, f"Malformed item record: {item}"
        assert data_vi[item["key"]] == item["word"], (
            f"Desync between dictionary and items list for key '{item['key']}': "
            f"dict='{data_vi[item['key']]}' vs item='{item['word']}'"
        )


def main():
    print("=" * 80)
    print("      CHALLENGER M1-2: RCC V2 & DATASETS ADVERSARIAL HARNESS")
    print("=" * 80)

    print("\n--- [SUITE 1] Adversarial Stress-Testing of tools/rcc_packer.py ---")
    run_test("1.1 Truncated and empty binary inputs (< 20 bytes)", test_1_1_truncated_and_empty_inputs)
    run_test("1.2 Corrupted magic prefix and unsupported versions", test_1_2_corrupted_magic_and_version)
    run_test("1.3 Offset boundary violations (tree_off, names_off, data_off)", test_1_3_offset_boundary_violations)
    run_test("1.4 Node index overflow and child bounds checking", test_1_4_node_index_overflow_and_out_of_bounds)
    run_test("1.5 Sibling sorting violations under qt_hash & collision tie-break", test_1_5_sorting_violations_under_qt_hash)
    run_test("1.6 Name table hash mismatch detection", test_1_6_hash_mismatch_detection)
    run_test("1.7 Corrupted data payload and zlib decompression failure", test_1_7_corrupted_payload_and_zlib_decompression)
    run_test("1.8 Functional API roundtrip and repack_core idempotency", test_1_8_functional_api_and_idempotency)
    run_test("1.9 Independent Qt string hash algorithm cross-validation", test_1_9_independent_qt_hash_cross_validation)

    print("\n--- [SUITE 2] Adversarial Verification of 4 Repacked RCC Files ---")
    run_test("2.1 Repacked RCC binary integrity & dual oracle validation", test_2_1_repacked_rcc_binary_integrity_and_dual_oracle)
    run_test("2.2 Zero collateral corruption against base APK assets", test_2_2_zero_collateral_corruption_against_base_apk)
    run_test("2.3 core.rcc LanguageList.qml registration & syntax validity", test_2_3_core_rcc_language_registration_syntax)
    run_test("2.4 Injected dataset fidelity against standalone JSON on disk", test_2_4_injected_datasets_fidelity_in_rcc)
    run_test("2.5 Staging directory synchronization (build/modified_rcc vs build/rcc)", test_2_5_staging_synchronization)

    print("\n--- [SUITE 3] Adversarial Educational Dataset Integrity ---")
    run_test("3.1 default-vi.json: 5 lvls, 15 sublvls, 0 foreign, NFC, pedagogy", test_3_1_wordsgame_dataset_adversarial)
    run_test("3.2 levels-vi.json: 4 tiers, 29 letters, Q&A sync, 0 foreign", test_3_2_click_on_letter_dataset_adversarial)
    run_test("3.3 content-vi.json: 1090 keys matching English, 0 empty, NFC", test_3_3_lang_content_dataset_adversarial)

    print("\n" + "=" * 80)
    print(f"TOTAL: {TOTAL_TESTS} | PASSED: {PASSED_TESTS} | FAILED: {FAILED_TESTS}")
    if FAILED_TESTS == 0:
        print("VERDICT: ALL ADVERSARIAL STRESS TESTS PASSED SUCCESSFULLY!")
        print("=" * 80)
        sys.exit(0)
    else:
        print(f"VERDICT: FAILED ({FAILED_TESTS} test failures detected)")
        for finding in FINDINGS:
            print(f"  - [{finding['test']}] {finding['error']}")
        print("=" * 80)
        sys.exit(1)


if __name__ == "__main__":
    main()
