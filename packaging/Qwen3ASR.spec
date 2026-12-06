# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec: self-contained macOS .app (libraries only, no model weights).

Weights are downloaded to the standard Hugging Face cache on first run.
"""

from pathlib import Path

from PyInstaller.utils.hooks import (
    collect_data_files,
    collect_dynamic_libs,
    collect_submodules,
    get_package_paths,
)

ROOT = Path(SPECPATH).parent
APP_NAME = "Qwen3-ASR"

# mlx ships prebuilt Metal kernels next to its dylibs; both must keep the
# ``mlx/lib`` layout so the @loader_path/lib rpath and metallib lookup work.
mlx_base, mlx_dir = get_package_paths("mlx")
binaries = collect_dynamic_libs("mlx")
binaries += [(str(Path(mlx_dir) / "lib" / "mlx.metallib"), "mlx/lib")]

datas = collect_data_files("mlx_qwen3_asr", includes=["assets/*"])

hiddenimports = collect_submodules("mlx") + collect_submodules("mlx_qwen3_asr")

a = Analysis(
    [str(ROOT / "app.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=[
        "tkinter",
        "matplotlib",
        "pandas",
        "scipy",
        "torch",
        "IPython",
        "pytest",
        "PyQt5",
        "PyQt6",
        "nagisa",
        "soynlp",
        "pyannote.audio",
        "sounddevice",
        "soundfile",
        "fastapi",
        "uvicorn",
    ],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=APP_NAME,
    debug=False,
    strip=False,
    upx=False,
    console=False,
    icon=str(ROOT / "assets" / "icon.icns"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name=APP_NAME,
)

app = BUNDLE(
    coll,
    name=f"{APP_NAME}.app",
    icon=str(ROOT / "assets" / "icon.icns"),
    bundle_identifier="local.qwen3asr.gui",
    info_plist={
        "CFBundleDisplayName": "Qwen3-ASR",
        "CFBundleShortVersionString": "1.0.0",
        "CFBundleVersion": "1.0.0",
        "LSMinimumSystemVersion": "14.0",
        "NSHighResolutionCapable": True,
        "NSRequiresAquaSystemAppearance": False,
        "LSApplicationCategoryType": "public.app-category.productivity",
    },
)
