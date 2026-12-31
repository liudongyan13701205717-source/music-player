# -*- coding: utf-8 -*-
"""可选本地转写：组件未安装时优雅降级；URL 白名单防 SSRF。"""
import pytest  # noqa: E402

from app import app  # noqa: E402
import routes.transcribe as rt  # noqa: E402


@pytest.fixture
def client():
    return app.test_client()


def test_status_reports_unavailable(monkeypatch):
    monkeypatch.setattr(rt, "_available", lambda: False)
    d = app.test_client().get("/api/transcribe/status").get_json()
    assert d["available"] is False and "未安装" in d["note"]


def test_transcribe_503_when_unavailable(monkeypatch):
    monkeypatch.setattr(rt, "_available", lambda: False)
    r = app.test_client().post("/api/transcribe", json={"url": "/api/stream/bilibili?bvid=BV1"})
    assert r.status_code == 503


def test_transcribe_rejects_external_url(monkeypatch):
    monkeypatch.setattr(rt, "_available", lambda: True)
    r = app.test_client().post("/api/transcribe", json={"url": "http://169.254.169.254/latest/meta-data"})
    assert r.status_code == 400


def test_transcribe_rejects_non_stream_path(monkeypatch):
    monkeypatch.setattr(rt, "_available", lambda: True)
    r = app.test_client().post("/api/transcribe", json={"url": "/api/favorites"})
    assert r.status_code == 400


def test_transcribe_busy_guard(monkeypatch):
    monkeypatch.setattr(rt, "_available", lambda: True)
    rt._STATE["busy"] = True
    try:
        r = app.test_client().post("/api/transcribe", json={"url": "/api/stream/x?bvid=1"})
        assert r.status_code == 429
    finally:
        rt._STATE["busy"] = False
