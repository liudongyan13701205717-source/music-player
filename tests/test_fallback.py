"""
播放回退（不依赖网络）
当一首歌在其音源解析失败时，自动改用另一个启用的音源播放同一首歌。
运行：pytest tests/test_fallback.py -v
"""
import os
import tempfile

_test_dir = tempfile.mkdtemp(prefix="music_fallback_test_")
os.environ.setdefault("MUSIC_DB_PATH", os.path.join(_test_dir, "test.db"))
os.environ.setdefault("MUSIC_ADMIN_PASSWORD_HASH", "$2b$04$abcdefghijklmnopqrstuvabcdefghijklmnopqrstuvwxyz012345")

import pytest  # noqa: E402

from app import app  # noqa: E402
import core.helpers as H  # noqa: E402
import routes.player as RP  # noqa: E402
import sources as sources_mod  # noqa: E402
from sources.base import SourceProvider  # noqa: E402


@pytest.fixture()
def client():
    return app.test_client()


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    H._PLAYABLE_CACHE.clear()
    H._audio_url_cache.clear()
    monkeypatch.delenv("MUSIC_SOURCE_FALLBACK", raising=False)
    # 绝不触网
    class _Sess:
        def get(self, *a, **k):
            raise AssertionError("fallback test attempted a network request")
    for mod in (RP, H):
        monkeypatch.setattr(mod, "_get_stream_session", lambda: _Sess(), raising=False)
    yield
    H._PLAYABLE_CACHE.clear()
    H._audio_url_cache.clear()


class _Prov(SourceProvider):
    """可控的假 provider：playable 是一组能解析出音频的平台内 id；search_results 是搜索返回。
    继承 SourceProvider 以获得 strip_prefix / full_id 等工具方法。"""
    def __init__(self, name, playable=(), search_results=(), enabled=True):
        self.name, self.display_name, self.enabled = name, name, enabled
        self.playable, self.search_results = set(playable), list(search_results)
        self.resolved, self.searched = [], []

    def resolve_audio(self, song_id):
        pid = str(song_id).replace(self.name + "_", "", 1)
        self.resolved.append(pid)
        return "http://%s/%s.mp3" % (self.name, pid) if pid in self.playable else None

    def get_stream_url(self, song_id):
        pid = str(song_id).replace(self.name + "_", "", 1)
        return "/api/stream/%s?id=%s" % (self.name, pid) if pid in self.playable else None

    def search(self, query, limit=10):
        self.searched.append(query)
        return [dict(r) for r in self.search_results][:limit]

    def proxy_headers(self):
        return {}


def _song(provider, pid, title="夜曲", artist="周杰伦", **extra):
    d = {"id": "%s_%s" % (provider, pid), "platform": provider, "title": title, "artist": artist, "duration": 200}
    d.update(extra)
    return d


@pytest.fixture()
def sources(monkeypatch):
    """两个假源。默认：bilibili 的 'bad' 不可播；netease 的 '9' 可播。返回 (b, n) 以便按需调整。

    只 patch `sources` 模块上的两个名字——路由与 helpers 都是在函数内 `from sources import ...`，
    运行时才取值，所以 patch 模块属性对它们都生效。还原完全交给 monkeypatch，不要手动 setitem 还原：
    手动还原本身会被 monkeypatch 记成一次新的修改，teardown 后反而把假函数留在那里，泄漏到其他测试文件。
    """
    b = _Prov("bilibili", playable=())
    n = _Prov("netease", playable=("9",))
    reg = {"bilibili": b, "netease": n}
    monkeypatch.setattr(sources_mod, "get_provider", lambda name: reg.get(name), raising=False)
    monkeypatch.setattr(sources_mod, "get_providers",
                        lambda enabled_only=True: [p for p in reg.values() if p.enabled or not enabled_only], raising=False)
    return b, n


