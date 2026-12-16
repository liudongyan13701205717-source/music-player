# -*- mode: python ; coding: utf-8 -*-
# PyInstaller 打包配置：桌面客户端（onedir，稳定产出 dist/MusicAggregator/）
import os
import sys

block_cipher = None

# Python 3.15 的 abi3t 兼容垫片（free-threaded ABI wheel 依赖），PyInstaller 不自动收集
binaries = []
_t_dll = os.path.join(sys.base_prefix, "abi3t-compat", "python3t.dll")
if os.path.exists(_t_dll):
    binaries.append((_t_dll, "."))

# Windows/Linux 用控制台（黑窗口=日志，关窗即退）；macOS 出 .app（无终端）
_console = sys.platform in ("win32", "linux")

a = Analysis(
    ['desktop_main.py'],
    pathex=[],
    binaries=binaries,
    datas=[
        ('web/templates', 'web/templates'),
        ('static', 'static'),
    ],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tkinter', 'matplotlib', 'numpy', 'pandas', 'PIL', 'scipy'],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='MusicAggregator',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=_console,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name='MusicAggregator',
)
