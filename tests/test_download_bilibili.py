# -*- coding: utf-8 -*-
"""B 站 MP3/MP4 下载分发回归：_download_via_ytdlp 必须存在且被正确调用。

背景：重试层重构（180001b）误删了 _download_via_ytdlp 的定义，调用点仍在，
B 站下载全部 500 NameError，而现有测试只覆盖网易云直链下载，没抓到。
"""
import pytest  # noqa: E402
from app import app  # noqa: E402  （conftest 已先设 MUSIC_DB_PATH）
import routes.downloads as dl


@pytest.fixture
def client():
    return app.test_client()


def test_download_via_ytdlp_exists():
    assert callable(getattr(dl, "_download_via_ytdlp", None))


def test_bilibili_mp3_dispatches_to_ytdlp(client, monkeypatch):
    calls = []

    def fake(song_id, title, is_video=False, quality="192"):
        calls.append((song_id, title, is_video, quality))
        return dl.jsonify({"ok": True, "kind": "mp3"}), 200

    monkeypatch.setattr(dl, "_download_via_ytdlp", fake)
    r = client.get("/api/download?platform=bilibili&song_id=BV1x&title=T&type=mp3&quality=320")
    assert r.status_code == 200
    assert r.get_json()["kind"] == "mp3"
    assert calls == [("BV1x", "T", False, "320")]


def test_bilibili_mp4_dispatches_to_ytdlp(client, monkeypatch):
    calls = []

    def fake(song_id, title, is_video=False, quality="192"):
        calls.append((song_id, title, is_video))
        return dl.jsonify({"ok": True, "kind": "mp4"}), 200

    monkeypatch.setattr(dl, "_download_via_ytdlp", fake)
    r = client.get("/api/download?platform=bilibili&song_id=BV1y&title=T&type=mp4")
    assert r.status_code == 200
    assert calls == [("BV1y", "T", True)]


def test_bilibili_bad_type_rejected(client, monkeypatch):
    monkeypatch.setattr(dl, "_download_via_ytdlp", lambda *a, **k: (_ for _ in ()).throw(AssertionError("should not be called")))
    r = client.get("/api/download?platform=bilibili&song_id=BV1z&type=avi")
    assert r.status_code == 400


def test_ytdlp_missing_returns_json_500_not_crash(client, monkeypatch):
    """yt_dlp 不可用时返回 JSON 500（而非未捕获异常导致的 HTML 500）。"""
    import builtins, sys
    real_import = builtins.__import__

    def fake_import(name, *a, **k):
        if name == "yt_dlp":
            raise ImportError("no yt_dlp")
        return real_import(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    r = client.get("/api/download?platform=bilibili&song_id=BV1q&type=mp3&title=T")
    assert r.status_code == 500
    assert r.get_json() and "下载组件缺失" in r.get_json()["error"]


def test_ytdlp_quality_whitelist():
    assert dl._YTDLP_QUALITY == {"128": "128", "192": "192", "320": "320"}
