"""core.lyricmatch 单元测试：B站标题清洗 + 候选匹配（TDD 先行）。

复现用户反馈「B 站的音乐它没有歌词，所以歌词都是错误的」的根因：
1. _clean_artist_title 只处理 ASCII 括号且在首个连字符处盲切；
2. get_lyrics_from_netease/qq 直接取搜索第一首，零验证。
"""
import pytest

from app import app  # noqa: E402  （conftest 已先设 MUSIC_DB_PATH）

from core.lyricmatch import (
    clean_artist,
    clean_title,
    pick_best_match,
    title_similarity,
)


@pytest.fixture()
def client():
    return app.test_client()


# ===== clean_title：控制器实测探针（根因 1）=====
@pytest.mark.parametrize("raw,artist,want", [
    # 「-」右边是歌名：左侧是歌手（带 【4K60帧】 前缀标签）
    ("【4K60帧】周杰伦 - 夜曲 (超清修复版)", "周杰伦", "夜曲"),
    # 紧凑连字符 + 【动态歌词】 尾部标签
    ("周杰伦-夜曲【动态歌词】", "周杰伦", "夜曲"),
    # 《》书名号内是歌名
    ("林俊杰《修炼爱情》官方MV", "林俊杰", "修炼爱情"),
    # 探针标题：光年之外
    ("邓紫棋《光年之外》完整版", "邓紫棋", "光年之外"),
    # 「周深」大鱼 周深 版《大鱼》海棠 → 标题含多余歌手名/「版」字与书名号并存
    ("「周深」大鱼 周深 版《大鱼》海棠", "周深", "大鱼"),
    # 尾部 Live 年份 + 官方MV 描述符
    ("夜曲 Live 2023 官方MV", "周杰伦", "夜曲"),
])
def test_clean_title_probe_titles(raw, artist, want):
    assert clean_title(raw, artist) == want, (raw, clean_title(raw, artist))


def test_clean_title_keeps_hyphen_without_artist_match():
    # 无歌手匹配时不得盲切连字符（"Jay-Chou" 风格歌名必须存活）
    assert clean_title("Jay-Chou Style Song", "") == "Jay-Chou Style Song"
    # 艺术家与左侧不匹配：保留原文（不猜测哪边是歌名）
    assert clean_title("A-B-C", "邓紫棋") == "A-B-C"


def test_clean_title_garbage_and_empty():
    assert clean_title("", "任何") == ""
    assert clean_title(None, "任何") == ""
    assert clean_title("【4K60帧】", "任何") == ""
    assert clean_title("  \u00a0 ", "任何") == ""
    # 全是标签/描述词 → 空
    assert clean_title("【MV】(Live) 官方MV", "") == ""


def test_clean_title_strips_tag_noise():
    # 词首标签（含内容）
    assert clean_title("【高清修复】晴天", "周杰伦") == "晴天"
    # nbsp 规范化
    assert clean_title("晴天\u00a0\u00a0", "周杰伦") == "晴天"
    # feat./prod. 尾部
    assert clean_title("反方向的钟 feat. 周杰伦", "周杰伦") == "反方向的钟"
    # remix 尾部（大小写不敏感）
    assert clean_title("晴天 Remix", "周杰伦") == "晴天"


# ===== clean_artist =====
@pytest.mark.parametrize("raw,want", [
    ("周杰伦", "周杰伦"),
    ("周杰伦/费玉清", "周杰伦"),
    ("周杰伦、费玉清", "周杰伦"),
    ("周杰伦, 费玉清", "周杰伦"),
    ("周杰伦 & 费玉清", "周杰伦"),
    ("周杰伦 x 费玉清", "周杰伦"),
    ("周杰伦 feat. 费玉清", "周杰伦"),
    ("【官方】周杰伦", "周杰伦"),
    ("「周深」", "周深"),
    ("", ""),
    (None, ""),
])
def test_clean_artist_table(raw, want):
    assert clean_artist(raw) == want, (raw, clean_artist(raw))


def test_clean_artist_ascii_paren_split():
    # ASCII 括号注释 + 多人斜杠 → 取主（首个）歌手
    assert clean_artist("周杰伦 (feat. 费玉清)/林俊杰") == "周杰伦"


# ===== title_similarity =====
def test_similarity_exact():
    assert title_similarity("夜曲", "夜曲") == 1.0
    assert title_similarity("  Ye  QU ", "yequ") == 1.0