# ===========================================================================
# 1. 用 alt_sources 回退
# ===========================================================================
class TestFallbackViaAltSources:
    def test_alt_source_is_used(self, client, sources):
        b, n = sources
        song = _song("bilibili", "bad", alt_sources=["netease_9"])
        r = client.post("/api/player/url", json={"song": song})
        assert r.status_code == 200, r.get_json()
        d = r.get_json()
        assert d["url"] == "/api/stream/netease?id=9"
        assert d["fallback"] is True
        assert d["fallback_from"] == "bilibili"
        assert d["song"]["id"] == "netease_9"
        assert d["song"]["platform"] == "netease"

    def test_no_fallback_when_song_plays_normally(self, client, sources):
        b, n = sources
        b.playable = {"ok"}
        r = client.post("/api/player/url", json={"song": _song("bilibili", "ok", alt_sources=["netease_9"])})
        assert r.status_code == 200
        d = r.get_json()
        assert d["url"] == "/api/stream/bilibili?id=ok"
        assert "fallback" not in d
        assert n.resolved == []                                    # 没碰备选

    def test_tries_every_alt_until_one_works(self, client, sources):
        b, n = sources
        n.playable = {"good"}
        song = _song("bilibili", "bad", alt_sources=["netease_x", "netease_good", "netease_y"])
        r = client.post("/api/player/url", json={"song": song})
        assert r.status_code == 200
        assert r.get_json()["url"] == "/api/stream/netease?id=good"

    def test_alt_from_same_provider_is_skipped(self, client, sources):
        """alt_sources 里来自原音源（同样不可播）的项不应被反复尝试"""
        b, n = sources
        n.playable = {"z"}
        song = _song("bilibili", "bad", alt_sources=["bilibili_other", "netease_z"])
        r = client.post("/api/player/url", json={"song": song})
        assert r.status_code == 200
        assert r.get_json()["url"] == "/api/stream/netease?id=z"


# ===========================================================================
# 2. 没有 alt_sources 时按标题+歌手搜索
# ===========================================================================
class TestFallbackViaSearch:
    def test_exact_title_and_artist_match(self, client, sources):
        b, n = sources
        n.playable = {"orig"}
        n.search_results = [_song("netease", "1", "夜曲", "别人"),                        # 歌手不对
                            _song("netease", "orig", "夜曲", "周杰伦")]
        r = client.post("/api/player/url", json={"song": _song("bilibili", "bad")})
        assert r.status_code == 200
        d = r.get_json()
        assert d["url"] == "/api/stream/netease?id=orig"
        assert d["fallback"] is True
        assert n.searched and "夜曲" in n.searched[0] and "周杰伦" in n.searched[0]

    def test_cover_versions_are_not_accepted(self, client, sources):
        """真实数据：网易云把翻唱排在前面。歌手不一致 → 不能回退到翻唱版。"""
        b, n = sources
        n.playable = {"piano", "favor", "timi"}
        n.search_results = [_song("netease", "piano", "夜曲 (钢琴版)", "纪钧瀚"),
                            _song("netease", "favor", "夜曲", "Favor"),
                            _song("netease", "timi", "夜曲", "提米FM")]
        r = client.post("/api/player/url", json={"song": _song("bilibili", "bad", "夜曲", "周杰伦")})
        assert r.status_code == 404
        assert "fallback" not in r.get_json()

    def test_different_title_is_not_accepted(self, client, sources):
        """真实数据：B 站搜索会返回跑题的结果。标题不一致 → 不算同一首歌。"""
        b, n = sources
        n.playable = {"sunny"}
        n.search_results = [_song("netease", "sunny", "晴天", "周杰伦")]
        r = client.post("/api/player/url", json={"song": _song("bilibili", "bad", "夜曲", "周杰伦")})
        assert r.status_code == 404

    def test_bracketed_title_counts_as_same_song(self, client, sources):
        b, n = sources
        n.playable = {"live"}
        n.search_results = [_song("netease", "live", "夜曲 (Live)", "周杰伦")]
        r = client.post("/api/player/url", json={"song": _song("bilibili", "bad", "夜曲", "周杰伦")})
        assert r.status_code == 200 and r.get_json()["fallback"] is True

    def test_unplayable_search_hit_is_not_used(self, client, sources):
        """搜到了同名同歌手，但它自己也解析失败 → 不算回退成功"""
        b, n = sources
        n.playable = set()
        n.search_results = [_song("netease", "dead", "夜曲", "周杰伦")]
        r = client.post("/api/player/url", json={"song": _song("bilibili", "bad", "夜曲", "周杰伦")})
        assert r.status_code == 404

    def test_bilibili_style_titles_match_by_containment(self, client, sources):
        """真实数据：B 站结果的 artist 字段是 UP 主名而不是歌手，标题里混着歌名+歌手+描述。
        例如 artist='jlrsleofm' title='朴树《平凡之路》百万豪装录音棚大声听'。
        所以对 B 站不能要求标题/歌手相等，而是：歌名与歌手名都出现在标题里。"""
        b, n = sources
        b.playable = {"pu1"}
        b.search_results = [
            _song("bilibili", "pu1", "朴树《平凡之路》百万豪装录音棚大声听", "jlrsleofm"),
            _song("bilibili", "pu2", "平凡之路无损音质伴奏mv", "飘落栖林"),            # 没有"朴树" → 伴奏，不该匹配
        ]
        r = client.post("/api/player/url", json={"song": _song("netease", "dead", "平凡之路", "朴树")})
        assert r.status_code == 200, r.get_json()
        assert r.get_json()["url"] == "/api/stream/bilibili?id=pu1"

    def test_accompaniment_and_unrelated_video_not_matched(self, client, sources):
        """只有歌名、没有歌手（伴奏/纯音乐），或只有歌手、没有歌名（同歌手别的歌）→ 都不算"""
        b, n = sources
        b.playable = {"acc", "other"}
        b.search_results = [
            _song("bilibili", "acc", "平凡之路 无损音质 伴奏mv", "某人"),
            _song("bilibili", "other", "朴树《生如夏花》", "某人"),                    # 同歌手，不同歌
        ]
        r = client.post("/api/player/url", json={"song": _song("netease", "dead", "平凡之路", "朴树")})
        assert r.status_code == 404

    def test_cover_by_other_artist_on_bilibili_not_matched(self, client, sources):
        """标题里有歌名但没有原歌手名（翻唱）→ 不匹配"""
        b, n = sources
        b.playable = {"cov"}
        b.search_results = [_song("bilibili", "cov", "《平凡之路》翻唱 小明", "up")]
        r = client.post("/api/player/url", json={"song": _song("netease", "dead", "平凡之路", "朴树")})
        assert r.status_code == 404

    def test_alt_sources_preferred_over_search(self, client, sources):
        """有 alt_sources 时不再发起搜索（alt 是搜索时记录的同一行，更准）"""
        b, n = sources
        n.playable = {"alt"}
        r = client.post("/api/player/url", json={"song": _song("bilibili", "bad", alt_sources=["netease_alt"])})
        assert r.status_code == 200
        assert n.searched == []


