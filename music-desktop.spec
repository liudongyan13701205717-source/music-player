# -*- mode: python ; coding: utf-8 -*-
# PyInstaller 打包配置：桌面客户端（onedir，稳定产出 dist/MusicAggregator/）
#
# v2.0.2 起：无控制台窗口（console=False），内置 yt-dlp + imageio-ffmpeg
# （每个平台的 wheel 自带 ffmpeg 二进制），打包版也能下载 MP3/MP4。
import os
import sys

block_cipher = None

# Python 3.15 的 abi3t 兼容垫片（free-threaded ABI wheel 依赖），PyInstaller 不自动收集
binaries = []
_t_dll = os.path.join(sys.base_prefix, "abi3t-compat", "python3t.dll")
if os.path.exists(_t_dll):
    binaries.append((_t_dll, "."))

# 让 PyInstaller 把 imageio-ffmpeg 自带的 ffmpeg 二进制收进来
_datas = [
    ('web/templates', 'web/templates'),
    ('static', 'static'),
]
try:
    import imageio_ffmpeg  # noqa: F401
    _ff_bin = imageio_ffmpeg.get_ffmpeg_exe()
    if os.path.exists(_ff_bin):
        _datas.append((_ff_bin, 'imageio_ffmpeg/binaries'))
except Exception:
    pass

a = Analysis(
    ['desktop_main.py'],
    pathex=[],
    binaries=binaries,
    datas=_datas,
    hiddenimports=['yt_dlp', 'imageio_ffmpeg', 'mutagen', 'brotli', 'certifi'],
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
    console=False,      # 无黑窗：双击即用，关掉浏览器标签页后从托盘/任务管理器退出
    icon=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name='MusicAggregator',
)
