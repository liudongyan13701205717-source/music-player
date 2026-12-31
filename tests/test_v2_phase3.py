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
