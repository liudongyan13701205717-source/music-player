"""
网易云歌曲下载（MP3 直链转发）——不依赖网络。
POST/GET /api/download?platform=netease&song_id=netease_9&type=mp3
  - resolve_audio 拿直链（打桩）→ 服务端拉流（打桩）→ attachment 回传 + 下载记录
  - type=mp4 → 400（网易云无视频）
  - 解析失败 → 404；上游拉流失败 → 502
运行：pytest tests/test_download_netease.py -v
"""
import os
import tempfile

_test_dir = tempfile.mkdtemp(prefix="music_nedl_test_")
os.environ.setdefault("MUSIC_DB_PATH", os.path.join(_test_dir, "test.db"))

import pytest  # noqa: E402

from app import app  # noqa: E402
import core.database as db  # noqa: E402
import routes.downloads as dl  # noqa: E402
from sources import get_provider  # noqa: E402


@pytest.fixture()
def client():
    return app.test_client()


@pytest.fixture()
def netease_stubs(monkeypatch):
    """网易云直链 + 上游响应全部打桩；resolve_audio 收到的参数也会记录。"""
    p = get_provider("netease")
    calls = {"resolve": []}

    class _Resp:
        status_code = 200
        headers = {"Content-Type": "audio/mpeg", "Content-Length": "4096"}
        def raise_for_status(self):
            pass
        def iter_content(self, chunk_size=1):
            yield b"a" * 4096
        def close(self):
            pass

    def fake_resolve(song_id):
        calls["resolve"].append(song_id)
        return "http://upstream.test/audio.mp3"

    def fake_get(url, headers=None, stream=True, timeout=None):
        calls["url"] = url
        calls["headers"] = headers or {}
        return _Resp()

    monkeypatch.setattr(p, "resolve_audio", fake_resolve)
    monkeypatch.setattr(dl.requests, "get", fake_get)
    # 歌词拉取打桩（测试不得触网）；返回 LRC 形态数据以覆盖内嵌歌词路径
    monkeypatch.setattr("sources.bilibili.get_lyrics_multi", lambda a, t: [{"time": 1.0, "text": "stub行"}])
    return calls


@pytest.fixture(autouse=True)
def _clean_records():
    yield
    conn = db.get_db()
    try:
        conn.execute("DELETE FROM download_records WHERE device_id LIKE 'nedl-%'")
        conn.commit()
    finally:
        conn.close()


class TestNeteaseDownload:
    def test_mp3_streams_attachment_and_records(self, client, netease_stubs):
        dev = {"X-Device-Id": "nedl-device-00000001"}
        r = client.get("/api/download", headers=dev, query_string={
            "platform": "netease", "song_id": "netease_9",
            "type": "mp3", "title": "夜曲", "artist": "周杰伦"})
        assert r.status_code == 200, r.get_data(as_text=True)[:120]
        assert "audio" in (r.headers.get("Content-Type") or "")
        cd = r.headers.get("Content-Disposition") or ""
        assert "attachment" in cd and ".mp3" in cd, cd
        body = r.get_data()
        assert body.startswith(b"ID3") and len(body) >= 4096   # ID3 标签 + 音频数据
        # 直链请求带网易云 Referer（防盗链）
        assert "music.163.com" in (netease_stubs["headers"].get("Referer") or ""), netease_stubs["headers"]
        # 下载记录：规范 id netease_9、mp3、大小 4096
        conn = db.get_db()
        try:
            row = conn.execute(
                "SELECT song_id, title, type, size, status FROM download_records WHERE device_id=?",
                ("nedl-device-00000001",)).fetchone()
        finally:
            conn.close()
        assert row is not None, "下载未记录"
        assert row["song_id"] == "netease_9" and row["type"] == "mp3"
        assert row["size"] >= 4096 and row["status"] == "done"

    def test_accepts_bare_and_prefixed_song_id(self, client, netease_stubs):
        r = client.get("/api/download", headers={"X-Device-Id": "nedl-device-00000002"},
                       query_string={"platform": "netease", "song_id": "9", "type": "mp3"})
        assert r.status_code == 200
        assert netease_stubs["resolve"][-1] == "9"

    def test_mp4_rejected(self, client):
        r = client.get("/api/download", query_string={
            "platform": "netease", "song_id": "netease_9", "type": "mp4"})
        assert r.status_code == 400
        assert "MP3" in (r.get_json() or {}).get("error", "")

    def test_unresolvable_song_404(self, client, monkeypatch):
        p = get_provider("netease")
        monkeypatch.setattr(p, "resolve_audio", lambda sid: None)
        r = client.get("/api/download", query_string={
            "platform": "netease", "song_id": "netease_dead", "type": "mp3"})
        assert r.status_code == 404

    def test_upstream_failure_502(self, client, monkeypatch):
        p = get_provider("netease")
        monkeypatch.setattr(p, "resolve_audio", lambda sid: "http://upstream.test/x.mp3")
        def boom(*a, **k):
            raise ConnectionError("upstream down")
        monkeypatch.setattr(dl.requests, "get", boom)
        r = client.get("/api/download", query_string={
            "platform": "netease", "song_id": "netease_9", "type": "mp3"})
        assert r.status_code == 502

    def test_quality_floor_64_falls_back(self, client, netease_stubs):
        """音质下限（用户约束）：64k 档已移除，传入 64 应回落到默认档，绝不产 64k"""
        r = client.get("/api/download", headers={"X-Device-Id": "nedl-device-00000003"},
                       query_string={"platform": "bilibili", "song_id": "BV1q", "type": "mp3", "quality": "64"})
        # 该请求会走 yt_dlp（无网环境），此处只钉住枚举与白名单：格式枚举无 64k
        fr = client.get("/api/download/format")
        assert "64k" not in [q["id"] for q in (fr.get_json() or {}).get("qualities", [])]

    def test_unknown_platform_still_rejected(self, client):
        r = client.get("/api/download", query_string={
            "platform": "kugou", "song_id": "x", "type": "mp3"})
        assert r.status_code == 400
