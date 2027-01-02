"""
核心链路测试（Flask test_client，无需真实服务器/网络）
覆盖：注册→登录→VIP→付款通知→收藏→M3U 导入导出→搜索健康
运行：pytest tests/test_core_flow.py -v
"""
import os
import io
import shutil
import uuid

# === 必须在导入 app 之前设置测试环境变量 ===

from app import app  # noqa: E402

import pytest  # noqa: E402


@pytest.fixture()
def client():
    """每个测试用全新client，避免session cookie串扰"""
    return app.test_client()


@pytest.fixture(autouse=True, scope="session")
def _cleanup_test_dir():
    yield
    # 共享测试库目录来自 conftest.py 设置的环境变量
    shutil.rmtree(os.path.dirname(os.environ["MUSIC_DB_PATH"]), ignore_errors=True)


def test_vip_endpoint_removed(client):
    r = client.get("/api/vip/status")
    assert r.status_code == 404


# ===== 收藏链路（设备ID分桶） =====
def test_favorites_add_list_remove(client):
    dev = {"X-Device-Id": "suitetest0001"}
    song = {"id": "bilibili_BV1test001", "title": "测试歌曲", "artist": "测试歌手",
            "platform": "bilibili", "play_url": "https://www.bilibili.com/video/BV1test001"}
    r = client.post("/api/favorites/add", json={"song": song}, headers=dev)
    assert r.get_json()["success"] is True
    r = client.get("/api/favorites", headers=dev)
    favs = r.get_json()["favorites"]
    assert any(f["id"] == song["id"] for f in favs)
    r = client.post("/api/favorites/remove", json={"song_id": song["id"]}, headers=dev)
    assert r.get_json()["success"] is True
    r = client.get("/api/favorites", headers=dev)
    assert all(f["id"] != song["id"] for f in r.get_json()["favorites"])


# ===== M3U 导出/导入链路（设备ID分桶） =====
def test_m3u_export_import(client):
    dev = {"X-Device-Id": "suitetest0002"}
    song = {"id": "bilibili_BV1test002", "title": "导入测试", "artist": "测试",
            "platform": "bilibili", "play_url": "https://www.bilibili.com/video/BV1test002"}
    client.post("/api/favorites/add", json={"song": song}, headers=dev)
    r = client.get("/api/export/m3u", headers=dev)
    assert r.status_code == 200
    assert r.data.startswith(b"#EXTM3U")
    assert b"BV1test002" in r.data
    m3u_content = "#EXTM3U\n#EXTINF:180,寸入歌手 - 导入次成\nhttps://www.bilibili.com/video/BV1importAAA\n"
    r = client.post("/api/import/m3u", headers=dev,
                    data={"file": (io.BytesIO(m3u_content.encode()), "playlist.m3u")},
                    content_type="multipart/form-data")
    data = r.get_json()
    assert data["success"] is True
    assert data["imported"] == 1


# ===== 匿名访问链路 =====
def test_anonymous_search_allowed(client, monkeypatch):
    import routes.search as rs
    fake = [{"id": "bilibili_BV1anon", "title": "t", "artist": "a",
             "cover_url": "http://x/c.jpg", "platform": "bilibili"}]
    monkeypatch.setattr(rs, "search_all", lambda q, n: {"results": list(fake)})
    monkeypatch.setattr(rs, "_filter_playable_songs",
                        lambda songs, target_limit=20, max_workers=6: list(songs)[:target_limit])
    monkeypatch.setattr(rs, "enrich_covers", lambda songs, max_workers=8: None)
    r = client.get("/api/search?q=hello")
    assert r.status_code == 200
    body = r.get_json()
    assert body["results"] and all(s["favorited"] is False for s in body["results"])


def test_anonymous_play_url_allowed(client):
    song = {"id": "bilibili_BV1anon", "title": "t", "artist": "a",
            "platform": "bilibili", "play_url": "https://www.bilibili.com/video/BV1anon"}
    r = client.post("/api/player/url", json={"song": song})
    assert r.status_code == 200
    assert r.get_json()["url"] == song["play_url"]


# ===== 路径冻结适配 + 能力标志 =====
def test_paths_base_dir_exists():
    from core import paths
    assert os.path.isdir(paths.base_dir())
    assert os.path.isdir(paths.data_dir())  # 自动创建平台可写目录


def test_capabilities_default_allows_downloads(client):
    r = client.get("/api/capabilities")
    assert r.status_code == 200
    assert r.get_json()["downloads"] is True


