"""
跨平台音乐聚合播放器 - Flask入口
端口: 5050
音源: 哔哩哔哩
gunicorn 启动：gunicorn -w 2 --threads 8 app:app
"""
import os
import logging

# 日志配置：控制台 + 文件落盘（10MB×7滚动，journald丢失日志时仍有文件可查）
from logging.handlers import RotatingFileHandler
_log_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs")
os.makedirs(_log_dir, exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S',
    handlers=[
        logging.StreamHandler(),
        RotatingFileHandler(
            os.path.join(_log_dir, "app.log"),
            maxBytes=10 * 1024 * 1024,
            backupCount=7,
            encoding="utf-8"
        )
    ]
)

from routes import create_app

app = create_app()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5050"))
    app.run(host="0.0.0.0", port=port, debug=False)
