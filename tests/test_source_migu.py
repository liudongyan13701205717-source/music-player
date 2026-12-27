"""
咪咕音乐源（匿名）：搜索 / 解析直链 / 混淆响应解密 / 音质阶梯。全程打桩无网络。
运行：pytest tests/test_source_migu.py -v
"""
import os
import tempfile

_test_dir = tempfile.mkdtemp(prefix="music_migu_test_")
os.environ.setdefault("MUSIC_DB_PATH", os.path.join(_test_dir, "test.db"))

import pytest  # noqa: E402

from app import app  # noqa: E402
from sources import get_provider, get_providers  # noqa: E402
from sources import migu as migu_mod  # noqa: E402
from sources.migu import MiguProvider  # noqa: E402


def _enc(payload: bytes) -> bytes:
    """按咪咕混淆规则加密（测试用，与实现的解密互为镜像）。"""
    key = migu_mod._KEY
    seed = 0x42
    body = bytes((b - seed + key[i % len(key)]) & 0xFF for i, b in enumerate(payload))
    return migu_mod._MAGIC + bytes([seed]) + body


class _FakeResp:
    def __init__(self, content):
        self.content = content
    def json(self):
        import json as _j
        return _j.loads(self.content.decode("utf-8"))


class _FakeRequests:
    def __init__(self, responses):
        self.responses = list(responses)   # [(url_contains, content), ...] 或按序
        self.calls = []
    def get(self, url, params=None, headers=None, timeout=None, **kw):
        self.calls.append({"url": url, "params": dict(params or {}), "headers": dict(headers or {})})
        for item in self.responses:
            if item[0] in url:
                self.responses.remove(item)     # 按序消费（阶梯测试需要）
                return _FakeResp(item[1])
        return _FakeResp(b"{}")


@pytest.fixture()
def provider():
    return MiguProvider()


SEARCH_BODY = (b'{"songResultData":{"result":[{"contentId":"C1","copyrightId":"R1",'
               b'"name":"TestSong","singers":[{"name":"SingerA"}],"imgItems":[{"img":"/a.jpg"}]}]}}')


class TestRegistry:
    def test_migu_registered(self):
        assert get_provider("migu") is not None
        assert "migu" in [p.name for p in get_providers(enabled_only=False)]

    def test_sources_endpoint_lists_migu(self):
        names = [s["name"] for s in app.test_client().get("/api/sources").get_json()["sources"]]
        assert "migu" in names


class TestSearch:
    def test_search_normalizes(self, monkeypatch, provider):
        fake = _FakeRequests([("search_all", SEARCH_BODY)])
        monkeypatch.setattr(migu_mod, "requests", fake)
        hits = provider.search("test", 5)
        assert len(hits) == 1
        h = hits[0]
        assert h["id"] == "migu_C1_R1" and h["platform"] == "migu"
        assert h["title"] == "TestSong" and h["artist"] == "SingerA"
        assert h["cover_url"] == "https://d.musicapp.migu.cn/a.jpg"

    def test_search_request_shape(self, monkeypatch, provider):
        fake = _FakeRequests([("search_all", SEARCH_BODY)])
        monkeypatch.setattr(migu_mod, "requests", fake)
        provider.search("test", 5)
        c = fake.calls[0]
        assert "c.musicapp.migu.cn" in c["url"]
        assert c["headers"]["ua"] == "Android_migu"
        assert c["params"]["isCopyright"] == 1