def test_similarity_containment():
    s = title_similarity("夜曲", "夜曲 (超清修复版)")
    assert s >= 0.8, s


def test_similarity_far():
    assert title_similarity("夜曲", "晴天") < 0.6
    assert title_similarity("夜曲", "修炼爱情") < 0.6


def test_similarity_fullwidth_and_punct():
    # 全角→半角 + 标点/空白剥离
    assert title_similarity("ｙｅｑｕ", "y e q u!") == 1.0
    # 空 → 0
    assert title_similarity("", "") == 0.0
    assert title_similarity("abc", "") == 0.0


# ===== pick_best_match =====
def _cand(title, artist):
    return {"title": title, "artist": artist}


def test_pick_exact_match_wins():
    cands = [_cand("晴天", "别人"), _cand("夜曲", "周杰伦")]
    got = pick_best_match(cands, "夜曲", "周杰伦")
    assert got is not None and got["title"] == "夜曲"


def test_pick_reject_low_title_sim():
    # 所有候选标题相似度 < 0.6 → None（宁缺勿错）
    cands = [_cand("晴天", "周杰伦"), _cand("七里香", "周杰伦")]
    assert pick_best_match(cands, "夜曲", "周杰伦") is None


def test_pick_accept_high_title_sim_artist_mismatch():
    # 标题精确（>=0.9）但歌手不同：接受（重名歌曲）
    cands = [_cand("夜曲", "无名氏")]
    got = pick_best_match(cands, "夜曲", "周杰伦")
    assert got is not None and got["title"] == "夜曲"


def test_pick_artist_token_slash():
    # 候选 "A/B" 形式歌手：任一 token 命中想要歌手即可
    cands = [_cand("千里之外", "周杰伦/费玉清")]
    got = pick_best_match(cands, "千里之外", "周杰伦")
    assert got is not None and got["title"] == "千里之外"


def test_pick_artist_mismatch_and_title_mid():
    # 标题相似度中等（0.6~0.9）且歌手不匹配 → 拒绝
    cands = [_cand("夜曲钢琴版爵士", "无名氏")]
    got = pick_best_match(cands, "夜曲", "周杰伦")
    assert got is None


def test_pick_ties_first():
    cands = [_cand("夜曲", "周杰伦"), _cand("夜曲", "周杰伦")]
    got = pick_best_match(cands, "夜曲", "周杰伦")
    assert got is cands[0]


def test_pick_empty_candidates():
    assert pick_best_match([], "夜曲", "周杰伦") is None


def test_pick_bilingual_tokens():
    # 候选歌手 token 与想要歌手的相似度部分匹配（中文近形不同人）
    cands = [_cand("大鱼", "周深"), _cand("大鱼", "周杰深")]
    got = pick_best_match(cands, "大鱼", "周深")
    assert got is not None and got["title"] == "大鱼"


# ===== get_lyrics_from_netease 集成（monkeypatch，无网络）=====
class _Resp:
    def __init__(self, body, status=200):
        self._body, self.status_code = body, status
        self.text = body

    def json(self):
        import json as _json
        return _json.loads(self._body)


def test_netease_picks_third_not_first(monkeypatch):
    """搜索第一首是错的歌、第三首是对的 → 必须返回第三首的歌词（根因 2）。
    候选用 netease 真实字段 artists。"""
    import json as _json
    import requests as _requests
    import sources.bilibili as blib

    search_body = _json.dumps({"code": 200, "result": {"songs": [
        {"id": 11, "name": "晴天", "artists": [{"name": "周杰伦"}]},
        {"id": 12, "name": "七里香", "artists": [{"name": "周杰伦"}]},
        {"id": 13, "name": "夜曲", "artists": [{"name": "周杰伦"}]},
    ]}})
    lyric_bodies = {
        "11": _json.dumps({"lrc": {"lyric": "[00:00.00]晴天歌词"}}),
        "12": _json.dumps({"lrc": {"lyric": "[00:00.00]七里香歌词"}}),
        "13": _json.dumps({"lrc": {"lyric": "[00:01.00]夜曲第一行\n[00:06.00]夜曲第二行\n"}}),
    }
    calls = []

    def fake_get(url, params=None, headers=None, timeout=None, **kw):
        calls.append(url)
        if "search/get" in url:
            return _Resp(search_body)
        if "song/lyric" in url:
            sid = url.split("id=")[1].split("&")[0]
            return _Resp(lyric_bodies[sid])
        return _Resp("{}", 404)

    monkeypatch.setattr(_requests, "get", fake_get)
    lyrics = blib.get_lyrics_from_netease("周杰伦", "【4K60帧】周杰伦 - 夜曲 (超清修复版)")
    assert lyrics, "应取到第三首夜曲的歌词"
    assert lyrics[0]["text"] == "夜曲第一行", lyrics
    assert "id=13" in "".join(c for c in calls if "song/lyric" in c)


