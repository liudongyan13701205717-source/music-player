# -*- coding: utf-8 -*-
"""歌曲评论区：公开、按歌聚合、匿名昵称、只能删自己的。"""
import pytest  # noqa: E402

from app import app  # noqa: E402


@pytest.fixture
def client():
    return app.test_client()


A = {"X-Device-Id": "cmt-dev-A-0001"}
B = {"X-Device-Id": "cmt-dev-B-0002"}
SID = "bilibili_BVcmt1"


def _cleanup():
    from routes.comments import _spawn_table
    _spawn_table()
    from core.database import get_db
    conn = get_db()
    conn.execute("DELETE FROM song_comments WHERE song_id=?", (SID,))
    conn.commit(); conn.close()


def test_post_and_list_public(client):
    _cleanup()
    r = client.post(f"/api/songs/{SID}/comments", json={"content": "这首歌前奏绝了", "nickname": "夜曲迷"}, headers=A)
    assert r.status_code == 200 and r.get_json()["comment"]["mine"] is True
    # 设备 B 也能看到（公开）
    r = client.get(f"/api/songs/{SID}/comments", headers=B)
    cs = r.get_json()["comments"]
    assert len(cs) == 1 and cs[0]["content"] == "这首歌前奏绝了" and cs[0]["nickname"] == "夜曲迷"
    assert cs[0]["mine"] is False and "device_id" not in cs[0]
    # 自己看是 mine
    r = client.get(f"/api/songs/{SID}/comments", headers=A)
    assert r.get_json()["comments"][0]["mine"] is True


def test_delete_only_own(client):
    _cleanup()
    cid = client.post(f"/api/songs/{SID}/comments", json={"content": "x"}, headers=A).get_json()["comment"]["id"]
    assert client.delete(f"/api/comments/{cid}", headers=B).status_code == 403
    assert client.delete(f"/api/comments/{cid}", headers=A).status_code == 200
    assert client.get(f"/api/songs/{SID}/comments").get_json()["count"] == 0


def test_validation_and_nickname(client):
    _cleanup()
    assert client.post(f"/api/songs/{SID}/comments", json={"content": "   "}, headers=A).status_code == 400
    assert client.post(f"/api/songs/{SID}/comments", json={"content": "x" * 301}, headers=A).status_code == 400
    # 空昵称 → 听众+设备尾号
    c = client.post(f"/api/songs/{SID}/comments", json={"content": "hi"}, headers=A).get_json()["comment"]
    assert c["nickname"] == "听众0001"
    # 按歌隔离
    other = client.get("/api/songs/bilibili_OTHER/comments").get_json()["count"]
    assert other == 0


def test_rate_limit_per_device(client):
    _cleanup()
    import routes.comments as rc
    rc._RATE.clear()
    for i in range(rc._RATE_MAX):
        assert client.post(f"/api/songs/{SID}/comments", json={"content": f"c{i}"}, headers=A).status_code == 200
    assert client.post(f"/api/songs/{SID}/comments", json={"content": "overflow"}, headers=A).status_code == 429
    rc._RATE.clear()
