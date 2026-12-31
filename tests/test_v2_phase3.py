# -*- coding: utf-8 -*-
"""v2.0.0 Phase 3：跨端导出/导入（F6）+ 离线缓存管理（B-11）。"""
import io as _io
import os
import tempfile
import time

import pytest  # noqa: E402

from app import app  # noqa: E402  （conftest 已先设 MUSIC_DB_PATH）


@pytest.fixture
def client():
    """每个测试用干净桶：清掉本测试用的三个设备（共享 DB，防跨测试残留）。"""
    from core.database import get_db
    conn = get_db()
    try:
        for dev in (DEV_A, DEV_B, DEV_C):
            for tbl in ("favorites", "play_stats", "playlists", "song_notes", "song_tags"):
                try:
                    conn.execute(f"DELETE FROM {tbl} WHERE user_id=?", (dev,))
                except Exception:
                    pass
            # 歌单删除需连带删歌（playlist_songs 无 user_id）
            try:
                pids = [r[0] for r in conn.execute("SELECT id FROM playlists WHERE user_id=?", (dev,)).fetchall()]
                for pid in pids:
                    conn.execute("DELETE FROM playlist_songs WHERE playlist_id=?", (pid,))
            except Exception:
                pass
        conn.commit()
    finally:
        conn.close()
    return app.test_client()


DEV_A = "devA-phase3-0001"
DEV_B = "devB-phase3-0002"
DEV_C = "devC-phase3-0003"


def _h(dev):
    return {"X-Device-Id": dev}


def _fav(client, dev, song_id, title="歌", artist="手"):
    return client.post("/api/favorites/add", json={"song_id": song_id, "title": title, "artist": artist}, headers=_h(dev))


def _play(client, dev, song_id, title="歌", artist="手"):
    """直接写播放记录（/api/player/state 只是状态查询，不是记播放入口）。"""
    from core.database import record_play
    record_play(song_id, title, artist, user_id=dev)


# ---------------------------------------------------------------------------
# F6 导出 / 导入
# ---------------------------------------------------------------------------
def test_export_json_shape_and_bucket(client):
    _fav(client, DEV_A, "bilibili_BVp3a1", "夜曲", "周杰伦")
    _fav(client, DEV_A, "netease_1001", "晴天", "周杰伦")
    pl = client.post("/api/playlists", json={"name": "我的夜曲"}, headers=_h(DEV_A)).get_json()
    pid = pl.get("id") or pl.get("playlist_id")
    assert pid
    for sid, t in [("bilibili_BVp3a1", "夜曲"), ("netease_1001", "晴天")]:
        client.post("/api/playlists/add", json={"id": pid, "song": {"id": sid, "title": t, "artist": "周杰伦"}}, headers=_h(DEV_A))
    _play(client, DEV_A, "bilibili_BVp3a1", "夜曲")
    _play(client, DEV_A, "netease_1001", "晴天")
    _play(client, DEV_A, "bilibili_BVp3a2", "稻香")

    r = client.get("/api/v1/export?format=json", headers=_h(DEV_A))
    assert r.status_code == 200
    d = r.get_json()
    assert d["version"] == 1 and d["exported_at"]
    assert d["device_id"] == DEV_A
    assert len(d["favorites"]) == 2
    assert len(d["playlists"]) == 1 and d["playlists"][0]["name"] == "我的夜曲"
    assert len(d["playlists"][0]["songs"]) == 2
    assert len(d["play_stats"]) == 3


def test_export_no_cross_device_leak(client):
    _fav(client, DEV_B, "bilibili_BVp3b1", "B歌", "B手")
    _play(client, DEV_B, "bilibili_BVp3b1", "B歌")
    _fav(client, DEV_A, "bilibili_BVp3a1", "A歌", "A手")

    # 无头 → default 桶，不含 B
    r = client.get("/api/v1/export?format=json")
    ids = [f["id"] for f in r.get_json()["favorites"]]
    assert "bilibili_BVp3b1" not in ids

    # 带 B 头 → 不含 A
    r = client.get("/api/v1/export?format=json", headers=_h(DEV_B))
    ids = [f["id"] for f in r.get_json()["favorites"]]
    assert "bilibili_BVp3b1" in ids and "bilibili_BVp3a1" not in ids


