param(
    [Parameter(Mandatory=$true)][string]$TuxpaintAndroidPath
)
$ErrorActionPreference = "Stop"
$source = (Resolve-Path -LiteralPath $TuxpaintAndroidPath).Path
$project = Split-Path -Parent $PSScriptRoot
$compressedPatch = Join-Path $PSScriptRoot "0001-vietnamese-child-ui.patch.gz"
$tempPatch = Join-Path ([System.IO.Path]::GetTempPath()) ("tuxpaint-vi-" + [guid]::NewGuid().ToString("N") + ".patch")
$inputStream = $null
$gzipStream = $null
$outputStream = $null
try {
    $inputStream = [System.IO.File]::OpenRead($compressedPatch)
    $gzipStream = [System.IO.Compression.GZipStream]::new($inputStream, [System.IO.Compression.CompressionMode]::Decompress)
    $outputStream = [System.IO.File]::Create($tempPatch)
    $gzipStream.CopyTo($outputStream)
    $outputStream.Dispose(); $outputStream = $null
    $gzipStream.Dispose(); $gzipStream = $null
    $inputStream.Dispose(); $inputStream = $null

    git -C $source apply --check $tempPatch
    if ($LASTEXITCODE -ne 0) { throw "Upstream patch does not apply cleanly." }
    git -C $source apply $tempPatch
    if ($LASTEXITCODE -ne 0) { throw "Failed to apply upstream source patch." }

    $overlay = Join-Path $PSScriptRoot "overlay"
    Get-ChildItem -LiteralPath $overlay -Recurse -File | ForEach-Object {
        $relative = $_.FullName.Substring($overlay.Length + 1)
        $destination = Join-Path $source $relative
        New-Item -ItemType Directory -Path (Split-Path -Parent $destination) -Force | Out-Null
        Copy-Item -LiteralPath $_.FullName -Destination $destination -Force
    }
    function Copy-Tree([string]$From, [string]$To) {
        if (-not (Test-Path -LiteralPath $From)) { throw "Missing source asset directory: $From" }
        Get-ChildItem -LiteralPath $From -Recurse -File | ForEach-Object {
            $relative = $_.FullName.Substring($From.Length + 1)
            $destination = Join-Path $To $relative
            New-Item -ItemType Directory -Path (Split-Path -Parent $destination) -Force | Out-Null
            Copy-Item -LiteralPath $_.FullName -Destination $destination -Force
        }
    }
    $assets = Join-Path $source "app\src\main\assets"
    Copy-Tree (Join-Path $project "build\sounds_vi") (Join-Path $assets "data\sounds\vi")
    Copy-Tree (Join-Path $project "build\stamps_txt") (Join-Path $assets "stamps")
    Copy-Tree (Join-Path $project "build\stamps_ogg") (Join-Path $assets "stamps")
    $mo = Join-Path $project "build\tuxpaint.mo"
    if (-not (Test-Path -LiteralPath $mo)) { throw "Missing compiled Vietnamese catalog." }
    $moDestination = Join-Path $assets "locale\vi\LC_MESSAGES\tuxpaint.mo"
    New-Item -ItemType Directory -Path (Split-Path -Parent $moDestination) -Force | Out-Null
    Copy-Item -LiteralPath $mo -Destination $moDestination -Force
    Write-Host "Applied Vietnamese Tux Paint source patch and copied localized voice/data assets."
} finally {
    if ($outputStream) { $outputStream.Dispose() }
    if ($gzipStream) { $gzipStream.Dispose() }
    if ($inputStream) { $inputStream.Dispose() }
    if (Test-Path -LiteralPath $tempPatch) { [System.IO.File]::Delete($tempPatch) }
}
