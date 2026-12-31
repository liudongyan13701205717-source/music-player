"""
B-12 笔记与标签（设备ID分桶，无登录墙）
POST /api/my/notes            → upsert {song_id, note}（note 为空串=删除）
GET  /api/my/notes[?song_id=] → {"notes":[...]}（缺 song_id → 本设备全量）
DELETE /api/my/notes?song_id= → {"success":true}（不存在也 success）
GET  /api/my/tags[?song_id=]  → 聚合 {"tags":[{tag,count,song_ids}]}；单曲 {"tags":[tag字符串]}
POST /api/my/tags             → {"success":true,"tags":[...]}（重复幂等）
DELETE /api/my/tags?song_id=&tag= → {"success":true}
运行：pytest tests/test_notes_tags.py -q
"""
import time
from collections import defaultdict

import pytest

from app import app  # noqa: E402
import core.database as db  # noqa: E402
from routes import common  # noqa: E402

DEV_A = {"X-Device-Id": "notesdevA00001"}
DEV_B = {"X-Device-Id": "notesdevB00001"}


@pytest.fixture()
def client():
    return app.test_client()


@pytest.fixture(autouse=True)
def _clean_rate_and_tables():
    """限流桶按 IP 计数，测试进程内共享：每个用例前后清空，避免 429 污染相邻用例；
    同时清理本文件设备桶的数据，避免污染套件内其他文件。"""
    common._RATE_BUCKETS.clear()
    yield
    common._RATE_BUCKETS.clear()
    conn = db.get_db()
    try:
        conn.execute("DELETE FROM song_notes WHERE device_id LIKE 'notesdev%'")
        conn.execute("DELETE FROM song_tags WHERE device_id LIKE 'notesdev%'")
        conn.commit()
    finally:
        conn.close()


class TestNotes:
    def test_note_upsert_get_delete(self, client):
        # 首次写入（CJK 原样保留）
        r = client.post("/api/my/notes", headers=DEV_A,
                        json={"song_id": "netease_1", "note": "副歌在 1:23，粤语歌"})
        assert r.status_code == 200
        d = r.get_json()
        assert d["success"] is True
        assert d["note"]["note"] == "副歌在 1:23，粤语歌"
        assert d["note"]["song_id"] == "netease_1"
        assert d["note"]["updated_at"]

        # 二次写入覆盖 + updated_at 变化
        time.sleep(0.02)
        r2 = client.post("/api/my/notes", headers=DEV_A,
                         json={"song_id": "netease_1", "note": "改成新笔记"})
        assert r2.status_code == 200
        assert r2.get_json()["note"]["note"] == "改成新笔记"
        assert r2.get_json()["note"]["updated_at"] != d["note"]["updated_at"]

        # 单曲 GET
        r3 = client.get("/api/my/notes", headers=DEV_A, query_string={"song_id": "netease_1"})
        assert r3.status_code == 200
        notes = r3.get_json()["notes"]
        assert len(notes) == 1
        assert notes[0]["note"] == "改成新笔记"

        # 全量 GET（另加一首歌）
        client.post("/api/my/notes", headers=DEV_A,
                    json={"song_id": "netease_2", "note": "第二首"})
        all_notes = client.get("/api/my/notes", headers=DEV_A).get_json()["notes"]
        assert {n["song_id"] for n in all_notes} == {"netease_1", "netease_2"}

        # DELETE（不存在也 success）
        assert client.delete("/api/my/notes", headers=DEV_A,
                             query_string={"song_id": "netease_1"}).get_json() == {"success": True}
        assert client.delete("/api/my/notes", headers=DEV_A,
                             query_string={"song_id": "netease_1"}).get_json() == {"success": True}
        left = client.get("/api/my/notes", headers=DEV_A).get_json()["notes"]
        assert [n["song_id"] for n in left] == ["netease_2"]

    def test_note_missing_song_id_400(self, client):
        assert client.post("/api/my/notes", headers=DEV_A,
                           json={"note": "没有song_id"}).status_code == 400
        assert client.post("/api/my/notes", headers=DEV_A,
                           json={"song_id": "", "note": "空song_id"}).status_code == 400
        assert client.post("/api/my/notes", headers=DEV_A,
                           json={"song_id": "netease_1", "note": 123}).status_code == 400
        assert client.post("/api/my/notes", headers=DEV_A,
                           json={"song_id": 42, "note": "x"}).status_code == 400

    def test_note_overlong_400(self, client):
        assert client.post("/api/my/notes", headers=DEV_A,
                           json={"song_id": "netease_1", "note": "长" * 5001}).status_code == 400

    def test_empty_note_clears_note(self, client):
        """约定：空串/纯空白 note = 清除该歌笔记（返回 success 且 note 为 null）"""
        client.post("/api/my/notes", headers=DEV_A,
                    json={"song_id": "netease_1", "note": "待清除"})
        r = client.post("/api/my/notes", headers=DEV_A,
                        json={"song_id": "netease_1", "note": "   "})
        assert r.status_code == 200
        assert r.get_json() == {"success": True, "note": None}
        assert client.get("/api/my/notes", headers=DEV_A,
                          query_string={"song_id": "netease_1"}).get_json()["notes"] == []

    def test_device_isolation(self, client):
        client.post("/api/my/notes", headers=DEV_A,
                    json={"song_id": "netease_1", "note": "A的笔记"})
        client.post("/api/my/tags", headers=DEV_A, json={"song_id": "netease_1", "tag": "粤语"})
        # B 看不到 A 的笔记与标签
        assert client.get("/api/my/notes", headers=DEV_B).get_json()["notes"] == []
        assert client.get("/api/my/tags", headers=DEV_B).get_json()["tags"] == []
        # B 写入自己的也互不影响
        client.post("/api/my/notes", headers=DEV_B,
                    json={"song_id": "netease_1", "note": "B的笔记"})
        notes_a = client.get("/api/my/notes", headers=DEV_A,
                             query_string={"song_id": "netease_1"}).get_json()["notes"]
        notes_b = client.get("/api/my/notes", headers=DEV_B,
                             query_string={"song_id": "netease_1"}).get_json()["notes"]
        assert notes_a[0]["note"] == "A的笔记" and notes_b[0]["note"] == "B的笔记"
        # A 删除不影响 B
        client.delete("/api/my/notes", headers=DEV_A, query_string={"song_id": "netease_1"})
        notes_b = client.get("/api/my/notes", headers=DEV_B,
                             query_string={"song_id": "netease_1"}).get_json()["notes"]
        assert notes_b and notes_b[0]["note"] == "B的笔记"


