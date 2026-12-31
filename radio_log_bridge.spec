# -*- mode: python ; coding: utf-8 -*-
# Transitional onefile build: upgrades old onefile installations to onedir ZIP.

a = Analysis(
    ['radio_log.py'],
    pathex=[],
    binaries=[],
    datas=[('phone_qso.html', '.'),
           ('propagation/propagation_report.html', 'propagation'),
           ('propagation/regions.json', 'propagation'),
           ('i18n/en.json', 'i18n')],
    hiddenimports=['serial', 'serial.tools.list_ports', 'segno'],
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
    name='UD6AUO_V2.21.4_bridge',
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
    icon='app.ico',
)
