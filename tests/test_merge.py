"""
搜索多源合并（不依赖网络）
用假 provider 测合并算法本身：轮转顺序 / 同名歌去重并记录 alt_sources / 关闭的源不参与
运行：pytest tests/test_merge.py -v
"""
import os
import tempfile

os.environ.setdefault("MUSIC_ADMIN_PASSWORD_HASH", "$2b$04$abcdefghijklmnopqrstuvabcdefghijklmnopqrstuvwxyz012345")

import pytest  # noqa: E402

import core.aggregator as agg  # noqa: E402
from sources import get_provider, get_providers  # noqa: E402


@pytest.fixture(autouse=True)
def _no_live_sources(monkeypatch):
    """安全网：合并测试绝不触网。若实现没有读 get_providers 而是走了真实 provider，
    这里会让调用立刻失败（而不是去打真实接口、把测试拖到几十秒）。"""
    def _refuse(*a, **k):
        raise AssertionError("merge test reached a real provider — stub not in effect")
    for p in get_providers(enabled_only=False):
        monkeypatch.setattr(type(p), "search", _refuse)
    monkeypatch.setattr(type(p), "resolve_audio", _refuse)
    yield


class _FakeProvider:
    """最小假 provider：只实现 search"""
    def __init__(self, name, results, enabled=True):
        self.name, self.display_name, self.enabled = name, name, enabled
        self._results = results
        self.calls = 0

    def search(self, query, limit=10):
        self.calls += 1
        return [dict(r) for r in self._results][:limit]

    def resolve_audio(self, song_id):
        return None

    def get_stream_url(self, song_id):
        return None


def _song(provider, n, title=None, artist="歌手"):
    return {"id": "%s_%d" % (provider, n), "platform": provider, "source_name": provider,
            "title": title or ("歌%d" % n), "artist": artist, "duration": 100, "cover_url": "", "play_url": ""}


@pytest.fixture()
def two_sources(monkeypatch):
    """用两个假 provider 替换注册表里的真实源。两源的歌标题不同（否则会被去重合并）。"""
    a = _FakeProvider("alpha", [_song("alpha", i, "甲歌%d" % i) for i in (1, 2, 3)])
    b = _FakeProvider("beta", [_song("beta", i, "乙歌%d" % i) for i in (1, 2, 3)])
    monkeypatch.setattr(agg, "get_providers", lambda enabled_only=True: [p for p in (a, b) if p.enabled or not enabled_only], raising=False)
    return a, b


class TestRoundRobin:
    def test_results_alternate_between_sources(self, two_sources):
        """轮转：a1,b1,a2,b2,a3,b3 —— 而不是 a1,a2,a3,b1,b2,b3"""
        a, b = two_sources
        out = agg.search_all("q", 10)["results"]
        assert [x["id"] for x in out] == ["alpha_1", "beta_1", "alpha_2", "beta_2", "alpha_3", "beta_3"]

    def test_respects_limit(self, two_sources):
        out = agg.search_all("q", 4)["results"]
        assert [x["id"] for x in out] == ["alpha_1", "beta_1", "alpha_2", "beta_2"]

    def test_uneven_sources_keep_order(self, monkeypatch):
        """一个源结果少：用完后另一个源接着排，不丢也不重复"""
        a = _FakeProvider("alpha", [_song("alpha", i, "甲歌%d" % i) for i in (1, 2, 3)])
        b = _FakeProvider("beta", [_song("beta", 1, "乙歌1")])
        monkeypatch.setattr(agg, "get_providers", lambda enabled_only=True: [a, b], raising=False)
        out = agg.search_all("q", 10)["results"]
        assert [x["id"] for x in out] == ["alpha_1", "beta_1", "alpha_2", "alpha_3"]

    def test_single_source_unchanged(self, monkeypatch):
        """只有一个源时，结果与源自身的顺序一致（B 站单独存在时的旧行为）"""
        a = _FakeProvider("alpha", [_song("alpha", i) for i in (1, 2, 3)])
        monkeypatch.setattr(agg, "get_providers", lambda enabled_only=True: [a], raising=False)
        out = agg.search_all("q", 10)["results"]
        assert [x["id"] for x in out] == ["alpha_1", "alpha_2", "alpha_3"]
        assert all("alt_sources" not in x for x in out)

    def test_each_source_asked_for_limit_results(self, two_sources):
        a, b = two_sources
        agg.search_all("q", 5)
        assert a.calls == 1 and b.calls == 1

    def test_response_shape_unchanged(self, two_sources):
        d = agg.search_all("q", 10)
        assert set(d.keys()) >= {"results", "total"}   # v2.0.0 起追加 has_more/page（无限滚动）
        assert d["page"] == 1 and d["has_more"] in (True, False)
        assert d["total"] == len(d["results"])

    def test_play_url_is_stripped(self, monkeypatch):
        """回归：不把真实播放地址泄露给前端（现有行为）"""
        a = _FakeProvider("alpha", [dict(_song("alpha", 1), play_url="http://secret/audio.mp3")])
        monkeypatch.setattr(agg, "get_providers", lambda enabled_only=True: [a], raising=False)
        out = agg.search_all("q", 10)["results"]
        assert "play_url" not in out[0]


