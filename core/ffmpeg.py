# -*- coding: utf-8 -*-
"""ffmpeg 定位：安装包内置优先，其次系统 PATH，都没有返回 None。

打包版（PyInstaller）：imageio-ffmpeg 的 wheel 自带各平台 ffmpeg 二进制，
music-desktop.spec 把它收进 imageio_ffmpeg/binaries/；运行时按
sys._MEIPASS → imageio_ffmpeg.get_ffmpeg_exe() → PATH 的顺序找。
"""
import os
import shutil
import subprocess
import sys


def _bundled_candidates():
    cands = []
    base = getattr(sys, "_MEIPASS", None)
    if base:
        # PyInstaller onedir：二进制在 <app>/imageio_ffmpeg/binaries/ 或 <app>/binaries/
        for sub in ("imageio_ffmpeg/binaries", "binaries", "imageio_ffmpeg"):
            for name in ("ffmpeg.exe", "ffmpeg"):
                cands.append(os.path.join(base, sub, name))
        # onedir 时 _MEIPASS 指向 <app>/_internal；exe 旁边也找一下
        try:
            app_dir = os.path.dirname(os.path.abspath(sys.executable))
            for sub in ("_internal/imageio_ffmpeg/binaries", "imageio_ffmpeg/binaries", "binaries"):
                for name in ("ffmpeg.exe", "ffmpeg"):
                    cands.append(os.path.join(app_dir, sub, name))
        except Exception:
            pass
    return cands


_CACHED = {"key": None, "result": None}


def find_ffmpeg():
    """返回 ffmpeg 可执行文件路径，找不到返回 None。结果缓存（进程生命周期内）。"""
    key = (getattr(sys, "frozen", False), os.environ.get("MUSIC_FFMPEG_PATH"))
    if _CACHED["key"] == key:
        return _CACHED["result"]
    result = _find_ffmpeg_uncached()
    _CACHED["key"], _CACHED["result"] = key, result
    return result


def _find_ffmpeg_uncached():
    # 0) 用户/环境显式指定
    env = os.environ.get("MUSIC_FFMPEG_PATH") or os.environ.get("FFMPEG_BINARY")
    if env and os.path.exists(env):
        return env
    # 1) 打包内置
    for c in _bundled_candidates():
        if c and os.path.isfile(c):
            return c
    # 2) imageio-ffmpeg（源码运行 / 未被 PyInstaller 收进 _MEIPASS 的情况）
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and os.path.isfile(exe):
            return exe
    except Exception:
        pass
    # 3) 系统 PATH
    return shutil.which("ffmpeg")


def has_ffmpeg():
    return find_ffmpeg() is not None


# Windows 下从无窗口进程（pythonw）启动控制台程序（ffmpeg/curl/ffprobe）会
# 临时弹出一个黑色控制台窗口（用户反馈"执行操作时突然弹出黑框"）。
# CREATE_NO_WINDOW 抑制之；非 Windows 平台没有该常量，传 0 即可。
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
