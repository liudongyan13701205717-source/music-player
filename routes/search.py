"""搜索、排行榜、每日推荐、搜索失败率统计、缓存预热"""
import time
import threading
from collections import defaultdict

from flask import Blueprint, jsonify, request

from core.aggregator import search_all
from core.database import get_db
from core.helpers import (
    enrich_covers, _filter_playable_songs, _cache_clone, _cache_trim,
    _SEARCH_RESULT_CACHE, _SEARCH_RESULT_TTL, _SEARCH_RESULT_CACHE_MAX
)
from routes.common import log, _check_rate_limit, _get_user_id_from_request

bp = Blueprint("search", __name__)


# ===== 搜索联想/热搜（B-4，轻量实现） =====

def _hot_songs(limit=10):
    """全站播放历史聚合 top 歌手/歌曲（匿名+登录通用，匿名也返回历史数据）"""
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT song_id, artist, title, COUNT(*) as plays FROM play_stats "
            "WHERE artist != '' AND title != '' GROUP BY song_id, artist, title "
            "ORDER BY plays DESC LIMIT ?", (limit,)).fetchall()
    finally:
        conn.close()
    return [{"id": r["song_id"], "title": r["title"], "artist": r["artist"], "plays": int(r["plays"])} for r in rows]


@bp.route("/api/search/hot")
def api_search_hot():
    """热搜：基于 play_stats 全站聚合，匿名可用"""
    rate_err = _check_rate_limit()
    if rate_err:
        return rate_err
    limit = min(request.args.get("limit", 10, type=int), 20)
    songs = _hot_songs(limit)
    return jsonify({"hot": songs, "total": len(songs)})


@bp.route("/api/search/suggest")
def api_search_suggest():
    """联想：基于历史词+hot词前缀匹配，空则回退 []（轻量，不引外部依赖）"""
    rate_err = _check_rate_limit()
    if rate_err:
        return rate_err
    q = request.args.get("q", "").strip().lower()
    # 候选池：热搜歌手的歌名/歌手 + 全站历史词
    candidates = []
    try:
        for s in _hot_songs(20):
            for key in (s.get("title", ""), s.get("artist", "")):
                if key:
                    candidates.append(key)
    except Exception:
        pass
    # 去重保序
    seen = set()
    uniq = []
    for c in candidates:
        if c not in seen:
            seen.add(c)
            uniq.append(c)
    if not q:
        return jsonify({"suggestions": uniq[:10]})
    matches = [c for c in uniq if q in c.lower()]
    return jsonify({"suggestions": matches[:10]})


# ===== B-8 相关/相似歌曲（基于本地 play_stats 轻量相似度） =====

_RELATED_STOPWORDS = set("的了吗呢啊了哦嗯 the a an of live ver version official mv hd".split())

def _title_keywords(title):
    """标题分词：去停用词、去符号，取长度≥2的词"""
    if not title:
        return set()
    import re
    words = re.split(r"[\s\-·【】\[\]（）()《》,，。.!！?？~～]+", title.lower())
    return {w for w in words if len(w) >= 2 and w not in _RELATED_STOPWORDS}


@bp.route("/api/related")
def api_related_songs():
    """相似歌曲：同 artist 聚合 top + 标题关键词匹配（全站 play_stats），排除自身，≤10"""
    rate_err = _check_rate_limit()
    if rate_err:
        return rate_err
    song_id = request.args.get("song_id", "").strip()
    if not song_id:
        return jsonify({"songs": []})
    conn = get_db()
    try:
        # 目标歌的元数据（从 play_stats 最近一条）
        row = conn.execute(
            "SELECT title, artist FROM play_stats WHERE song_id=? ORDER BY played_at DESC LIMIT 1",
            (song_id,)).fetchone()
        if not row:
            return jsonify({"songs": []})
        artist = (row["artist"] or "").strip()
        kws = _title_keywords(row["title"])
        # 1) 同歌手 top（排除自身）
        same_artist = []
        if artist:
            same_artist = [dict(r) for r in conn.execute(
                "SELECT song_id, MAX(title) as title, MAX(artist) as artist, MAX(cover_url) as cover_url, COUNT(*) as plays "
                "FROM play_stats WHERE artist=? AND song_id!=? GROUP BY song_id ORDER BY plays DESC LIMIT 10",
                (artist, song_id)).fetchall()]
        # 2) 标题关键词匹配（补充，排除已选与自身）
        picked = {s["song_id"] for s in same_artist}
        picked.add(song_id)
        if kws and len(same_artist) < 10:
            # 简化：逐关键词 LIKE 匹配
            for kw in list(kws)[:5]:
                for r in conn.execute(
                    "SELECT song_id, MAX(title) as title, MAX(artist) as artist, MAX(cover_url) as cover_url, COUNT(*) as plays "
                    "FROM play_stats WHERE title LIKE ? AND song_id NOT IN ({}) GROUP BY song_id ORDER BY plays DESC LIMIT 3".format(
                        ",".join(["?"] * len(picked))),
                    ("%" + kw + "%",) + tuple(picked)).fetchall():
                    d = dict(r)
                    if d["song_id"] not in picked:
                        picked.add(d["song_id"])
                        same_artist.append(d)
                if len(same_artist) >= 10:
                    break
        songs = same_artist[:10]
    finally:
        conn.close()
    try:
        enrich_covers(songs, max_workers=4)
    except Exception:
        pass
    return jsonify({"songs": songs})


