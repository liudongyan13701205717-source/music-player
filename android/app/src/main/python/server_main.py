"""安卓端启动脚本：Chaquopy 从 Java 调 start_server()，返回本地服务URL"""
import os
import socket
import sys
import threading
import time

# 客户端模式：隐藏下载能力（无ffmpeg/yt_dlp）
os.environ.setdefault("MUSIC_CLIENT_MODE", "1")

_started = False


def pick_free_port():
    for port in range(5050, 5060):
        s = socket.socket()
        try:
            s.bind(("127.0.0.1", port))
            s.close()
            return port
        except OSError:
            pass
    return 5050


def start_server():
    """幂等启动本地 Flask 服务，返回可加载的URL"""
    global _started, _url
    if _started:
        return _url

    # HOME 由 Chaquopy 指向应用私有存储；数据库/日志/上传全部落这里
    os.environ.setdefault("MUSIC_DATA_DIR", os.environ.get("HOME", "/data/data/com.musicaggregator.app/files"))

    from core import paths
    paths.mirror_static_resources()

    from app import app

    port = pick_free_port()
    threading.Thread(
        target=lambda: app.run(host="127.0.0.1", port=port, debug=False, use_reloader=False),
        daemon=True,
    ).start()
    for _ in range(50):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=1).close()
            break
        except OSError:
            time.sleep(0.2)
    _url = f"http://127.0.0.1:{port}/"
    _started = True
    print("server ready:", _url, file=sys.stderr)
    return _url
