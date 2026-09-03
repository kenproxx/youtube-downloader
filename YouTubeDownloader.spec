# -*- mode: python ; coding: utf-8 -*-

from pathlib import Path
from PyInstaller.utils.hooks import collect_all

PROJECT_ROOT = Path(SPEC).resolve().parent

yt_datas, yt_binaries, yt_hiddenimports = collect_all("yt_dlp")
ejs_datas, ejs_binaries, ejs_hiddenimports = collect_all("yt_dlp_ejs")

runtime_binaries = [
    (str(PROJECT_ROOT / "runtime" / "ffmpeg.exe"), "runtime"),
    (str(PROJECT_ROOT / "runtime" / "ffprobe.exe"), "runtime"),
    (str(PROJECT_ROOT / "runtime" / "deno.exe"), "runtime"),
    (str(PROJECT_ROOT / "runtime" / "aria2c.exe"), "runtime"),
]

a = Analysis(
    [str(PROJECT_ROOT / "main.py")],
    pathex=[str(PROJECT_ROOT)],
    binaries=yt_binaries + ejs_binaries + runtime_binaries,
    datas=yt_datas + ejs_datas,
    hiddenimports=yt_hiddenimports + ejs_hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="YouTubeDownloader",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
