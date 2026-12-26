"""播放器端点 + 音频流代理"""
import os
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

    play_url = song.get("play_url", "")

    if play_url:
        # 记录播放统计
        try:
            from core.database import record_play
            record_play(song.get("id", ""), song.get("title", ""), song.get("artist", ""), user_id=user_id, duration=song.get("duration", 0))
        except:
            pass
        return jsonify({"url": play_url})

    from sources import get_provider
    from core.helpers import _song_ref, _cache_get_playable, _find_alternative
    try:
        ref = _song_ref(song)
        if not ref:
            return jsonify({"error": "不支持的平台"}), 400
        pname, pid, full_id = ref
        provider = get_provider(pname)
        if provider is None or not provider.enabled:
            return jsonify({"error": "不支持的平台"}), 400
        if pname == "bilibili" and not pid:
            return jsonify({"error": "缺少B站视频ID"}), 400

        unplayable = False
        # 预检缓存命中"不可播" → 直接告知，不再解析
        cache_key = pid if pname == "bilibili" else full_id
        cached_ok = _cache_get_playable(cache_key)
        if cached_ok is False:
            unplayable = True
        # 缓存未命中（启动初期、回退/歌单里未经搜索预检的歌）：主动解析一次，
        # 让不可播的歌在这里就得到明确错误，而不是等 <audio> 去请求流时才 404
        elif cached_ok is None:
            from core.helpers import _is_song_playable
            if not _is_song_playable(song):
                unplayable = True

        stream_url = None
        fallback = None
        if unplayable:
            # 回退：在别的启用的音源里找同一首歌（可用 MUSIC_SOURCE_FALLBACK=0 关闭）
            if os.environ.get("MUSIC_SOURCE_FALLBACK", "") != "0":
                try:
                    fallback = _find_alternative(song)
                except Exception as e:  # noqa: BLE001
                    log.warning("Fallback failed for %s: %s", full_id, e)
                    fallback = None
            if fallback:
                fb_ref = _song_ref(fallback)
                fb_provider = get_provider(fb_ref[0]) if fb_ref else None
                stream_url = fb_provider.get_stream_url(fb_ref[1]) if fb_provider else None
            if not stream_url:
                return jsonify({"error": "这首歌已下架或暂时无法播放，已自动过滤"}), 404
        else:
            stream_url = provider.get_stream_url(pid)
            if not stream_url:
                return jsonify({"error": "这首歌已下架或暂时无法播放"}), 404

        # 记录播放统计：回退时记实际播放的那一条
        try:
            from core.database import record_play
            played = fallback if fallback else song
            record_play(played.get("id", ""), played.get("title", ""), played.get("artist", ""), played.get("cover_url", ""), user_id=user_id, duration=played.get("duration", 0))
        except:
            pass
        resp = {"url": stream_url}
        if fallback:
            resp["fallback"] = True
            resp["fallback_from"] = pname
            resp["song"] = fallback
        return jsonify(resp)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


def _proxy_stream(provider, song_id):
    """通用音频流代理：解析上游地址（带 60s 缓存）→ 转发 Range → 回传音频。
    provider 解析失败返回 404，上游错误返回 502。"""
    if not song_id:
        return "Missing id", 400
    from sources import get_provider

    cache_key = song_id if provider.name == "bilibili" else provider.full_id(song_id)
    url = None
    cache_entry = _audio_url_cache.get(cache_key)
    if cache_entry:
        cached_url, expire = cache_entry
        if time.time() < expire:
            url = cached_url
    if not url:
        try:
            url = provider.resolve_audio(song_id)
        except Exception:
            url = None
        if url:
            _audio_url_cache[cache_key] = (url, time.time() + _AUDIO_URL_CACHE_TTL)
            if len(_audio_url_cache) > _AUDIO_URL_CACHE_MAX:
                _audio_url_cache.clear()
        if not url:
            _mark_song_unplayable(cache_key, "播放解析失败")
            return "Cannot get audio URL", 404

    # 反检测请求头（provider 提供基础头，每次换 UA 由 provider 自己处理）
    req_headers = {"Accept": "*/*", "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8", "Accept-Encoding": "identity",
                   "Connection": "keep-alive"}
    req_headers.update(provider.proxy_headers() or {})

    range_header = request.headers.get("Range", "")
    if range_header:
        req_headers["Range"] = range_header

    session = _get_stream_session()
    try:
        resp = session.get(url, headers=req_headers, stream=True, timeout=25)
    except Exception:
        # URL 可能过期，清除缓存重试一次
        _audio_url_cache.pop(cache_key, None)
        try:
            url = provider.resolve_audio(song_id)
        except Exception:
            url = None
        if not url:
            _mark_song_unplayable(cache_key, "播放解析失败")
            return "Cannot get audio URL", 404
        _audio_url_cache[cache_key] = (url, time.time() + _AUDIO_URL_CACHE_TTL)
        resp = session.get(url, headers=req_headers, stream=True, timeout=25)

    if resp.status_code not in (200, 206):
        if resp.status_code in (403, 404, 410):
            _mark_song_unplayable(cache_key, f"上游不可播放 {resp.status_code}")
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


@bp.route("/api/stream/bilibili")
def api_stream_bilibili():
    """B 站音频流（旧路径，前端与 PWA Service Worker 仍在引用——保留）"""
    from sources import get_provider
    provider = get_provider("bilibili")
    if provider is None or not provider.enabled:
        return "Source unavailable", 404
    return _proxy_stream(provider, request.args.get("bvid", ""))


@bp.route("/api/stream/<provider_name>")
def api_stream_provider(provider_name):
    """通用音频流：/api/stream/<provider>?id=<平台内ID>。按注册表分发。"""
    from sources import get_provider
    provider = get_provider(provider_name)
    if provider is None or not provider.enabled:
        return "Unknown source", 404
    return _proxy_stream(provider, request.args.get("id", ""))


@bp.route("/api/stream/paojiao")
def api_stream_paojiao():
    """代理泡椒音乐音频流（已废弃——泡椒源文件已删除）"""
    return "Paojiao source removed", 404
