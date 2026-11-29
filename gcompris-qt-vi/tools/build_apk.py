#!/usr/bin/env python3
"""
tools/build_apk.py
Low-memory (< 80 MB RAM) streaming Android APK repackager, 4-byte / 4096-byte page aligner,
and Android v1 + v2 + v3 cryptographic signer for GCompris Vietnamese Localization.

Assembles dist/GCompris-TiengViet-FullVoice.apk from base gcompris-arm64.apk plus:
  - assets/share/GCompris/gcompris_qt_vi.qm
  - assets/share/GCompris/gcompris_qt_vi_VN.qm
  - assets/share/GCompris/rcc/core.rcc
  - assets/share/GCompris/rcc/wordsgame.rcc
  - assets/share/GCompris/rcc/click_on_letter.rcc
  - assets/share/GCompris/rcc/lang.rcc
  - assets/share/GCompris/rcc/voices-vi.rcc
"""

import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Dict

REPO_ROOT = Path(__file__).resolve().parent.parent
SDK_MINI = Path(os.environ.get("ANDROID_SDK_MINI", str(REPO_ROOT / "toolchain")))
BASE_APK = Path(os.environ.get("GCOMPRIS_BASE_APK", str(REPO_ROOT / "base-apk" / "gcompris-arm64.apk")))
JDK_HOME = Path(os.environ.get("JAVA_HOME", str(SDK_MINI / "jdk-17.0.21.0.2+1")))
JAVA_EXE = Path(os.environ.get("JAVA_EXE", str(JDK_HOME / "bin" / "java.exe")))
KEYTOOL_EXE = Path(os.environ.get("KEYTOOL_EXE", str(JDK_HOME / "bin" / "keytool.exe")))
ANDROID_TOOLS = Path(os.environ.get("ANDROID_BUILD_TOOLS", str(SDK_MINI / "android-14")))
ZIPALIGN_EXE = Path(os.environ.get("ZIPALIGN_EXE", str(ANDROID_TOOLS / "zipalign.exe")))
AAPT2_EXE = Path(os.environ.get("AAPT2_EXE", str(ANDROID_TOOLS / "aapt2.exe")))
APKSIGNER_JAR = Path(os.environ.get("APKSIGNER_JAR", str(ANDROID_TOOLS / "lib" / "apksigner.jar")))

KEYSTORE_PATH = Path(os.environ.get("ANDROID_KEYSTORE", str(REPO_ROOT / "dist" / "kids-games-release.keystore")))
KEYSTORE_PASS = os.environ.get("ANDROID_KEYSTORE_PASS", "")
KEY_ALIAS = os.environ.get("ANDROID_KEY_ALIAS", "gcompris_vi")

UNALIGNED_APK = REPO_ROOT / "build/unaligned_gcompris_vi.apk"
ALIGNED_UNSIGNED_APK = REPO_ROOT / "build/aligned_unsigned_gcompris_vi.apk"
FINAL_APK = REPO_ROOT / "dist/GCompris-TiengViet-FullVoice.apk"


def ensure_keystore() -> None:
    if not KEYSTORE_PASS:
        raise RuntimeError("Set ANDROID_KEYSTORE_PASS in the environment before signing.")
    KEYSTORE_PATH.parent.mkdir(parents=True, exist_ok=True)
    if KEYSTORE_PATH.is_file():
        print(f"[KEYSTORE] Using existing keystore: {KEYSTORE_PATH}")
        return

    print(f"[KEYSTORE] Generating 2048-bit RSA keystore (30-year validity) at {KEYSTORE_PATH}...")
    cmd = [
        str(KEYTOOL_EXE),
        "-genkeypair",
        "-v",
        "-keystore", str(KEYSTORE_PATH),
        "-alias", KEY_ALIAS,
        "-keyalg", "RSA",
        "-keysize", "2048",
        "-validity", "10950",
        "-storepass", KEYSTORE_PASS,
        "-keypass", KEYSTORE_PASS,
        "-dname", "CN=GCompris Tieng Viet, OU=Preschool Education, O=GCompris Vietnam, L=Ho Chi Minh, ST=Ho Chi Minh, C=VN",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"keytool failed: {res.stderr or res.stdout}")
    print("[KEYSTORE] Keystore generated successfully.")


