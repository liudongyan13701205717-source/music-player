"""
请求重试 + 下载直链 Content-Type 防护（musicdl 借鉴 ⑥）。
运行：pytest tests/test_retry_precheck.py -v
"""
import os
import tempfile

_test_dir = tempfile.mkdtemp(prefix="music_retry_test_")
os.environ.setdefault("MUSIC_DB_PATH", os.path.join(_test_dir, "test.db"))

import pytest  # noqa: E402
import requests as real_requests  # noqa: E402

from app import app  # noqa: E402
from sources import netease as ne_mod  # noqa: E402
from sources import migu as migu_mod  # noqa: E402
from sources.base import request_with_retry  # noqa: E402


class TestRequestWithRetry:
    def test_retries_then_succeeds(self):
        calls = {"n": 0}
        def flaky(url, **kw):
            calls["n"] += 1
            if calls["n"] < 3:
                raise real_requests.ConnectionError("reset")
            return "resp"
        assert request_with_retry(flaky, "http://x", tries=3, backoff=0) == "resp"
        assert calls["n"] == 3

    def test_exhausted_raises_last(self):
        def always(url, **kw):
            raise real_requests.Timeout("t")
        with pytest.raises(real_requests.Timeout):
            request_with_retry(always, "http://x", tries=2, backoff=0)

    def test_success_first_try_no_delay(self):
        calls = {"n": 0}
        def ok(url, **kw):
            calls["n"] += 1
            return "r"
        assert request_with_retry(ok, "http://x", tries=2, backoff=0) == "r"
        assert calls["n"] == 1


class TestNeteaseResolveRetry:
    def test_transient_error_retried_same_br(self, monkeypatch):
        """同档位瞬时网络错误重试，不跳档；重试成功即返回"""
        class _Resp:
            def json(self):
                return {"code": 200, "data": [{"code": 200, "url": "http://x/320.mp3"}]}
        calls = {"n": 0}
        def fake_get(url, params=None, headers=None, timeout=None, **kw):
            calls["n"] += 1
            if calls["n"] == 1:
                raise real_requests.ConnectionError("reset")
            return _Resp()
        monkeypatch.setattr(ne_mod, "requests", type("R", (), {"get": staticmethod(fake_get)}))
        monkeypatch.delenv("MUSIC_NETEASE_COOKIE", raising=False)
        assert ne_mod.NeteaseProvider().resolve_audio("9") == "http://x/320.mp3"
        assert calls["n"] == 2   # 第一次失败重试，同 br


class TestDownloadContentTypeGuard:
    @pytest.fixture()
    def client(self):
        return app.test_client()

    def test_html_upstream_rejected_502(self, client, monkeypatch):
        """直链返回的是 HTML/JSON 错误页而非音频 → 502，不保存垃圾文件"""
        from sources import get_provider
        import routes.downloads as dl
        p = get_provider("netease")
        monkeypatch.setattr(p, "resolve_audio", lambda sid: "http://up/page.html")

        class _HtmlResp:
            headers = {"Content-Type": "text/html; charset=utf-8", "Content-Length": "500"}
            def raise_for_status(self):
                pass
            def iter_content(self, chunk_size=1):
                yield b"<html>error</html>"
        monkeypatch.setattr(dl.requests, "get", lambda url, **kw: _HtmlResp())
        r = client.get("/api/download", query_string={
            "platform": "netease", "song_id": "netease_9", "type": "mp3"})
        assert r.status_code == 502

    def test_octet_stream_accepted(self, client, monkeypatch):
        """application/octet-stream（部分 CDN 的写法）应放行"""
        from sources import get_provider
        import routes.downloads as dl
        p = get_provider("netease")
        monkeypatch.setattr(p, "resolve_audio", lambda sid: "http://up/a.mp3")

        class _BinResp:
            headers = {"Content-Type": "application/octet-stream", "Content-Length": "4096"}
            def raise_for_status(self):
                pass
            def iter_content(self, chunk_size=1):
                yield b"a" * 4096
        monkeypatch.setattr(dl.requests, "get", lambda url, **kw: _BinResp())
        monkeypatch.setattr("sources.bilibili.get_lyrics_multi", lambda a, t: [])
        r = client.get("/api/download", query_string={
            "platform": "netease", "song_id": "netease_9", "type": "mp3"})
        assert r.status_code == 200
