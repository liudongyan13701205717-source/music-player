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
    """冻结/客户端模式：把包内 static 母本同步到可写 static。

    规则：普通文件/目录与母本精确一致（内容变则覆盖、母本删了则清理——保证客户端
    升级后 JS/CSS 是新版）；icons/、downloads/ 是用户上传目录，只补缺不覆盖不删除。
    """
    src = os.path.join(resource_dir(), "static")
    dst = public_static_dir()
    if os.path.abspath(src) == os.path.abspath(dst) or not os.path.isdir(src):
        return
    import shutil

    user_dirs = {"icons", "downloads"}

    def _same(a, b):
        """内容级比较（filecmp的stat缓存对同秒写入的同尺寸文件会误判相等）"""
        try:
            if os.path.getsize(a) != os.path.getsize(b):
                return False
            with open(a, "rb") as fa, open(b, "rb") as fb:
                return fa.read() == fb.read()
        except OSError:
            return False

    def is_user(rel):
        top = rel.split(os.sep)[0] if rel != "." else ""
        return top in user_dirs

    os.makedirs(dst, exist_ok=True)
    # 1. 母本 → 目标（用户目录只补缺，其余覆盖差异）
    for root, _dirs, files in os.walk(src):
        rel = os.path.relpath(root, src)
        target_root = os.path.join(dst, rel) if rel != "." else dst
        os.makedirs(target_root, exist_ok=True)
        for f in files:
            s_path = os.path.join(root, f)
            t_path = os.path.join(target_root, f)
            if os.path.exists(t_path):
                if is_user(rel):
                    continue  # 用户上传：永不覆盖
                if _same(s_path, t_path):
                    continue
            shutil.copy2(s_path, t_path)
    # 2. 目标 → 清理母本中已不存在的普通文件（用户目录不动）
    for root, _dirs, files in os.walk(dst):
        rel = os.path.relpath(root, dst)
        if is_user(rel):
            continue
        for f in files:
            s_path = os.path.join(src, rel, f) if rel != "." else os.path.join(src, f)
            if not os.path.exists(s_path):
                try:
                    os.unlink(os.path.join(root, f))
                except OSError:
                    pass


def db_path():
    """数据库文件路径（尊重 MUSIC_DB_PATH 覆盖）。"""
    override = os.environ.get("MUSIC_DB_PATH", "")
    if override:
        return override
    return os.path.join(data_dir(), "data", "favorites.db")
