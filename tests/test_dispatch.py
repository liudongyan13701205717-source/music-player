"""
按平台分发：搜索预检 / 播放地址 / 流代理（不依赖网络）
回归重点：
  - B 站的缓存键仍是 bvid（不带前缀），旧路径 /api/stream/bilibili 仍可用
  - 网易云的歌不会被预检静默判为"不可播放"（改之前 _is_song_playable 对无 bvid 的歌直接返回 False）
运行：pytest tests/test_dispatch.py -v
"""
import os
import tempfile

os.environ.setdefault("MUSIC_ADMIN_PASSWORD_HASH", "$2b$04$abcdefghijklmnopqrstuvabcdefghijklmnopqrstuvwxyz012345")

import pytest  # noqa: E402

from app import app  # noqa: E402
import core.helpers as H  # noqa: E402


@pytest.fixture()
def client():
    return app.test_client()


@pytest.fixture()
def clean_playable_cache():
    """每个测试用空的可播缓存，避免互相污染"""
    H._PLAYABLE_CACHE.clear()
    yield
    H._PLAYABLE_CACHE.clear()


def _no_network_session():
    """一个绝不联网的流会话：任何上游请求立刻抛错（测试不得触网，包括 DNS 解析）"""
    class _Sess:
        def get(self, url, headers=None, stream=None, timeout=None):
            raise RuntimeError("test attempted upstream request to %s" % url)
    return _Sess()


def _stub_resolve(monkeypatch, bilibili=None, netease=None):
    """打桩两个 provider 的 resolve_audio。记录调用。同时切断流会话，防止测试意外联网。"""
    import sources.bilibili as blib
    import sources.netease as ne
    calls = {"bilibili": [], "netease": []}

    def fake_bili(bvid):
        calls["bilibili"].append(bvid)
        return bilibili(bvid) if callable(bilibili) else bilibili

    def fake_ne(sid):
        calls["netease"].append(sid)
        return netease(sid) if callable(netease) else netease

    monkeypatch.setattr(blib, "get_bilibili_audio", fake_bili)
    monkeypatch.setattr(ne.requests, "get", lambda *a, **k: (_ for _ in ()).throw(AssertionError("netease 不应发真实请求")))
    monkeypatch.setattr(type(__import__("sources").get_provider("netease")), "resolve_audio", lambda self, sid: fake_ne(sid))
    import routes.player as rp
    for mod in (rp, H):
        monkeypatch.setattr(mod, "_get_stream_session", _no_network_session, raising=False)
    H._audio_url_cache.clear()
    return calls


# ===========================================================================
# _song_ref：解析歌曲引用
# ===========================================================================
class TestSongRef:
    def test_prefixed_id(self):
        assert H._song_ref({"id": "netease_123", "platform": "netease"}) == ("netease", "123", "netease_123")

    def test_bilibili_prefixed_id(self):
        assert H._song_ref({"id": "bilibili_BV1x"}) == ("bilibili", "BV1x", "bilibili_BV1x")

    def test_bvid_field_takes_precedence_for_bilibili(self):
        """B 站结果带 _bvid；与现有 _normalize_bvid 的优先级一致"""
        assert H._song_ref({"id": "", "_bvid": "BV1y", "platform": "bilibili"}) == ("bilibili", "BV1y", "bilibili_BV1y")

    def test_platform_plus_bare_id(self):
        assert H._song_ref({"id": "777", "platform": "netease"}) == ("netease", "777", "netease_777")

    def test_unknown_platform_without_prefix(self):
        assert H._song_ref({"id": "xyz_1", "platform": "nope"}) is None

    def test_empty(self):
        assert H._song_ref({}) is None
        assert H._song_ref(None) is None

    def test_unknown_prefix_is_not_guessed(self):
        """前缀对应的 provider 不存在 → None（不能把 unknown_x 当成某个源）"""
        assert H._song_ref({"id": "kugou_ABC"}) is None


