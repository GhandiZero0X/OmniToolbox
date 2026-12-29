# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller spec for OmniToolbox Windows Desktop (--onedir, windowed).

Build with:
    python build_desktop.py
"""
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).resolve()
ICON_PATH = ROOT / "build" / "omnitoolbox.ico"

# Read-only bundled web assets placed inside `_internal/app/...`
datas = [
    (str(ROOT / "app" / "templates"), "app/templates"),
    (str(ROOT / "app" / "static"), "app/static"),
    (str(ROOT / "app" / "translations"), "app/translations"),
]
# Ensure python-pptx default template assets are available at runtime
datas += collect_data_files("pptx", includes=["templates/*"])

# Dynamic imports for Flask blueprints, services, utilities, COM, archives, and tray
hiddenimports = []
hiddenimports += collect_submodules("app.controllers")
hiddenimports += collect_submodules("app.services")
hiddenimports += collect_submodules("app.utils")
hiddenimports += [
    "win32com",
    "win32com.client",
    "win32process",
    "pythoncom",
    "pywintypes",
    "pillow_heif",
    "py7zr",
    "rarfile",
    "defusedxml",
    "defusedxml.ElementTree",
    "defusedxml.common",
    "yaml",
    "pystray._win32",
    "PIL._tkinter_finder",
]
# Deduplicate while preserving order
hiddenimports = list(dict.fromkeys(hiddenimports))

# Exclude heavy optional ML/test/unused frameworks to keep the desktop bundle compact
excludes = [
    "torch",
    "torchaudio",
    "torchvision",
    "faster_whisper",
    "ctranslate2",
    "onnxruntime",
    "rembg",
    "numba",
    "llvmlite",
    "scipy",
    "matplotlib",
    "playwright",
    "pytest",
    "pandas",
    "pyarrow",
    "h5py",
    "pytz",
    "pygame",
    "Pythonwin",
    "pywin.debugger",
    "pywin.dialogs",
    "tkinter",
    "_tkinter",
]

a = Analysis(
    [str(ROOT / "desktop_launcher.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=0,
)

# Drop stale OpenCV FFmpeg DLLs from older OpenCV versions and unused static libs
_STALE_DROP_NAMES = {
    "opencv_videoio_ffmpeg4110_64.dll",
    "opencv_videoio_ffmpeg4130_64.dll",
    "mupdfcpp64.lib",
}
a.binaries = [
    entry for entry in a.binaries
    if Path(entry[0]).name.lower() not in _STALE_DROP_NAMES
]
a.datas = [
    entry for entry in a.datas
    if Path(entry[0]).name.lower() not in _STALE_DROP_NAMES
]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="OmniToolbox",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ICON_PATH) if ICON_PATH.is_file() else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="OmniToolbox",
)