def test_import_json_merge_dedupe(client):
    _fav(client, DEV_A, "bilibili_BVp3a1", "夜曲", "周杰伦")
    pl = client.post("/api/playlists", json={"name": "导入歌单"}, headers=_h(DEV_A)).get_json()
    pid = pl.get("id") or pl.get("playlist_id")
    client.post("/api/playlists/add", json={"id": pid, "song": {"id": "bilibili_BVp3a1", "title": "夜曲", "artist": "周杰伦"}}, headers=_h(DEV_A))
    data = client.get("/api/v1/export?format=json", headers=_h(DEV_A)).get_json()

    # 同设备再导入一次 → 全部 skip
    r = client.post("/api/v1/import", json=data, headers=_h(DEV_A))
    assert r.status_code == 200
    assert r.get_json()["imported"]["favorites"] == 0
    assert r.get_json()["skipped"] >= 1

    # 设备 C 导入同一份 → 数据出现在 C 桶
    r = client.post("/api/v1/import", json=data, headers=_h(DEV_C))
    assert r.status_code == 200
    assert r.get_json()["imported"]["favorites"] == 1
    c_favs = client.get("/api/favorites", headers=_h(DEV_C)).get_json()["favorites"]
    assert [f["id"] for f in c_favs] == ["bilibili_BVp3a1"]
    # 歌单按 name 合并，不重复建
    c_pls = client.get("/api/playlists", headers=_h(DEV_C)).get_json()
    lists = c_pls.get("playlists") or c_pls.get("lists") or []
    same = [p for p in lists if p.get("name") == "导入歌单"]
    assert len(same) == 1
    # 再导一次 → 歌单不重复、歌不重复
    client.post("/api/v1/import", json=data, headers=_h(DEV_C))
    lists2 = client.get("/api/playlists", headers=_h(DEV_C)).get_json()
    lists2 = lists2.get("playlists") or lists2.get("lists") or []
    assert len([p for p in lists2 if p.get("name") == "导入歌单"]) == 1


def test_import_platform_prefix_normalized(client):
    payload = {
        "version": 1,
        "favorites": [{"id": "25906124", "title": "夜曲", "artist": "周杰伦", "platform": "netease"}],
        "playlists": [],
        "play_stats": [],
    }
    r = client.post("/api/v1/import", json=payload, headers=_h(DEV_C))
    assert r.status_code == 200
    favs = client.get("/api/favorites", headers=_h(DEV_C)).get_json()["favorites"]
    assert favs[0]["id"] == "netease_25906124"

    # 同首歌再给规范 id 导入 → 不重复
    payload2 = {
        "version": 1,
        "favorites": [{"id": "netease_25906124", "title": "夜曲", "artist": "周杰伦", "platform": "netease"}],
        "playlists": [], "play_stats": [],
    }
    client.post("/api/v1/import", json=payload2, headers=_h(DEV_C))
    favs = client.get("/api/favorites", headers=_h(DEV_C)).get_json()["favorites"]
    assert len([f for f in favs if f["id"] == "netease_25906124"]) == 1


def test_export_m3u_roundtrip(client):
    _fav(client, DEV_A, "bilibili_BVp3a1", "夜曲", "周杰伦")
    r = client.get("/api/v1/export?format=m3u", headers=_h(DEV_A))
    assert r.status_code == 200
    assert "mpegurl" in (r.headers.get("Content-Type") or "")
    m3u = r.data

    r2 = client.post("/api/v1/import", data={"file": (_io.BytesIO(m3u), "list.m3u")},
                     content_type="multipart/form-data", headers=_h(DEV_C))
    assert r2.status_code == 200
    assert r2.get_json()["imported"]["favorites"] >= 1