# ===========================================================================
# _is_song_playable：按平台分发 + 缓存键
# ===========================================================================
class TestIsSongPlayable:
    def test_bilibili_cache_key_is_bare_bvid(self, monkeypatch, clean_playable_cache):
        """回归：B 站缓存键保持 bvid（不带前缀），现有缓存不失效"""
        _stub_resolve(monkeypatch, bilibili="http://up/a.m4s")
        assert H._is_song_playable({"id": "bilibili_BV1keep", "platform": "bilibili"}) is True
        assert H._cache_get_playable("BV1keep") is True                 # 命中：不带前缀
        assert H._cache_get_playable("bilibili_BV1keep") is None        # 不命中：带前缀

    def test_netease_song_passes_precheck(self, monkeypatch, clean_playable_cache):
        """核心回归：网易云的歌必须能通过预检。改之前这里是 False。"""
        calls = _stub_resolve(monkeypatch, netease="http://m/x.mp3")
        assert H._is_song_playable({"id": "netease_1945895728", "platform": "netease"}) is True
        assert calls["netease"] == ["1945895728"]
        assert H._cache_get_playable("netease_1945895728") is True     # 缓存键 = 完整 id

    def test_netease_unplayable_is_cached(self, monkeypatch, clean_playable_cache):
        _stub_resolve(monkeypatch, netease=None)
        assert H._is_song_playable({"id": "netease_5", "platform": "netease"}) is False
        assert H._cache_get_playable("netease_5") is False

    def test_precheck_uses_cache_and_skips_network(self, monkeypatch, clean_playable_cache):
        calls = _stub_resolve(monkeypatch, netease="http://m/x.mp3")
        H._cache_set_playable("netease_9", True, "ok")
        assert H._is_song_playable({"id": "netease_9", "platform": "netease"}) is True
        assert calls["netease"] == []                                   # 命中缓存，没打网络

    def test_unknown_provider_is_unplayable(self, monkeypatch, clean_playable_cache):
        assert H._is_song_playable({"id": "kugou_ABC", "platform": "kugou"}) is False

    def test_disabled_provider_is_unplayable(self, monkeypatch, clean_playable_cache):
        from sources import get_provider
        p = get_provider("netease")
        monkeypatch.setattr(p, "enabled", False)
        assert H._is_song_playable({"id": "netease_1", "platform": "netease"}) is False

    def test_resolve_exception_is_unplayable(self, monkeypatch, clean_playable_cache):
        _stub_resolve(monkeypatch, netease=lambda sid: (_ for _ in ()).throw(RuntimeError("boom")))
        assert H._is_song_playable({"id": "netease_1", "platform": "netease"}) is False

    def test_bilibili_does_not_call_netease(self, monkeypatch, clean_playable_cache):
        calls = _stub_resolve(monkeypatch, bilibili="http://up/a.m4s")
        H._is_song_playable({"id": "bilibili_BV1z", "platform": "bilibili"})
        assert calls["netease"] == []


# ===========================================================================
# /api/player/url：按 provider 分发
# ===========================================================================
class TestPlayUrlEndpoint:
    def test_bilibili_unchanged(self, client, monkeypatch, clean_playable_cache):
        _stub_resolve(monkeypatch, bilibili="http://up/a.m4s")
        r = client.post("/api/player/url", json={"song": {"id": "bilibili_BV1abc", "_bvid": "BV1abc", "platform": "bilibili", "title": "t"}})
        assert r.status_code == 200
        assert r.get_json()["url"] == "/api/stream/bilibili?bvid=BV1abc"

    def test_netease_song_gets_netease_stream(self, client, monkeypatch, clean_playable_cache):
        _stub_resolve(monkeypatch, netease="http://m/x.mp3")
        r = client.post("/api/player/url", json={"song": {"id": "netease_1945895728", "platform": "netease", "title": "夜曲", "artist": "周杰伦"}})
        assert r.status_code == 200
        assert r.get_json()["url"] == "/api/stream/netease?id=1945895728"

    def test_netease_unplayable_returns_404(self, client, monkeypatch, clean_playable_cache):
        _stub_resolve(monkeypatch, netease=None)
        r = client.post("/api/player/url", json={"song": {"id": "netease_5", "platform": "netease", "title": "x"}})
        assert r.status_code == 404

    def test_unknown_platform_400(self, client, clean_playable_cache):
        r = client.post("/api/player/url", json={"song": {"id": "kugou_X", "platform": "kugou"}})
        assert r.status_code == 400
        assert "不支持" in r.get_json()["error"]

    def test_missing_bilibili_id_400(self, client, clean_playable_cache):
        r = client.post("/api/player/url", json={"song": {"platform": "bilibili", "title": "x"}})
        assert r.status_code == 400

    def test_embedded_play_url_still_short_circuits(self, client, clean_playable_cache):
        """回归：歌曲自带 play_url 时直接返回（现有行为）"""
        r = client.post("/api/player/url", json={"song": {"id": "x_1", "play_url": "/direct.mp3"}})
        assert r.status_code == 200 and r.get_json()["url"] == "/direct.mp3"


