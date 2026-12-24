# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller build specification for GramCred (Windows x64 desktop)."""

from pathlib import Path

block_cipher = None
root = Path.cwd()
icon_path = root / "packaging" / "assets" / "gramcred.ico"
version_path = root / "packaging" / "version_info.txt"

# Explicitly bundle only the app icon for runtime QIcon fallback;
# never bundle plaintext databases, .env files, tests, or secrets.
datas = []
if icon_path.is_file():
    datas.append((str(icon_path), "assets"))

a = Analysis(
    [str(root / "src" / "gramcred" / "__main__.py")],
    pathex=[str(root / "src")],
    binaries=[],
    datas=datas,
    hiddenimports=[
        "argon2",
        "argon2.low_level",
        "cryptography",
        "cryptography.hazmat.primitives.ciphers.aead",
        "cryptography.hazmat.primitives.kdf.hkdf",
        "cryptography.hazmat.primitives.hashes",
        "structlog",
        "pydantic",
        "ulid",
        "winreg",
        "PySide6.QtCore",
        "PySide6.QtGui",
        "PySide6.QtWidgets",
        "PySide6.QtSvg",
        "PySide6.QtCharts",
        "gramcred.infrastructure.knowledge.catalog",
        "gramcred.infrastructure.ai.providers",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "pytest",
        "pytestqt",
        "mypy",
        "ruff",
        "coverage",
        "tkinter",
        "unittest",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="GramCred",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon=str(icon_path) if icon_path.is_file() else None,
    version=str(version_path) if version_path.is_file() else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    name="GramCred",
)
