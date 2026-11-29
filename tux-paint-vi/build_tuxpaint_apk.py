#!/usr/bin/env python3
"""
Stream-repackage TuxPaint_v0.9.35.apk -> TuxPaint_v0.9.35_vi.apk:
- Strip META-INF signature files (preserving androidx.*/services/* metadata)
- Strip 8,066 foreign/English _desc*.ogg/_desc*.wav + 304 foreign <stamp>_<lang>.ogg
- Preserve all 134 matched <stamp>.ogg SFX + 2 orphaned SFX + data/sounds + data/starters
- Patch assets/etc/tuxpaint.cfg (lang=vietnamese, print=no, nolockfile=yes)
- Inject compiled assets/locale/vi/LC_MESSAGES/tuxpaint.mo (ZIP_DEFLATED)
- Inject assets/data/fonts/locale/vi.ttf copied from default_font.ttf (ZIP_DEFLATED)
- Inject patched assets/stamps/*.txt (ZIP_DEFLATED)
- Inject 951 *_desc_vi.ogg + 027_0..9_vi.ogg (ZIP_STORED)
- Run zipalign -p -f 4 and apksigner.jar sign (v1+v2+v3, -Xmx48m -XX:+UseSerialGC)
- Clean up intermediate APKs and .idsig files
"""

from __future__ import annotations

import argparse
import gc
import json
import os
import re
import subprocess
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE_DIR = Path(__file__).resolve().parent

DEFAULT_SRC_APK = Path(os.environ["TUXPAINT_BASE_APK"]) if os.environ.get("TUXPAINT_BASE_APK") else None
DEFAULT_OUT_APK = ROOT / "TuxPaint_v0.9.35_vi.apk"
DEFAULT_KEYSTORE = Path(os.environ.get("ANDROID_KEYSTORE", str(ROOT / "dist" / "kids-games-release.keystore")))
SDK_MINI = Path(os.environ.get("ANDROID_SDK_MINI", str(ROOT / "toolchain")))
ZIPALIGN_EXE = Path(os.environ.get("ZIPALIGN_EXE", str(SDK_MINI / "android-14" / "zipalign.exe")))
APKSIGNER_JAR = Path(os.environ.get("APKSIGNER_JAR", str(SDK_MINI / "android-14" / "lib" / "apksigner.jar")))
JAVA_EXE = Path(os.environ.get("JAVA_EXE", str(SDK_MINI / "jdk-17.0.21.0.2+1" / "bin" / "java.exe")))
KEY_ALIAS = os.environ.get("ANDROID_KEY_ALIAS", "gcompris_vi")

DESC_AUDIO_RE = re.compile(r"_desc(?:_([a-zA-Z0-9_@-]+))?\.(?:ogg|wav)$")
FOREIGN_NONDESC_RE = re.compile(
    r"^assets/stamps/symbols/(?:006|007|009|010|027)_[^/]+_(?:be|bg|ca|de|el|en_GB|es|fr|it|ja|ko|lt|nb|nl|nn|pt|ro|ru|sl|sv|zh_tw)\.ogg$"
)
META_SIG_RE = re.compile(r"^META-INF/(?:MANIFEST\.MF|[^/]+\.(?:SF|RSA|DSA|EC))$", re.IGNORECASE)


def patch_tuxpaint_cfg(orig_cfg: str) -> bytes:
    lines = []
    for raw_ln in orig_cfg.splitlines():
        s = raw_ln.strip()
        if s.startswith("lang="):
            continue
        if s == "print=yes":
            lines.append("print=no")
            continue
        lines.append(raw_ln)
    if not any(ln.strip() == "nolockfile=yes" for ln in lines):
        lines.append("nolockfile=yes")
    lines.append("")
    lines.append("lang=vietnamese")
    return ("\n".join(lines) + "\n").encode("utf-8")