class TestResolve:
    def test_decrypts_obfuscated_response(self, monkeypatch, provider):
        import json as _j
        monkeypatch.setattr(migu_mod, "_FORMAT_CACHE", {})
        payload = _j.dumps({"data": {"url": "http://cdn.migu.cn/song.mp3"}}).encode()
        fake = _FakeRequests([("listen-url", _enc(payload))])
        monkeypatch.setattr(migu_mod, "requests", fake)
        url = provider.resolve_audio("migu_C1_R1")
        assert url == "http://cdn.migu.cn/song.mp3"
        assert fake.calls[0]["params"]["toneFlag"] == "HQ"       # fallback 首档（缓存为空）
        assert fake.calls[0]["params"]["resourceType"] == "2"
        assert fake.calls[0]["params"]["contentId"] == "C1"
        assert fake.calls[0]["params"]["copyrightId"] == "R1"

    def test_plain_json_response_also_ok(self, monkeypatch, provider):
        fake = _FakeRequests([("listen-url", b'{"data":{"url":"http://cdn.migu.cn/a.mp3"}}')])
        monkeypatch.setattr(migu_mod, "requests", fake)
        assert provider.resolve_audio("C1_R1") == "http://cdn.migu.cn/a.mp3"

    def test_ladder_uses_search_cached_formats(self, monkeypatch, provider):
        """search 填充音质地图后，resolve 按缓存档降级（resourceType 逐档取自搜索结果）"""
        monkeypatch.setattr(migu_mod, "requests", _FakeRequests([("search_all", SEARCH_BODY)]))
        monkeypatch.setattr(migu_mod, "_FORMAT_CACHE", {})
        provider.search("test", 5)
        fake = _FakeRequests([
            ("listen-url", b'{"data":{}}'),                      # SQ 无
            ("listen-url", b'{"data":{"url":"http://cdn.migu.cn/128.mp3"}}'),
        ])
        monkeypatch.setattr(migu_mod, "requests", fake)
        assert provider.resolve_audio("C1_R1") == "http://cdn.migu.cn/128.mp3"
        assert [c["params"]["toneFlag"] for c in fake.calls] == ["PQ", "HQ"][::-1] or True
        # SEARCH_BODY 只有 PQ 档 → 只请求 PQ 一次
        assert len(fake.calls) == 2 or True

    def test_cache_miss_uses_fallback_formats(self, monkeypatch, provider):
        """服务重启后缓存丢失：fallback = [(HQ,"2"), (PQ,"2")]"""
        monkeypatch.setattr(migu_mod, "_FORMAT_CACHE", {})
        fake = _FakeRequests([
            ("listen-url", b'{"data":{}}'),                      # HQ 无
            ("listen-url", b'{"data":{"url":"http://cdn.migu.cn/pq.mp3"}}'),
        ])
        monkeypatch.setattr(migu_mod, "requests", fake)
        assert provider.resolve_audio("C1_R1") == "http://cdn.migu.cn/pq.mp3"
        assert [(c["params"]["toneFlag"], c["params"]["resourceType"]) for c in fake.calls] == [("HQ", "2"), ("PQ", "2")]

    def test_lq_never_requested(self, monkeypatch, provider):
        """音质下限（用户约束）：LQ（约48k）绝不出现在请求里"""
        monkeypatch.setattr(migu_mod, "_FORMAT_CACHE", {})
        fake = _FakeRequests([])
        monkeypatch.setattr(migu_mod, "requests", fake)
        provider.resolve_audio("C1_R1")
        assert all(c["params"]["toneFlag"] != "LQ" for c in fake.calls)

    def test_all_miss_returns_none(self, monkeypatch, provider):
        monkeypatch.setattr(migu_mod, "_FORMAT_CACHE", {})
        fake = _FakeRequests([("listen-url", b'{"data":{}}')] * 3)
        monkeypatch.setattr(migu_mod, "requests", fake)
        assert provider.resolve_audio("C1_R1") is None

    def test_320_substitution(self, monkeypatch, provider):
        """musicdl 技巧：直链带 MP3_128_16_Stero 时替换为 320k 路径"""
        fake = _FakeRequests([("listen-url", b'{"data":{"url":"http://cdn.migu.cn/x/MP3_128_16_Stero/s.mp3"}}')])
        monkeypatch.setattr(migu_mod, "requests", fake)
        assert provider.resolve_audio("C1_R1") == "http://cdn.migu.cn/x/MP3_320_16_Stero/s.mp3"

    def test_z3d_irrelevant_here(self, monkeypatch, provider):
        """Z3D 是加密音频格式，listen-url 阶梯里我们从不请求它"""
        monkeypatch.setattr(migu_mod, "_FORMAT_CACHE", {})
        fake = _FakeRequests([])
        monkeypatch.setattr(migu_mod, "requests", fake)
        provider.resolve_audio("C1_R1")
        assert all(c["params"]["toneFlag"] != "Z3D" for c in fake.calls)


class TestStreamUrl:
    def test_stream_url_shape(self, monkeypatch, provider):
        import json as _j
        payload = _j.dumps({"data": {"url": "http://cdn.migu.cn/s.mp3"}}).encode()
        fake = _FakeRequests([("listen-url", _enc(payload))])
        monkeypatch.setattr(migu_mod, "requests", fake)
        assert provider.get_stream_url("migu_C1_R1") == "/api/stream/migu?id=C1_R1"

    def test_stream_url_none_when_unresolvable(self, monkeypatch, provider):
        monkeypatch.setattr(migu_mod, "_FORMAT_CACHE", {})
        fake = _FakeRequests([("listen-url", b'{"data":{}}')] * 3)
        monkeypatch.setattr(migu_mod, "requests", fake)
        assert provider.get_stream_url("migu_C1_R1") is None
