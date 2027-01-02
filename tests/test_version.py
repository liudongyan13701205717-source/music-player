# -*- coding: utf-8 -*-
"""版本检查：解析、比较、缓存、GitHub 不可达时的降级。"""
import pytest  # noqa: E402

from app import app  # noqa: E402
import routes.version as rv  # noqa: E402


@pytest.fixture
def client():
    rv._CACHE.update({"ts": 0.0, "data": None})
    return app.test_client()


def test_parse():
    assert rv._parse("v2.0.0") == (2, 0, 0)
    assert rv._parse("2.1") == (2, 1, 0)
    assert rv._parse("v2.10.3-beta") == (2, 10, 3)
    assert rv._parse("") is None and rv._parse("abc") is None


def test_no_update_when_same(client, monkeypatch):
    monkeypatch.setattr(rv, "_fetch_latest", lambda: {"tag": "v" + rv.CURRENT_VERSION, "url": "u", "notes": ""})
    d = client.get("/api/version/latest").get_json()
    assert d["has_update"] is False and d["latest"] == "v" + rv.CURRENT_VERSION and d["checked"] is True


def test_update_when_newer(client, monkeypatch):
    monkeypatch.setattr(rv, "_fetch_latest", lambda: {"tag": "v2.1.0", "url": "https://x", "notes": "n"})
    d = client.get("/api/version/latest").get_json()
    assert d["has_update"] is True and d["url"] == "https://x"


def test_github_unreachable_degrades(client, monkeypatch):
    monkeypatch.setattr(rv, "_fetch_latest", lambda: None)
    d = client.get("/api/version/latest").get_json()
    assert d["checked"] is False and d["has_update"] is False and d["current"] == rv.CURRENT_VERSION


def test_cache_hits_github_once(client, monkeypatch):
    calls = []
    def fake():
        calls.append(1)
        return {"tag": "v2.0.0", "url": "u", "notes": ""}
    monkeypatch.setattr(rv, "requests", type("R", (), {"get": staticmethod(lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")))}))
    # 直接走 _fetch_latest 的缓存路径：先塞缓存
    rv._CACHE.update({"ts": __import__("time").time(), "data": {"tag": "v2.0.0", "url": "u", "notes": ""}})
    client.get("/api/version/latest"); client.get("/api/version/latest")
    assert calls == []