def test_import_rejects_oversize_and_bad_json(client):
    r = client.post("/api/v1/import", data=b"x" * (5 * 1024 * 1024 + 10),
                    content_type="application/json", headers=_h(DEV_A))
    assert r.status_code == 400
    r2 = client.post("/api/v1/import", data="not json at all", content_type="text/plain", headers=_h(DEV_A))
    assert r2.status_code == 400


# ---------------------------------------------------------------------------
# B-11 离线缓存管理
# ---------------------------------------------------------------------------
def test_cache_list_and_total(client, monkeypatch):
    import routes.downloads as rd
    with tempfile.TemporaryDirectory() as td:
        monkeypatch.setattr(rd, "MP4_TMP_DIR", td)
        monkeypatch.setattr(rd, "_mp4_tasks", {})
        open(os.path.join(td, "a.mp4"), "wb").write(b"x" * 100)
        open(os.path.join(td, "b.mp3"), "wb").write(b"y" * 200)
        r = client.get("/api/my/cache")
        assert r.status_code == 200
        d = r.get_json()
        assert d["count"] == 2 and d["total_bytes"] == 300
        assert {f["name"] for f in d["files"]} == {"a.mp4", "b.mp3"}


def test_cache_clear_skips_active_tasks(client, monkeypatch):
    import routes.downloads as rd
    with tempfile.TemporaryDirectory() as td:
        monkeypatch.setattr(rd, "MP4_TMP_DIR", td)
        active = os.path.join(td, "active.mp4")
        other = os.path.join(td, "other.mp4")
        open(active, "wb").write(b"a")
        open(other, "wb").write(b"b")
        monkeypatch.setattr(rd, "_mp4_tasks", {"t1": {"status": "ready", "path": active}})
        r = client.post("/api/my/cache/clear")
        assert r.status_code == 200
        d = r.get_json()
        assert d["ok"] is True and d["deleted"] == 1 and d["skipped"] == 1
        assert os.path.exists(active) and not os.path.exists(other)


def test_cache_clear_oserror_tolerated(client, monkeypatch):
    import routes.downloads as rd
    with tempfile.TemporaryDirectory() as td:
        monkeypatch.setattr(rd, "MP4_TMP_DIR", td)
        monkeypatch.setattr(rd, "_mp4_tasks", {})
        open(os.path.join(td, "x.mp4"), "wb").write(b"x")
        real_unlink = os.unlink
        calls = {"n": 0}
        def flaky(p, *a, **k):
            calls["n"] += 1
            if calls["n"] == 1:
                raise OSError("busy")
            return real_unlink(p, *a, **k)
        monkeypatch.setattr(os, "unlink", flaky)
        r = client.post("/api/my/cache/clear")
        monkeypatch.setattr(os, "unlink", real_unlink)
        assert r.status_code == 200 and r.get_json()["ok"] is True
        assert r.get_json()["skipped"] >= 1


def test_cache_endpoints_anonymous(client):
    assert client.get("/api/my/cache").status_code == 200
    assert client.post("/api/my/cache/clear").status_code == 200