def test_netease_none_match_returns_empty(monkeypatch):
    """所有候选都不匹配 → 返回 []（绝不返回错歌）；候选用 netease 旧版字段 ar。"""
    import json as _json
    import requests as _requests
    import sources.bilibili as blib

    search_body = _json.dumps({"code": 200, "result": {"songs": [
        {"id": 21, "name": "晴天", "ar": [{"name": "周杰伦"}]},
    ]}})
    lyric_bodies = {"21": _json.dumps({"lrc": {"lyric": "[00:00.00]晴天歌词"}})}

    def fake_get(url, params=None, headers=None, timeout=None, **kw):
        if "search/get" in url:
            return _Resp(search_body)
        if "song/lyric" in url:
            sid = url.split("id=")[1].split("&")[0]
            return _Resp(lyric_bodies[sid])
        return _Resp("{}", 404)

    monkeypatch.setattr(_requests, "get", fake_get)
    lyrics = blib.get_lyrics_from_netease("周杰伦", "周杰伦 - 夜曲")
    assert lyrics == []


# ===== ReDoS 回归（安全修复 round 1）=====
import time


def _timed(fn, *args):
    t0 = time.perf_counter()
    fn(*args)
    return time.perf_counter() - t0


def test_redos_tail_desc_clean_title():
    r"""嵌套量词灾难回溯：'夜曲'+' 完整版'*8+'x' 旧正则实测 ~11s（审稿人报 9.5s）→ 修复后 < 0.5s"""
    adversarial = "夜曲" + " 完整版" * 8 + "x"
    elapsed = _timed(clean_title, adversarial, "周杰伦")
    assert elapsed < 0.5, "clean_title ReDoS: %.2fs" % elapsed


def test_redos_similarity_digit_tail():
    r"""(live|...|\d+)+$ 嵌套 \d+：'夜曲'+'1'*22+'x' 旧正则实测 1.8s → 修复后 < 0.5s"""
    adversarial = "夜曲" + "1" * 22 + "x"
    elapsed = _timed(title_similarity, "夜曲", adversarial)
    assert elapsed < 0.5, "title_similarity ReDoS: %.2fs" % elapsed


def test_redos_similarity_10k_digit_tail():
    """10k 字符数字尾：清洗/相似度路径都必须 < 0.5s（防超长输入放大）"""
    adversarial = "夜曲 完整版" + "1" * 10000
    elapsed = _timed(clean_title, adversarial, "周杰伦")
    assert elapsed < 0.5, "clean_title 10k digit tail: %.2fs" % elapsed
    adversarial2 = "夜曲" + "1" * 10000
    elapsed2 = _timed(title_similarity, "夜曲", adversarial2)
    assert elapsed2 < 0.5, "title_similarity 10k digit tail: %.2fs" % elapsed2


# ===== 限流：反馈端点 429 形状（安全修复 round 1）=====
def test_lyrics_feedback_rate_limited_429(client, monkeypatch):
    """/api/lyrics/feedback 限流后 429，形状与其他端点一致：{"error": ...}"""
    from collections import defaultdict
    from routes import common

    monkeypatch.setattr(common, "_RATE_BUCKETS", defaultdict(list))
    now = time.time()
    common._RATE_BUCKETS["127.0.0.1"].extend([now] * common._RATE_LIMIT_MAX)
    r = client.post("/api/lyrics/feedback", json={"song_id": "bilibili_BV1rl01", "reason": "wrong"})
    assert r.status_code == 429
    assert "error" in r.get_json()


