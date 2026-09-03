$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$RuntimeDir = Join-Path $Root "runtime"
$WorkDir = Join-Path $Root ".runtime-download"

Write-Host "============================================"
Write-Host " PREPARE PORTABLE FFMPEG + DENO + ARIA2"
Write-Host "============================================"
Write-Host ""

if (Test-Path $RuntimeDir) {
    Remove-Item $RuntimeDir -Recurse -Force
}

if (Test-Path $WorkDir) {
    Remove-Item $WorkDir -Recurse -Force
}

New-Item -ItemType Directory -Force -Path $RuntimeDir | Out-Null
New-Item -ItemType Directory -Force -Path $WorkDir | Out-Null

$Headers = @{
    "User-Agent" = "YouTubeDownloaderPortableBuild"
    "Accept" = "application/vnd.github+json"
}

function Download-GitHubAsset {
    param(
        [Parameter(Mandatory=$true)][string]$Repo,
        [Parameter(Mandatory=$true)][scriptblock]$Selector,
        [Parameter(Mandatory=$true)][string]$Destination
    )

    Write-Host "Reading latest release: $Repo"

    $Release = Invoke-RestMethod `
        -Headers $Headers `
        -Uri "https://api.github.com/repos/$Repo/releases/latest"

    $Asset = $Release.assets |
        Where-Object $Selector |
        Select-Object -First 1

    if (-not $Asset) {
        Write-Host ""
        Write-Host "Available assets:"
        $Release.assets | ForEach-Object {
            Write-Host " - $($_.name)"
        }
        throw "Could not find a suitable asset in $Repo latest release."
    }

    Write-Host "Downloading $($Asset.name)..."

    Invoke-WebRequest `
        -Headers $Headers `
        -Uri $Asset.browser_download_url `
        -OutFile $Destination

    return $Asset.name
}

# FFmpeg + FFprobe
$FfmpegZip = Join-Path $WorkDir "ffmpeg.zip"

$FfmpegAssetName = Download-GitHubAsset `
    -Repo "yt-dlp/FFmpeg-Builds" `
    -Selector {
        $_.name -eq "ffmpeg-master-latest-win64-gpl.zip"
    } `
    -Destination $FfmpegZip

$FfmpegExtract = Join-Path $WorkDir "ffmpeg"

Write-Host "Extracting FFmpeg..."
Expand-Archive -Path $FfmpegZip -DestinationPath $FfmpegExtract -Force

$FfmpegExe = Get-ChildItem `
    -Path $FfmpegExtract `
    -Filter "ffmpeg.exe" `
    -File `
    -Recurse |
    Select-Object -First 1

$FfprobeExe = Get-ChildItem `
    -Path $FfmpegExtract `
    -Filter "ffprobe.exe" `
    -File `
    -Recurse |
    Select-Object -First 1

if (-not $FfmpegExe) {
    throw "ffmpeg.exe was not found inside $FfmpegAssetName"
}

if (-not $FfprobeExe) {
    throw "ffprobe.exe was not found inside $FfmpegAssetName"
}

Copy-Item $FfmpegExe.FullName (Join-Path $RuntimeDir "ffmpeg.exe") -Force
Copy-Item $FfprobeExe.FullName (Join-Path $RuntimeDir "ffprobe.exe") -Force

# Deno
$DenoZip = Join-Path $WorkDir "deno.zip"

$DenoAssetName = Download-GitHubAsset `
    -Repo "denoland/deno" `
    -Selector {
        $_.name -eq "deno-x86_64-pc-windows-msvc.zip"
    } `
    -Destination $DenoZip

$DenoExtract = Join-Path $WorkDir "deno"

Write-Host "Extracting Deno..."
Expand-Archive -Path $DenoZip -DestinationPath $DenoExtract -Force

$DenoExe = Get-ChildItem `
    -Path $DenoExtract `
    -Filter "deno.exe" `
    -File `
    -Recurse |
    Select-Object -First 1

if (-not $DenoExe) {
    throw "deno.exe was not found inside $DenoAssetName"
}

Copy-Item $DenoExe.FullName (Join-Path $RuntimeDir "deno.exe") -Force


# aria2c
$Aria2Zip = Join-Path $WorkDir "aria2.zip"

$Aria2AssetName = Download-GitHubAsset `
    -Repo "aria2/aria2" `
    -Selector {
        $_.name -match '^aria2-.*-win-64bit-build1\.zip$'
    } `
    -Destination $Aria2Zip

$Aria2Extract = Join-Path $WorkDir "aria2"

Write-Host "Extracting aria2..."
Expand-Archive -Path $Aria2Zip -DestinationPath $Aria2Extract -Force

$Aria2Exe = Get-ChildItem `
    -Path $Aria2Extract `
    -Filter "aria2c.exe" `
    -File `
    -Recurse |
    Select-Object -First 1

if (-not $Aria2Exe) {
    throw "aria2c.exe was not found inside $Aria2AssetName"
}

Copy-Item $Aria2Exe.FullName (Join-Path $RuntimeDir "aria2c.exe") -Force

Write-Host ""
Write-Host "Verifying bundled tools..."

& (Join-Path $RuntimeDir "ffmpeg.exe") -version | Select-Object -First 1
& (Join-Path $RuntimeDir "ffprobe.exe") -version | Select-Object -First 1
& (Join-Path $RuntimeDir "deno.exe") --version | Select-Object -First 1
& (Join-Path $RuntimeDir "aria2c.exe") --version | Select-Object -First 1

Write-Host ""
Write-Host "Portable runtime ready."

Remove-Item $WorkDir -Recurse -Force
