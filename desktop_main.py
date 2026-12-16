"""桌面客户端入口：启动本地服务并自动打开浏览器（PyInstaller 打包目标）"""
import os
import sys
import socket
import threading
import webbrowser

# 客户端模式：隐藏下载能力（无ffmpeg/yt_dlp），并优先使用本地可写目录
os.environ.setdefault("MUSIC_CLIENT_MODE", "1")

from core import paths

# 启动即镜像包内 static 母本到可写目录（上传的图标/文件才有落点）
paths.mirror_static_resources()

from app import app  # noqa: E402


def pick_free_port():
    """返回 5050-5059 中首个空闲端口（全占用则返回 5050 让系统报错）。"""
    for port in range(5050, 5060):
        s = socket.socket()
        try:
            s.bind(("127.0.0.1", port))
            s.close()
            return port
        except OSError:
            continue
        finally:
            try:
                s.close()
            except Exception:
                pass
    return 5050


def main():
    port = pick_free_port()
    url = f"http://127.0.0.1:{port}"
    threading.Thread(
        target=lambda: app.run(host="127.0.0.1", port=port, debug=False, use_reloader=False),
        daemon=True,
    ).start()
    # 等服务就绪再开浏览器
    import time
    for _ in range(30):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=1).close()
            break
        except OSError:
            time.sleep(0.3)
    webbrowser.open(url)
    print(f"音乐聚合播放器已启动: {url}")
    print("关闭本窗口即退出。")
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