# ===== 路由层 =====
def test_lyrics_route_returns_matched_title(client, monkeypatch):
    """/api/lyrics 响应携带 matched_title/matched_artist（UI 展示匹配到了哪首）"""
    import sources.bilibili as blib

    def fake_multi(artist, title, duration=None):
        # 模拟真实 get_lyrics_multi：命中时把所选候选记到 last_matched
        fake_multi.last_matched = {"title": "夜曲", "artist": "周杰伦"}
        return [{"time": 1.0, "text": "行"}]

    fake_multi.last_matched = None
    monkeypatch.setattr(blib, "get_lyrics_multi", fake_multi)
    r = client.get("/api/lyrics?song_id=bilibili_BV1mt01&artist=周杰伦&title=夜曲")
    assert r.status_code == 200
    d = r.get_json()
    assert d["success"] is True
    assert d.get("matched_title") == "夜曲"
    assert d.get("matched_artist") == "周杰伦"


def test_lyrics_route_no_match_msg(client, monkeypatch):
    import sources.bilibili as blib
    monkeypatch.setattr(blib, "get_lyrics_multi", lambda a, t: [])
    r = client.get("/api/lyrics?song_id=bilibili_BV1mt02&artist=乙&title=曲")
    d = r.get_json()
    assert d["success"] is False and d["lyrics"] == []
    assert d["msg"] == "未找到匹配歌词"
    assert d.get("matched_title") in (None, "")


def test_lyrics_feedback_clears_cache(client, monkeypatch):
    """/api/lyrics/feedback 删除该 bvid 的缓存，下次加载会重新搜索"""
    import sources.bilibili as blib
    from core.database import get_cached_lyrics, save_cached_lyrics

    fixed = [{"time": 2.0, "text": "缓存行"}]
    monkeypatch.setattr(blib, "get_lyrics_multi", lambda a, t: [])
    save_cached_lyrics("BV1fb01", "", "曲", "乙", fixed)
    assert get_cached_lyrics("BV1fb01") == fixed
    r = client.post("/api/lyrics/feedback", json={"song_id": "bilibili_BV1fb01", "reason": "wrong song"})
    assert r.status_code == 200
    d = r.get_json()
    assert d["success"] is True
    assert get_cached_lyrics("BV1fb01") is None


def test_lyrics_feedback_bad_request(client):
    r = client.post("/api/lyrics/feedback", json={})
    assert r.status_code == 400
    r2 = client.post("/api/lyrics/feedback", json={"song_id": ""})
    assert r2.status_code == 400


# ---------------------------------------------------------------------------
# parse_video_title：B 站搜索结果的 artist 是 UP 主名，真歌手藏在标题里。
# 以下 7 行是 "周杰伦 夜曲" 的真实搜索结果（2026-12-31 真机抓取）。
# ---------------------------------------------------------------------------
from core.lyricmatch import parse_video_title  # noqa: E402

_PVT_ROWS = [
    ("索性自挂东南枝", "周杰伦-夜曲「为你弹奏肖邦的夜曲 纪念我死去的爱情」动态歌词"),
    ("十月Free-music", "《夜曲》周杰伦丨百万级录音棚试听丨"),
    ("zyl2012_音乐无限", "周杰伦 - 夜曲 MV 2160P修复版 新专辑《最伟大的作品》即将发行"),
    ("恐怖如斯的玄真子", "周杰伦《夜曲》"),
    ("时光唱片行", "周杰伦《夜曲》 MV Hi-Res无损音频超清修复"),
    ("如歌如梦", "夜曲-周杰伦"),
    ("小陈凡凡", "Jay 周杰伦 - 夜曲"),
]


@pytest.mark.parametrize("artist,title", _PVT_ROWS)
def test_parse_video_title_real_rows(artist, title):
    assert parse_video_title(title, artist) == ("夜曲", "周杰伦")


def test_parse_video_title_plain_title_keeps_artist_hint():
    assert parse_video_title("大鱼", "周深") == ("大鱼", "周深")


def test_parse_video_title_never_leaks_uploader_as_artist():
    # UP 主名绝不能被当成歌手
    for artist, title in _PVT_ROWS:
        got_artist = parse_video_title(title, artist)[1]
        assert got_artist != artist


def test_parse_video_title_ascii_word_not_cut_by_live():
    assert parse_video_title("Liverpool Sky", "x")[0] == "Liverpool Sky"


def test_parse_video_title_empty():
    assert parse_video_title("", "周深") == ("", "周深")


