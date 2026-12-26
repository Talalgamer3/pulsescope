<#
.SYNOPSIS
    Bootstraps the 100% Offline, CapCut-First PulseScope Prototype environment
    for low-RAM / SSE4.2 (non-AVX2) Windows hosts with Smart App Control compatibility.
#>
[CmdletBinding()]
param(
    [switch]$SkipVerify
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$BinDir = Join-Path $ProjectRoot "bin"
$ModelsDir = Join-Path $ProjectRoot "models"
$VenvDir = Join-Path $ProjectRoot ".venv"

New-Item -ItemType Directory -Force -Path $BinDir, $ModelsDir | Out-Null

Write-Host "=== PulseScope Offline Bootstrap ===" -ForegroundColor Cyan
Write-Host "Project root: $ProjectRoot"

# 1. Locate or install official Authenticode-signed Python 3.11 (Smart App Control safe)
$PythonCandidates = @(
    (Join-Path $env:LOCALAPPDATA "Programs\Python\Python311\python.exe"),
    (Join-Path $env:LOCALAPPDATA "Programs\Python\Python312\python.exe"),
    "C:\Program Files\Python311\python.exe",
    "C:\Program Files\Python312\python.exe"
)
$BasePython = $PythonCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1

if (-not $BasePython) {
    Write-Host "[1/4] Installing official signed Python 3.11 via winget (per-user, zero UAC)..." -ForegroundColor Yellow
    winget install --id Python.Python.3.11 --exact --scope user `
        --override "/quiet InstallAllUsers=0 InstallLauncherAllUsers=0 Include_launcher=0 Include_doc=0 Include_test=0 Include_tcltk=0 PrependPath=1" `
        --accept-package-agreements --accept-source-agreements
    $BasePython = Join-Path $env:LOCALAPPDATA "Programs\Python\Python311\python.exe"
    if (-not (Test-Path $BasePython)) {
        throw "Python 3.11 installation failed; expected $BasePython"
    }
}
Write-Host "[1/4] Signed Python ready: $BasePython" -ForegroundColor Green

# 2. Create .venv and install featherweight dependencies (zero PyTorch/Paddle/MediaPipe)
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    Write-Host "[2/4] Creating virtual environment at $VenvDir..." -ForegroundColor Yellow
    & $BasePython -m venv $VenvDir
}

$UvExe = @(
    (Get-Command "uv" -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source),
    (Join-Path $env:USERPROFILE ".local\bin\uv.exe")
) | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1

Write-Host "[2/4] Installing approved featherweight dependencies..." -ForegroundColor Yellow
Push-Location $ProjectRoot
try {
    if ($UvExe) {
        & $UvExe pip install --python $VenvPython -e ".[dev]"
    } else {
        & $VenvPython -m pip install --upgrade pip
        & $VenvPython -m pip install -e ".[dev]"
    }
} finally {
    Pop-Location
}

# 3. Ensure FFmpeg + FFprobe via local ./bin, PATH, WinGet Packages, or winget install
$WingetBase = Join-Path $env:LOCALAPPDATA "Microsoft\WinGet"
$WingetLinks = Join-Path $WingetBase "Links"
if ((Test-Path $WingetLinks) -and ($env:Path -notlike "*$WingetLinks*")) {
    $env:Path = "$WingetLinks;$env:Path"
}

function Find-FfmpegPair {
    $ff = (Test-Path (Join-Path $BinDir "ffmpeg.exe")) -or [bool](Get-Command "ffmpeg" -ErrorAction SilentlyContinue)
    $fp = (Test-Path (Join-Path $BinDir "ffprobe.exe")) -or [bool](Get-Command "ffprobe" -ErrorAction SilentlyContinue)
    if ($ff -and $fp) { return $true }
    $pkgFf = Get-ChildItem -Path (Join-Path $WingetBase "Packages") -Recurse -Filter "ffmpeg.exe" -ErrorAction SilentlyContinue | Select-Object -First 1
    $pkgFp = Get-ChildItem -Path (Join-Path $WingetBase "Packages") -Recurse -Filter "ffprobe.exe" -ErrorAction SilentlyContinue | Select-Object -First 1
    return [bool]($pkgFf -and $pkgFp)
}

if (-not (Find-FfmpegPair)) {
    Write-Host "[3/4] Installing FFmpeg via winget (Gyan.FFmpeg.Essentials)..." -ForegroundColor Yellow
    winget install --id Gyan.FFmpeg.Essentials --exact --accept-package-agreements --accept-source-agreements
    if (-not (Find-FfmpegPair)) {
        winget install --id BtbN.FFmpeg.GPL.7.1 --exact --accept-package-agreements --accept-source-agreements
    }
}
Write-Host "[3/4] FFmpeg/FFprobe ready." -ForegroundColor Green

# 4. Download OpenCV YuNet face detection model (230 KB) & Whisper tiny.en quantized model (31 MB)
$YunetPath = Join-Path $ModelsDir "face_detection_yunet_2023mar.onnx"
if (-not (Test-Path $YunetPath) -or ((Get-Item $YunetPath).Length -lt 100000)) {
    Write-Host "[4/5] Downloading OpenCV YuNet face detector (230 KB)..." -ForegroundColor Yellow
    $YunetUrl = "https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx"
    & curl.exe -L --fail --retry 3 -o $YunetPath $YunetUrl
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to download YuNet ONNX model from $YunetUrl"
    }
}
Write-Host "[4/5] YuNet ONNX model ready: $YunetPath ($((Get-Item $YunetPath).Length) bytes)" -ForegroundColor Green

$WhisperModelPath = Join-Path $ModelsDir "ggml-tiny.en-q5_1.bin"
if (-not (Test-Path $WhisperModelPath) -or ((Get-Item $WhisperModelPath).Length -lt 20000000)) {
    Write-Host "[5/5] Downloading quantized Whisper tiny.en model (31 MB) for portable whisper-cli..." -ForegroundColor Yellow
    $WhisperUrl = "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-tiny.en-q5_1.bin"
    & curl.exe -L --fail --retry 3 -o $WhisperModelPath $WhisperUrl
    if ($LASTEXITCODE -ne 0) {
        Write-Warning "Could not download ggml-tiny.en-q5_1.bin; Windows native SAPI5 offline ASR remains available."
    }
}
if (Test-Path $WhisperModelPath) {
    Write-Host "[5/5] Whisper model ready: $WhisperModelPath ($((Get-Item $WhisperModelPath).Length) bytes)" -ForegroundColor Green
}

if (-not $SkipVerify) {
    Write-Host "`nRunning offline environment verification..." -ForegroundColor Cyan
    & $VenvPython (Join-Path $PSScriptRoot "verify_offline_env.py")
    if ($LASTEXITCODE -ne 0) {
        throw "Environment verification failed with exit code $LASTEXITCODE"
    }
}

Write-Host "`nBootstrap completed successfully." -ForegroundColor Green