def build_apk(
    src_apk: Path,
    out_apk: Path,
    mo_path: Path,
    txt_dir: Path,
    ogg_dir: Path,
    manifest_path: Path,
    keystore: Path,
) -> dict:
    key_pass = os.environ.get("ANDROID_KEYSTORE_PASS")
    if not key_pass:
        raise RuntimeError("Set ANDROID_KEYSTORE_PASS in the environment before signing.")
    if not keystore.is_file():
        raise RuntimeError("Set ANDROID_KEYSTORE to a signing keystore outside the repository.")
    assert mo_path.exists(), f"Missing {mo_path}"
    assert txt_dir.is_dir(), f"Missing {txt_dir}"
    assert manifest_path.exists(), f"Missing {manifest_path}"

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    synth_targets = [e for e in manifest["entries"] if e.get("synthesize")]

    build_dir = BASE_DIR / "build"
    build_dir.mkdir(parents=True, exist_ok=True)
    unaligned_apk = build_dir / "TuxPaint_v0.9.35_unaligned.apk"
    aligned_apk = build_dir / "TuxPaint_v0.9.35_aligned.apk"

    for p in (unaligned_apk, aligned_apk, out_apk, out_apk.with_suffix(".apk.idsig")):
        if p.exists():
            p.unlink()

    stripped_sigs = 0
    stripped_desc = 0
    stripped_foreign_nondesc = 0
    preserved_sfx = 0
    patched_txts = 0
    injected_vi_oggs = 0
    injected_digit_oggs = 0

    with zipfile.ZipFile(src_apk, "r") as zin, zipfile.ZipFile(unaligned_apk, "w") as zout:
        default_font_bytes = zin.read("assets/data/fonts/default_font.ttf")

        for info in zin.infolist():
            name = info.filename
            if META_SIG_RE.match(name):
                stripped_sigs += 1
                continue

            if name.startswith("assets/stamps/"):
                if DESC_AUDIO_RE.search(name):
                    stripped_desc += 1
                    continue
                if FOREIGN_NONDESC_RE.match(name):
                    stripped_foreign_nondesc += 1
                    continue
                if name.endswith(".txt"):
                    rel_txt = name[len("assets/stamps/") :]
                    patched_file = txt_dir / rel_txt
                    assert patched_file.exists(), f"Missing patched txt: {patched_file}"
                    payload = patched_file.read_bytes()
                    zi = zipfile.ZipInfo(name, date_time=info.date_time)
                    zout.writestr(zi, payload, compress_type=zipfile.ZIP_DEFLATED)
                    del payload
                    patched_txts += 1
                    continue
                if name.endswith(".ogg") or name.endswith(".wav"):
                    preserved_sfx += 1

            if name == "assets/etc/tuxpaint.cfg":
                orig_cfg = zin.read(name).decode("utf-8")
                payload = patch_tuxpaint_cfg(orig_cfg)
                zi = zipfile.ZipInfo(name, date_time=info.date_time)
                zout.writestr(zi, payload, compress_type=zipfile.ZIP_DEFLATED)
                del payload
                continue

            if name == "assets/locale/vi/LC_MESSAGES/tuxpaint.mo":
                payload = mo_path.read_bytes()
                zi = zipfile.ZipInfo(name, date_time=info.date_time)
                zout.writestr(zi, payload, compress_type=zipfile.ZIP_DEFLATED)
                del payload
                continue

            if name == "assets/data/fonts/locale/vi.ttf":
                # Will inject explicitly below
                continue

            # Copy entry verbatim preserving original compress_type
            payload = zin.read(name)
            zi = zipfile.ZipInfo(name, date_time=info.date_time)
            zi.external_attr = info.external_attr
            zout.writestr(zi, payload, compress_type=info.compress_type)
            del payload

        # Inject assets/data/fonts/locale/vi.ttf (DejaVu Sans copy)
        zi_font = zipfile.ZipInfo("assets/data/fonts/locale/vi.ttf")
        zout.writestr(zi_font, default_font_bytes, compress_type=zipfile.ZIP_DEFLATED)
        del default_font_bytes

        # Inject all 951 *_desc_vi.ogg as ZIP_STORED
        for entry in synth_targets:
            ogg_file = ogg_dir / f"{entry['rel_base']}_desc_vi.ogg"
            assert ogg_file.exists(), f"Missing synthesized ogg: {ogg_file}"
            payload = ogg_file.read_bytes()
            zi = zipfile.ZipInfo(entry["ogg_entry"])
            zout.writestr(zi, payload, compress_type=zipfile.ZIP_STORED)
            del payload
            injected_vi_oggs += 1

        # Inject 027_0..9_vi.ogg if present (ZIP_STORED)
        for d in range(10):
            dp = ogg_dir / "symbols" / f"027_{d}_vi.ogg"
            if dp.exists():
                payload = dp.read_bytes()
                zi = zipfile.ZipInfo(f"assets/stamps/symbols/027_{d}_vi.ogg")
                zout.writestr(zi, payload, compress_type=zipfile.ZIP_STORED)
                del payload
                injected_digit_oggs += 1

    gc.collect()

    # Step 2: zipalign -p -f 4
    subprocess.run(
        [str(ZIPALIGN_EXE), "-p", "-f", "4", str(unaligned_apk), str(aligned_apk)],
        check=True,
    )
    unaligned_apk.unlink(missing_ok=True)

    # Step 3: apksigner sign (v1+v2+v3, capped heap)
    sign_cmd = [
        str(JAVA_EXE),
        "-Xmx48m",
        "-XX:+UseSerialGC",
        "-jar",
        str(APKSIGNER_JAR),
        "sign",
        "--ks",
        str(keystore),
        "--ks-key-alias",
        KEY_ALIAS,
        "--ks-pass",
        f"pass:{key_pass}",
        "--key-pass",
        f"pass:{key_pass}",
        "--min-sdk-version",
        "21",
        "--v1-signing-enabled",
        "true",
        "--v2-signing-enabled",
        "true",
        "--v3-signing-enabled",
        "true",
        "--out",
        str(out_apk),
        str(aligned_apk),
    ]
    subprocess.run(sign_cmd, check=True)
    aligned_apk.unlink(missing_ok=True)

    # Remove .idsig if created by apksigner
    for idsig in (out_apk.with_suffix(".apk.idsig"), Path(str(out_apk) + ".idsig")):
        if idsig.exists():
            idsig.unlink()

    return {
        "out_apk": str(out_apk),
        "out_bytes": out_apk.stat().st_size,
        "stripped_sigs": stripped_sigs,
        "stripped_desc": stripped_desc,
        "stripped_foreign_nondesc": stripped_foreign_nondesc,
        "preserved_sfx": preserved_sfx,
        "patched_txts": patched_txts,
        "injected_vi_oggs": injected_vi_oggs,
        "injected_digit_oggs": injected_digit_oggs,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Build signed Vietnamese Tux Paint APK")
    parser.add_argument("--src-apk", type=Path, default=DEFAULT_SRC_APK, help="Base APK; defaults to TUXPAINT_BASE_APK")
    parser.add_argument("--out-apk", type=Path, default=DEFAULT_OUT_APK)
    parser.add_argument("--mo", type=Path, default=BASE_DIR / "build" / "tuxpaint.mo")
    parser.add_argument("--txt-dir", type=Path, default=BASE_DIR / "build" / "stamps_txt")
    parser.add_argument("--ogg-dir", type=Path, default=BASE_DIR / "build" / "stamps_ogg")
    parser.add_argument("--manifest", type=Path, default=BASE_DIR / "stamps_vi_manifest.json")
    parser.add_argument("--keystore", type=Path, default=DEFAULT_KEYSTORE)
    args = parser.parse_args()
    if args.src_apk is None:
        parser.error("provide --src-apk or set TUXPAINT_BASE_APK")

    res = build_apk(
        src_apk=args.src_apk,
        out_apk=args.out_apk,
        mo_path=args.mo,
        txt_dir=args.txt_dir,
        ogg_dir=args.ogg_dir,
        manifest_path=args.manifest,
        keystore=args.keystore,
    )
    print(json.dumps(res, ensure_ascii=False))


if __name__ == "__main__":
    main()