# ===========================================================================
# 流代理：新通用路径 + 旧路径
# ===========================================================================
class _Upstream:
    def __init__(self, body=b"\0" * 4096, status=200, ctype="audio/mpeg"):
        self.status_code, self._body, self.headers = status, body, {"Content-Type": ctype, "Content-Length": str(len(body)), "Accept-Ranges": "bytes"}

    def iter_content(self, chunk_size=None):
        for i in range(0, len(self._body), chunk_size or 4096):
            yield self._body[i:i + (chunk_size or 4096)]


def _stub_upstream(monkeypatch, upstream=None, upstream_url="http://up/audio.mp3"):
    """打桩：provider.resolve_audio 返回 upstream_url；流会话的 get 返回 upstream。记录上游请求。
    注意：routes/player.py 以 `from core.helpers import _get_stream_session` 在模块顶部绑定了这个名字，
    所以必须桩 routes.player 上的那份引用，桩 core.helpers 的属性不会生效（会让测试偷偷联网）。"""
    import sources.bilibili as blib
    import sources
    import routes.player as rp
    seen = []
    monkeypatch.setattr(blib, "get_bilibili_audio", lambda bvid: upstream_url)
    monkeypatch.setattr(type(sources.get_provider("netease")), "resolve_audio", lambda self, sid: upstream_url)

    class _Sess:
        def get(self, url, headers=None, stream=None, timeout=None):
            seen.append((url, dict(headers or {})))
            return upstream if upstream is not None else _Upstream()

    for mod in (rp, H):
        monkeypatch.setattr(mod, "_get_stream_session", lambda: _Sess(), raising=False)
    H._audio_url_cache.clear()
    return seen


class TestStreamEndpoint:
    def test_legacy_bilibili_path_still_works(self, client, monkeypatch):
        """回归：/api/stream/bilibili 被 PWA Service Worker 与前端引用，必须继续可用"""
        _stub_upstream(monkeypatch)
        r = client.get("/api/stream/bilibili?bvid=BV1legacy")
        assert r.status_code == 200
        assert r.headers.get("Accept-Ranges") == "bytes"
        assert r.headers.get("Content-Type", "").startswith("audio/")
        assert r.data[:4096] == b"\0" * 4096

    def test_legacy_path_requires_bvid(self, client, clean_playable_cache):
        r = client.get("/api/stream/bilibili")
        assert r.status_code == 400

    def test_netease_generic_path(self, client, monkeypatch):
        seen = _stub_upstream(monkeypatch)
        r = client.get("/api/stream/netease?id=1945895728")
        assert r.status_code == 200
        assert r.headers.get("Content-Type", "").startswith("audio/")
        assert r.headers.get("Accept-Ranges") == "bytes"
        assert seen and "up/audio.mp3" in seen[0][0]

    def test_netease_path_accepts_prefixed_id(self, client, monkeypatch):
        _stub_upstream(monkeypatch)
        r = client.get("/api/stream/netease?id=netease_1945895728")
        assert r.status_code == 200

    def test_netease_path_sends_provider_headers_upstream(self, client, monkeypatch):
        seen = _stub_upstream(monkeypatch)
        client.get("/api/stream/netease?id=7")
        assert "Referer" in seen[0][1] and "music.163.com" in seen[0][1]["Referer"]

    def test_netease_path_missing_id_400(self, client, clean_playable_cache):
        assert client.get("/api/stream/netease").status_code == 400

    def test_unknown_provider_404(self, client, clean_playable_cache):
        r = client.get("/api/stream/kugou?id=1")
        assert r.status_code == 404

    def test_unresolvable_returns_404(self, client, monkeypatch):
        _stub_upstream(monkeypatch, upstream_url=None)
        r = client.get("/api/stream/netease?id=404")
        assert r.status_code == 404

    def test_upstream_403_maps_to_502(self, client, monkeypatch):
        _stub_upstream(monkeypatch, upstream=_Upstream(status=403))
        assert client.get("/api/stream/netease?id=1").status_code == 502

    def test_range_header_forwarded(self, client, monkeypatch):
        seen = _stub_upstream(monkeypatch)
        client.get("/api/stream/netease?id=1", headers={"Range": "bytes=100-200"})
        assert seen[0][1].get("Range") == "bytes=100-200"

    def test_resolved_url_is_cached_per_full_id(self, client, monkeypatch):
        """同一首歌 60 秒内不重复解析"""
        import sources.netease as ne
        import sources
        n = {"c": 0}

        def counting(self, sid):
            n["c"] += 1
            return "http://up/audio.mp3"
        monkeypatch.setattr(type(sources.get_provider("netease")), "resolve_audio", counting)
        _stub_upstream_session_only(monkeypatch)
        client.get("/api/stream/netease?id=42")
        client.get("/api/stream/netease?id=42")
        assert n["c"] == 1, n