def stream_assemble_apk() -> None:
    """Streams entries one-by-one from base APK into UNALIGNED_APK to keep RAM < 80 MB."""
    replacements: Dict[str, Path] = {
        "assets/share/GCompris/gcompris_qt_vi.qm": REPO_ROOT / "build/translations/gcompris_qt_vi.qm",
        "assets/share/GCompris/gcompris_qt_vi_VN.qm": REPO_ROOT / "build/translations/gcompris_qt_vi_VN.qm",
        "assets/share/GCompris/rcc/core.rcc": REPO_ROOT / "build/modified_rcc/core.rcc",
        "assets/share/GCompris/rcc/menu.rcc": REPO_ROOT / "build/modified_rcc/menu.rcc",
        "assets/share/GCompris/rcc/wordsgame.rcc": REPO_ROOT / "build/modified_rcc/wordsgame.rcc",
        "assets/share/GCompris/rcc/click_on_letter.rcc": REPO_ROOT / "build/modified_rcc/click_on_letter.rcc",
        "assets/share/GCompris/rcc/lang.rcc": REPO_ROOT / "build/modified_rcc/lang.rcc",
        "assets/share/GCompris/rcc/voices-vi.rcc": REPO_ROOT / "assets/share/GCompris/rcc/voices-vi.rcc",
        "assets/data3/voices-ogg/Contents": REPO_ROOT / "assets/data3/voices-ogg/Contents",
        "assets/data3/voices-ogg/voices-vi.rcc": REPO_ROOT / "assets/data3/voices-ogg/voices-vi.rcc",
    }

    for vpath, fpath in replacements.items():
        if not fpath.is_file():
            raise FileNotFoundError(f"Missing required build artifact for {vpath}: {fpath}")

    # Also ensure build/rcc/ has copies for staging tests
    staging_rcc_dir = REPO_ROOT / "build/rcc"
    staging_rcc_dir.mkdir(parents=True, exist_ok=True)
    for rcc_name in ["core.rcc", "menu.rcc", "wordsgame.rcc", "click_on_letter.rcc", "lang.rcc"]:
        shutil.copyfile(REPO_ROOT / "build/modified_rcc" / rcc_name, staging_rcc_dir / rcc_name)
    shutil.copyfile(REPO_ROOT / "assets/share/GCompris/rcc/voices-vi.rcc", staging_rcc_dir / "voices-vi.rcc")

    UNALIGNED_APK.parent.mkdir(parents=True, exist_ok=True)
    if UNALIGNED_APK.exists():
        UNALIGNED_APK.unlink()

    written_names = set()
    skipped_sigs = 0

    print(f"[APK] Streaming base APK {BASE_APK} -> {UNALIGNED_APK}...")
    with zipfile.ZipFile(BASE_APK, "r") as zin, zipfile.ZipFile(UNALIGNED_APK, "w") as zout:
        for info in zin.infolist():
            fname = info.filename
            # Strip original META-INF signatures
            if fname.startswith("META-INF/"):
                upper = fname.upper()
                if upper == "META-INF/MANIFEST.MF" or upper.endswith((".SF", ".RSA", ".DSA", ".EC", ".MF")):
                    skipped_sigs += 1
                    continue

            if fname in written_names:
                continue

            out_info = zipfile.ZipInfo(filename=fname, date_time=info.date_time)
            out_info.compress_type = info.compress_type
            out_info.external_attr = info.external_attr
            out_info.create_system = info.create_system

            if fname in replacements:
                payload = replacements[fname].read_bytes()
                zout.writestr(out_info, payload, compress_type=info.compress_type)
                print(f"  [REPLACE] {fname} ({len(payload):,} bytes, compress_type={info.compress_type})")
            else:
                # Stream in 1MB chunks if large, or read single entry (largest .so is ~28MB)
                payload = zin.read(fname)
                zout.writestr(out_info, payload, compress_type=info.compress_type)
                del payload

            written_names.add(fname)

        # Inject brand-new Vietnamese files not present in original APK
        for vpath, fpath in replacements.items():
            if vpath not in written_names:
                new_info = zipfile.ZipInfo(filename=vpath, date_time=(2026, 11, 11, 12, 0, 0))
                # Store voices-vi.rcc uncompressed (ZIP_STORED) for fast Android mmap/asset access,
                # and deflate .qm files just like gcompris_qt_fr.qm in the base APK.
                ctype = zipfile.ZIP_STORED if vpath.endswith("voices-vi.rcc") else zipfile.ZIP_DEFLATED
                new_info.compress_type = ctype
                new_info.external_attr = 0o644 << 16
                payload = fpath.read_bytes()
                zout.writestr(new_info, payload, compress_type=ctype)
                written_names.add(vpath)
                print(f"  [INJECT]  {vpath} ({len(payload):,} bytes, compress_type={ctype})")

    print(f"[APK] Assembled {UNALIGNED_APK} ({UNALIGNED_APK.stat().st_size:,} bytes; stripped {skipped_sigs} old signature files).")


