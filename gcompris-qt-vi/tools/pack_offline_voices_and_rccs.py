#!/usr/bin/env python3
"""
tools/pack_offline_voices_and_rccs.py
Rebuilds all modified GCompris Qt 6 RCC Version 2 archives with 100% offline Vietnamese voice mounting:
  1. assets/share/GCompris/rcc/voices-vi.rcc
     - All .ogg files from build/audio/vi/** under virtual prefix gcompris/data/voices-ogg/vi/ (flags=0x0000 uncompressed)
  2. assets/data3/voices-ogg/Contents + assets/data3/voices-ogg/voices-vi.rcc
     - Native DownloadManager::initializeAssets() format so getVoicesResourceForLocale("vi") and haveLocalResource(...) return TRUE natively in C++!
  3. build/modified_rcc/core.rcc
     - Patched LanguageList.qml + patched main.qml + ALL .ogg files from build/audio/vi/** directly inside core.rcc
       so ActivityInfoTree::registerResources() mounts :/gcompris/data/voices-ogg/vi/** at C++ startup BEFORE main.qml even loads!
  4. build/modified_rcc/menu.rcc
     - Patched ConfigurationItem.qml hiding broken CDN update button for "vi" while keeping "Giọng đọc bản địa" checked.
  5. build/modified_rcc/click_on_letter.rcc
     - Patched click_on_letter.js + levels-vi.json.
"""

import hashlib
import os
import shutil
import sys
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from tools.rcc_packer import RCCBuilder, RCCValidator, build_rcc, extract_rcc_files, inject_file_into_rcc, repack_core_with_vietnamese
from tests.binary_parsers import OggVorbisParser, RccV2Parser

BASE_APK = Path(r"C:\Users\ADMIN\.gemini\antigravity\brain\24ecc44c-f12f-403e-95ea-2278658556b1\scratch\apks\gcompris-arm64.apk")
AUDIO_VI_DIR = REPO_ROOT / "build/audio/vi"
MOD_RCC_DIR = REPO_ROOT / "build/modified_rcc"


def build_voices_vi_rcc() -> Path:
    builder = RCCBuilder()
    count = 0
    for root, _, fnames in sorted(os.walk(AUDIO_VI_DIR)):
        for fn in sorted(fnames):
            if not fn.endswith(".ogg"):
                continue
            fpath = Path(root) / fn
            data = fpath.read_bytes()
            # Validate every Ogg Vorbis header
            ogg = OggVorbisParser(data)
            if ogg.sample_rate != 44100 or ogg.channels != 1:
                raise ValueError(f"Invalid Ogg Vorbis format in {fpath}: sr={ogg.sample_rate}, ch={ogg.channels}")
            rel = fpath.relative_to(AUDIO_VI_DIR).as_posix()
            vpath = f"gcompris/data/voices-ogg/vi/{rel}"
            builder.add_file(vpath, data, compress=False)
            count += 1

    rcc_bytes = builder.build()
    RCCValidator(rcc_bytes).validate()
    parser = RccV2Parser(rcc_bytes)
    ok, msg = parser.validate_offsets()
    if not ok:
        raise ValueError(f"voices-vi.rcc offset validation failed: {msg}")

    out_rcc = REPO_ROOT / "assets/share/GCompris/rcc/voices-vi.rcc"
    out_rcc.parent.mkdir(parents=True, exist_ok=True)
    out_rcc.write_bytes(rcc_bytes)

    # Also create native DownloadManager data3/voices-ogg/Contents + voices-vi.rcc
    data3_dir = REPO_ROOT / "assets/data3/voices-ogg"
    data3_dir.mkdir(parents=True, exist_ok=True)
    data3_rcc = data3_dir / "voices-vi.rcc"
    shutil.copyfile(out_rcc, data3_rcc)
    md5_hex = hashlib.md5(rcc_bytes).hexdigest()
    contents_txt = f"{md5_hex}  voices-vi.rcc\n"
    (data3_dir / "Contents").write_text(contents_txt, encoding="utf-8", newline="\n")

    print(f"[VOICES] Built voices-vi.rcc with {count} uncompressed Ogg Vorbis files ({len(rcc_bytes):,} bytes, MD5={md5_hex})")
    return out_rcc


