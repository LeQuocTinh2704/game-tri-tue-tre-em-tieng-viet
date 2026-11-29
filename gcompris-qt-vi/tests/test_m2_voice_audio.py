#!/usr/bin/env python3
"""
tests/test_m2_voice_audio.py
Verification suite for Milestone M2: Southern Vietnamese Voice Audio Package.
Covers Feature F4 (Voice Audio Prompts) and Feature F5 (Offline RCC Archive Mounting).
"""

import os
import sys
from pathlib import Path

import mutagen.oggvorbis

# Ensure tests/binary_parsers.py is importable
REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from tests.binary_parsers import RccV2Parser, OggVorbisParser, qt_hash


def test_t1_f4_hoaimy_voice_files_generated():
    """Verify all 271 .ogg voice files generated in build/audio/vi."""
    audio_dir = REPO_ROOT / "build/audio/vi"
    assert audio_dir.exists(), f"Audio directory does not exist: {audio_dir}"
    ogg_files = list(audio_dir.glob("**/*.ogg"))
    print(f"[TEST] Found {len(ogg_files)} .ogg voice files in {audio_dir}")
    assert len(ogg_files) == 271, f"Expected 271 voice prompts, got {len(ogg_files)}"


def test_t1_f4_audio_format_and_properties():
    """Verify all generated files are valid 44.1kHz Mono Ogg Vorbis with proper duration and headers."""
    audio_dir = REPO_ROOT / "build/audio/vi"
    ogg_files = list(audio_dir.glob("**/*.ogg"))
    assert len(ogg_files) == 271, f"Expected 271 files, got {len(ogg_files)}"

    for f in ogg_files:
        size = f.stat().st_size
        assert size >= 1024, f"{f.name} too small: {size} bytes"

        # Check raw bytes
        with open(f, "rb") as fp:
            data = fp.read()
        assert data.startswith(b"OggS"), f"{f.name} missing OggS container magic"

        # Mutagen verification
        audio = mutagen.oggvorbis.OggVorbis(str(f))
        assert audio.info.sample_rate == 44100, f"{f.name}: sample rate {audio.info.sample_rate} != 44100"
        assert audio.info.channels == 1, f"{f.name}: channels {audio.info.channels} != 1"
        assert 0.1 <= audio.info.length <= 15.0, f"{f.name}: abnormal duration {audio.info.length:.2f}s"

        # Independent OggVorbisParser verification
        parser = OggVorbisParser(data)
        assert parser.sample_rate == 44100, f"{f.name}: binary parser sample rate mismatch"
        assert parser.channels == 1, f"{f.name}: binary parser channels mismatch"
        assert parser.total_samples > 0, f"{f.name}: zero PCM samples"

    print("[TEST] All 271 .ogg files passed mutagen and bitstream assertions.")


def test_t1_f4_core_voice_categories_covered():
    """Verify all required categories and file manifests are complete."""
    audio_dir = REPO_ROOT / "build/audio/vi"
    alphabet_dir = audio_dir / "alphabet"
    colors_dir = audio_dir / "colors"
    misc_dir = audio_dir / "misc"
    words_dir = audio_dir / "words"
    intro_dir = audio_dir / "intro"

    assert alphabet_dir.exists() and len(list(alphabet_dir.glob("*.ogg"))) == 54, "Alphabet category mismatch (54 files expected)"
    assert colors_dir.exists() and len(list(colors_dir.glob("*.ogg"))) == 11, "Colors category mismatch (11 files expected)"
    assert misc_dir.exists() and len(list(misc_dir.glob("*.ogg"))) == 12, "Misc category mismatch (12 files expected)"
    assert words_dir.exists() and len(list(words_dir.glob("*.ogg"))) == 134, "Words category mismatch (134 files expected)"
    assert intro_dir.exists() and len(list(intro_dir.glob("*.ogg"))) == 60, "Intro category mismatch (60 files expected)"

    # Verify key specific prompts
    assert (alphabet_dir / "U0061.ogg").exists(), "Letter 'a' (U0061.ogg) missing"
    assert (alphabet_dir / "U0078.ogg").exists(), "Letter 'x' (U0078.ogg) missing"
    assert (alphabet_dir / "U007A.ogg").exists(), "Letter 'z' (U007A.ogg) missing"
    assert (alphabet_dir / "U0111.ogg").exists(), "Letter 'đ' (U0111.ogg) missing"
    assert (alphabet_dir / "U0030.ogg").exists(), "Digit '0' (U0030.ogg) missing"
    assert (alphabet_dir / "10.ogg").exists(), "Number '10' (10.ogg) missing"
    assert (alphabet_dir / "20.ogg").exists(), "Number '20' (20.ogg) missing"
    assert (colors_dir / "yellow.ogg").exists(), "Color 'yellow.ogg' missing"
    assert (colors_dir / "blue.ogg").exists(), "Color 'blue.ogg' missing"
    assert (misc_dir / "welcome.ogg").exists(), "Prompt 'welcome.ogg' missing"
    assert (misc_dir / "try_again.ogg").exists(), "Prompt 'try_again.ogg' missing"
    assert (words_dir / "circle.ogg").exists(), "Shape 'circle.ogg' missing"
    assert (words_dir / "cat.ogg").exists(), "Word 'cat.ogg' missing"
    assert (intro_dir / "reversecount.ogg").exists(), "Intro 'reversecount.ogg' missing"
    print("[TEST] All 5 categories (alphabet: 54, colors: 11, misc: 12, words: 134, intro: 60 = 271) verified complete.")


