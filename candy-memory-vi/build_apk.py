import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SDK_MINI = Path(os.environ.get("ANDROID_SDK_MINI", str(ROOT / "toolchain")))
JAVA_EXE = Path(os.environ.get("JAVA_EXE", str(SDK_MINI / "jdk-17.0.21.0.2+1" / "bin" / "java.exe")))
JAVAC_EXE = Path(os.environ.get("JAVAC_EXE", str(SDK_MINI / "jdk-17.0.21.0.2+1" / "bin" / "javac.exe")))
ANDROID_JAR = Path(os.environ.get("ANDROID_PLATFORM_JAR", str(SDK_MINI / "android-13" / "android.jar")))
AAPT2_EXE = Path(os.environ.get("AAPT2_EXE", str(SDK_MINI / "android-14" / "aapt2.exe")))
ZIPALIGN_EXE = Path(os.environ.get("ZIPALIGN_EXE", str(SDK_MINI / "android-14" / "zipalign.exe")))
D8_JAR = Path(os.environ.get("D8_JAR", str(SDK_MINI / "android-14" / "lib" / "d8.jar")))
APKSIGNER_JAR = Path(os.environ.get("APKSIGNER_JAR", str(SDK_MINI / "android-14" / "lib" / "apksigner.jar")))

KEYSTORE = Path(os.environ.get("ANDROID_KEYSTORE", str(ROOT.parent / "dist" / "kids-games-release.keystore")))
KEY_ALIAS = os.environ.get("ANDROID_KEY_ALIAS", "gcompris_vi")
KEY_PASS = os.environ.get("ANDROID_KEYSTORE_PASS", "")

OUT_APK = ROOT.parent / "CandyMemory_v1.7.0_vi.apk"

DEPS_DIR = ROOT / "deps"
GDX_JARS = [
    DEPS_DIR / "gdx-1.9.7.jar",
    DEPS_DIR / "gdx-backend-android-1.9.7.jar",
    DEPS_DIR / "gdx-freetype-1.9.7.jar",
]
TUBE42_SRC = DEPS_DIR / "tube42_src"
LIBS_DIR = DEPS_DIR / "libs"


def run(cmd, **kwargs):
    print("+", " ".join(str(c) for c in cmd))
    res = subprocess.run([str(c) for c in cmd], **kwargs)
    if res.returncode != 0:
        sys.exit(res.returncode)


