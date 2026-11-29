$ErrorActionPreference = "Stop"

$projDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ftmProject = Join-Path (Split-Path -Parent $projDir) "FeedTheMonsterJS"
$ftmBuild = Join-Path $ftmProject "build"
$finalApk = Join-Path (Split-Path -Parent $projDir) "FeedTheMonster_v1.8.0_vi.apk"

$sdkRoot = $env:ANDROID_SDK_MINI
if (-not $sdkRoot) { throw "Set ANDROID_SDK_MINI to the local Android build tools directory." }
$jdkBin = "$sdkRoot\jdk-17.0.21.0.2+1\bin"
$javacExe = "$jdkBin\javac.exe"
$javaExe = "$jdkBin\java.exe"
$androidJar = "$sdkRoot\android-13\android.jar"
$buildTools = "$sdkRoot\android-14"
$aapt2Exe = "$buildTools\aapt2.exe"
$zipalignExe = "$buildTools\zipalign.exe"
$d8Jar = "$buildTools\lib\d8.jar"
$apksignerJar = "$buildTools\lib\apksigner.jar"
$keystore = $env:ANDROID_KEYSTORE
$keystorePass = $env:ANDROID_KEYSTORE_PASS
if (-not $keystore -or -not (Test-Path $keystore)) { throw "Set ANDROID_KEYSTORE to a signing keystore outside the repository." }
if (-not $keystorePass) { throw "Set ANDROID_KEYSTORE_PASS in the environment before signing." }

$wwwDir = "$projDir\assets\www"
$resDrawable = "$projDir\res\drawable"
$buildOut = "$projDir\build"

Write-Host "[1/6] Staging web bundle into $wwwDir..."
if (Test-Path $wwwDir) { Remove-Item $wwwDir -Recurse -Force }
New-Item -ItemType Directory -Force -Path $wwwDir | Out-Null
Copy-Item -Path "$ftmBuild\*" -Destination $wwwDir -Recurse -Force

if (Test-Path "$wwwDir\sw.js") { Remove-Item "$wwwDir\sw.js" -Force }
if (-not (Test-Path "$wwwDir\index.html")) { throw "Missing index.html" }
if (-not (Test-Path "$wwwDir\lang\vietnamese\ftm_vietnamese.json")) { throw "Missing ftm_vietnamese.json" }
if (-not (Test-Path "$wwwDir\assets\rive\rive.wasm")) { throw "Missing rive.wasm" }
$langDirs = @(Get-ChildItem "$wwwDir\lang" -Directory | Select-Object -ExpandProperty Name)
if ($langDirs.Count -ne 1 -or $langDirs[0] -ne "vietnamese") {
    throw "Expected only vietnamese in lang/, got: $($langDirs -join ', ')"
}

Write-Host "[2/6] Staging launcher icon..."
New-Item -ItemType Directory -Force -Path $resDrawable | Out-Null
Copy-Item -Path (Join-Path $ftmProject "public\assets\images\favicon.png") -Destination "$resDrawable\ic_launcher.png" -Force

if (Test-Path $buildOut) { Remove-Item $buildOut -Recurse -Force }
New-Item -ItemType Directory -Force -Path "$buildOut\res_compiled", "$buildOut\gen", "$buildOut\obj" | Out-Null

Write-Host "[3/6] Compiling & linking resources with aapt2..."
& $aapt2Exe compile --dir "$projDir\res" -o "$buildOut\res_compiled\res.zip"
if ($LASTEXITCODE -ne 0) { throw "aapt2 compile failed ($LASTEXITCODE)" }

& $aapt2Exe link `
    -I $androidJar `
    --manifest "$projDir\AndroidManifest.xml" `
    --java "$buildOut\gen" `
    -o "$buildOut\unaligned.apk" `
    "$buildOut\res_compiled\res.zip"
if ($LASTEXITCODE -ne 0) { throw "aapt2 link failed ($LASTEXITCODE)" }

Write-Host "[4/6] Compiling Java and running d8 (heap capped at 64m)..."
$javaFiles = @(Get-ChildItem "$projDir\src", "$buildOut\gen" -Recurse -Filter "*.java" | Select-Object -ExpandProperty FullName)
& $javacExe -encoding UTF-8 --release 11 -cp $androidJar -d "$buildOut\obj" $javaFiles
if ($LASTEXITCODE -ne 0) { throw "javac failed ($LASTEXITCODE)" }

$classFiles = @(Get-ChildItem "$buildOut\obj" -Recurse -Filter "*.class" | Select-Object -ExpandProperty FullName)
& $javaExe -Xmx64m -XX:+UseSerialGC -cp $d8Jar com.android.tools.r8.D8 --lib $androidJar --min-api 21 --output "$buildOut" $classFiles
if ($LASTEXITCODE -ne 0) { throw "d8 failed ($LASTEXITCODE)" }

Write-Host "[5/6] Injecting classes.dex & assets (UTF-8) & running zipalign..."
python -c "
import os, zipfile
apk_path = r'$buildOut\unaligned.apk'
dex_path = r'$buildOut\classes.dex'
assets_root = r'$projDir\assets'
stored_exts = {'.mp3', '.ogg', '.wav', '.wasm', '.riv', '.webp', '.ttf', '.png', '.jpg', '.jpeg', '.gif'}
with zipfile.ZipFile(apk_path, 'a') as z:
    z.write(dex_path, 'classes.dex', compress_type=zipfile.ZIP_DEFLATED)
    for root, dirs, files in os.walk(assets_root):
        dirs.sort()
        for fn in sorted(files):
            full = os.path.join(root, fn)
            rel = os.path.relpath(full, os.path.dirname(assets_root)).replace(os.sep, '/')
            ext = os.path.splitext(fn)[1].lower()
            ctype = zipfile.ZIP_STORED if ext in stored_exts else zipfile.ZIP_DEFLATED
            z.write(full, rel, compress_type=ctype)
"
if ($LASTEXITCODE -ne 0) { throw "zipfile injection failed ($LASTEXITCODE)" }

& $zipalignExe -p -f 4 "$buildOut\unaligned.apk" "$buildOut\aligned.apk"
if ($LASTEXITCODE -ne 0) { throw "zipalign failed ($LASTEXITCODE)" }

Write-Host "[6/6] Signing APK (v1+v2+v3, heap capped at 48m)..."
& $javaExe -Xmx48m -XX:+UseSerialGC -jar $apksignerJar sign `
    --ks $keystore `
    --ks-key-alias gcompris_vi `
    --ks-pass "pass:$keystorePass" `
    --key-pass "pass:$keystorePass" `
    --min-sdk-version 21 `
    --v1-signing-enabled true `
    --v2-signing-enabled true `
    --v3-signing-enabled true `
    --v4-signing-enabled false `
    --out $finalApk `
    "$buildOut\aligned.apk"
if ($LASTEXITCODE -ne 0) { throw "apksigner sign failed ($LASTEXITCODE)" }

if (Test-Path "$finalApk.idsig") { Remove-Item "$finalApk.idsig" -Force }
Write-Host "Built and signed: $finalApk"