# ===========================================================================
# 3. 开关 / 关闭的源 / 全部失败 / 不递归
# ===========================================================================
class TestFallbackGuards:
    def test_env_switch_disables_fallback(self, client, sources, monkeypatch):
        b, n = sources
        monkeypatch.setenv("MUSIC_SOURCE_FALLBACK", "0")
        r = client.post("/api/player/url", json={"song": _song("bilibili", "bad", alt_sources=["netease_9"])})
        assert r.status_code == 404
        assert n.resolved == []                                     # 完全没碰备选

    def test_disabled_provider_is_not_used(self, client, sources):
        b, n = sources
        n.enabled = False
        r = client.post("/api/player/url", json={"song": _song("bilibili", "bad", alt_sources=["netease_9"])})
        assert r.status_code == 404
        assert n.resolved == []                                     # 关闭的源连 resolve 都不调
        assert n.searched == []

    def test_all_alternatives_fail_returns_original_error(self, client, sources):
        b, n = sources
        n.playable = set()
        r = client.post("/api/player/url", json={"song": _song("bilibili", "bad", alt_sources=["netease_1", "netease_2"])})
        assert r.status_code == 404
        d = r.get_json()
        assert "fallback" not in d
        assert "无法播放" in d["error"] or "已下架" in d["error"]

    def test_fallback_does_not_recurse(self, client, sources):
        """备选自身不可播、且它也带 alt_sources → 不再展开第二层。"""
        b, n = sources
        n.playable = set()
        # 唯一"备选"是 netease 的 dead；它自己也有 alt_sources 指回 bilibili——不能绕回来
        n.search_results = [dict(_song("netease", "dead", "夜曲", "周杰伦"), alt_sources=["bilibili_other"])]
        b.playable = {"other"}                                       # 如果递归，会解析到 bilibili/other 并"成功"
        r = client.post("/api/player/url", json={"song": _song("bilibili", "bad", "夜曲", "周杰伦")})
        assert r.status_code == 404

    def test_only_one_layer_of_search(self, client, sources):
        """回退只搜其他源一次，不会无限查找"""
        b, n = sources
        n.playable = set()
        client.post("/api/player/url", json={"song": _song("bilibili", "bad", "夜曲", "周杰伦")})
        assert len(n.searched) <= 1

    def test_unknown_song_still_400(self, client, sources):
        r = client.post("/api/player/url", json={"song": {"id": "kugou_x", "platform": "kugou"}})
        assert r.status_code == 400


# ===========================================================================
# 4. 统计记录的是实际播放的那一条
# ===========================================================================
class TestPlayStatsRecordActualSong:
    def test_record_play_gets_the_alternative(self, client, sources, monkeypatch):
        b, n = sources
        recorded = []
        import core.database as db
        monkeypatch.setattr(db, "record_play", lambda *a, **k: recorded.append((a, k)))
        r = client.post("/api/player/url", json={"song": _song("bilibili", "bad", "夜曲", "周杰伦", alt_sources=["netease_9"])})
        assert r.status_code == 200
        assert len(recorded) == 1
        args, kw = recorded[0]
        assert args and args[0] == "netease_9", recorded           # 记的是备选，不是原歌