# ===== 每日热歌推荐 =====
@bp.route("/api/daily-recommend")
def api_daily_recommend():
    """每日推荐：基于播放历史+收藏，**绝不推荐听过的歌**，给的是同类型（同歌手/同关键词）的新歌。

    本地池（play_stats 里其他人播过的）不够时，用常听歌手名去三源搜索补齐，
    同样排除听过的 + 收藏的 —— 这是用户"别推听过的，要同类型"的正解。
    """
    rate_err = _check_rate_limit()
    if rate_err: return rate_err
    user_id = _get_user_id_from_request()
    limit = min(request.args.get("limit", 20, type=int), 50)
    from core.database import get_daily_recommendations, get_db
    songs = []
    if user_id:
        songs = get_daily_recommendations(user_id, limit)
        # 二次保险：本地结果里若混进听过的（schema 变更/旧数据），这里兜底剔除
        try:
            conn = get_db()
            heard = {r[0] for r in conn.execute("SELECT DISTINCT song_id FROM play_stats WHERE user_id=?", (user_id,)).fetchall()}
            conn.close()
            songs = [s for s in songs if s.get("id") not in heard]
        except Exception:
            pass
        # 搜索扩展：不够 limit 时，用常听歌手去三源搜新歌
        if len(songs) < limit:
            try:
                songs = _extend_recommend_via_search(songs, user_id, limit)
            except Exception:
                pass
    # 并发补充所有空封面的B站封面（不限数量）
    try:
        enrich_covers(songs, max_workers=8)
    except Exception:
        pass
    return jsonify({"songs": songs})


def _extend_recommend_via_search(songs, user_id, limit):
    """用常听歌手名搜索三源，补"同类型但没听过"的歌。"""
    from core.aggregator import search_all
    from core.database import get_db, get_favorites
    conn = get_db()
    try:
        top_artists = [r[0] for r in conn.execute(
            "SELECT artist FROM play_stats WHERE user_id=? AND artist!='' GROUP BY artist ORDER BY COUNT(*) DESC LIMIT 4",
            (user_id,)).fetchall()]
        heard = {r[0] for r in conn.execute("SELECT DISTINCT song_id FROM play_stats WHERE user_id=?", (user_id,)).fetchall()}
    finally:
        conn.close()
    try:
        fav_ids = {f["id"] for f in get_favorites(user_id)}
    except Exception:
        fav_ids = set()
    seen = {s.get("id") for s in songs}
    for artist in top_artists:
        if len(songs) >= limit:
            break
        try:
            res = search_all(artist, limit=12) or {}
        except Exception:
            continue
        for r in res.get("results", []):
            sid = r.get("id")
            if not sid or sid in seen or sid in heard or sid in fav_ids:
                continue
            # 只要这位歌手的歌（搜索结果可能混进别的）
            if artist.split("/")[0].strip() and artist.split("/")[0].strip() not in (r.get("artist") or ""):
                continue
            seen.add(sid)
            songs.append({
                "id": sid, "title": r.get("title", ""), "artist": r.get("artist", ""),
                "cover_url": r.get("cover_url", ""), "platform": r.get("platform", ""),
                "duration": r.get("duration"), "reason": "同歌手新歌",
            })
            if len(songs) >= limit:
                break
    return songs


