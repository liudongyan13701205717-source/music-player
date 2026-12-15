"""路径解析：源码模式 / PyInstaller 桌面冻结模式 / 安卓(Chaquopy) 统一适配

- 只读资源（templates/static 母本）：resource_dir()
- 可写数据（数据库/日志/上传/缓存）：data_dir()（按平台选择，Windows=exe旁，macOS/Linux=用户数据目录）
- 对外服务的 static 目录：public_static_dir()（源码模式=项目static；冻结模式=可写目录下的 static，
  首启由入口脚本从母本镜像过去，上传的图标/安装包才有地方写）
"""
import os
import sys


def is_frozen():
    return bool(getattr(sys, "frozen", False))


def base_dir():
    """安装根目录：frozen 取 exe 所在目录，源码取项目根。"""
    if is_frozen():
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def resource_dir():
    """只读资源根（web/templates、static 母本所在）。"""
    if is_frozen():
        meipass = getattr(sys, "_MEIPASS", "")
        if meipass:
            return meipass
    return base_dir()


def data_dir():
    """可写数据根目录（自动创建）。环境变量 MUSIC_DATA_DIR 优先（安卓由 MainActivity 注入）。"""
    override = os.environ.get("MUSIC_DATA_DIR", "")
    if override:
        d = override
    elif is_frozen():
        if sys.platform == "darwin":
            d = os.path.expanduser("~/Library/Application Support/MusicAggregator")
        elif os.name == "posix":
            d = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share/MusicAggregator")
        else:
            d = os.path.join(base_dir(), "client_data")
    else:
        d = base_dir()
    os.makedirs(d, exist_ok=True)
    return d


def template_dir():
    return os.path.join(resource_dir(), "web", "templates")


def public_static_dir():
    """Flask static_folder 实际指向的目录。"""
    if is_frozen() or os.environ.get("MUSIC_CLIENT_MODE"):
        return os.path.join(data_dir(), "static")
    return os.path.join(base_dir(), "static")


def mirror_static_resources():
    """冻结/客户端模式：把包内 static 母本镜像到可写 static（不覆盖已存在的上传文件）。"""
    src = os.path.join(resource_dir(), "static")
    dst = public_static_dir()
    if os.path.abspath(src) == os.path.abspath(dst) or not os.path.isdir(src):
        return
    import shutil
    os.makedirs(dst, exist_ok=True)
    for root, _dirs, files in os.walk(src):
        rel = os.path.relpath(root, src)
        target_root = os.path.join(dst, rel) if rel != "." else dst
        os.makedirs(target_root, exist_ok=True)
        for f in files:
            target = os.path.join(target_root, f)
            if not os.path.exists(target):
                shutil.copy2(os.path.join(root, f), target)


def db_path():
    """数据库文件路径（尊重 MUSIC_DB_PATH 覆盖）。"""
    override = os.environ.get("MUSIC_DB_PATH", "")
    if override:
        return override
    return os.path.join(data_dir(), "data", "favorites.db")