def align_and_sign_apk() -> None:
    FINAL_APK.parent.mkdir(parents=True, exist_ok=True)
    if ALIGNED_UNSIGNED_APK.exists():
        ALIGNED_UNSIGNED_APK.unlink()
    if FINAL_APK.exists():
        FINAL_APK.unlink()
    idsig_path = FINAL_APK.with_name(FINAL_APK.name + ".idsig")
    if idsig_path.exists():
        idsig_path.unlink()

    # 1. 4-byte + 4096-byte page alignment (-p -f 4)
    print("[ALIGN] Running zipalign -p -f 4...")
    align_cmd = [
        str(ZIPALIGN_EXE),
        "-p", "-f", "4",
        str(UNALIGNED_APK),
        str(ALIGNED_UNSIGNED_APK),
    ]
    res = subprocess.run(align_cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"zipalign failed: {res.stderr or res.stdout}")

    # 2. Sign with v1 + v2 + v3 schemes via apksigner.jar (capped heap -Xmx48m + SerialGC for <150MB RSS)
    print("[SIGN] Signing APK with v1 + v2 + v3 schemes...")
    sign_cmd = [
        str(JAVA_EXE),
        "-Xmx48m",
        "-XX:+UseSerialGC",
        "-jar", str(APKSIGNER_JAR),
        "sign",
        "--ks", str(KEYSTORE_PATH),
        "--ks-key-alias", KEY_ALIAS,
        "--ks-pass", f"pass:{KEYSTORE_PASS}",
        "--key-pass", f"pass:{KEYSTORE_PASS}",
        "--min-sdk-version", "21",
        "--v1-signing-enabled", "true",
        "--v2-signing-enabled", "true",
        "--v3-signing-enabled", "true",
        "--out", str(FINAL_APK),
        str(ALIGNED_UNSIGNED_APK),
    ]
    res = subprocess.run(sign_cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"apksigner sign failed: {res.stderr or res.stdout}")

    if idsig_path.exists():
        idsig_path.unlink()

    # Remove intermediate unsigned files to save disk space
    if UNALIGNED_APK.exists():
        UNALIGNED_APK.unlink()
    if ALIGNED_UNSIGNED_APK.exists():
        ALIGNED_UNSIGNED_APK.unlink()

    # 3. Verify zipalign -c 4 AFTER signing
    print("[VERIFY] Verifying 4-byte zipalign on signed APK...")
    chk_align = subprocess.run([str(ZIPALIGN_EXE), "-c", "4", str(FINAL_APK)], capture_output=True, text=True)
    if chk_align.returncode != 0:
        raise RuntimeError(f"Post-sign zipalign -c 4 failed: {chk_align.stderr or chk_align.stdout}")
    print("  -> zipalign -c 4: OK (exit code 0)")

    # 4. Verify cryptographic signature (v1/v2/v3)
    print("[VERIFY] Verifying apksigner v1/v2/v3 signatures...")
    chk_sign = subprocess.run(
        [str(JAVA_EXE), "-Xmx64m", "-XX:+UseSerialGC", "-jar", str(APKSIGNER_JAR), "verify", "--verbose", str(FINAL_APK)],
        capture_output=True,
        text=True,
    )
    if chk_sign.returncode != 0:
        raise RuntimeError(f"apksigner verify failed: {chk_sign.stderr or chk_sign.stdout}")
    for line in chk_sign.stdout.splitlines():
        if "Verified" in line:
            print(f"  -> {line.strip()}")

    # 5. Verify AndroidManifest / badging via aapt2
    chk_aapt = subprocess.run([str(AAPT2_EXE), "dump", "badging", str(FINAL_APK)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if chk_aapt.returncode != 0:
        raise RuntimeError(f"aapt2 dump badging failed: {chk_aapt.stderr}")
    first_line = chk_aapt.stdout.splitlines()[0] if chk_aapt.stdout else ""
    print(f"  -> aapt2 badging: {first_line}")
    print(f"[SUCCESS] Built & verified: {FINAL_APK} ({FINAL_APK.stat().st_size:,} bytes)")


def main() -> None:
    ensure_keystore()
    stream_assemble_apk()
    align_and_sign_apk()


if __name__ == "__main__":
    main()
