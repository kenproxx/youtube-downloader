@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Virtual environment not found.
    echo Run build.bat once first.
    pause
    exit /b 1
)

if not exist "runtime\ffmpeg.exe" (
    echo Runtime not prepared. Downloading FFmpeg + Deno...
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0prepare_runtime.ps1"
    if errorlevel 1 (
        pause
        exit /b 1
    )
)

call ".venv\Scripts\activate.bat"
python main.py
