"""B-2 歌词：缓存优先，未命中调多源网络歌词并回写"""
from flask import Blueprint, jsonify, request

from core.database import get_cached_lyrics, save_cached_lyrics

bp = Blueprint("lyrics", __name__)


def _extract_bvid(song_id):
    """song_id 可能是 'bilibili_BVxxx' 或裸 bvid"""
    sid = str(song_id or "")
    if sid.startswith("bilibili_"):
        return sid[len("bilibili_"):]
    return sid


@bp.route("/api/lyrics")
def api_lyrics():
    song_id = request.args.get("song_id", "")
    artist = request.args.get("artist", "")
    title = request.args.get("title", "")
    bvid = _extract_bvid(song_id)

    # 缓存优先（仅对有效 bvid 查询）
    if bvid:
        cached = get_cached_lyrics(bvid)
        if cached:
            return jsonify({"success": True, "lyrics": cached, "source": "cache", "msg": ""})

    # 网络多源
    try:
        from sources.bilibili import get_lyrics_multi
        lyrics = get_lyrics_multi(artist, title)
    except Exception:
        lyrics = []

    if lyrics:
        if bvid:
            try:
                save_cached_lyrics(bvid, "", title, artist, lyrics)
            except Exception:
                pass
        return jsonify({"success": True, "lyrics": lyrics, "source": "netease", "msg": ""})

    return jsonify({"success": False, "lyrics": [], "source": "", "msg": "暂无歌词"})
