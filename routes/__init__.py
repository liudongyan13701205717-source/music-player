"""Flask应用工厂：组装蓝图 + 全局安全钩子 + 启动任务

gunicorn 入口：app:app（见项目根目录 app.py）
"""
import os
import sys
import shutil
import secrets
import datetime as _dt

project_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, project_dir)

from flask import Flask

from core import paths
from core.database import init_db, DB_PATH as _DB_PATH
from routes import common  # noqa: F401 确保共享状态初始化


def create_app():
    app = Flask(__name__, template_folder=paths.template_dir(),
                static_folder=paths.public_static_dir())

    # === 安全: 隐藏服务器指纹 ===
    app.config['SECRET_KEY'] = secrets.token_hex(32)

    # 初始化数据库
    init_db()

    # 全局安全钩子
    common.register_security_hooks(app)

    # 注册蓝图（保持原端点路径不变）
    from routes.main import bp as bp_main
    from routes.search import bp as bp_search
    from routes.player import bp as bp_player
    from routes.favorites import bp as bp_favorites
    from routes.downloads import bp as bp_downloads
    from routes.playlists import bp as bp_playlists
    from routes.lyrics import bp as bp_lyrics
    from routes.my import bp as bp_my
    from routes.sources import bp as bp_sources, load_source_settings
    from routes.sync import bp as bp_sync
    from routes.comments import bp as bp_comments
    from routes.version import bp as bp_version
    from routes.transcribe import bp as bp_transcribe
    for bp in (bp_main, bp_search, bp_player, bp_favorites, bp_downloads, bp_playlists, bp_lyrics, bp_my, bp_sources, bp_sync, bp_comments, bp_version, bp_transcribe):
        app.register_blueprint(bp)

    # ── 恢复音源开关（用户关闭的音源重启后仍关闭） ──
    try:
        load_source_settings()
    except Exception:
        pass

    # ── 启动时备份数据库（保留最近5个） ──
    _backup_dir = os.path.join(os.path.expanduser("~"), "music_player_secure_data")
    os.makedirs(_backup_dir, exist_ok=True)
    _backup_path = os.path.join(_backup_dir, f"favorites_{_dt.datetime.now().strftime('%Y%m%d_%H%M%S')}.db")
    try:
        shutil.copy2(_DB_PATH, _backup_path)
        _backups = sorted([f for f in os.listdir(_backup_dir) if f.endswith('.db')])
        while len(_backups) > 5:
            os.remove(os.path.join(_backup_dir, _backups.pop(0)))
    except Exception:
        pass

    # ── 启动后台任务（每worker一次） ──
    from routes.downloads import start_cleanup_thread
    start_cleanup_thread()

    return app
