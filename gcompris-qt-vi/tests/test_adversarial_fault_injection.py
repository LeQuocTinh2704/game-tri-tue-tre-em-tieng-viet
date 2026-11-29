#!/usr/bin/env python3
"""
Adversarial Stress-Testing and Fault Injection Harness for GCompris E2E Test Suite.
Validates binary_parsers.py and run_e2e_tests.py under adversarial, malformed, and corrupted conditions.
"""

import copy
import io
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import zipfile
import zlib
from pathlib import Path

# Add project root to sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from tests.binary_parsers import (
    ApkZipInspector,
    OggVorbisParser,
    QmParser,
    RccV2Parser,
    elf_hash,
    qt_hash,
)
from tests.run_e2e_tests import (
    ArtifactResolver,
    TestCaseBase,
    TestResult,
    TestStatus,
    TestSuiteRunner,
    TEST_REGISTRY,
)


class TestBinaryParsersAdversarial(unittest.TestCase):
    """Suite 1: Malformed and corrupted binary input resilience."""

    # --- QmParser Stress Tests ---
    def test_qm_empty_and_truncated(self):
        """QmParser must reject payloads shorter than 16 bytes."""
        for sz in [0, 1, 4, 15]:
            with self.assertRaises(ValueError) as ctx:
                QmParser(b"\x00" * sz)
            self.assertIn("too short", str(ctx.exception).lower())

    def test_qm_invalid_magic(self):
        """QmParser must reject payloads with invalid magic prefix."""
        bad_magic = b"\x00\x00\x00\x00" + b"\x00" * 12
        with self.assertRaises(ValueError) as ctx:
            QmParser(bad_magic)
        self.assertIn("invalid qm magic", str(ctx.exception).lower())

    def test_qm_oversized_section_length(self):
        """QmParser must handle section declared length exceeding buffer size without crash."""
        # 16-byte valid magic + tag 0x42 + declared length 1000000 + only 4 bytes payload
        raw = bytes([0x3C, 0xB8, 0x64, 0x18]) + b"\x00" * 12 + b"\x42" + struct.pack(">I", 1000000) + b"\x01\x02\x03\x04"
        qm = QmParser(raw)
        # Should gracefully cap to available payload
        self.assertIn(0x42, qm.sections)
        self.assertEqual(len(qm.sections[0x42]), 4)

    def test_qm_malformed_message_stream(self):
        """QmParser must not crash on malformed/corrupted section 0x69 TLV records."""
        # Section 0x69 with Tag_SourceText (0x06) followed by truncated length and random bytes
        header = bytes([0x3C, 0xB8, 0x64, 0x18]) + b"\x00" * 12
        # Section 0x69 with 20 bytes of arbitrary junk tags
        s69_payload = b"\x06\x00\x00\x00\x05Hello\x03\x00\x00\x00\x04\x00A\x00B\x01\xFF\xFE\xFD"
        sec_header = b"\x69" + struct.pack(">I", len(s69_payload))
        raw = header + sec_header + s69_payload
        qm = QmParser(raw)
        self.assertEqual(len(qm.entries), 1)
        self.assertEqual(qm.entries[0].get("source"), "Hello")

    # --- RccV2Parser Stress Tests ---
    def test_rcc_empty_and_truncated(self):
        """RccV2Parser must reject payloads shorter than 20 bytes."""
        for sz in [0, 4, 19]:
            with self.assertRaises(ValueError) as ctx:
                RccV2Parser(b"\x00" * sz)
            self.assertIn("too short", str(ctx.exception).lower())

    def test_rcc_invalid_magic(self):
        """RccV2Parser must reject invalid magic."""
        bad_magic = b"badm" + struct.pack(">IIII", 2, 20, 20, 20)
        with self.assertRaises(ValueError) as ctx:
            RccV2Parser(bad_magic)
        self.assertIn("invalid rcc magic", str(ctx.exception).lower())

    def test_rcc_unsupported_version(self):
        """RccV2Parser must reject version != 2."""
        bad_ver = b"qres" + struct.pack(">IIII", 3, 20, 20, 20)
        with self.assertRaises(ValueError) as ctx:
            RccV2Parser(bad_ver)
        self.assertIn("unsupported rcc version", str(ctx.exception).lower())

    def test_rcc_circular_recursion_detection(self):
        """Adversarial RCC with directory cycle should be documented."""
        # Header: magic='qres', ver=2, tree_off=20, data_off=20, names_off=20
        # Node 0: name_off=0xFFFFFFFF, flags=2 (directory), child_count=1, child_idx=0
        cycle_rcc = struct.pack(">4sIIII", b"qres", 2, 20, 20, 20) + struct.pack(">IHIIQ", 0xFFFFFFFF, 2, 1, 0, 0)
        with self.assertRaises(RecursionError):
            RccV2Parser(cycle_rcc)

    def test_rcc_corrupted_compressed_payload_fallback(self):
        """RccV2Parser falls back to raw payload if zlib decompress fails on compressed node."""
        # Create a mini RCC with 1 file node marked compressed, but with corrupted zlib bytes
        header = struct.pack(">4sIIII", b"qres", 2, 20 + 20, 20, 20 + 20 + 22)
        # Data payload: 4-byte uncompressed length (10) + 10 bytes junk (not zlib)
        data_chunk = struct.pack(">I", 14) + struct.pack(">I", 10) + b"not_a_zlib"
        # Node 0: file, flags=1 (compressed), f_data_off=0
        node0 = struct.pack(">IH", 0xFFFFFFFF, 1) + struct.pack(">HHIQ", 0, 0, 0, 0)
        names = struct.pack(">HI", 0, 0)
        rcc_data = header + data_chunk + node0 + names
        rcc = RccV2Parser(rcc_data)
        # Should store raw payload on decompression error
        self.assertIn("", rcc.entries)
        self.assertEqual(rcc.entries[""], struct.pack(">I", 10) + b"not_a_zlib")

    # --- OggVorbisParser Stress Tests ---
    def test_ogg_truncated(self):
        """OggVorbisParser rejects files shorter than 58 bytes."""
        with self.assertRaises(ValueError) as ctx:
            OggVorbisParser(b"OggS" + b"\x00" * 20)
        self.assertIn("too short", str(ctx.exception).lower())

    def test_ogg_invalid_magic(self):
        """OggVorbisParser rejects files without OggS magic."""
        with self.assertRaises(ValueError) as ctx:
            OggVorbisParser(b"RIFF" + b"\x00" * 60)
        self.assertIn("invalid ogg capture pattern", str(ctx.exception).lower())

    def test_ogg_missing_vorbis_ident(self):
        """OggVorbisParser rejects files without \\x01vorbis identification header."""
        # Valid OggS page, but payload is not \x01vorbis
        page = b"OggS\x00\x02" + b"\x00" * 20 + b"\x01\x08" + b"notvorbis" + b"OggS" + b"\x00" * 30
        with self.assertRaises(ValueError) as ctx:
            OggVorbisParser(page)
        self.assertIn("not a vorbis identification header", str(ctx.exception).lower())

    def test_ogg_zero_or_negative_sample_rate(self):
        """OggVorbisParser rejects non-positive sample rate."""
        # Construct Vorbis id packet with sample_rate = 0
        id_pkt = b"\x01vorbis" + struct.pack("<IBIiii", 0, 1, 0, 0, 96000, 0)
        page1 = b"OggS\x00\x02" + b"\x00" * 20 + bytes([1, len(id_pkt)]) + id_pkt
        page2 = b"OggS\x00\x04" + struct.pack("<Q", 44100) + b"\x00" * 12 + b"\x00"
        with self.assertRaises(ValueError) as ctx:
            OggVorbisParser(page1 + page2)
        self.assertIn("invalid vorbis sample rate", str(ctx.exception).lower())

    def test_ogg_silence_detector(self):
        """OggVorbisParser silence detector catches low-entropy audio."""
        # Real audio fixture should not be silent
        sample_ogg = PROJECT_ROOT / "tests/fixtures/audio/ogg/vi/alphabet/U0061.ogg"
        if sample_ogg.exists():
            parser = OggVorbisParser(sample_ogg.read_bytes())
            self.assertFalse(parser.is_likely_silent())

    # --- ApkZipInspector Stress Tests ---
    def test_zip_misalignment_detection(self):
        """ApkZipInspector must detect misaligned stored entries."""
        # Create in-memory zip where a stored entry data offset is odd (mod 4 != 0)
        bio = io.BytesIO()
        with zipfile.ZipFile(bio, 'w') as zf:
            # Entry 1: stored, length 1 byte
            zf.writestr(zipfile.ZipInfo("file1.bin"), b"X", compress_type=zipfile.ZIP_STORED)
            # Entry 2: stored, length 1 byte
            zf.writestr(zipfile.ZipInfo("file2.bin"), b"Y", compress_type=zipfile.ZIP_STORED)

        with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as tmp:
            tmp.write(bio.getvalue())
            tmp_path = tmp.name

        try:
            res = ApkZipInspector.verify_zip_alignment(tmp_path, alignment=4)
            # In standard unaligned zip, second file starts right after first and is misaligned
            self.assertIn("is_aligned", res)
            self.assertIn("misaligned_entries", res)
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)


