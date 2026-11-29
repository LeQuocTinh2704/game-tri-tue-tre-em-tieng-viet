# Build notes

The repository stores source changes, localized data, generated voice assets, tests, and build scripts. Large upstream base APKs, signing keystores, and passwords are supplied locally and are not stored in Git.

## Common configuration

The Android build scripts accept these environment variables:

- `ANDROID_SDK_MINI`: local Android/JDK tool bundle containing `android-13`, `android-14`, and `jdk-17.0.21.0.2+1` directories.
- `ANDROID_KEYSTORE`: path to a signing keystore kept outside this repository.
- `ANDROID_KEYSTORE_PASS`: signing password, provided through the shell environment.
- `ANDROID_KEY_ALIAS`: signing alias (defaults to `gcompris_vi`).
- Optional overrides: `JAVA_EXE`, `JAVAC_EXE`, `ANDROID_PLATFORM_JAR`, `AAPT2_EXE`, `ZIPALIGN_EXE`, `APKSIGNER_JAR`, `KEYTOOL_EXE`.

Example in PowerShell:

```powershell
$env:ANDROID_SDK_MINI = "<local Android tool bundle>"
$env:ANDROID_KEYSTORE = "<path outside this repository>\release.keystore"
$env:ANDROID_KEYSTORE_PASS = Read-Host "Signing keystore password"
$env:ANDROID_KEY_ALIAS = "gcompris_vi"
```

Do not save the password in `.ps1`, project files, or Git history. The root `.gitignore` excludes APKs, keystores, and intermediate signing files.

## Project-specific inputs

- **GCompris:** set `GCOMPRIS_BASE_APK` to the upstream ARM64 base APK, then run `python tools/build_apk.py` from `gcompris-qt-vi/`.
- **Tux Paint:** the patch targets the upstream commit recorded in [`../tux-paint-vi/patches/UPSTREAM.txt`](../tux-paint-vi/patches/UPSTREAM.txt). Clone that source, apply `patches/apply_source_patch.ps1` to copy the native/UI changes and Vietnamese data, then build the Android project with the upstream Gradle/NDK workflow. The optional `build_tuxpaint_apk.py` helper only repackages a base APK with catalog and stamp resources; it does not compile the current native/UI code changes.
- **Candy Memory:** initialize the declared Git submodules, set the common Android variables, and run `python build_apk.py` from `candy-memory-vi/`.
- **Feed The Monster:** build the Vietnamese web bundle in `FeedTheMonsterJS/`, set the common Android variables, and run `build_ftm_apk.ps1` from `feed-the-monster-vi/ftm-apk/`.

The base APKs and private signing key are release inputs. They are intentionally not committed. For a published build, use a key you control and verify the resulting APK and checksum before distribution.