def _stub_upstream_session_only(monkeypatch):
    import routes.player as rp
    class _Sess:
        def get(self, url, headers=None, stream=None, timeout=None):
            return _Upstream()
    for mod in (rp, H):
        monkeypatch.setattr(mod, "_get_stream_session", lambda: _Sess(), raising=False)
    H._audio_url_cache.clear()


class TestStatsDerivedRowsKeepPlatform:
    """统计来源的视图（/api/my/music）必须保留歌曲的真实平台（审查 Important #2）。
    回退播放会把 netease_9 记进 play_stats；旧实现硬编码 platform=bilibili 且
    _bvid=netease_9，前端收藏/加歌单时会拼出 bilibili_netease_9（永久不可播）。"""

    def test_netease_row_in_my_music_keeps_platform(self, client):
        dev = {"X-Device-Id": "statsrow-device-0001"}
        r = client.post("/api/player/url", headers=dev, json={
            "song": {"id": "netease_9", "title": "夜曲", "artist": "周杰伦", "duration": 226,
                      "play_url": "/api/stream/netease?id=9"},
        })
        assert r.status_code == 200, r.get_json()
        r = client.get("/api/my/music?limit=10", headers=dev)
        assert r.status_code == 200, r.get_json()
        rows = (r.get_json() or {}).get("top") or []
        hit = next((s for s in rows if s.get("id") == "netease_9"), None)
        assert hit is not None, rows
        assert hit["platform"] == "netease", hit
        assert not hit.get("_bvid"), hit          # netease 行没有 _bvid
        # bilibili 行不受影响
        r = client.post("/api/player/url", headers=dev, json={
            "song": {"id": "bilibili_BV1xx", "title": "B歌", "artist": "UP", "duration": 100,
                      "play_url": "/api/stream/bilibili?bvid=BV1xx"},
        })
        assert r.status_code == 200
        rows = (client.get("/api/my/music?limit=10", headers=dev).get_json() or {}).get("top") or []
        bi = next((s for s in rows if s.get("id") == "bilibili_BV1xx"), None)
        assert bi is not None, rows
        assert bi["platform"] == "bilibili" and bi["_bvid"] == "BV1xx", bi


class TestLegacyStreamRespectsEnabled:
    """审查 Minor #3：旧路径 /api/stream/bilibili 与通用路径一样遵守音源开关"""

    def test_legacy_bilibili_stream_404_when_disabled(self, client, monkeypatch):
        from sources import get_provider
        p = get_provider("bilibili")
        # enabled 时 _proxy_stream 走到解析失败分支（无网，get_stream_url 打桩）
        monkeypatch.setattr(p, "get_stream_url", lambda pid: None, raising=False)
        monkeypatch.setattr(p, "resolve_audio", lambda pid: None, raising=False)
        assert client.get("/api/stream/bilibili?bvid=BV1x").get_data(as_text=True) != "Source unavailable"
        monkeypatch.setattr(p, "enabled", False)
        r = client.get("/api/stream/bilibili?bvid=BV1x")
        assert r.status_code == 404
        assert r.get_data(as_text=True) == "Source unavailable"