def test_capabilities_env_runtime(client, monkeypatch):
    """v2.0.2 起打包版也开放下载（MP3 直下 m4a、MP4 走 durl 单文件流、安装包内置 ffmpeg）；
    capabilities 额外告知是否有 ffmpeg 合并能力。"""
    monkeypatch.setenv("MUSIC_CLIENT_MODE", "1")
    d = client.get("/api/capabilities").get_json()
    assert d["downloads"] is True
    assert "ffmpeg" in d and isinstance(d["ffmpeg"], bool)


def test_capabilities_reflects_ffmpeg_presence(client, monkeypatch):
    import core.ffmpeg
    monkeypatch.setattr(core.ffmpeg, "find_ffmpeg", lambda: None)
    core.ffmpeg._CACHED["key"] = None
    assert client.get("/api/capabilities").get_json()["ffmpeg"] is False
    monkeypatch.setattr(core.ffmpeg, "find_ffmpeg", lambda: "/usr/bin/ffmpeg")
    core.ffmpeg._CACHED["key"] = None
    assert client.get("/api/capabilities").get_json()["ffmpeg"] is True
    core.ffmpeg._CACHED["key"] = None


# ===== 桌面客户端 =====
def test_pick_free_port_skips_occupied():
    from desktop_main import pick_free_port
    import socket
    blocker = socket.socket()
    blocker.bind(("127.0.0.1", 5050))
    blocker.listen(1)
    try:
        port = pick_free_port()
        assert port != 5050
        assert 5051 <= port <= 5059
    finally:
        blocker.close()


def test_pick_free_port_default():
    from desktop_main import pick_free_port
    assert pick_free_port() == 5050


def test_get_db_creates_parent_dirs(monkeypatch):
    """DB路径的多级父目录不存在时，get_db 自动创建（桌面版首次运行场景）"""
    import importlib
    import core.database as cd
    nested = os.path.join(os.path.dirname(os.environ["MUSIC_DB_PATH"]), "deep", "nested", "favorites.db")
    monkeypatch.setenv("MUSIC_DB_PATH", nested)
    importlib.reload(cd)
    try:
        conn = cd.get_db()
        conn.execute("CREATE TABLE IF NOT EXISTS t(x)")
        conn.commit()
        conn.close()
        assert os.path.exists(nested)
    finally:
        monkeypatch.undo()  # 先恢复env再reload，否则DB_PATH固化到嵌套路径污染后续测试
        importlib.reload(cd)  # 恢复默认DB_PATH


# ===== 下载页稳定直链一致性 =====
def test_download_page_assets_consistent(client):
    import sys
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
    from release_assets import ASSETS
    html = client.get("/download").get_data(as_text=True)
    for name in ASSETS:
        assert name in html, f"下载页缺少 {name} 的直链"
    assert "添加到主屏幕" in html  # iOS PWA 局域网引导


# ===== 我的音乐（个人统计，替代全站排行） =====
def test_top_charts_removed(client):
    r = client.get("/api/top-charts")
    assert r.status_code == 404


def test_my_music_top_and_recent(client):
    from core.database import record_play
    dev = {"X-Device-Id": "suitetest0003"}
    uid = "suitetest0003"
    # A 播3次，C 播2次，B 播1次；最后一次播的是A
    record_play("bilibili_BVA1", "歌曲A", "歌手甲", "", user_id=uid)
    record_play("bilibili_BVC1", "歌曲C", "歌手丙", "", user_id=uid)
    record_play("bilibili_BVA1", "歌曲A", "歌手甲", "", user_id=uid)
    record_play("bilibili_BVB1", "歌曲B", "歌手乙", "", user_id=uid)
    record_play("bilibili_BVA1", "歌曲A", "歌手甲", "", user_id=uid)
    r = client.get("/api/my/music", headers=dev)
    assert r.status_code == 200
    d = r.get_json()
    assert [s["id"] for s in d["top"]][:2] == ["bilibili_BVA1", "bilibili_BVC1"]  # 3次>2次>1次
    assert d["top"][0]["plays"] == 3
    assert d["top"][0]["rank"] == 1
    assert d["recent"][0]["id"] == "bilibili_BVA1"  # 最近一次是A
    assert d["recent"][0]["last_played"]


