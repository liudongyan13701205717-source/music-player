"""搜索、排行榜、每日推荐、搜索失败率统计、缓存预热"""
import time
import threading
from collections import defaultdict

from flask import Blueprint, jsonify, request

from core.aggregator import search_all
from core.database import get_db
from core.helpers import (
    enrich_covers, _filter_playable_songs, _cache_clone, _cache_trim,
    _SEARCH_RESULT_CACHE, _SEARCH_RESULT_TTL, _SEARCH_RESULT_CACHE_MAX,
    _CHARTS_RESULT_CACHE, _CHARTS_RESULT_TTL, _CHARTS_RESULT_CACHE_MAX
)
from routes.common import log, _check_rate_limit, _get_user_id_from_request

bp = Blueprint("search", __name__)


# ===== 每日热歌推荐 =====
@bp.route("/api/daily-recommend")
def api_daily_recommend():
    """每日推荐：登录用户基于播放历史+收藏；匿名返回空列表"""
    rate_err = _check_rate_limit()
    if rate_err: return rate_err
    user_id = _get_user_id_from_request()
    limit = min(request.args.get("limit", 20, type=int), 50)
    from core.database import get_daily_recommendations
    songs = []
    if user_id:
        songs = get_daily_recommendations(user_id, limit)
    # 并发补充所有空封面的B站封面（不限数量）
    try:
        enrich_covers(songs, max_workers=8)
    except Exception:
        pass
    return jsonify({"songs": songs})


# ===== 全站播放排行榜 =====
def _build_top_charts(limit):
    """构建排行榜数据（供路由与缓存预热共用）"""
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT song_id, MAX(title) as title, MAX(artist) as artist, MAX(cover_url) as cover_url, COUNT(*) as plays FROM play_stats WHERE title != '' GROUP BY song_id ORDER BY plays DESC LIMIT ?",
            (limit,)
        ).fetchall()
        # 获取所有song_id对应的cover_url（从favorites表）
        fav_ids = [r["song_id"] for r in rows]
        cover_map = {}
        if fav_ids:
            placeholders = ",".join(["?"]*len(fav_ids))
            covers = conn.execute(
                f"SELECT id, cover_url FROM favorites WHERE id IN ({placeholders})",
                fav_ids
            ).fetchall()
            for c in covers:
                if c["cover_url"]:
                    cover_map[c["id"]] = c["cover_url"]
            # 补充：从play_stats查找非空cover_url
            for sid in fav_ids:
                if not cover_map.get(sid):
                    cr = conn.execute(
                        "SELECT cover_url FROM play_stats WHERE song_id=? AND cover_url!='' ORDER BY played_at DESC LIMIT 1",
                        (sid,)
                    ).fetchone()
                    if cr:
                        cover_map[sid] = cr["cover_url"]

        candidates = []
        for r in rows:
            candidates.append({
                "id": r["song_id"],
                "title": r["title"] or "",
                "artist": r["artist"] or "",
                "cover_url": r["cover_url"] or cover_map.get(r["song_id"], ""),
                "plays": r["plays"],
                "platform": "bilibili",
                "_bvid": r["song_id"].replace("bilibili_", ""),
                "favorited": False
            })
        songs = _filter_playable_songs(candidates, target_limit=limit, max_workers=6)
        for i, song in enumerate(songs):
            song["rank"] = i + 1
        try:
            enrich_covers(songs, max_workers=8)
        except Exception:
            pass
        return songs
    finally:
        conn.close()


def _prewarm_cache():
    """服务启动后预热排行榜内存缓存，避免重启后首个用户遭遇冷启动"""
    time.sleep(15)
    try:
        for limit in (30, 50):
            cache_key = str(limit)
            if _CHARTS_RESULT_CACHE.get(cache_key):
                continue
            songs = _build_top_charts(limit)
            _CHARTS_RESULT_CACHE[cache_key] = {"ts": time.time(), "songs": _cache_clone(songs)}
            log.info("Cache prewarm: charts limit=%s (%s songs)", limit, len(songs))
    except Exception as e:
        log.warning("Cache prewarm failed: %s", e)


def start_prewarm_thread():
    """启动预热线程（每worker一次）"""
    threading.Thread(target=_prewarm_cache, daemon=True).start()


@bp.route("/api/top-charts")
def api_top_charts():
    """全站播放排行榜（匿名可看）"""
    rate_err = _check_rate_limit()
    if rate_err: return rate_err
    limit = min(request.args.get("limit", 30, type=int), 100)
    cache_key = str(limit)
    cached = _CHARTS_RESULT_CACHE.get(cache_key)
    if cached and time.time() - cached.get("ts", 0) < _CHARTS_RESULT_TTL:
        return jsonify({"songs": _cache_clone(cached.get("songs", [])), "cached": True})
    songs = _build_top_charts(limit)
    _CHARTS_RESULT_CACHE[cache_key] = {"ts": time.time(), "songs": _cache_clone(songs)}
    _cache_trim(_CHARTS_RESULT_CACHE, _CHARTS_RESULT_CACHE_MAX, _CHARTS_RESULT_TTL)
    return jsonify({"songs": songs})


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
    cache_key = f"{query.lower()}::{limit}"
    cached = _SEARCH_RESULT_CACHE.get(cache_key)
    if cached and time.time() - cached.get("ts", 0) < _SEARCH_RESULT_TTL:
        results = _cache_clone(cached.get("results", []))
    else:
        fetch_limit = min(max(limit * 3, 30), 50)
        try:
            data = search_all(query, fetch_limit)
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
        _SEARCH_RESULT_CACHE[cache_key] = {"ts": time.time(), "results": _cache_clone(results)}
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
    return jsonify({"results": results, "total": len(results), "cached": bool(cached)})
