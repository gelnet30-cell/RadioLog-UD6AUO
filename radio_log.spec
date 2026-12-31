# -*- mode: python ; coding: utf-8 -*-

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
    [],
    exclude_binaries=True,
    name='Радиолюбительский_журнал_UD6AUO',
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
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='Радиолюбительский_журнал_UD6AUO',
)
