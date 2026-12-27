"""
网易云 cookie（可选增强）+ 匿名音质阶梯。

硬约束（用户 2026-12-27 确认）：所有音源默认匿名开箱即用。
- 不配 MUSIC_NETEASE_COOKIE：行为与现状一致（br 从 320000 起步），不带 Cookie 头
- 配了：请求带 Cookie 头（裸值包装成 MUSIC_U=...），br 从 999000 起步逐级降
- 阶梯：取到 url 即停；全 miss 返回 None
"""
import os
import tempfile

_test_dir = tempfile.mkdtemp(prefix="music_necookie_test_")
os.environ.setdefault("MUSIC_DB_PATH", os.path.join(_test_dir, "test.db"))

import pytest  # noqa: E402

from app import app  # noqa: E402  noqa: E402
from sources import netease as ne_mod  # noqa: E402
from sources.netease import NeteaseProvider  # noqa: E402


class _FakeResp:
    def __init__(self, payload):
        self._payload = payload
    def json(self):
        return self._payload


class _FakeRequests:
    """按脚本顺序返回响应；记录每次调用的 params 与 headers。"""
    def __init__(self, payloads):
        self.payloads = list(payloads)
        self.calls = []
    def get(self, url, params=None, headers=None, timeout=None, **kw):
        self.calls.append({"url": url, "params": dict(params or {}), "headers": dict(headers or {})})
        return _FakeResp(self.payloads.pop(0) if self.payloads else {"code": -1})


@pytest.fixture(autouse=True)
def _no_cookie():
    """每个测试默认无 cookie，需要 cookie 的测试自己 setenv。"""
    old = os.environ.pop("MUSIC_NETEASE_COOKIE", None)
    yield
    if old is not None:
        os.environ["MUSIC_NETEASE_COOKIE"] = old


@pytest.fixture()
def provider():
    return NeteaseProvider()


class TestAnonymousLadder:
    def test_anonymous_starts_at_320_and_stops_on_hit(self, monkeypatch, provider):
        fake = _FakeRequests([{"code": 200, "data": [{"code": 200, "url": "http://x/320.mp3"}]}])
        monkeypatch.setattr(ne_mod, "requests", fake)
        assert provider.resolve_audio("9") == "http://x/320.mp3"
        assert len(fake.calls) == 1
        assert fake.calls[0]["params"]["br"] == "320000"
        assert "Cookie" not in fake.calls[0]["headers"]   # 匿名不带 Cookie

    def test_anonymous_falls_to_128(self, monkeypatch, provider):
        fake = _FakeRequests([
            {"code": 200, "data": [{"code": 200, "url": None}]},        # 320 无
            {"code": 200, "data": [{"code": 200, "url": "http://x/128.mp3"}]},
        ])
        monkeypatch.setattr(ne_mod, "requests", fake)
        assert provider.resolve_audio("9") == "http://x/128.mp3"
        assert [c["params"]["br"] for c in fake.calls] == ["320000", "128000"]

    def test_all_miss_returns_none(self, monkeypatch, provider):
        fake = _FakeRequests([
            {"code": 200, "data": [{"code": 200, "url": None}]},
            {"code": 200, "data": [{"code": 200, "url": None}]},
        ])
        monkeypatch.setattr(ne_mod, "requests", fake)
        assert provider.resolve_audio("9") is None
        assert len(fake.calls) == 2


class TestOptionalCookie:
    def test_cookie_enables_999_ladder_and_header(self, monkeypatch, provider):
        monkeypatch.setenv("MUSIC_NETEASE_COOKIE", "MUSIC_U=abc123; os=pc")
        fake = _FakeRequests([{"code": 200, "data": [{"code": 200, "url": "http://x/flac.mp3"}]}])
        monkeypatch.setattr(ne_mod, "requests", fake)
        assert provider.resolve_audio("9") == "http://x/flac.mp3"
        assert fake.calls[0]["params"]["br"] == "999000"
        assert fake.calls[0]["headers"]["Cookie"] == "MUSIC_U=abc123; os=pc"

    def test_bare_value_wrapped_as_music_u(self, monkeypatch, provider):
        monkeypatch.setenv("MUSIC_NETEASE_COOKIE", "abc123")
        fake = _FakeRequests([{"code": 200, "data": [{"code": 200, "url": "http://x/u.mp3"}]}])
        monkeypatch.setattr(ne_mod, "requests", fake)
        provider.resolve_audio("9")
        assert fake.calls[0]["headers"]["Cookie"] == "MUSIC_U=abc123"

    def test_cookie_ladder_falls_through(self, monkeypatch, provider):
        monkeypatch.setenv("MUSIC_NETEASE_COOKIE", "MUSIC_U=abc123")
        fake = _FakeRequests([
            {"code": 200, "data": [{"code": 200, "url": None}]},        # 999000 无
            {"code": 200, "data": [{"code": 200, "url": None}]},        # 320000 无
            {"code": 200, "data": [{"code": 200, "url": "http://x/128.mp3"}]},
        ])
        monkeypatch.setattr(ne_mod, "requests", fake)
        assert provider.resolve_audio("9") == "http://x/128.mp3"
        assert [c["params"]["br"] for c in fake.calls] == ["999000", "320000", "128000"]

    def test_search_carries_cookie_when_set(self, monkeypatch, provider):
        monkeypatch.setenv("MUSIC_NETEASE_COOKIE", "MUSIC_U=abc123")
        fake = _FakeRequests([{"code": 200, "result": {"songs": []}}])
        monkeypatch.setattr(ne_mod, "requests", fake)
        provider.search("夜曲", 3)
        assert fake.calls[0]["headers"]["Cookie"] == "MUSIC_U=abc123"