@pytest.mark.parametrize("raw", [
    "周杰伦-夜曲「" * 12 + "x",
    "夜曲" + "1" * 30 + "x",
    "MV " * 200 + "x",
    "《" * 40 + "x",
])
def test_parse_video_title_no_redos(raw):
    import time
    t0 = time.perf_counter()
    parse_video_title(raw, "x")
    assert time.perf_counter() - t0 < 0.5


def test_lyrics_sources_use_parse_video_title(monkeypatch):
    """netease/qq 歌词搜索用解析后的 (歌名, 歌手) 发请求，而不是 UP 主名 + 原始标题。"""
    import sources.bilibili as blib
    seen = {}

    class _Resp:
        status_code = 200
        def json(self):
            return {"code": 200, "result": {"songs": []}}

    def fake_get(url, **kw):
        seen["params"] = kw.get("params")
        return _Resp()

    monkeypatch.setattr(blib.requests, "get", fake_get)
    blib.get_lyrics_from_netease("索性自挂东南枝", "周杰伦-夜曲「为你弹奏肖邦的夜曲 纪念我死去的爱情」动态歌词")
    q = (seen.get("params") or {}).get("s", "")
    assert "周杰伦" in q and "夜曲" in q
    assert "索性自挂东南枝" not in q and "「" not in q


# ===========================================================================
# T-C3：时长校验 / 纯音乐检测 / 置信度
# ===========================================================================
from core.lyricmatch import _duration_ok, is_useless_lyrics, lyric_confidence  # noqa: E402


class TestDurationGate:
    @pytest.mark.parametrize("video,song,want_ok", [
        (226, 237, True),   # 视频≈歌（不同版本/裁剪片头）
        (237, 226, True),
        (240, 240, True),
        (60, 237, False),   # 视频短一截 → 片段/试听，拒绝
        (400, 237, False),  # 视频超长 → 合集/口播，拒绝
    ])
    def test_duration_ok(self, video, song, want_ok):
        ok, _pen = _duration_ok(video, song)
        assert ok is want_ok

    def test_missing_duration_is_neutral(self):
        assert _duration_ok(226, None) == (None, 0.0)
        assert _duration_ok(None, 226) == (None, 0.0)

    def test_short_video_penalised_harder_than_long(self):
        _, p_short = _duration_ok(60, 237)
        _, p_long = _duration_ok(400, 237)
        assert p_short > p_long

    def test_pick_rejects_mismatched_duration(self):
        from core.lyricmatch import pick_best_match
        cands = [
            {"title": "夜曲", "artist": "周杰伦", "duration": 60},    # 同名但只有 60 秒
            {"title": "夜曲", "artist": "周杰伦", "duration": 237},
        ]
        best = pick_best_match(cands, "夜曲", "周杰伦", want_duration=226)
        assert best["duration"] == 237

    def test_pick_without_duration_keeps_old_behaviour(self):
        from core.lyricmatch import pick_best_match
        cands = [{"title": "夜曲", "artist": "周杰伦"}]
        assert pick_best_match(cands, "夜曲", "周杰伦") == cands[0]


class TestUselessLyrics:
    @pytest.mark.parametrize("lyrics,useless", [
        ([], True),
        ([{"time": 0, "text": "此歌曲为没有填词的纯音乐，请您欣赏"}], True),
        ([{"time": 0, "text": "纯音乐，请欣赏"}], True),
        ([{"time": 0, "text": ""}], True),
        ([{"time": 0, "text": "一行"}], False),                      # 只有 1 行但有内容 → 仍算歌词
        ([{"time": 0, "text": "一群嗜血的蚂蚁"}, {"time": 5, "text": "被腐肉所吸引"}], False),
    ])
    def test_is_useless(self, lyrics, useless):
        assert is_useless_lyrics(lyrics) is useless


class TestConfidence:
    def test_exact_match_high(self):
        c = lyric_confidence({"title": "夜曲", "artist": "周杰伦"}, "周杰伦-夜曲", "周杰伦")
        assert c >= 0.9

    def test_wrong_song_low(self):
        c = lyric_confidence({"title": "别的歌", "artist": "别的歌手"}, "周杰伦-夜曲", "周杰伦")
        assert c < 0.5

    def test_missing_match_zero(self):
        assert lyric_confidence(None, "夜曲", "周杰伦") == 0.0


