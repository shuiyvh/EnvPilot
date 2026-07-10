# -*- mode: python ; coding: utf-8 -*-

from PyInstaller.utils.hooks import collect_all, collect_data_files


qfluent_datas, qfluent_binaries, qfluent_hidden_imports = collect_all(
    "qfluentwidgets"
)
qt_translation_datas = collect_data_files(
    "PySide6",
    includes=["translations/qtbase_zh_CN.qm"],
)

analysis = Analysis(
    ["main.py"],
    pathex=[],
    binaries=qfluent_binaries,
    datas=[
        ("resources", "resources"),
        ("config", "config"),
        *qfluent_datas,
        *qt_translation_datas,
    ],
    hiddenimports=qfluent_hidden_imports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(analysis.pure)

exe = EXE(
    pyz,
    analysis.scripts,
    analysis.binaries,
    analysis.datas,
    [],
    name="EnvPilot",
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
    icon=["resources/envpilot.ico"],
    version="resources/version_info.txt",
)