# ===== 静态资源镜像（客户端更新后必须同步） =====
def test_mirror_syncs_changed_and_extras():
    """镜像规则：普通文件覆盖更新+清理多余；用户上传目录(icons/downloads)只补不覆盖"""
    import shutil as _sh
    root = os.path.join(os.path.dirname(os.environ["MUSIC_DB_PATH"]), "mirror")
    src = os.path.join(root, "src")            # 母本根（内含 static/）
    dst = os.path.join(root, "dst")            # 可写 static 目录
    _sh.rmtree(root, ignore_errors=True)
    os.makedirs(os.path.join(src, "static", "js"))
    os.makedirs(os.path.join(src, "static", "icons"))
    os.makedirs(os.path.join(dst, "js"))
    os.makedirs(os.path.join(dst, "icons"))
    open(os.path.join(src, "static", "js", "app.js"), "w").write("new")
    open(os.path.join(src, "static", "icons", "x.png"), "w").write("bundle")
    open(os.path.join(dst, "js", "app.js"), "w").write("old")
    open(os.path.join(dst, "js", "stale.js"), "w").write("z")
    open(os.path.join(dst, "icons", "user.png"), "w").write("user")
    from core import paths
    orig_res, orig_pub = paths.resource_dir, paths.public_static_dir
    paths.resource_dir = lambda: src
    paths.public_static_dir = lambda: dst
    try:
        paths.mirror_static_resources()
    finally:
        paths.resource_dir = orig_res
        paths.public_static_dir = orig_pub
    assert open(os.path.join(dst, "js", "app.js")).read() == "new"      # 更新覆盖
    assert not os.path.exists(os.path.join(dst, "js", "stale.js"))      # 旧文件清理
    assert open(os.path.join(dst, "icons", "user.png")).read() == "user"  # 用户上传不动
    assert os.path.exists(os.path.join(dst, "icons", "x.png"))          # 母本新文件补入


# ===== 数据库层免费化 =====
def test_index_html_scripts_exist():
    """index.html 引用的静态脚本必须真实存在（本地运行不404）"""
    import re
    html = open("web/templates/index.html", encoding="utf-8").read()
    srcs = re.findall(r'src="(/static/[^"]+)"', html)
    assert srcs, "index.html 未引用任何静态脚本"
    for src in srcs:
        path = src.split("?")[0].lstrip("/")  # 允许 ?v=xxx 缓存穿透参数
        assert os.path.exists(path), f"引用的静态文件不存在: {src}"


def test_admin_users_endpoint_removed(client):
    r = client.get("/api/admin/users")
    assert r.status_code == 404