def main():
    if not KEY_PASS:
        raise SystemExit("Set ANDROID_KEYSTORE_PASS in the environment before signing.")
    if not KEYSTORE.is_file():
        raise SystemExit("Set ANDROID_KEYSTORE to a signing keystore outside the repository.")
    build_dir = ROOT / "build"
    if build_dir.exists():
        shutil.rmtree(build_dir)
    gen_dir = build_dir / "gen"
    obj_dir = build_dir / "obj"
    dex_dir = build_dir / "dex"
    for d in (gen_dir, obj_dir, dex_dir):
        d.mkdir(parents=True, exist_ok=True)

    res_zip = build_dir / "res.zip"
    unaligned_apk = build_dir / "unaligned.apk"
    aligned_apk = build_dir / "aligned.apk"

    # 1. aapt2 compile
    run([AAPT2_EXE, "compile", "--dir", ROOT / "android" / "res", "-o", res_zip])

    # 2. aapt2 link
    run([
        AAPT2_EXE, "link",
        "-I", ANDROID_JAR,
        "--manifest", ROOT / "android" / "AndroidManifest.xml",
        "-A", ROOT / "android" / "assets",
        "-0", "ogg",
        "-0", "png",
        "--java", gen_dir,
        "-o", unaligned_apk,
        res_zip,
    ])

    # 3. Collect java sources
    java_files = []
    for base in (TUBE42_SRC, ROOT / "core" / "src", gen_dir):
        java_files.extend(sorted(base.rglob("*.java")))
    java_files.append(ROOT / "android" / "src" / "se" / "tube42" / "kidsmem" / "android" / "MainActivity.java")

    sources_txt = build_dir / "sources.txt"
    sources_txt.write_text("\n".join(f'"{p.as_posix()}"' for p in java_files), encoding="utf-8")

    cp = ";".join(str(p) for p in [ANDROID_JAR, *GDX_JARS])
    run([
        JAVAC_EXE,
        "-encoding", "UTF-8",
        "--release", "8",
        "-cp", cp,
        "-d", obj_dir,
        f"@{sources_txt}",
    ])

    # 4. Pack compiled classes into app.jar and dex with d8
    app_jar = build_dir / "app.jar"
    with zipfile.ZipFile(app_jar, "w", compression=zipfile.ZIP_STORED) as jf:
        for cf in sorted(obj_dir.rglob("*.class")):
            jf.write(cf, cf.relative_to(obj_dir).as_posix())

    run([
        JAVA_EXE,
        "-Xmx512m",
        "-XX:+UseSerialGC",
        "-cp", D8_JAR,
        "com.android.tools.r8.D8",
        "--lib", ANDROID_JAR,
        "--min-api", "21",
        "--output", dex_dir,
        app_jar,
        *GDX_JARS,
    ])

    # 5. Package classes*.dex, libGDX classpath resources, and native .so libs into unaligned.apk
    with zipfile.ZipFile(unaligned_apk, "a") as out_zf:
        existing = set(out_zf.namelist())
        for dex in sorted(dex_dir.glob("classes*.dex")):
            out_zf.write(dex, dex.name, compress_type=zipfile.ZIP_DEFLATED)
            existing.add(dex.name)

        with zipfile.ZipFile(GDX_JARS[0], "r") as gdx_zf:
            for info in gdx_zf.infolist():
                name = info.filename
                if name.endswith("/") or name.endswith(".class") or name.endswith(".java"):
                    continue
                if name.startswith("META-INF/"):
                    continue
                if name in existing:
                    continue
                payload = gdx_zf.read(name)
                out_zf.writestr(name, payload, compress_type=zipfile.ZIP_DEFLATED)
                existing.add(name)
                del payload

        arm64_dir = LIBS_DIR / "arm64-v8a"
        for so_path in sorted(arm64_dir.glob("*.so")):
            rel = so_path.relative_to(LIBS_DIR).as_posix()
            arcname = f"lib/{rel}"
            out_zf.write(so_path, arcname, compress_type=zipfile.ZIP_STORED)

    # 6. zipalign
    run([ZIPALIGN_EXE, "-p", "-f", "4", unaligned_apk, aligned_apk])

    # 7. Sign APK (v1+v2+v3, no v4 .idsig)
    run([
        JAVA_EXE,
        "-Xmx48m",
        "-XX:+UseSerialGC",
        "-jar", APKSIGNER_JAR,
        "sign",
        "--ks", KEYSTORE,
        "--ks-key-alias", KEY_ALIAS,
        "--ks-pass", f"pass:{KEY_PASS}",
        "--key-pass", f"pass:{KEY_PASS}",
        "--min-sdk-version", "21",
        "--v1-signing-enabled", "true",
        "--v2-signing-enabled", "true",
        "--v3-signing-enabled", "true",
        "--v4-signing-enabled", "false",
        "--out", OUT_APK,
        aligned_apk,
    ])

    # 8. Cleanup intermediate artifacts and ensure zero .idsig files
    for p in (unaligned_apk, aligned_apk, res_zip):
        if p.exists():
            p.unlink()
    for idsig_dir in (ROOT.parent, ROOT, build_dir):
        for idsig in idsig_dir.glob("*.idsig"):
            idsig.unlink()

    local_apk = ROOT / OUT_APK.name
    shutil.copy2(OUT_APK, local_apk)
    print(f"Built signed APK: {OUT_APK} ({OUT_APK.stat().st_size} bytes)")
    print(f"Synced local APK: {local_apk} ({local_apk.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