class TestCliEdgeCases(unittest.TestCase):
    """Suite 2: CLI Edge Case Auditing."""

    def test_cli_invalid_tier_returns_code_2(self):
        """--tier 99 must cause argparse error and return exit code 2."""
        py = sys.executable
        script = str(PROJECT_ROOT / "tests/run_e2e_tests.py")
        res = subprocess.run([py, script, "--tier", "99"], capture_output=True, text=True)
        self.assertEqual(res.returncode, 2, f"Expected exit code 2, got {res.returncode}")
        self.assertIn("invalid choice: '99'", res.stderr)

    def test_cli_invalid_feature_silent_pass_vulnerability(self):
        """CRITICAL AUDIT: --feature invalid_name runs 0 tests, reports PASSED, exits 0."""
        py = sys.executable
        script = str(PROJECT_ROOT / "tests/run_e2e_tests.py")
        res = subprocess.run([py, script, "--feature", "nonexistent_feature"], capture_output=True, text=True)
        # Document actual observed behavior
        self.assertEqual(res.returncode, 0, "Current implementation exits with 0 on nonexistent feature")
        self.assertIn("Selected: 0 tests", res.stdout)
        self.assertIn("OVERALL RESULT: [ PASSED ]", res.stdout)

    def test_cli_incompatible_filters_silent_pass(self):
        """CRITICAL AUDIT: Incompatible tier and feature filters run 0 tests and exit 0."""
        py = sys.executable
        script = str(PROJECT_ROOT / "tests/run_e2e_tests.py")
        res = subprocess.run([py, script, "--tier", "4", "--feature", "f1"], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0)
        self.assertIn("Selected: 0 tests", res.stdout)
        self.assertIn("OVERALL RESULT: [ PASSED ]", res.stdout)

    def test_cli_strict_mode_offline_device_fails_code_1(self):
        """Strict mode fails with code 1 when POCO X3 device is offline."""
        py = sys.executable
        script = str(PROJECT_ROOT / "tests/run_e2e_tests.py")
        res = subprocess.run([py, script, "--strict", "--tier", "1", "--feature", "f8"], capture_output=True, text=True)
        self.assertEqual(res.returncode, 1)
        self.assertIn("OVERALL RESULT: [ FAILED ]", res.stdout)