# ---------------------------------------------------------------------------
# 一键清空
# ---------------------------------------------------------------------------
def test_clear_each_domain(client):
    _fav(client, DEV_A, "bilibili_BVcl1", "a", "b")
    _fav(client, DEV_A, "bilibili_BVcl2", "a", "b")
    _play(client, DEV_A, "bilibili_BVcl1", "a", "b")
    pl = client.post("/api/playlists", json={"name": "待清"}, headers=_h(DEV_A)).get_json()
    pid = pl.get("id") or pl.get("playlist_id")
    client.post("/api/playlists/add", json={"id": pid, "song": {"id": "bilibili_BVcl1", "title": "a"}}, headers=_h(DEV_A))
    client.post("/api/my/notes", json={"song_id": "bilibili_BVcl1", "note": "n"}, headers=_h(DEV_A))
    client.post("/api/my/tags", json={"song_id": "bilibili_BVcl1", "tag": "t"}, headers=_h(DEV_A))
    # 另一个设备的数据不受影响
    _fav(client, DEV_B, "bilibili_BVclB", "B", "B")

    r = client.post("/api/v1/clear", json={"what": "favorites"}, headers=_h(DEV_A))
    assert r.status_code == 200 and r.get_json()["cleared"]["favorites"] == 2
    assert client.get("/api/favorites", headers=_h(DEV_A)).get_json()["favorites"] == []
    assert len(client.get("/api/favorites", headers=_h(DEV_B)).get_json()["favorites"]) == 1

    r = client.post("/api/v1/clear", json={"what": "all"}, headers=_h(DEV_A))
    assert r.status_code == 200
    cleared = r.get_json()["cleared"]
    assert cleared["playlists"] == 1 and cleared["history"] == 1 and cleared["notes"] == 1 and cleared["tags"] == 1
    assert client.get("/api/playlists", headers=_h(DEV_A)).get_json() in ({"playlists": []}, {"lists": []}, [])
    assert client.get("/api/my/tags?song_id=bilibili_BVcl1", headers=_h(DEV_A)).get_json()["tags"] == []


def test_clear_unknown_target(client):
    r = client.post("/api/v1/clear", json={"what": "everything!!"}, headers=_h(DEV_A))
    assert r.status_code == 400


# ---------------------------------------------------------------------------
# T-I 每日推荐：绝不推荐听过的 / 收藏的；不够时用同歌手搜索补新歌
# ---------------------------------------------------------------------------
def test_recommend_never_suggests_heard_songs(client, monkeypatch):
    from core.database import record_play
    uid = "devRec-0001"
    # 用户听过 夜曲、晴天（周杰伦）；另一个人播过 周杰伦 的稻香、七里香 → 本地池能推这两首
    record_play("bilibili_BVrec1", "夜曲", "周杰伦", user_id=uid)
    record_play("bilibili_BVrec2", "晴天", "周杰伦", user_id=uid)
    record_play("bilibili_BVrec3", "稻香", "周杰伦", user_id="other-dev-1")
    record_play("bilibili_BVrec4", "七里香", "周杰伦", user_id="other-dev-2")
    # 搜索扩展关闭（monkeypatch 为不返回）→ 只测本地池
    import routes.search as rs
    monkeypatch.setattr(rs, "_extend_recommend_via_search", lambda songs, u, l: songs)
    r = client.get("/api/daily-recommend?limit=10", headers={"X-Device-Id": uid})
    assert r.status_code == 200
    ids = [s["id"] for s in r.get_json()["songs"]]
    assert "bilibili_BVrec1" not in ids and "bilibili_BVrec2" not in ids, "听过的歌不能出现在推荐里"
    assert "bilibili_BVrec3" in ids and "bilibili_BVrec4" in ids


def test_recommend_extends_via_search_excluding_heard(client, monkeypatch):
    from core.database import record_play, add_favorite
    uid = "devRec-0002"
    record_play("bilibili_BVrecA", "夜曲", "周杰伦", user_id=uid)
    add_favorite({"id": "bilibili_BVrecF", "title": "收藏的歌", "artist": "周杰伦"}, uid)
    import routes.search as rs
    fake_results = [
        {"id": "bilibili_BVnew1", "title": "新歌1", "artist": "周杰伦", "platform": "bilibili"},
        {"id": "bilibili_BVrecA", "title": "夜曲", "artist": "周杰伦", "platform": "bilibili"},   # 听过
        {"id": "bilibili_BVrecF", "title": "收藏的歌", "artist": "周杰伦", "platform": "bilibili"},  # 收藏的
        {"id": "netease_99", "title": "别人的歌", "artist": "路人甲", "platform": "netease"},      # 不是这位歌手
    ]
    monkeypatch.setattr(rs, "_extend_recommend_via_search", rs._extend_recommend_via_search)
    import core.aggregator as agg
    monkeypatch.setattr(agg, "search_all", lambda q, limit=20: {"results": fake_results, "total": len(fake_results)})
    r = client.get("/api/daily-recommend?limit=10", headers={"X-Device-Id": uid})
    ids = [s["id"] for s in r.get_json()["songs"]]
    assert "bilibili_BVnew1" in ids
    assert "bilibili_BVrecA" not in ids and "bilibili_BVrecF" not in ids and "netease_99" not in ids