def test_api_lyrics_passes_duration_and_confidence(client, monkeypatch):
    """路由把 duration 传给匹配器，并在响应里带 confidence；纯音乐结果被过滤。"""
    import sources.bilibili as blib
    captured = {}

    def fake_multi(artist, title, duration=None):
        captured["duration"] = duration
        fake_multi.last_matched = {"title": "夜曲", "artist": "周杰伦"}
        return [{"time": 1.0, "text": "一群嗜血的蚂蚁"}, {"time": 4.0, "text": "被腐肉所吸引"}]

    monkeypatch.setattr(blib, "get_lyrics_multi", fake_multi)
    r = client.get("/api/lyrics?song_id=bilibili_BVtc3a&artist=%E5%91%A8%E6%9D%B0%E4%BC%A6&title=%E5%A4%9C%E6%9B%B2&duration=226")
    d = r.get_json()
    assert captured["duration"] == 226.0
    assert d["success"] is True and d["confidence"] >= 0.9
    assert d["matched_title"] == "夜曲"


def test_api_lyrics_filters_instrumental(client, monkeypatch):
    import sources.bilibili as blib

    def fake_multi(artist, title, duration=None):
        fake_multi.last_matched = {"title": "纯音乐", "artist": "某"}
        return [{"time": 0, "text": "此歌曲为没有填词的纯音乐，请您欣赏"}]

    monkeypatch.setattr(blib, "get_lyrics_multi", fake_multi)
    r = client.get("/api/lyrics?song_id=bilibili_BVtc3b&artist=%E5%91%A8%E6%9D%B0%E4%BC%A6&title=%E5%A4%9C%E6%9B%B2")
    d = r.get_json()
    assert d["success"] is False and d["lyrics"] == [] and d["confidence"] == 0.0


# ===========================================================================
# 非原曲拒绝 + 空格分隔「歌手 歌名」（用户：没歌词就去搜最像的，结果完全不一样）
# ===========================================================================
from core.lyricmatch import is_non_original  # noqa: E402


@pytest.mark.parametrize("title", [
    "周杰伦 晴天 翻唱 女声版",
    "周杰伦 晴天 吉他教学 只弹前奏",
    "周杰伦 晴天 抖音热门片段 15秒",
    "周杰伦 晴天 2024演唱会 live 全场大合唱",
    "周杰伦 晴天 DJ版 重低音 车载",
    "【纯音乐】雨声白噪音 助眠 8小时",
    "钢琴翻奏 夜曲 自学三个月成果",
])
def test_non_original_detected(title):
    assert is_non_original(title) is True


@pytest.mark.parametrize("title", [
    "周杰伦 - 夜曲 MV 2160P修复版",
    "【Hi-Res无损】周杰伦-夜曲「为你弹奏肖邦的夜曲」动态歌词",
    "夜曲-周杰伦",
    "《夜曲》周杰伦丨百万级录音棚试听丨",
])
def test_original_not_flagged(title):
    assert is_non_original(title) is False


def test_parse_space_separated_artist_title():
    assert parse_video_title("周杰伦 晴天", "某UP") == ("晴天", "周杰伦")
    # 前半太长 / 像描述词 → 不拆
    assert parse_video_title("周杰伦 Hosea 柯有伦", "某UP")[0] == "Hosea 柯有伦"


def test_parse_bracket_tag_then_dash():
    assert parse_video_title("【Hi-Res无损】周杰伦-夜曲「为你弹奏肖邦的夜曲」动态歌词", "某UP") == ("夜曲", "周杰伦")
    assert parse_video_title("周杰伦《夜曲》 MV Hi-Res无损音频超清修复", "某UP") == ("夜曲", "周杰伦")


def test_lyrics_source_refuses_non_original(monkeypatch):
    """翻唱/片段标题 → 歌词源直接返回 []，不发请求。"""
    import sources.bilibili as blib
    calls = []
    def fake_get(*a, **k):
        calls.append(1); raise AssertionError("不应发起网络请求")
    monkeypatch.setattr(blib.requests, "get", fake_get)
    assert blib.get_lyrics_from_netease("某UP", "周杰伦 晴天 翻唱 女声版") == []
    assert blib.get_lyrics_from_qq("某UP", "周杰伦 晴天 抖音热门片段 15秒") == []
    assert calls == []
