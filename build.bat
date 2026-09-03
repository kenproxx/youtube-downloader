@echo off
setlocal
cd /d "%~dp0"

set "ROOT=%~dp0"
set "DIST_DIR=%ROOT%dist"
set "BUILD_DIR=%ROOT%build"
set "SPEC_FILE=%ROOT%YouTubeDownloader.spec"

echo ============================================
echo   BUILD PORTABLE YOUTUBE DOWNLOADER V4.14.1
echo ============================================
echo.

set "PYTHON_CMD="

where py >nul 2>nul
if not errorlevel 1 set "PYTHON_CMD=py"

if not defined PYTHON_CMD (
    where python >nul 2>nul
    if not errorlevel 1 set "PYTHON_CMD=python"
)

if not defined PYTHON_CMD (
    echo Python is required ONLY on this build computer.
    echo The final EXE does not require Python.
    echo.
    pause
    exit /b 1
)

echo [1/6] Creating virtual environment...
if not exist ".venv\Scripts\python.exe" (
    %PYTHON_CMD% -m venv .venv
    if errorlevel 1 goto :error
)

call ".venv\Scripts\activate.bat"

echo [2/6] Updating pip...
python -m pip install -U pip
if errorlevel 1 goto :error

echo [3/6] Installing latest yt-dlp + build dependencies...
python -m pip install -U --upgrade-strategy eager "yt-dlp[default]" pyinstaller psutil
if errorlevel 1 goto :error

echo [4/6] Downloading portable FFmpeg + Deno...
powershell -NoProfile -ExecutionPolicy Bypass -File "%ROOT%prepare_runtime.ps1"
if errorlevel 1 goto :error

echo [5/6] Verifying runtime files...
if not exist "%ROOT%runtime\ffmpeg.exe" (
    echo ERROR: runtime\ffmpeg.exe not found.
    goto :error
)
if not exist "%ROOT%runtime\ffprobe.exe" (
    echo ERROR: runtime\ffprobe.exe not found.
    goto :error
)
if not exist "%ROOT%runtime\deno.exe" (
    echo ERROR: runtime\deno.exe not found.
    goto :error
)
if not exist "%ROOT%runtime\aria2c.exe" (
    echo ERROR: runtime\aria2c.exe not found.
    goto :error
)
if not exist "%SPEC_FILE%" (
    echo ERROR: YouTubeDownloader.spec not found.
    goto :error
)

echo [6/6] Building EXE using PyInstaller spec...

if exist "%DIST_DIR%" rmdir /s /q "%DIST_DIR%"
if exist "%BUILD_DIR%" rmdir /s /q "%BUILD_DIR%"

python -m PyInstaller ^
    --noconfirm ^
    --clean ^
    --distpath "%DIST_DIR%" ^
    --workpath "%BUILD_DIR%" ^
    "%SPEC_FILE%"

if errorlevel 1 goto :error

if not exist "%DIST_DIR%\YouTubeDownloader.exe" (
    echo ERROR: Build finished but dist\YouTubeDownloader.exe was not found.
    goto :error
)

echo.
echo ============================================
echo BUILD COMPLETED
echo ============================================
echo.
echo Final EXE:
echo   %DIST_DIR%\YouTubeDownloader.exe
echo.
echo build\ and dist\ are at the same level as build.bat.
echo.
pause
exit /b 0

:error
echo.
echo ============================================
echo BUILD FAILED
echo ============================================
echo Check the error above.
echo.
pause
exit /b 1
