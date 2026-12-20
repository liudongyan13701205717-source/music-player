"""播放器端点 + 音频流代理"""
import time

from flask import Blueprint, jsonify, request, Response

from core.helpers import (
    log, _get_stream_session, _mark_song_unplayable, _cache_get_playable,
    _audio_url_cache, _AUDIO_URL_CACHE_TTL, _AUDIO_URL_CACHE_MAX
)
from routes.common import _check_rate_limit, _get_user_id_from_request

bp = Blueprint("player", __name__)


# ===== 播放器端点 =====
@bp.route("/api/player/play", methods=["POST"])
def api_player_play():
    return jsonify({"success": True})

@bp.route("/api/player/pause", methods=["POST"])
def api_player_pause():
    return jsonify({"success": True})

@bp.route("/api/player/stop", methods=["POST"])
def api_player_stop():
    return jsonify({"success": True})

@bp.route("/api/player/next", methods=["POST"])
def api_player_next():
    return jsonify({"success": True})

@bp.route("/api/player/previous", methods=["POST"])
def api_player_previous():
    return jsonify({"success": True})

@bp.route("/api/player/volume", methods=["POST"])
def api_player_volume():
    return jsonify({"success": True})

@bp.route("/api/player/seek", methods=["POST"])
def api_player_seek():
    return jsonify({"success": True})

@bp.route("/api/player/state")
def api_player_state():
    return jsonify({"playing": False, "current_time": 0, "duration": 0})


@bp.route("/api/player/url", methods=["POST"])
def api_get_play_url():
    """获取歌曲的真实播放链接（匿名可用）"""
    rate_err = _check_rate_limit()
    if rate_err: return rate_err
    data = request.get_json() or {}
    user_id = _get_user_id_from_request()
    song = data.get("song", {})

    platform = song.get("platform", "")
    play_url = song.get("play_url", "")

    if play_url:
        # 记录播放统计
        try:
            from core.database import record_play
            record_play(song.get("id", ""), song.get("title", ""), song.get("artist", ""), user_id=user_id, duration=song.get("duration", 0))
        except:
            pass
        return jsonify({"url": play_url})

    try:
        if platform == "bilibili":
            bvid = song.get("_bvid", "")
            if bvid.startswith("bilibili_"):
                bvid = bvid.replace("bilibili_", "", 1)
            if not bvid and song.get("id", "").startswith("bilibili_"):
                bvid = song.get("id", "").replace("bilibili_", "", 1)
            if not bvid:
                return jsonify({"error": "缺少B站视频ID"}), 400
            cached_ok = _cache_get_playable(bvid)
            if cached_ok is False:
                return jsonify({"error": "这首歌已下架或暂时无法播放，已自动过滤"}), 404
            # 记录播放统计
            try:
                from core.database import record_play
                record_play(song.get("id", ""), song.get("title", ""), song.get("artist", ""), song.get("cover_url", ""), user_id=user_id, duration=song.get("duration", 0))
            except:
                pass
            return jsonify({"url": f"/api/stream/bilibili?bvid={bvid}"})
        else:
            return jsonify({"error": "不支持的平台"}), 400
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@bp.route("/api/stream/bilibili")
def api_stream_bilibili():
    """代理B站音频流——连接池复用+Range全支持+URL缓存"""
    bvid = request.args.get("bvid", "")
    if not bvid:
        return "Missing bvid", 400

    from sources.bilibili import _base_headers as _bh, _random_ua

    # URL缓存：60秒内同一bvid不走API解析
    url = None
    cache_entry = _audio_url_cache.get(bvid)
    if cache_entry:
        cached_url, expire = cache_entry
        if time.time() < expire:
            url = cached_url
    if not url:
        from sources.bilibili import get_bilibili_audio
        url = get_bilibili_audio(bvid)
        if url:
            _audio_url_cache[bvid] = (url, time.time() + _AUDIO_URL_CACHE_TTL)
            if len(_audio_url_cache) > _AUDIO_URL_CACHE_MAX:
                _audio_url_cache.clear()
        if not url:
            _mark_song_unplayable(bvid, "播放解析失败")
            return "Cannot get audio URL", 404

    # 反检测请求头（每次换UA）
    req_headers = _bh()
    req_headers.update({
        "Accept": "*/*",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Accept-Encoding": "identity",  # 不压缩，减少解压开销
        "Sec-Fetch-Dest": "audio",
        "Sec-Fetch-Mode": "no-cors",
        "Sec-Fetch-Site": "cross-site",
        "DNT": "1",
        "Connection": "keep-alive",
    })

    # Range请求（支持拖动进度条）
    range_header = request.headers.get("Range", "")
    if range_header:
        req_headers["Range"] = range_header

    # 使用连接池Session，复用TCP
    session = _get_stream_session()
    try:
        resp = session.get(url, headers=req_headers, stream=True, timeout=25)
    except Exception:
        # URL可能过期，清除缓存重试一次
        _audio_url_cache.pop(bvid, None)
        from sources.bilibili import get_bilibili_audio
        url = get_bilibili_audio(bvid)
        if not url:
            _mark_song_unplayable(bvid, "播放解析失败")
            return "Cannot get audio URL", 404
        _audio_url_cache[bvid] = (url, time.time() + _AUDIO_URL_CACHE_TTL)
        resp = session.get(url, headers=req_headers, stream=True, timeout=25)

    if resp.status_code not in (200, 206):
        if resp.status_code in (403, 404, 410):
            _mark_song_unplayable(bvid, f"上游不可播放 {resp.status_code}")
        return f"Upstream error: {resp.status_code}", 502

    resp_headers = {
        "Accept-Ranges": "bytes",
        "Cache-Control": "public, max-age=300",
        "Content-Type": resp.headers.get("Content-Type", "audio/mp4"),
    }
    if "Content-Range" in resp.headers:
        resp_headers["Content-Range"] = resp.headers["Content-Range"]
    if "Content-Length" in resp.headers:
        resp_headers["Content-Length"] = resp.headers["Content-Length"]

    return Response(
        resp.iter_content(chunk_size=262144),  # 256KB chunks，减少API调用
        status=resp.status_code,
        content_type=resp_headers.pop("Content-Type", "audio/mp4"),
        headers=resp_headers
    )


@bp.route("/api/stream/paojiao")
def api_stream_paojiao():
    """代理泡椒音乐音频流（已废弃——泡椒源文件已删除）"""
    return "Paojiao source removed", 404
