"""
网易云音源 provider 测试（不依赖网络）
桩数据按 2026-12-26 抓到的真实响应结构构造：
  - GET /api/search/get                  → {"result": {"songs": [...]}, "code": 200}；song.album **没有** picUrl
  - GET /api/song/detail?ids=[..]        → {"songs": [{"id", "album": {"picUrl": ...}}], "code": 200}  （一次批量补封面）
  - GET /api/song/enhance/player/url     → {"data": [{"id", "url", "code", "br"}], "code": 200}；ids 是 JSON 数组字符串
运行：pytest tests/test_source_netease.py -v
"""
import json
import os
import tempfile

_test_dir = tempfile.mkdtemp(prefix="music_netease_test_")
os.environ.setdefault("MUSIC_DB_PATH", os.path.join(_test_dir, "test.db"))
os.environ.setdefault("MUSIC_ADMIN_PASSWORD_HASH", "$2b$04$abcdefghijklmnopqrstuvabcdefghijklmnopqrstuvwxyz012345")


def _netease_song(sid=1945895728, name="夜曲", artists=("周杰伦",), duration_ms=226000, album_id=260499608):
    """结构对照真实响应：album 里没有 picUrl（只有 picId / artist）"""
    return {
        "id": sid, "name": name, "duration": duration_ms, "fee": 8, "ftype": 0, "mark": 0, "mvid": 0,
        "rtype": 0, "status": 1, "alias": [], "copyrightId": 1,
        "album": {
            "id": album_id, "name": "十一月的萧邦", "picId": 109951170413587092, "publishTime": 1130000000000,
            "size": 1, "status": 1,
            "artist": {"name": "", "id": 0, "picId": 0, "img1v1Url": "https://p2.music.126.net/singer.jpg"},
        },
        "artists": [{"name": n, "id": i + 1, "alias": [], "img1v1Url": ""} for i, n in enumerate(artists)],
        "artist": None,
    }


class _Resp:
    def __init__(self, body):
        self._body, self.status_code, self.text = body, 200, body

    def json(self):
        return json.loads(self._body)

    def raise_for_status(self):
        pass


def _stub(monkeypatch, search=None, detail=None, play=None, fail_on=()):
    """给 sources.netease.requests.get 打桩。返回调用记录 [(url, params)]。
    search/detail/play 传 dict（会被 dumps）或 None（用默认空响应）。fail_on: URL 子串，命中则抛 ConnectionError。"""
    import sources.netease as ne
    calls = []
    dumps = json.dumps

    def fake_get(url, params=None, headers=None, timeout=None, **kw):
        calls.append((url, dict(params or {})))
        for key in fail_on:
            if key in url:
                raise ConnectionError("simulated network failure")
        if "/api/search/get" in url:
            return _Resp(dumps(search if search is not None else {"result": {"songs": []}, "code": 200}))
        if "/api/song/detail" in url:
            return _Resp(dumps(detail if detail is not None else {"songs": [], "code": 200}))
        if "/api/song/enhance/player/url" in url:
            return _Resp(dumps(play if play is not None else {"data": [], "code": 200}))
        return _Resp("{}")

    monkeypatch.setattr(ne.requests, "get", fake_get)
    return calls


def _p():
    from sources import get_provider
    p = get_provider("netease")
    assert p is not None, "netease provider 未注册"
    return p


# ===========================================================================
# 注册
# ===========================================================================
class TestRegistration:
    def test_provider_registered(self):
        p = _p()
        assert p.name == "netease"
        assert p.display_name == "网易云音乐"
        assert p.enabled is True

    def test_both_sources_registered(self):
        from sources import get_providers
        assert [x.name for x in get_providers()] == ["bilibili", "netease"]