class TestDedup:
    def test_same_song_keeps_first_and_records_alt(self, monkeypatch):
        """两源同一首歌 → 只留先出现的那条，另一条的 id 记进 alt_sources"""
        a = _FakeProvider("alpha", [_song("alpha", 1, "夜曲", "周杰伦")])
        b = _FakeProvider("beta", [_song("beta", 9, "夜曲", "周杰伦"), _song("beta", 2, "晴天", "周杰伦")])
        monkeypatch.setattr(agg, "get_providers", lambda enabled_only=True: [a, b], raising=False)
        out = agg.search_all("q", 10)["results"]
        assert [x["id"] for x in out] == ["alpha_1", "beta_2"]
        assert out[0]["alt_sources"] == ["beta_9"]
        assert "alt_sources" not in out[1]

    def test_dedup_normalises_brackets_and_case(self, monkeypatch):
        """标题里的括号内容、大小写、空白差异不算不同的歌"""
        a = _FakeProvider("alpha", [_song("alpha", 1, "Night  曲", "Jay")])
        b = _FakeProvider("beta", [_song("beta", 1, "night曲 (Live)", "jay"), _song("beta", 2, "别的歌", "jay")])
        monkeypatch.setattr(agg, "get_providers", lambda enabled_only=True: [a, b], raising=False)
        out = agg.search_all("q", 10)["results"]
        assert [x["id"] for x in out] == ["alpha_1", "beta_2"]

    def test_same_title_different_artist_not_merged(self, monkeypatch):
        """同标题不同歌手是不同的歌，不能合并"""
        a = _FakeProvider("alpha", [_song("alpha", 1, "夜曲", "周杰伦")])
        b = _FakeProvider("beta", [_song("beta", 1, "夜曲", "翻唱歌手")])
        monkeypatch.setattr(agg, "get_providers", lambda enabled_only=True: [a, b], raising=False)
        out = agg.search_all("q", 10)["results"]
        assert len(out) == 2

    def test_dedup_within_one_source(self, monkeypatch):
        """同一源内重复的歌也去重（原逻辑就有）"""
        a = _FakeProvider("alpha", [_song("alpha", 1, "夜曲", "周杰伦"), _song("alpha", 2, "夜曲", "周杰伦")])
        monkeypatch.setattr(agg, "get_providers", lambda enabled_only=True: [a], raising=False)
        out = agg.search_all("q", 10)["results"]
        assert [x["id"] for x in out] == ["alpha_1"]

    def test_alt_sources_accumulate(self, monkeypatch):
        p = [_FakeProvider(n, [_song(n, 1, "夜曲", "周杰伦")]) for n in ("a", "b", "c")]
        monkeypatch.setattr(agg, "get_providers", lambda enabled_only=True: p, raising=False)
        out = agg.search_all("q", 10)["results"]
        assert len(out) == 1
        assert out[0]["alt_sources"] == ["b_1", "c_1"]