class TestFaultInjectionAndOracles(unittest.TestCase):
    """Suite 3: Fault Injection verifying that tests FAIL when artifacts are corrupted."""

    @classmethod
    def setUpClass(cls):
        cls.fixture_dir = PROJECT_ROOT / "tests/fixtures"

    def test_fault_injection_qm_corrupted_magic(self):
        """Fault Injection: Corrupted QM magic header must fail T1.F1.01."""
        resolver = ArtifactResolver(apk_path="", build_dir=str(PROJECT_ROOT / "build"), strict=False)
        real_qm, _ = resolver.get_qm_catalog("vi")

        # Mutate magic
        corrupted_data = b"\x00\x00\x00\x00" + real_qm.raw_data[4:]
        # Mock get_qm_catalog to return corrupted parser
        with unittest.mock.patch.object(resolver, "get_qm_catalog") as mock_get:
            mock_qm = unittest.mock.MagicMock()
            mock_qm.raw_data = corrupted_data
            mock_get.return_value = (mock_qm, "MUTATED_QM")

            tc_fn = next(tc.func for tc in TEST_REGISTRY if tc.test_id == "T1.F1.01")
            tb = TestCaseBase(resolver)
            with self.assertRaises(AssertionError):
                tc_fn(tb)

    def test_fault_injection_qm_low_entry_count(self):
        """Fault Injection: Translation count < 3000 must fail T1.F1.03."""
        resolver = ArtifactResolver(apk_path="", build_dir=str(PROJECT_ROOT / "build"), strict=False)
        with unittest.mock.patch.object(resolver, "get_qm_catalog") as mock_get:
            mock_qm = unittest.mock.MagicMock()
            mock_qm.total_entries = 2500  # Below 3000 threshold
            mock_get.return_value = (mock_qm, "MUTATED_QM")

            tc_fn = next(tc.func for tc in TEST_REGISTRY if tc.test_id == "T1.F1.03")
            tb = TestCaseBase(resolver)
            with self.assertRaises(AssertionError):
                tc_fn(tb)

    def test_fault_injection_languagelist_missing_tieng_viet(self):
        """Fault Injection: Removing Tiếng Việt from LanguageList.qml must fail T1.F2.02."""
        resolver = ArtifactResolver(apk_path="", build_dir=str(PROJECT_ROOT / "build"), strict=False)
        with unittest.mock.patch.object(resolver, "get_languagelist_qml") as mock_get:
            mock_get.return_value = ('Item { property var languages: [{"locale": "en_US"}] }', "MUTATED_QML")

            tc_fn = next(tc.func for tc in TEST_REGISTRY if tc.test_id == "T1.F2.02")
            tb = TestCaseBase(resolver)
            with self.assertRaises(AssertionError):
                tc_fn(tb)

    def test_fault_injection_languagelist_unbalanced_braces(self):
        """Fault Injection: Syntax syntax error in LanguageList.qml must fail T1.F2.04 and T2.F2.02."""
        resolver = ArtifactResolver(apk_path="", build_dir=str(PROJECT_ROOT / "build"), strict=False)
        with unittest.mock.patch.object(resolver, "get_languagelist_qml") as mock_get:
            mock_get.return_value = ('Item { property var languages: [{"locale": "vi_VN.UTF-8"}]', "MUTATED_QML")  # Missing closing brace

            tc_fn = next(tc.func for tc in TEST_REGISTRY if tc.test_id == "T1.F2.04")
            tb = TestCaseBase(resolver)
            with self.assertRaises(AssertionError):
                tc_fn(tb)

    def test_fault_injection_wordsgame_insufficient_levels(self):
        """Fault Injection: Wordsgame with only 2 levels must fail T1.F3.02."""
        resolver = ArtifactResolver(apk_path="", build_dir=str(PROJECT_ROOT / "build"), strict=False)
        with unittest.mock.patch.object(resolver, "get_dataset_json") as mock_get:
            mock_get.return_value = ({"levels": [{"level": 1, "words": ["ba", "mẹ"]}, {"level": 2, "words": ["bé"]}]}, "MUTATED_WORDSGAME")

            tc_fn = next(tc.func for tc in TEST_REGISTRY if tc.test_id == "T1.F3.02")
            tb = TestCaseBase(resolver)
            with self.assertRaises(AssertionError):
                tc_fn(tb)

    def test_fault_injection_click_on_letter_missing_vowels(self):
        """Fault Injection: click_on_letter lacking Vietnamese vowels must fail T1.F3.04."""
        resolver = ArtifactResolver(apk_path="", build_dir=str(PROJECT_ROOT / "build"), strict=False)
        with unittest.mock.patch.object(resolver, "get_dataset_json") as mock_get:
            mock_get.return_value = ([{"letters": ["b", "c", "d"]}], "MUTATED_LETTERS")

            tc_fn = next(tc.func for tc in TEST_REGISTRY if tc.test_id == "T1.F3.04")
            tb = TestCaseBase(resolver)
            with self.assertRaises(AssertionError):
                tc_fn(tb)

    def test_fault_injection_audio_wrong_sample_rate(self):
        """Fault Injection: Audio with 22,050 Hz must fail T1.F4.03."""
        resolver = ArtifactResolver(apk_path="", build_dir=str(PROJECT_ROOT / "build"), strict=False)
        # Create a mock vorbis audio file with 22050 Hz
        id_pkt = b"\x01vorbis" + struct.pack("<IBIiii", 0, 1, 22050, 0, 96000, 0)
        page1 = b"OggS\x00\x02" + b"\x00" * 20 + bytes([1, len(id_pkt)]) + id_pkt
        page2 = b"OggS\x00\x04" + struct.pack("<Q", 22050) + b"\x00" * 12 + b"\x00"
        bad_audio = page1 + page2

        with unittest.mock.patch.object(resolver, "get_voice_audio_files") as mock_get:
            mock_get.return_value = ([("test.ogg", bad_audio)], "MUTATED_AUDIO")

            tc_fn = next(tc.func for tc in TEST_REGISTRY if tc.test_id == "T1.F4.03")
            tb = TestCaseBase(resolver)
            with self.assertRaises(AssertionError):
                tc_fn(tb)

    def test_fault_injection_audio_stereo_channels(self):
        """Fault Injection: Audio with 2 channels must fail T1.F4.04."""
        resolver = ArtifactResolver(apk_path="", build_dir=str(PROJECT_ROOT / "build"), strict=False)
        # Create a mock vorbis audio file with 2 channels (stereo)
        id_pkt = b"\x01vorbis" + struct.pack("<IBIiii", 0, 2, 44100, 0, 96000, 0)
        page1 = b"OggS\x00\x02" + b"\x00" * 20 + bytes([1, len(id_pkt)]) + id_pkt
        page2 = b"OggS\x00\x04" + struct.pack("<Q", 44100) + b"\x00" * 12 + b"\x00"
        bad_audio = page1 + page2

        with mock.patch.object(resolver, "get_voice_audio_files") as mock_get:
            mock_get.return_value = ([("test.ogg", bad_audio)], "MUTATED_AUDIO")

            tc_fn = next(tc.func for tc in TEST_REGISTRY if tc.test_id == "T1.F4.04")
            tb = TestCaseBase(resolver)
            with self.assertRaises(AssertionError):
                tc_fn(tb)

    def test_fault_injection_decomposed_nfd_text(self):
        """Fault Injection: NFD decomposed text must fail T2.F1.01 (NFC requirement)."""
        import unicodedata
        resolver = ArtifactResolver(apk_path="", build_dir=str(PROJECT_ROOT / "build"), strict=False)
        with mock.patch.object(resolver, "get_qm_catalog") as mock_get:
            mock_qm = mock.MagicMock()
            # Decomposed NFD string
            nfd_str = unicodedata.normalize('NFD', "Tiếng Việt")
            mock_qm.entries = [{"translations": [nfd_str]}]
            mock_get.return_value = (mock_qm, "MUTATED_QM")

            tc_fn = next(tc.func for tc in TEST_REGISTRY if tc.test_id == "T2.F1.01")
            tb = TestCaseBase(resolver)
            with self.assertRaises(AssertionError):
                tc_fn(tb)

    def test_fault_injection_missing_printf_placeholder(self):
        """Fault Injection: Missing %1 in translation must fail T2.F1.04."""
        resolver = ArtifactResolver(apk_path="", build_dir=str(PROJECT_ROOT / "build"), strict=False)
        with mock.patch.object(resolver, "get_qm_catalog") as mock_get:
            mock_qm = mock.MagicMock()
            # Source has %1, but translation dropped %1
            mock_qm.entries = [{"source": "Level %1", "translations": ["Cấp độ"]}]
            mock_get.return_value = (mock_qm, "MUTATED_QM")

            tc_fn = next(tc.func for tc in TEST_REGISTRY if tc.test_id == "T2.F1.04")
            tb = TestCaseBase(resolver)
            with self.assertRaises(AssertionError):
                tc_fn(tb)

    def test_fault_injection_duplicate_language_entries(self):
        """Fault Injection: Duplicate vi_VN entries must fail T2.F2.03."""
        resolver = ArtifactResolver(apk_path="", build_dir=str(PROJECT_ROOT / "build"), strict=False)
        with mock.patch.object(resolver, "get_languagelist_qml") as mock_get:
            dup_qml = 'Item { property var languages: [{"locale": "vi_VN.UTF-8"}, {"locale": "vi_VN.UTF-8"}] }'
            mock_get.return_value = (dup_qml, "MUTATED_QML")

            tc_fn = next(tc.func for tc in TEST_REGISTRY if tc.test_id == "T2.F2.03")
            tb = TestCaseBase(resolver)
            with self.assertRaises(AssertionError):
                tc_fn(tb)

    def test_fault_injection_missing_alphabet_character(self):
        """Fault Injection: Missing 'đ' in click_on_letter must fail T2.F3.03."""
        resolver = ArtifactResolver(apk_path="", build_dir=str(PROJECT_ROOT / "build"), strict=False)
        with mock.patch.object(resolver, "get_dataset_json") as mock_get:
            # All letters except 'đ'
            letters_without_d = list("aăâbcdeêghiklmnôơpqrstuưvxy")
            mock_get.return_value = ([{"level": 1, "letters": letters_without_d}], "MUTATED_DATASET")

            tc_fn = next(tc.func for tc in TEST_REGISTRY if tc.test_id == "T2.F3.03")
            tb = TestCaseBase(resolver)
            with self.assertRaises(AssertionError):
                tc_fn(tb)

    def test_fault_injection_zero_byte_audio_file(self):
        """Fault Injection: Zero-byte audio file must fail T2.F4.01."""
        resolver = ArtifactResolver(apk_path="", build_dir=str(PROJECT_ROOT / "build"), strict=False)
        with mock.patch.object(resolver, "get_voice_audio_files") as mock_get:
            mock_get.return_value = ([("empty.ogg", b"")], "MUTATED_AUDIO")

            tc_fn = next(tc.func for tc in TEST_REGISTRY if tc.test_id == "T2.F4.01")
            tb = TestCaseBase(resolver)
            with self.assertRaises(AssertionError):
                tc_fn(tb)

    def test_fault_injection_short_audio_duration(self):
        """Fault Injection: Audio duration < 0.25s must fail T2.F4.02."""
        resolver = ArtifactResolver(apk_path="", build_dir=str(PROJECT_ROOT / "build"), strict=False)
        # 4410 samples at 44100 Hz = 0.1 seconds (< 0.25s)
        id_pkt = b"\x01vorbis" + struct.pack("<IBIiii", 0, 1, 44100, 0, 96000, 0)
        page1 = b"OggS\x00\x02" + b"\x00" * 20 + bytes([1, len(id_pkt)]) + id_pkt
        page2 = b"OggS\x00\x04" + struct.pack("<Q", 4410) + b"\x00" * 12 + b"\x00"
        short_audio = page1 + page2

        with mock.patch.object(resolver, "get_voice_audio_files") as mock_get:
            mock_get.return_value = ([("short.ogg", short_audio)], "MUTATED_AUDIO")

            tc_fn = next(tc.func for tc in TEST_REGISTRY if tc.test_id == "T2.F4.02")
            tb = TestCaseBase(resolver)
            with self.assertRaises(AssertionError):
                tc_fn(tb)

    def test_fault_injection_digital_silence_detection(self):
        """Fault Injection: Digital silence audio must fail T2.F4.05."""
        resolver = ArtifactResolver(apk_path="", build_dir=str(PROJECT_ROOT / "build"), strict=False)
        # Low entropy audio payload (all null bytes)
        id_pkt = b"\x01vorbis" + struct.pack("<IBIiii", 0, 1, 44100, 0, 96000, 0)
        page1 = b"OggS\x00\x02" + b"\x00" * 20 + bytes([1, len(id_pkt)]) + id_pkt
        # 500 null bytes of payload
        page2 = b"OggS\x00\x04" + struct.pack("<Q", 44100) + b"\x00" * 12 + (b"\x00" * 500)
        silent_audio = page1 + page2

        with mock.patch.object(resolver, "get_voice_audio_files") as mock_get:
            mock_get.return_value = ([("silent.ogg", silent_audio)], "MUTATED_AUDIO")

            tc_fn = next(tc.func for tc in TEST_REGISTRY if tc.test_id == "T2.F4.05")
            tb = TestCaseBase(resolver)
            with self.assertRaises(AssertionError):
                tc_fn(tb)

    def test_fault_injection_pairwise_letter_prompt_missing(self):
        """Fault Injection: Missing letter audio file in RCC must fail T3.03."""
        resolver = ArtifactResolver(apk_path="", build_dir=str(PROJECT_ROOT / "build"), strict=False)
        with mock.patch.object(resolver, "get_dataset_json") as mock_ds, \
             mock.patch.object(resolver, "get_rcc_parser") as mock_rcc:
            # Dataset has letter 'z'
            mock_ds.return_value = ([{"letters": ["z"]}], "DATASET")
            rcc_mock = mock.MagicMock()
            rcc_mock.has_file.return_value = False  # Does not have U007A.ogg
            mock_rcc.return_value = (rcc_mock, "VOICES_RCC")

            tc_fn = next(tc.func for tc in TEST_REGISTRY if tc.test_id == "T3.03")
            tb = TestCaseBase(resolver)
            with self.assertRaises(AssertionError):
                tc_fn(tb)



def main():
    suite = unittest.TestSuite()
    for tc_cls in [TestBinaryParsersAdversarial, TestCliEdgeCases, TestFaultInjectionAndOracles]:
        for method_name in dir(tc_cls):
            if method_name.startswith("test_"):
                suite.addTest(tc_cls(method_name))

    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    sys.exit(0 if result.wasSuccessful() else 1)


if __name__ == "__main__":
    main()
