# -*- coding: utf-8 -*-
"""v2.0.0 服务器部署：全量同步前端 + 后端，重启 gunicorn，冒烟验证。

用法：python scripts/deploy_v2.py
凭据：scripts/deploy_config.py（gitignored）。服务器路径 /opt/music-player，服务 gunicorn-music。
"""
import os
import sys

import paramiko

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(__file__))
from deploy_config import HOST, PORT, USER, PASSWORD  # noqa: E402

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REMOTE = "/opt/music-player"

# 需要同步的文件（相对仓库根）
FILES = [
    "app.py",
    "core/database.py", "core/helpers.py", "core/tags.py", "core/lyricmatch.py", "core/aggregator.py", "core/paths.py", "core/ffmpeg.py",
    "routes/__init__.py", "routes/common.py", "routes/main.py", "routes/search.py", "routes/player.py",
    "routes/favorites.py", "routes/downloads.py", "routes/playlists.py", "routes/lyrics.py", "routes/my.py",
    "routes/sources.py", "routes/sync.py", "routes/comments.py", "routes/version.py", "routes/transcribe.py",
    "sources/__init__.py", "sources/base.py", "sources/bilibili.py", "sources/netease.py", "sources/migu.py", "sources/lyrics_extra.py",
    "web/templates/index.html", "web/templates/download.html",
    "static/js/app.v8.js", "static/js/ui.v2.js", "static/css/style.css", "static/sw.js",
]
# 只在存在时同步（可选文件）
OPTIONAL = ["static/js/qrcode.min.js", "static/manifest.webmanifest"]


def main():
    s = paramiko.SSHClient()
    s.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    s.connect(HOST, port=PORT, username=USER, password=PASSWORD, timeout=20)
    sftp = s.open_sftp()

    def scmd(c):
        _, o, e = s.exec_command(c)
        return (o.read().decode(errors="replace") + e.read().decode(errors="replace")).strip()

    print("== 0 服务器状态 ==")
    print("  " + scmd("cd %s && git rev-parse --short HEAD 2>/dev/null || echo '(非 git 目录)'" % REMOTE))
    print("  gunicorn: " + scmd("systemctl is-active gunicorn-music"))

    print("== 1 上传 %d 个文件 ==" % len(FILES))
    for rel in FILES + OPTIONAL:
        local = os.path.join(BASE, rel.replace("/", os.sep))
        if not os.path.exists(local):
            if rel in OPTIONAL:
                continue
            raise SystemExit("本地缺文件: " + rel)
        remote = REMOTE + "/" + rel
        sftp.put(local, remote)
    # 确保 static/icons 等静态目录存在（不逐一同步）
    print("  OK")

    print("== 2 语法检查 ==")
    print("  " + scmd("cd %s && python3 -m py_compile app.py core/*.py routes/*.py sources/*.py && echo COMPILE_OK" % REMOTE))

    print("== 3 依赖（mutagen/yt_dlp 已装则跳过）==")
    print("  " + scmd("python3 -c 'import mutagen, yt_dlp; print(\"deps OK\")' 2>/dev/null || pip3 install -q mutagen yt_dlp && echo deps_installed"))

    print("== 4 重启 ==")
    print("  " + scmd("systemctl restart gunicorn-music && sleep 3 && echo RESTART_OK"))
    print("  gunicorn: " + scmd("systemctl is-active gunicorn-music"))

    print("== 5 冒烟 ==")
    checks = [
        ("首页", "curl -s -o /dev/null -w '%%{http_code}' http://127.0.0.1/"),
        ("下载页", "curl -s -o /dev/null -w '%%{http_code}' http://127.0.0.1/download"),
        ("capabilities", "curl -s http://127.0.0.1/api/capabilities"),
        ("三源", "curl -s http://127.0.0.1/api/sources | head -c 200"),
        ("搜索(含分页)", "curl -s 'http://127.0.0.1/api/search?q=%E5%91%A8%E6%9D%B0%E4%BC%A6&limit=5&page=2' | python3 -c 'import sys,json; d=json.load(sys.stdin); print(\"page\", d.get(\"page\"), \"n\", len(d.get(\"results\",[])), \"has_more\", d.get(\"has_more\"))'"),
        ("导出端点", "curl -s -o /dev/null -w '%%{http_code}' http://127.0.0.1/api/v1/export?format=json"),
        ("缓存端点", "curl -s http://127.0.0.1/api/my/cache | head -c 120"),
        ("歌词端点(带时长)", "curl -s 'http://127.0.0.1/api/lyrics?song_id=bilibili_BV1cG411S7Gq&artist=%E7%B4%A2%E6%80%A7%E8%87%AA%E6%8C%82%E4%B8%9C%E5%8D%97%E6%9E%9D&title=%E5%91%A8%E6%9D%B0%E4%BC%A6-%E5%A4%9C%E6%9B%B2&duration=226' | python3 -c 'import sys,json; d=json.load(sys.stdin); print(\"ok\", d.get(\"success\"), \"matched\", d.get(\"matched_title\"), \"conf\", d.get(\"confidence\"))'"),
        ("静态CSS(无BOM)", "curl -s http://127.0.0.1/static/css/style.css | head -c 3 | xxd -p"),
    ]
    for name, cmd in checks:
        print("  %s: %s" % (name, scmd(cmd)))

    print("== 6 错误日志 ==")
    print("  " + (scmd("journalctl -u gunicorn-music --since '2 min ago' --no-pager | grep -iE 'error|traceback' | tail -5") or "无错误"))

    sftp.close()
    s.close()


if __name__ == "__main__":
    main()