# ---------------------------------------------------------------------------
# T-G 无限滚动：/api/search 支持 page，各源透传；has_more 正确
# ---------------------------------------------------------------------------
def test_search_page_passthrough_and_has_more(client, monkeypatch):
    import core.aggregator as agg
    calls = []
    def fake_search_all(query, limit=20, page=1):
        calls.append((query, limit, page))
        # 第 1、2 页满页，第 3 页只有 1 条
        if page < 3:
            return {"results": [{"id": f"bilibili_BVp{page}_{i}", "title": f"s{page}-{i}", "artist": "a"} for i in range(limit)],
                    "total": limit, "has_more": True, "page": page}
        return {"results": [{"id": "bilibili_BVp3_0", "title": "last", "artist": "a"}], "total": 1, "has_more": False, "page": page}
    monkeypatch.setattr(agg, "search_all", fake_search_all)
    import routes.search as rs
    # 路由模块级 from core.aggregator import search_all → 要 patch 路由里的名字
    monkeypatch.setattr(rs, "search_all", fake_search_all)
    monkeypatch.setattr(rs, "_filter_playable_songs", lambda songs, target_limit, max_workers: songs[:target_limit])
    monkeypatch.setattr(rs, "enrich_covers", lambda songs, max_workers: None)
    r1 = client.get("/api/search?q=夜曲&page=1&limit=5")
    assert r1.status_code == 200 and r1.get_json()["page"] == 1 and r1.get_json()["has_more"] is True
    r2 = client.get("/api/search?q=夜曲&page=2&limit=5")
    assert r2.get_json()["page"] == 2
    r3 = client.get("/api/search?q=夜曲&page=3&limit=5")
    assert r3.get_json()["has_more"] is False
    assert [c[2] for c in calls] == [1, 2, 3]


def test_search_has_more_computed_in_aggregator(monkeypatch):
    import core.aggregator as agg
    class Src:
        name = "fake"; display_name = "fake"
        def search(self, q, limit=10, page=1):
            return [{"id": f"f_{page}_{i}", "title": f"t{i}", "artist": "a"} for i in range(limit)]
    class SrcShort:
        name = "short"; display_name = "short"
        def search(self, q, limit=10, page=1):
            return [{"id": f"s_{page}_{i}", "title": f"x{i}", "artist": "b"} for i in range(2)]
    monkeypatch.setattr(agg, "get_providers", lambda enabled_only=True: [Src()])
    full = agg.search_all("q", 5, 1)
    assert full["has_more"] is True and full["page"] == 1
    monkeypatch.setattr(agg, "get_providers", lambda enabled_only=True: [SrcShort()])
    short = agg.search_all("q", 5, 2)
    assert short["has_more"] is False and short["page"] == 2


# ---------------------------------------------------------------------------
# 搜索无缓存：每次都真搜（切换音源后立即生效）
# ---------------------------------------------------------------------------
def test_search_has_no_result_cache(client, monkeypatch):
    import routes.search as rs
    calls = []
    def fake(q, limit=20, page=1):
        calls.append(q)
        return {"results": [{"id": f"bilibili_BVnc{len(calls)}", "title": "t", "artist": "a", "platform": "bilibili"}],
                "total": 1, "has_more": False, "page": page}
    monkeypatch.setattr(rs, "search_all", fake)
    monkeypatch.setattr(rs, "_filter_playable_songs", lambda songs, target_limit, max_workers: songs)
    monkeypatch.setattr(rs, "enrich_covers", lambda songs, max_workers: None)
    r1 = client.get("/api/search?q=夜曲").get_json()
    r2 = client.get("/api/search?q=夜曲").get_json()
    assert len(calls) == 2, "两次相同搜索必须都真实执行"
    assert r1["results"][0]["id"] != r2["results"][0]["id"]
    assert "cached" not in r1 and "cached" not in r2
    assert not hasattr(rs, "_SEARCH_RESULT_CACHE")