def test_user_auth_tables_gone(client):
    from core.database import get_db
    conn = get_db()
    try:
        tables = [row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
    finally:
        conn.close()
    assert "users" not in tables
    assert "login_attempts" not in tables
    assert "verification_codes" not in tables
    assert "vip" not in tables


# ===== 无网络路径 + 安全 =====
def test_search_empty_query(client):
    # 匿名搜索：空关键词仍400
    r = client.get("/api/search")
    assert r.status_code == 400


def test_security_headers(client):
    r = client.get("/")
    assert r.status_code == 200
    assert r.headers.get("X-Content-Type-Options") == "nosniff"
    assert r.headers.get("X-Frame-Options") == "DENY"
    assert "Content-Security-Policy" in r.headers


def test_sensitive_path_blocked(client):
    r = client.get("/data/favorites.db")
    assert r.status_code == 404
    r = client.get("/.env")
    assert r.status_code == 404


def test_image_proxy_bad_url(client):
    r = client.get("/api/image/proxy")
    assert r.status_code == 400
    r = client.get("/api/image/proxy?url=http://192.168.1.1/x.jpg")
    assert r.status_code == 403


# ===== 设备ID身份（Task 1） =====
def test_device_id_fallback_to_default(client):
    """无 X-Device-Id 头：个人端点 200（落 default 桶），绝不 401"""
    r = client.get("/api/favorites")
    assert r.status_code == 200
    assert "favorites" in r.get_json()


def test_device_id_invalid_falls_back(client):
    """非法设备ID（特殊字符/超长）：不抛异常，回落 default 桶"""
    r = client.get("/api/favorites", headers={"X-Device-Id": "bad id!!<script>"})
    assert r.status_code == 200
    r2 = client.get("/api/favorites", headers={"X-Device-Id": "x" * 100})
    assert r2.status_code == 200


def test_device_id_two_buckets_isolated(client):
    """两个设备ID的收藏互不可见"""
    h1 = {"X-Device-Id": "dev1111111111"}
    h2 = {"X-Device-Id": "dev2222222222"}
    song = {"id": "devtest_s1", "title": "t", "artist": "a"}
    r = client.post("/api/favorites/add", json={"song": song}, headers=h1)
    assert r.status_code == 200 and r.get_json().get("success") is True
    assert len(client.get("/api/favorites", headers=h2).get_json()["favorites"]) == 0
    assert len(client.get("/api/favorites", headers=h1).get_json()["favorites"]) == 1
    # 清理，避免污染后续测试
    client.post("/api/favorites/remove", json={"song_id": "devtest_s1"}, headers=h1)


# ===== 数据库清理 + 认领 default 桶（Task 2） =====
def test_old_db_with_users_table_opens(tmp_path, monkeypatch):
    """旧结构库（含 users/login_attempts/verification_codes）打开不报错"""
    import sqlite3
    from core import database
    old_db = str(tmp_path / "old.db")
    conn = sqlite3.connect(old_db)
    conn.executescript("""
        CREATE TABLE users (id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE sessions (token TEXT PRIMARY KEY, user_id INTEGER NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, expires_at TIMESTAMP NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id));
        CREATE TABLE login_attempts (id INTEGER PRIMARY KEY AUTOINCREMENT,
            identifier TEXT NOT NULL, attempt_time REAL NOT NULL, success INTEGER DEFAULT 0);
        CREATE TABLE verification_codes (id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT NOT NULL,
            code TEXT NOT NULL, expires_at REAL NOT NULL, used INTEGER DEFAULT 0);
        CREATE TABLE favorites (id TEXT PRIMARY KEY, title TEXT NOT NULL, user_id TEXT DEFAULT 'default');
        INSERT INTO users (email, password_hash) VALUES ('old@example.com', 'x');
    """)
    conn.commit(); conn.close()
    monkeypatch.setattr(database, "DB_PATH", old_db)
    database.init_db()  # 不抛异常即可
    # 旧 users/sessions 表虽已不在建表语句里，但 favorites 等业务表仍可用
    conn = database.get_db()
    try:
        n = conn.execute("SELECT COUNT(*) FROM favorites").fetchone()[0]
        assert n >= 0
    finally:
        conn.close()


def test_default_bucket_count_and_claim(client):
    """count_default_bucket / claim_default_bucket：计数、转移、跳过重复、幂等"""
    from core import database
    from core.database import add_favorite, count_default_bucket, claim_default_bucket
    monkey_target = "devclaim00001"
    # 造 default 桶数据（song_id 唯一前缀避免与其他测试冲突）
    add_favorite({"id": "claim_a1", "title": "A1", "artist": "x"}, "default")
    add_favorite({"id": "claim_a2", "title": "A2", "artist": "x"}, "default")
    # 目标设备已有一条同 song_id 收藏 → 转移时应跳过
    add_favorite({"id": "claim_a1", "title": "A1", "artist": "x"}, monkey_target)
    counts = count_default_bucket()
    assert counts["favorites"] >= 1  # claim_a2（claim_a1 已被 target 的 REPLACE 顶掉）
    moved = claim_default_bucket(monkey_target)
    assert moved["favorites"] == 1  # 只有 claim_a2 需要转移
    from core.database import get_favorites
    # 注意：favorites.id 是全局主键 + INSERT OR REPLACE，同 song_id 跨设备只能一行，
    # 所以 target 的 claim_a1 把 default 桶里的顶掉了（既有 schema 行为，非本次改动）
    ids = {f["id"] for f in get_favorites(monkey_target)}
    assert "claim_a2" in ids and "claim_a1" in ids
    # 幂等：default 桶（该前缀）已空
    moved2 = claim_default_bucket("devclaim00002")
    assert moved2["favorites"] == 0
    # 清理
    for sid in ("claim_a1", "claim_a2"):
        database.remove_favorite(sid, monkey_target)


# ===== 登录端点已删除（Task 3/4） =====
def test_user_auth_endpoints_gone(client):
    """用户认证端点已删除；管理员端点保留"""
    for path in ["/api/auth/register", "/api/auth/login", "/api/auth/logout", "/api/auth/status"]:
        r = client.post(path, json={})
        assert r.status_code == 404, path
    r = client.get("/api/auth/verify", json={"token": "x"})
    assert r.status_code == 404
    for path in ["/api/admin/users", "/api/admin/reset-password"]:
        r = client.post(path, json={})
        assert r.status_code == 404, path  # 用户管理端点已删除（Task 4）


def test_admin_endpoints_removed(client):
    """管理后台已整体删除：认证端点一并 404"""
    r = client.post("/api/admin/auth", json={"password": "wrong"})
    assert r.status_code == 404
    r = client.get("/api/admin/check")
    assert r.status_code == 404


# ===== 登录墙已拆除（Task 5） =====
def test_favorites_no_login_needed(client):
    """收藏全端点无头可用（非 401）"""
    h = {"X-Device-Id": "walltest001"}
    song = {"id": "wall_s1", "title": "t", "artist": "a"}
    for r in [client.post("/api/favorites/add", json={"song": song}, headers=h),
              client.get("/api/favorites", headers=h),
              client.post("/api/favorites/remove", json={"song_id": "wall_s1"}, headers=h)]:
        assert r.status_code != 401
        assert r.status_code == 200


def test_download_endpoints_no_login_wall(client):
    """下载端点无头不返回 401（下游可能 5xx/4xx，但绝不是登录墙）"""
    r = client.get("/api/download/prepare?platform=bilibili&song_id=x&title=t")
    assert r.status_code != 401


# ===== 认领 default 桶端点（Task 6） =====
def test_claim_default_endpoints(client):
    from core.database import add_favorite, record_play
    dev = {"X-Device-Id": "claimdev00001"}
    add_favorite({"id": "ep_claim_1", "title": "T1", "artist": "a"}, "default")
    record_play("ep_claim_1", "T1", "a", user_id="default")
    r = client.get("/api/my/claim-default/check", headers=dev)
    assert r.status_code == 200
    data = r.get_json()
    assert data["favorites"] >= 1 and data["total"] >= 1
    r2 = client.post("/api/my/claim-default", headers=dev)
    assert r2.status_code == 200
    assert r2.get_json()["success"] is True
    assert r2.get_json()["transferred"]["favorites"] >= 1
    # 幂等：再认领 transferred 全 0
    r3 = client.post("/api/my/claim-default", headers=dev)
    t = r3.get_json()["transferred"]
    assert t["favorites"] == 0 and t["playlists"] == 0 and t["play_stats"] == 0


# ===== B-1 个人歌单 =====
def test_playlist_crud_and_isolation(client):
    devA = {"X-Device-Id": "playlistdevA1"}
    devB = {"X-Device-Id": "playlistdevB1"}
    # 建歌单
    r = client.post("/api/playlists", json={"name": "我的歌单"}, headers=devA)
    assert r.status_code == 200 and r.get_json()["success"] is True
    pid = r.get_json()["id"]
    # 加歌
    song = {"id": "bilibili_BV1pl001", "title": "T", "artist": "a",
            "cover_url": "", "duration": 100}
    r = client.post("/api/playlists/add", json={"id": pid, "song": song}, headers=devA)
    assert r.get_json()["success"] is True
    # 改名
    r = client.post("/api/playlists/rename", json={"id": pid, "name": "新名字"}, headers=devA)
    assert r.get_json()["success"] is True
    # 列表见 song_count=1
    r = client.get("/api/playlists", headers=devA)
    pls = r.get_json()["playlists"]
    assert any(p["id"] == pid and p["name"] == "新名字" and p["song_count"] == 1 for p in pls)
    # 设备B看不到
    r = client.get("/api/playlists", headers=devB)
    assert all(p["id"] != pid for p in r.get_json()["playlists"])
    # 越权 add 404
    r = client.post("/api/playlists/add", json={"id": pid, "song": song}, headers=devB)
    assert r.status_code == 404
    # 详情 + 排序 + 移除 + 删除
    r = client.get(f"/api/playlists/{pid}", headers=devA)
    assert r.get_json()["songs"][0]["song_id"] == "bilibili_BV1pl001"
    r = client.post("/api/playlists/reorder", json={"id": pid, "positions": ["bilibili_BV1pl001"]}, headers=devA)
    assert r.get_json()["success"] is True
    r = client.post("/api/playlists/remove", json={"id": pid, "song_id": "bilibili_BV1pl001"}, headers=devA)
    assert r.get_json()["success"] is True
    r = client.post("/api/playlists/delete", json={"id": pid}, headers=devA)
    assert r.get_json()["success"] is True


# ===== B-2 歌词 =====
def test_lyrics_endpoint_cache_and_net(client, monkeypatch):
    import routes.lyrics as rl
    import sources.bilibili as blib
    fixed = [{"time": 12.5, "text": "第一句"}, {"time": 18.0, "text": "第二句"}]
    monkeypatch.setattr(blib, "get_lyrics_multi", lambda a, t, duration=None: fixed)
    # 缓存未命中 → 网络源，且回写缓存
    r = client.get("/api/lyrics?song_id=bilibili_BV1lyric1&artist=甲&title=歌")
    assert r.status_code == 200
    d = r.get_json()
    assert d["success"] is True
    assert d["lyrics"] == fixed
    assert d["source"] in ("netease", "qq", "bilibili")
    # 再查 → 命中缓存
    r2 = client.get("/api/lyrics?song_id=bilibili_BV1lyric1&artist=甲&title=歌")
    d2 = r2.get_json()
    assert d2["success"] is True and d2["lyrics"] == fixed and d2["source"] == "cache"
    # 无歌词 → success False 但 HTTP 200
    monkeypatch.setattr(blib, "get_lyrics_multi", lambda a, t, duration=None: [])
    r3 = client.get("/api/lyrics?song_id=bilibili_BV1lyricNONE&artist=乙&title=曲")
    assert r3.status_code == 200
    d3 = r3.get_json()
    assert d3["success"] is False and d3.get("msg")


def test_my_stats_summary_and_extended_music(client):
    """B-3: /api/my/stats/summary 汇总数字正确；/api/my/music 追加 total_plays/duration/top_artists（向后兼容）"""
    from core.database import record_play
    dev = {"X-Device-Id": "statsdev00001"}
    uid = "statsdev00001"
    # 总播放次数 = 4；时长求和 = 10+20+30 = 60；top artists: 甲2次, 乙1次, 丙1次
    record_play("bilibili_SA1", "歌A", "歌手甲", "", duration=10.0, user_id=uid)
    record_play("bilibili_SB1", "歌B", "歌手乙", "", duration=20.0, user_id=uid)
    record_play("bilibili_SC1", "歌C", "歌手丙", "", duration=30.0, user_id=uid)
    record_play("bilibili_SA1", "歌A", "歌手甲", "", duration=10.0, user_id=uid)
    r = client.get("/api/my/stats/summary", headers=dev)
    assert r.status_code == 200
    d = r.get_json()
    assert d["total_plays"] == 4
    assert d["total_duration_sec"] == 70.0
    assert d["top_artists"][0]["artist"] == "歌手甲"
    assert d["top_artists"][0]["plays"] == 2
    assert len(d["top_artists"]) <= 5
    assert "d7" in d["trends"] and "d30" in d["trends"]
    # /api/my/music 向后兼容：原有 top/recent 仍在，且新增三字段
    r2 = client.get("/api/my/music", headers=dev)
    assert r2.status_code == 200
    d2 = r2.get_json()
    assert "top" in d2 and "recent" in d2
    assert d2["total_plays"] == 4
    assert d2["total_duration_sec"] == 70.0
    assert any(a["artist"] == "歌手甲" for a in d2["top_artists"])


def test_search_suggest_and_hot(client):
    """B-4: /api/search/suggest 返回补全词（历史+hot前缀匹配，空回退[]）；/api/search/hot 基于 play_stats 全站聚合 top10"""
    from core.database import record_play
    from routes import search as rsearch
    # 造全站播放历史：歌手甲、歌手乙各若干次
    record_play("bilibili_HOT1", "歌A", "歌手甲", "", user_id="hotdev001")
    record_play("bilibili_HOT2", "歌B", "歌手甲", "", user_id="hotdev001")
    record_play("bilibili_HOT3", "歌C", "歌手乙", "", user_id="hotdev001")
    r = client.get("/api/search/hot")
    assert r.status_code == 200
    d = r.get_json()
    assert d["total"] > 0  # 全站聚合可查
    assert any(s["artist"] == "歌手甲" for s in d["hot"])
    # suggest：无历史、无匹配时回退 []
    r2 = client.get("/api/search/suggest?q=zzz_nomatch_xyz")
    assert r2.status_code == 200
    d2 = r2.get_json()
    assert d2.get("suggestions") == []
    # suggest：命中历史词前缀（复用历史词表）
    r3 = client.get("/api/search/suggest?q=歌")
    assert r3.status_code == 200
    assert r3.get_json().get("suggestions") is not None


def test_download_format_and_quality(client):
    """B-8: /api/download/format 返回格式枚举；/api/download/info 返回时长/尺寸信息"""
    r = client.get("/api/download/format")
    assert r.status_code == 200
    d = r.get_json()
    assert d["formats"] and "mp3" in [f["id"] for f in d["formats"]]
    assert d["qualities"] and "128k" in [q["id"] for q in d["qualities"]]
    r2 = client.get("/api/download/info?song_id=bilibili_TEST1")
    assert r2.status_code == 200
    # info 可能因外网不可用而失败，但端点必须存在且返回 JSON
    assert isinstance(r2.get_json(), dict)


def test_related_songs_from_play_stats(client):
    """B-8: /api/related 基于 play_stats 同歌手聚合 top + 标题关键词匹配，排除自身，≤10，无结果回 []"""
    from core.database import record_play
    dev = "reldev001"
    # 目标歌：歌手甲
    record_play("bilibili_REL_T", "青花瓷", "歌手甲", "", user_id=dev)
    # 同歌手两首（应命中）
    record_play("bilibili_REL_A", "东风破", "歌手甲", "", user_id=dev)
    record_play("bilibili_REL_B", "菊花台", "歌手甲", "", user_id=dev)
    # 不同歌手（仅靠关键词不应盖过同歌手，且不含目标自身）
    record_play("bilibili_REL_C", "夜曲", "歌手乙", "", user_id=dev)
    r = client.get("/api/related?song_id=bilibili_REL_T")
    assert r.status_code == 200
    d = r.get_json()
    songs = d.get("songs", d if isinstance(d, list) else [])
    ids = [s["song_id"] for s in songs]
    assert "bilibili_REL_T" not in ids  # 排除自身
    assert "bilibili_REL_A" in ids and "bilibili_REL_B" in ids  # 同歌手命中
    assert len(songs) <= 10
    # 未知歌曲 → 空列表
    r2 = client.get("/api/related?song_id=bilibili_UNKNOWN_XYZ")
    assert r2.status_code == 200
    d2 = r2.get_json()
    assert (d2.get("songs") if isinstance(d2, dict) else d2) == []


def test_download_records_api(client):
    """B-9: download_records 表 CRUD + 设备隔离：插入→列表可见→单删→清空"""
    from core.database import add_download_record, get_download_records, delete_download_record, clear_download_records
    rid = add_download_record("dldev001", "bilibili_DL1", "歌DL1", "歌手甲", "mp3", 12345, "done")
    assert isinstance(rid, int) and rid > 0
    rows = get_download_records("dldev001")
    assert any(r["id"] == rid and r["song_id"] == "bilibili_DL1" and r["type"] == "mp3" for r in rows)
    # 设备隔离
    assert get_download_records("dldev_OTHER") == [] or all(r["device_id"] != "dldev001" for r in get_download_records("dldev_OTHER"))
    # 单删
    assert delete_download_record(rid, "dldev001") is True
    assert not any(r["id"] == rid for r in get_download_records("dldev001"))
    # 清空
    add_download_record("dldev001", "bilibili_DL2", "歌DL2", "歌手乙", "mp4", 0, "done")
    add_download_record("dldev001", "bilibili_DL3", "歌DL3", "歌手丙", "mp3", 0, "done")
    n = clear_download_records("dldev001")
    assert n >= 2
    assert get_download_records("dldev001") == []
    # HTTP 端点存在且 200（带设备ID头）
    r = client.get("/api/my/downloads", headers={"X-Device-Id": "dldev001"})
    assert r.status_code == 200
    assert isinstance(r.get_json().get("records"), list)


def test_mp4_prepare_records_download(client, monkeypatch):
    """B-9: MP4 异步下载（prepare→status→file）也要写下载记录；并发计数必须真实增减（此前只有 -= 没有 +=）"""
    from routes import downloads as rd
    import sources.bilibili as bili
    import tempfile, os, subprocess, threading, time

    # 桩：B站解析返回可下载地址；下载流直接给本地字节，不走网络、不跑真 ffmpeg
    tmpdir = tempfile.mkdtemp(prefix="mp4rec_")
    monkeypatch.setattr(rd, "MP4_TMP_DIR", tmpdir, raising=False)

    class _Resp:
        status_code = 200
        headers = {"Content-Length": "4096"}
        def __init__(self, is_v): self._is_v = is_v
        def iter_content(self, n): yield bytes(4096 if self._is_v else 2048)
    class _Sess:
        headers = {}
        def get(self, url, timeout=None, stream=None): return _Resp("video" in url)
    monkeypatch.setattr(bili, "get_bilibili_video", lambda sid, want_both=False: {
        "durl_video": "http://cdn/video", "dash_audio": "http://cdn/audio"})
    monkeypatch.setattr(bili, "_make_session", lambda: _Sess())

    seen_active = []           # 任务期间采样到的并发计数
    def fake_run(cmd, **kw):
        seen_active.append(rd._PREPARE_ACTIVE)
        out = cmd[cmd.index("-movflags") - 3] if "-movflags" in cmd else cmd[-1]  # 合并命令里输出路径是最后一个
        out = cmd[-1]
        with open(out, "wb") as f:
            f.write(bytes(8192))
        return type("R", (), {"returncode": 0})()
    monkeypatch.setattr(subprocess, "run", fake_run)
    # 走合并路径（并发计数在 fake_run 里采样）；无 ffmpeg 时会直接用 durl 单文件流
    import core.ffmpeg as _cff
    monkeypatch.setattr(_cff, "find_ffmpeg", lambda: "/fake/ffmpeg")
    _cff._CACHED["key"] = None

    dev = "mp4recdev001"
    before = rd._PREPARE_ACTIVE
    r = client.post("/api/download/prepare?platform=bilibili&song_id=bilibili_MP4A&title=歌MP4A", headers={"X-Device-Id": dev})
    assert r.status_code == 200, r.get_json()
    task_id = r.get_json()["task_id"]
    st = None
    file_token = None
    for _ in range(200):
        s = client.get("/api/download/status?task_id=" + task_id, headers={"X-Device-Id": dev})
        status_data = s.get_json()
        st = status_data.get("status")
        file_token = status_data.get("file_token")
        if st in ("ready", "error"):
            break
        time.sleep(0.05)
    assert st == "ready" and file_token, st
    f = client.get("/api/download/file?task_id=" + task_id, headers={"X-Device-Id": dev})
    assert f.status_code == 200
    # 移动端 DownloadManager 不会携带 WebView 的设备头，文件 token 必须允许授权下载。
    mobile_file = client.get("/api/download/file?task_id=%s&file_token=%s" % (task_id, file_token))
    assert mobile_file.status_code == 200
    # 记录在文件端点被请求时写入（浏览器用 <a> 直接触发该端点，这是唯一可靠的成功点）
    from core.database import get_download_records
    recs = get_download_records(dev)
    assert any(x["song_id"] == "bilibili_MP4A" and x["type"] == "mp4" for x in recs), recs
    # 并发计数：任务运行期间应为 before+1，结束后回到 before
    assert seen_active and all(v == before + 1 for v in seen_active), seen_active
    time.sleep(0.2)
    assert rd._PREPARE_ACTIVE == before, rd._PREPARE_ACTIVE

def test_download_record_timestamp_is_local_time():
    """B-9: 下载记录时间应为本地时间（与 play_stats.played_at 一致），而非 SQLite CURRENT_TIMESTAMP 的 UTC。
    在非 UTC 时区上，UTC 与本地时间至少相差一个整小时；本机为 UTC+8。"""
    import datetime
    from core.database import add_download_record, get_download_records
    rid = add_download_record("tsdev001", "bilibili_TS1", "歌TS", "歌手", "mp3", 1, "done")
    rec = next(r for r in get_download_records("tsdev001") if r["id"] == rid)
    now_local = datetime.datetime.now()
    # 记录时间与"此刻本地时间"相差应远小于 1 小时（若存的是 UTC，在 UTC+8 会差 8 小时）
    ts = datetime.datetime.fromisoformat(str(rec["created_at"]).replace("T", " ")[:19])
    delta = abs((now_local - ts).total_seconds())
    assert delta < 600, "created_at=%s now_local=%s diff=%.0fs（应为本地时间）" % (rec["created_at"], now_local, delta)

def test_qq_lyrics_uses_live_search_endpoint(monkeypatch):
    """回归：QQ 歌词源曾使用已下线的 client_search_cp（2026-12-26 实测 HTTP 500），静默返回空。
    QQ 歌词必须走当前可用的搜索接口 u.y.qq.com/cgi-bin/musicu.fcg（music.search.SearchCgiService）。"""
    import json as _json
    import sources.bilibili as blib
    calls = []

    class _Resp:
        def __init__(self, body, status=200):
            self._body, self.status_code, self.text = body, status, body

        def json(self):
            return _json.loads(self._body)

    search_body = _json.dumps({
        "code": 0,
        "req": {"code": 0, "data": {"body": {"item_song": [
            {"id": 1, "mid": "SONGMID01", "name": "晴天", "singer": [{"id": 1, "name": "周杰伦"}]}]}}},
    })
    lyric_body = _json.dumps({"retcode": 0, "code": 0, "lyric": "[00:00.00]测试歌词\n[00:05.00]第二行"})

    def fake_get(url, params=None, headers=None, timeout=None, **kw):
        calls.append(url)
        if "client_search_cp" in url:
            return _Resp("", 500)                      # 旧接口：已下线
        if "musicu.fcg" in url:
            return _Resp(search_body)
        if "fcg_query_lyric_new" in url:
            return _Resp(lyric_body)
        return _Resp("{}", 404)

    import requests as _requests
    monkeypatch.setattr(_requests, "get", fake_get)
    lyrics = blib.get_lyrics_from_qq("周杰伦", "晴天")
    assert not any("client_search_cp" in u for u in calls), "仍在调用已下线的旧接口: %s" % calls
    assert any("musicu.fcg" in u for u in calls), "未使用新搜索接口: %s" % calls
    assert lyrics, "QQ 歌词应能取到"
    assert lyrics[0].get("text") == "测试歌词", lyrics