class TestDisabledAndFailures:
    def test_disabled_source_excluded(self, two_sources):
        a, b = two_sources
        b.enabled = False
        out = agg.search_all("q", 10)["results"]
        assert [x["id"] for x in out] == ["alpha_1", "alpha_2", "alpha_3"]
        assert b.calls == 0

    def test_source_that_raises_is_skipped(self, monkeypatch):
        """约定：一个源出错不影响另一个"""
        class _Boom(_FakeProvider):
            def search(self, query, limit=10):
                raise RuntimeError("upstream down")
        a = _Boom("alpha", [])
        b = _FakeProvider("beta", [_song("beta", 1)])
        monkeypatch.setattr(agg, "get_providers", lambda enabled_only=True: [a, b], raising=False)
        out = agg.search_all("q", 10)["results"]
        assert [x["id"] for x in out] == ["beta_1"]

    def test_all_sources_fail_returns_empty(self, monkeypatch):
        class _Boom(_FakeProvider):
            def search(self, query, limit=10):
                raise RuntimeError("down")
        monkeypatch.setattr(agg, "get_providers", lambda enabled_only=True: [_Boom("a", []), _Boom("b", [])], raising=False)
        assert agg.search_all("q", 10) == {"results": [], "total": 0, "has_more": False, "page": 1}

    def test_no_enabled_sources_returns_empty(self, monkeypatch):
        monkeypatch.setattr(agg, "get_providers", lambda enabled_only=True: [], raising=False)
        assert agg.search_all("q", 10) == {"results": [], "total": 0, "has_more": False, "page": 1}


# ---------------------------------------------------------------------------
# 真实注册表上的冒烟（不联网：只验证 aggregator 用的是注册表里启用的 provider）
# ---------------------------------------------------------------------------
class TestUsesRegistry:
    def test_queries_every_enabled_registered_provider(self, monkeypatch):
        seen = []
        real = get_providers()
        for p in real:
            monkeypatch.setattr(type(p), "search", lambda self, q, limit=10, page=1, _n=p.name: (seen.append(_n) or []))
        agg.search_all("q", 10)
        assert seen == [p.name for p in real]


# ===========================================================================
# 相关性重排序（B 站式：关键词命中 > 标题干净 > 噪声降权）
# ===========================================================================
class TestRelevance:
    def _song(self, t, a, i="x"):
        return {"id": i, "title": t, "artist": a, "platform": "bilibili"}

    def test_score_orders_original_above_noise(self):
        from core.aggregator import relevance_score, _tokens
        qt = _tokens("夜曲 周杰伦"); qj = "夜曲周杰伦"
        orig = relevance_score(self._song("夜曲", "周杰伦"), qt, qj)
        cover = relevance_score(self._song("邓紫棋 cover 周杰伦夜曲", "AI实现明星翻唱"), qt, qj)
        noise = relevance_score(self._song("【测评】200元的蓝牙耳机值不值得买？", "小胖"), qt, qj)
        assert orig > cover > noise
        assert noise == 0.0

    def test_tokens_split_punct(self):
        from core.aggregator import _tokens
        assert _tokens("夜曲 周杰伦") == ["夜曲", "周杰伦"]
        assert _tokens("Jay 周杰伦 - 夜曲 (MV)") == ["jay", "周杰伦", "夜曲", "mv"]

    def test_search_all_reranks_by_relevance(self, monkeypatch):
        import core.aggregator as agg
        class Src:
            name = "fake"; display_name = "fake"
            def search(self, q, limit=10, page=1):
                # 故意把噪声放前面
                return [
                    {"id": "n1", "title": "【测评】200元的蓝牙耳机值不值得买？", "artist": "小胖"},
                    {"id": "c1", "title": "邓紫棋 cover 周杰伦夜曲", "artist": "AI实现明星翻唱"},
                    {"id": "o1", "title": "夜曲", "artist": "周杰伦"},
                    {"id": "o2", "title": "周杰伦 - 夜曲 MV 2160P修复版", "artist": "zyl"},
                ]
        monkeypatch.setattr(agg, "get_providers", lambda enabled_only=True: [Src()])
        out = agg.search_all("夜曲 周杰伦", 10)["results"]
        ids = [x["id"] for x in out]
        assert ids.index("o1") < ids.index("c1") < ids.index("n1"), ids
        assert ids[0] in ("o1", "o2")