# ===========================================================================
# 搜索 → 统一结构
# ===========================================================================
class TestSearch:
    def test_normalizes_fields(self, monkeypatch):
        songs = [_netease_song(1945895728, "夜曲", ("周杰伦",), 226000),
                 _netease_song(1934001, "彩虹", ("周杰伦", "袁咏琳"), 240500)]
        detail = {"songs": [{"id": 1945895728, "album": {"picUrl": "https://p1.music.126.net/a.jpg"}},
                            {"id": 1934001, "album": {"picUrl": "https://p1.music.126.net/b.jpg"}}], "code": 200}
        _stub(monkeypatch, search={"result": {"songs": songs}, "code": 200}, detail=detail)
        res = _p().search("周杰伦 夜曲", 10)
        assert len(res) == 2
        a, b = res
        assert a["id"] == "netease_1945895728"
        assert a["platform"] == "netease" and a["source_name"] == "netease"
        assert a["title"] == "夜曲" and a["artist"] == "周杰伦" and a["album"] == "十一月的萧邦"
        assert a["duration"] == 226 and isinstance(a["duration"], int)   # 226000 ms → 226 s
        assert a["cover_url"] == "https://p1.music.126.net/a.jpg"
        assert a["play_url"] == ""
        assert b["artist"] == "周杰伦/袁咏琳"                            # 多歌手
        assert b["duration"] == 240                                      # 240500 ms → 240 s

    def test_cover_lookup_is_one_batched_request(self, monkeypatch):
        """封面不在搜索结果里；用 /api/song/detail 一次批量补齐，而不是每首歌一次"""
        songs = [_netease_song(i, "歌%d" % i) for i in (11, 12, 13)]
        detail = {"songs": [{"id": i, "album": {"picUrl": "https://p1.music.126.net/%d.jpg" % i}} for i in (11, 12, 13)], "code": 200}
        calls = _stub(monkeypatch, search={"result": {"songs": songs}, "code": 200}, detail=detail)
        res = _p().search("x", 10)
        detail_calls = [c for c in calls if "/api/song/detail" in c[0]]
        assert len(detail_calls) == 1, "封面应一次批量请求，实际 %d 次" % len(detail_calls)
        assert sorted(json.loads(detail_calls[0][1]["ids"])) == [11, 12, 13]
        assert [r["cover_url"] for r in res] == ["https://p1.music.126.net/11.jpg",
                                                 "https://p1.music.126.net/12.jpg",
                                                 "https://p1.music.126.net/13.jpg"]

    def test_song_without_album_still_returned(self, monkeypatch):
        s = _netease_song(31, "无专辑")
        s["album"] = None
        _stub(monkeypatch, search={"result": {"songs": [s]}, "code": 200})
        res = _p().search("x", 5)
        assert len(res) == 1 and res[0]["album"] == "" and res[0]["cover_url"] == ""

    def test_survives_cover_endpoint_failure(self, monkeypatch):
        """封面接口挂了：歌还在，只是 cover_url 为空"""
        _stub(monkeypatch, search={"result": {"songs": [_netease_song(21, "歌21")]}, "code": 200}, fail_on=["/api/song/detail"])
        res = _p().search("x", 10)
        assert len(res) == 1 and res[0]["cover_url"] == "" and res[0]["id"] == "netease_21"

    def test_respects_limit(self, monkeypatch):
        songs = [_netease_song(100 + i, "歌%d" % i) for i in range(10)]
        _stub(monkeypatch, search={"result": {"songs": songs}, "code": 200})
        assert len(_p().search("x", 3)) == 3

    def test_empty_when_code_not_200(self, monkeypatch):
        _stub(monkeypatch, search={"code": 400, "result": None})
        assert _p().search("x", 5) == []

    def test_empty_when_no_songs(self, monkeypatch):
        _stub(monkeypatch, search={"result": {"songCount": 0, "songs": []}, "code": 200})
        assert _p().search("zzz_nomatch", 5) == []

    def test_swallows_network_exception(self, monkeypatch):
        _stub(monkeypatch, fail_on=["/api/search/get"])
        assert _p().search("x", 5) == []

    def test_sends_search_params(self, monkeypatch):
        calls = _stub(monkeypatch)
        _p().search("晴天", 7)
        url, params = calls[0]
        assert "/api/search/get" in url
        assert params["type"] == 1 and params["s"] == "晴天" and params["limit"] == 7


# ===========================================================================
# 解析播放地址
# ===========================================================================
class TestResolveAudio:
    @staticmethod
    def _play(url, code=200):
        return {"data": [{"id": 1, "url": url, "code": code, "br": 320000}], "code": 200}

    def test_returns_url_when_playable(self, monkeypatch):
        _stub(monkeypatch, play=self._play("http://m801.music.126.net/x.mp3"))
        assert _p().resolve_audio("1945895728") == "http://m801.music.126.net/x.mp3"

    def test_accepts_prefixed_id_and_sends_json_array(self, monkeypatch):
        calls = _stub(monkeypatch, play=self._play("http://m/x.mp3"))
        assert _p().resolve_audio("netease_1945895728") == "http://m/x.mp3"
        url, params = [c for c in calls if "player/url" in c[0]][0]
        assert params["ids"] == "[1945895728]"          # JSON 数组字符串，不是裸数字
        assert params["br"] == "320000"

    def test_none_on_code_minus_110(self, monkeypatch):
        """fee=1 的歌实测返回 code=-110"""
        _stub(monkeypatch, play=self._play(None, -110))
        assert _p().resolve_audio("1") is None

    def test_none_on_null_url(self, monkeypatch):
        _stub(monkeypatch, play=self._play(None, 200))
        assert _p().resolve_audio("1") is None

    def test_none_on_empty_data(self, monkeypatch):
        _stub(monkeypatch, play={"data": [], "code": 200})
        assert _p().resolve_audio("1") is None

    def test_none_on_network_exception(self, monkeypatch):
        _stub(monkeypatch, fail_on=["player/url"])
        assert _p().resolve_audio("1") is None

    def test_none_on_blank_id(self):
        assert _p().resolve_audio("") is None
        assert _p().resolve_audio(None) is None
        assert _p().resolve_audio("netease_") is None


# ===========================================================================
# 流地址 / 请求头
# ===========================================================================
class TestStream:
    def test_stream_url(self):
        p = _p()
        assert p.get_stream_url("1945895728") == "/api/stream/netease?id=1945895728"
        assert p.get_stream_url("netease_1945895728") == "/api/stream/netease?id=1945895728"

    def test_stream_url_none_on_blank(self):
        assert _p().get_stream_url("") is None
        assert _p().get_stream_url(None) is None

    def test_proxy_headers(self):
        h = _p().proxy_headers()
        assert h.get("User-Agent")
        assert "music.163.com" in h.get("Referer", "")