def build_core_rcc_with_embedded_voices() -> Path:
    with zipfile.ZipFile(BASE_APK, "r") as zf:
        orig_core = zf.read("assets/share/GCompris/rcc/core.rcc")

    # 1. Patch LanguageList.qml
    core_bytes = repack_core_with_vietnamese(orig_core)

    # 2. Extract into dictionary so we can inject patched main.qml + all build/audio/vi/** in a single pass
    files_dict = extract_rcc_files(core_bytes)

    # Replace main.qml from build/rcc_unpacked/core/gcompris/src/core/main.qml
    main_qml_bytes = (REPO_ROOT / "build/rcc_unpacked/core/gcompris/src/core/main.qml").read_bytes()
    import struct, zlib
    comp_main = zlib.compress(main_qml_bytes, level=9)
    files_dict[("gcompris", "src", "core", "main.qml")] = {
        "flags": 0x0001,
        "country": 0,
        "lang": 1,
        "ts": 0,
        "raw_payload": struct.pack(">I", len(main_qml_bytes)) + comp_main,
        "uncompressed_data": main_qml_bytes,
    }

    # Inject all build/audio/vi/** uncompressed (flags=0x0000) under gcompris/data/voices-ogg/vi/...
    audio_count = 0
    for root, _, fnames in sorted(os.walk(AUDIO_VI_DIR)):
        for fn in sorted(fnames):
            if not fn.endswith(".ogg"):
                continue
            fpath = Path(root) / fn
            raw_ogg = fpath.read_bytes()
            rel_parts = tuple(fpath.relative_to(AUDIO_VI_DIR).parts)
            v_tuple = ("gcompris", "data", "voices-ogg", "vi") + rel_parts
            files_dict[v_tuple] = {
                "flags": 0x0000,
                "country": 0,
                "lang": 1,
                "ts": 0,
                "raw_payload": raw_ogg,
                "uncompressed_data": raw_ogg,
            }
            audio_count += 1

    new_core = build_rcc(files_dict)
    RCCValidator(new_core).validate()
    parser = RccV2Parser(new_core)
    ok, msg = parser.validate_offsets()
    if not ok:
        raise ValueError(f"core.rcc offset validation failed: {msg}")

    MOD_RCC_DIR.mkdir(parents=True, exist_ok=True)
    out_core = MOD_RCC_DIR / "core.rcc"
    out_core.write_bytes(new_core)
    print(f"[CORE] Built core.rcc with LanguageList.qml + main.qml + {audio_count} embedded .ogg voices ({len(new_core):,} bytes)")
    return out_core


def build_menu_rcc() -> Path:
    with zipfile.ZipFile(BASE_APK, "r") as zf:
        orig_menu = zf.read("assets/share/GCompris/rcc/menu.rcc")

    cfg_qml = (REPO_ROOT / "build/rcc_unpacked/menu/gcompris/src/activities/menu/ConfigurationItem.qml").read_bytes()
    new_menu = inject_file_into_rcc(orig_menu, "gcompris/src/activities/menu/ConfigurationItem.qml", cfg_qml, compress=True)
    RCCValidator(new_menu).validate()
    out_menu = MOD_RCC_DIR / "menu.rcc"
    out_menu.write_bytes(new_menu)
    print(f"[MENU] Built menu.rcc with patched ConfigurationItem.qml ({len(new_menu):,} bytes)")
    return out_menu


def update_click_on_letter_rcc() -> Path:
    # Start from existing build/modified_rcc/click_on_letter.rcc (which already has levels-vi.json)
    col_rcc_path = MOD_RCC_DIR / "click_on_letter.rcc"
    orig_col = col_rcc_path.read_bytes()
    col_js = (REPO_ROOT / "build/rcc_unpacked/click_on_letter/gcompris/src/activities/click_on_letter/click_on_letter.js").read_bytes()
    new_col = inject_file_into_rcc(orig_col, "gcompris/src/activities/click_on_letter/click_on_letter.js", col_js, compress=True)
    RCCValidator(new_col).validate()
    col_rcc_path.write_bytes(new_col)
    print(f"[CLICK_ON_LETTER] Updated click_on_letter.rcc with patched click_on_letter.js ({len(new_col):,} bytes)")
    return col_rcc_path


def main():
    build_voices_vi_rcc()
    build_core_rcc_with_embedded_voices()
    build_menu_rcc()
    update_click_on_letter_rcc()
    print("[ALL RCCS READY]")


if __name__ == "__main__":
    main()