def test_t1_f5_voices_vi_rcc_archive():
    """Verify voices-vi.rcc binary structure, version 2, virtual prefix, and uncompressed payloads."""
    rcc_path = REPO_ROOT / "assets/share/GCompris/rcc/voices-vi.rcc"
    assert rcc_path.exists(), f"RCC archive missing at {rcc_path}"
    assert rcc_path.stat().st_size > 1_000_000, f"RCC archive suspiciously small: {rcc_path.stat().st_size} bytes"

    with open(rcc_path, "rb") as f:
        data = f.read()

    # Verify header
    assert data[:4] == b"qres", "Invalid magic, expected b'qres'"
    rcc = RccV2Parser(data)
    assert rcc.version == 2, f"Expected RCC version 2, got {rcc.version}"
    ok, msg = rcc.validate_offsets()
    assert ok, f"Offset validation failed: {msg}"

    # Verify all virtual paths
    assert len(rcc.entries) == 271, f"Expected 271 virtual paths in RCC, got {len(rcc.entries)}"
    assert len(data) >= 2_000_000, f"Expected voices-vi.rcc >= 2,000,000 bytes, got {len(data)}"
    prefix = "gcompris/data/voices-ogg/vi/"

    for path, payload in rcc.entries.items():
        assert path.startswith(prefix), f"Virtual path '{path}' does not start with '{prefix}'"
        # Zero-latency mobile playback requirement: flags must be 0x0000 (uncompressed raw Vorbis)
        assert rcc.is_compressed_map[path] is False, f"File '{path}' must be uncompressed (flags=0x0000)"
        assert payload.startswith(b"OggS"), f"Payload for '{path}' is not valid Ogg container"

    print(f"[TEST] voices-vi.rcc verified: {len(rcc.entries)} entries under '{prefix}', 100% uncompressed raw payloads.")


def test_t1_f5_main_qml_offline_voice_registration():
    """Verify main.qml offline voice registration hook and embedded 271 .ogg voices in core.rcc."""
    main_qml_path = REPO_ROOT / "build/rcc_unpacked/core/gcompris/src/core/main.qml"
    assert main_qml_path.exists(), f"main.qml not found at {main_qml_path}"

    with open(main_qml_path, "r", encoding="utf-8") as f:
        content = f.read()

    assert "DownloadManager.registerResource" in content, "main.qml does not invoke DownloadManager.registerResource"
    assert "voices-vi.rcc" in content, "main.qml does not reference voices-vi.rcc"
    assert "isBuiltInVi" in content, "main.qml missing isBuiltInVi offline guard"
    assert 'ApplicationInfo.getFilePath("voices-vi.rcc")' in content or "voices-vi.rcc" in content

    # Verify compiled core.rcc in both build/modified_rcc/ and assets/share/GCompris/rcc/
    for core_rcc_path in [
        REPO_ROOT / "build/modified_rcc/core.rcc",
        REPO_ROOT / "assets/share/GCompris/rcc/core.rcc",
    ]:
        assert core_rcc_path.exists(), f"Compiled core.rcc missing at {core_rcc_path}"
        with open(core_rcc_path, "rb") as f:
            core_rcc = RccV2Parser(f.read())
        rcc_qml = core_rcc.read_text("gcompris/src/core/main.qml")
        assert "DownloadManager.registerResource" in rcc_qml, f"Missing registerResource in {core_rcc_path}"
        assert "voices-vi.rcc" in rcc_qml, f"Missing voices-vi.rcc in {core_rcc_path}"
        assert "isBuiltInVi" in rcc_qml, f"Missing isBuiltInVi in {core_rcc_path}"
        embedded_oggs = core_rcc.list_paths("gcompris/data/voices-ogg/vi/")
        assert len(embedded_oggs) == 271, f"Expected 271 embedded .ogg files in {core_rcc_path}, got {len(embedded_oggs)}"

    print("[TEST] main.qml + 271 embedded .ogg voices verified in filesystem, build/modified_rcc/core.rcc, and assets/share/GCompris/rcc/core.rcc.")


def main():
    print("=" * 70)
    print("Running Milestone M2 Verification Suite")
    print("=" * 70)

    test_t1_f4_hoaimy_voice_files_generated()
    test_t1_f4_audio_format_and_properties()
    test_t1_f4_core_voice_categories_covered()
    test_t1_f5_voices_vi_rcc_archive()
    test_t1_f5_main_qml_offline_voice_registration()

    print("=" * 70)
    print("ALL MILESTONE M2 TESTS PASSED PERFECTLY!")
    print("=" * 70)


if __name__ == "__main__":
    main()