class TestTags:
    def test_tags_add_list_delete_count(self, client):
        r = client.post("/api/my/tags", headers=DEV_A, json={"song_id": "netease_1", "tag": "粤语"})
        assert r.status_code == 200
        assert r.get_json()["success"] is True
        assert r.get_json()["tags"] == ["粤语"]

        # 重复添加幂等
        client.post("/api/my/tags", headers=DEV_A, json={"song_id": "netease_1", "tag": "粤语"})
        # 多首歌打同一标签 + 一首歌多标签
        client.post("/api/my/tags", headers=DEV_A, json={"song_id": "netease_2", "tag": "粤语"})
        client.post("/api/my/tags", headers=DEV_A, json={"song_id": "netease_1", "tag": "摇滚"})

        # 单曲视图：tag 字符串列表
        song_tags = client.get("/api/my/tags", headers=DEV_A,
                               query_string={"song_id": "netease_1"}).get_json()["tags"]
        assert set(song_tags) == {"粤语", "摇滚"}

        # 聚合视图：count + song_ids 映射正确
        agg = client.get("/api/my/tags", headers=DEV_A).get_json()["tags"]
        by_tag = {t["tag"]: t for t in agg}
        assert by_tag["粤语"]["count"] == 2
        assert set(by_tag["粤语"]["song_ids"]) == {"netease_1", "netease_2"}
        assert by_tag["摇滚"]["count"] == 1
        assert by_tag["摇滚"]["song_ids"] == ["netease_1"]

        # 删除（查询串传 CJK，URL 编码安全）
        assert client.delete("/api/my/tags", headers=DEV_A,
                             query_string={"song_id": "netease_1", "tag": "粤语"}).get_json() == {"success": True}
        assert client.get("/api/my/tags", headers=DEV_A,
                          query_string={"song_id": "netease_1"}).get_json()["tags"] == ["摇滚"]
        # 再删一次（不存在也 success）
        assert client.delete("/api/my/tags", headers=DEV_A,
                             query_string={"song_id": "netease_1", "tag": "粤语"}).get_json() == {"success": True}

    def test_tag_normalize_and_400(self, client):
        # 纯空格 → 400
        assert client.post("/api/my/tags", headers=DEV_A,
                           json={"song_id": "netease_1", "tag": "   "}).status_code == 400
        # 缺参/类型非法 → 400
        assert client.post("/api/my/tags", headers=DEV_A, json={"tag": "粤语"}).status_code == 400
        assert client.post("/api/my/tags", headers=DEV_A,
                           json={"song_id": "netease_1", "tag": 123}).status_code == 400
        # 超长（>32 字符）→ 400
        assert client.post("/api/my/tags", headers=DEV_A,
                           json={"song_id": "netease_1", "tag": "长" * 33}).status_code == 400
        # strip + 空白折叠；emoji 原样保留
        r = client.post("/api/my/tags", headers=DEV_A,
                        json={"song_id": "netease_1", "tag": "  粤语\t流行  "})
        assert r.get_json()["tags"] == ["粤语 流行"]
        r2 = client.post("/api/my/tags", headers=DEV_A,
                         json={"song_id": "netease_1", "tag": "🎵🔥"})
        assert r2.get_json()["tags"] == ["粤语 流行", "🎵🔥"]
        # 规范化后重复 → 幂等
        r3 = client.post("/api/my/tags", headers=DEV_A,
                         json={"song_id": "netease_1", "tag": "粤语 流行"})
        assert r3.get_json()["tags"] == ["粤语 流行", "🎵🔥"]

    def test_tag_missing_song_id_400_on_delete(self, client):
        assert client.delete("/api/my/tags", headers=DEV_A,
                             query_string={"tag": "粤语"}).status_code == 400
        assert client.delete("/api/my/tags", headers=DEV_A,
                             query_string={"song_id": "netease_1"}).status_code == 400

    def test_notes_missing_song_id_400_on_delete(self, client):
        assert client.delete("/api/my/notes", headers=DEV_A).status_code == 400


def test_rate_limit_429_shape(client, monkeypatch):
    """429 形状与其他端点一致：{"error": ...}"""
    monkeypatch.setattr(common, "_RATE_BUCKETS", defaultdict(list))
    now = time.time()
    common._RATE_BUCKETS["127.0.0.1"].extend([now] * common._RATE_LIMIT_MAX)
    r = client.get("/api/my/notes", headers=DEV_A)
    assert r.status_code == 429
    assert "error" in r.get_json()