# ===== 我的音乐（个人最常播放 + 最近播放，替代全站排行） =====
@bp.route("/api/my/music")
def api_my_music():
    """个人音乐统计：基于 play_stats 的本机/个人数据，匿名归入 default 桶"""
    rate_err = _check_rate_limit()
    if rate_err: return rate_err
    user_id = _get_user_id_from_request() or "default"
    limit = min(request.args.get("limit", 30, type=int), 100)
    conn = get_db()
    try:
        top_rows = conn.execute(
            "SELECT song_id, MAX(title) as title, MAX(artist) as artist, MAX(cover_url) as cover_url, COUNT(*) as plays "
            "FROM play_stats WHERE user_id=? AND title != '' GROUP BY song_id ORDER BY plays DESC LIMIT ?",
            (str(user_id), limit)).fetchall()
        recent_rows = conn.execute(
            "SELECT song_id, MAX(title) as title, MAX(artist) as artist, MAX(cover_url) as cover_url, "
            "MAX(id) as last_id, MAX(played_at) as last_played, COUNT(*) as plays "
            "FROM play_stats WHERE user_id=? AND title != '' GROUP BY song_id ORDER BY last_id DESC LIMIT ?",
            (str(user_id), limit)).fetchall()
    finally:
        conn.close()

    def _song(r, include_rank=False, rank=0):
        sid = r["song_id"]
        s = {"id": sid, "title": r["title"] or "", "artist": r["artist"] or "",
             "cover_url": r["cover_url"] or "", "plays": r["plays"],
             "favorited": False}
        # 平台由 song_id 前缀决定；只有 B 站行才有 _bvid（其他平台的行在前端
        # 用完整 id 播放，_song_ref 按前缀分发。回退播放会把 netease_N 记进
        # play_stats，硬编码 platform=bilibili 会让收藏/歌单拼出 bilibili_netease_N）
        if sid.startswith("bilibili_"):
            s["platform"] = "bilibili"
            s["_bvid"] = sid[len("bilibili_"):]
        else:
            s["platform"] = sid.split("_", 1)[0] if "_" in sid else "bilibili"
        if include_rank:
            s["rank"] = rank
        if "last_played" in r.keys():
            s["last_played"] = r["last_played"]
        return s

    top = [_song(r, True, i + 1) for i, r in enumerate(top_rows)]
    recent = [_song(r) for r in recent_rows]
    try:
        from core.database import get_favorites
        fav_ids = {f["id"] for f in get_favorites(user_id)}
        for s in top + recent:
            s["favorited"] = s["id"] in fav_ids
    except Exception:
        pass
    # B-3: 追加播放统计字段（向后兼容，不改已有键）
    try:
        from routes.my import compute_my_stats
        stats = compute_my_stats(user_id)
        result = {"top": top, "recent": recent}
        result.update(stats)
    except Exception:
        result = {"top": top, "recent": recent}
    return jsonify(result)


# ===== 搜索端点 =====
# 搜索失败率统计（内存计数，重启清零；用于监控上游B站接口健康度）
_SEARCH_STATS = {"total": 0, "ok": 0, "failed": 0, "fail_reasons": defaultdict(int)}
_SEARCH_STATS_LOCK = threading.Lock()

def _record_search(ok, reason=""):
    with _SEARCH_STATS_LOCK:
        _SEARCH_STATS["total"] += 1
        if ok:
            _SEARCH_STATS["ok"] += 1
        else:
            _SEARCH_STATS["failed"] += 1
            if reason:
                _SEARCH_STATS["fail_reasons"][str(reason)[:80]] += 1


@bp.route("/api/search")
def api_search():
    rate_err = _check_rate_limit()
    if rate_err: return rate_err
    user_id = _get_user_id_from_request()
    query = request.args.get("q", "").strip()
    # 搜索词长度限制，防止滥用
    if len(query) > 200:
        return jsonify({"error": "搜索关键词过长"}), 400
    if not query:
        return jsonify({"error": "请输入搜索关键词"}), 400
    limit = min(request.args.get("limit", 20, type=int), 50)
    page = max(1, min(request.args.get("page", 1, type=int), 20))   # 无限滚动：最多 20 页
    cache_key = f"{query.lower()}::{limit}::{page}"
    cached = _SEARCH_RESULT_CACHE.get(cache_key)
    if cached and time.time() - cached.get("ts", 0) < _SEARCH_RESULT_TTL:
        results = _cache_clone(cached.get("results", []))
        data = {"has_more": cached.get("has_more", True)}
    else:
        fetch_limit = min(max(limit * 3, 30), 50)
        try:
            try:
                data = search_all(query, fetch_limit, page)
            except TypeError:
                data = search_all(query, fetch_limit)   # 旧签名（测试桩/旧版聚合器）

            results = _filter_playable_songs(data.get("results", []), target_limit=limit, max_workers=6)
            _record_search(True)
        except Exception as e:
            _record_search(False, str(e))
            log.error("Search failed: %s: %s", query[:50], e)
            return jsonify({"error": "搜索服务暂时不可用，请稍后再试"}), 502
        try:
            enrich_covers(results, max_workers=8)
        except Exception:
            pass
        _SEARCH_RESULT_CACHE[cache_key] = {"ts": time.time(), "results": _cache_clone(results), "has_more": bool(data.get("has_more"))}
        _cache_trim(_SEARCH_RESULT_CACHE, _SEARCH_RESULT_CACHE_MAX, _SEARCH_RESULT_TTL)
    if results and user_id:
        song_ids = [s.get("id", "") for s in results if s.get("id")]
        if song_ids:
            conn = get_db()
            try:
                placeholders = ",".join(["?"] * len(song_ids))
                rows = conn.execute(f"SELECT id FROM favorites WHERE id IN ({placeholders}) AND user_id=?", song_ids + [user_id]).fetchall()
                fav_set = {r["id"] for r in rows}
            except:
                fav_set = set()
            finally:
                conn.close()
            for song in results:
                song["favorited"] = song.get("id", "") in fav_set
    elif results and not user_id:
        for song in results:
            song["favorited"] = False
    has_more = bool(data.get("has_more")) if page > 1 else True   # 第 1 页默认允许继续翻
    return jsonify({"results": results, "total": len(results), "cached": bool(cached), "page": page, "has_more": has_more})