# ---------------------------------------------------------------------------
# v2.0.2：ffmpeg 定位 + 打包版开放下载 + MP4 无 ffmpeg 走 durl
# ---------------------------------------------------------------------------
def test_ffmpeg_env_override(monkeypatch, tmp_path):
    import core.ffmpeg as cf
    fake = tmp_path / "ffmpeg.exe"
    fake.write_bytes(b"MZ")
    monkeypatch.setenv("MUSIC_FFMPEG_PATH", str(fake))
    cf._CACHED["key"] = None
    assert cf.find_ffmpeg() == str(fake)
    monkeypatch.delenv("MUSIC_FFMPEG_PATH")
    cf._CACHED["key"] = None


def test_ffmpeg_none_when_absent(monkeypatch):
    """所有来源都没有时 → None。CI 装了 imageio-ffmpeg，所以要把它的 import 也挡掉。"""
    import builtins, sys
    import core.ffmpeg as cf
    monkeypatch.setattr(cf, "_bundled_candidates", lambda: [])
    monkeypatch.setattr(cf.shutil, "which", lambda n: None)
    monkeypatch.delenv("MUSIC_FFMPEG_PATH", raising=False)
    monkeypatch.delenv("FFMPEG_BINARY", raising=False)
    sys.modules.pop("imageio_ffmpeg", None)
    real_import = builtins.__import__
    def no_imageio(name, *a, **k):
        if name.startswith("imageio_ffmpeg"):
            raise ImportError("blocked for test")
        return real_import(name, *a, **k)
    monkeypatch.setattr(builtins, "__import__", no_imageio)
    cf._CACHED["key"] = None
    assert cf.has_ffmpeg() is False


def test_mp4_durl_direct_without_ffmpeg(client, monkeypatch, tmp_path):
    """无 ffmpeg + durl 可下 → 直接用 durl 当成品（不调 ffmpeg，不报"找不到文件"）。"""
    import routes.downloads as rd
    import sources.bilibili as bili
    import subprocess, time, threading
    import core.ffmpeg as cf
    monkeypatch.setattr(rd, "MP4_TMP_DIR", str(tmp_path), raising=False)
    monkeypatch.setattr(cf, "find_ffmpeg", lambda: None)
    cf._CACHED["key"] = None

    class _Resp:
        status_code = 200
        headers = {"Content-Length": "16384"}
        def iter_content(self, n):
            for _ in range(4):
                yield bytes(4096)

    class _Sess:
        headers = {}
        def get(self, url, **kw):
            return _Resp()

    monkeypatch.setattr(bili, "get_bilibili_video", lambda sid, want_both=False: {
        "durl_video": "http://cdn/video", "dash_audio": "http://cdn/audio"})
    monkeypatch.setattr(bili, "_make_session", lambda: _Sess())
    called = []
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: called.append(1))

    dev = "mp4durl001"
    r = client.post("/api/download/prepare?platform=bilibili&song_id=bilibili_MP4D&title=歌D", headers={"X-Device-Id": dev})
    tid = r.get_json()["task_id"]
    for _ in range(100):
        st = client.get("/api/download/status?task_id=" + tid, headers={"X-Device-Id": dev}).get_json().get("status")
        if st in ("ready", "error"):
            break
        time.sleep(0.05)
    assert st == "ready", st
    assert called == [], "无 ffmpeg 时不应调用 ffmpeg"
    f = client.get("/api/download/file?task_id=" + tid, headers={"X-Device-Id": dev})
    assert f.status_code == 200 and f.headers.get("Content-Type", "").startswith("video/")
    # send_file 是流式响应：从磁盘上的成品文件核对大小
    import glob as _glob
    files = _glob.glob(os.path.join(str(tmp_path), tid + "*.mp4"))
    assert files and os.path.getsize(files[0]) == 16384, files
