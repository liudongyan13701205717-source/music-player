"""B-2 歌词：缓存优先，未命中调多源网络歌词并回写。

修复「B 站的音乐它没有歌词，所以歌词都是错误的」：
- 匹配层（core.lyricmatch）保证只缓存验证过的同首歌歌词，空/错结果不入缓存；
- 响应携带 matched_title/matched_artist，UI 可展示实际匹配到的歌；
- /api/lyrics/feedback 反馈错词 → 清缓存，下次加载重新搜索。
"""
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
    duration = request.args.get("duration", type=float)   # 视频时长（秒），参与候选评分
    bvid = _extract_bvid(song_id)

    # 缓存优先（仅对有效 bvid 查询）
    if bvid:
        cached = get_cached_lyrics(bvid)
        if cached:
            return jsonify({"success": True, "lyrics": cached, "source": "cache", "msg": "",
                            "matched_title": "", "matched_artist": "", "confidence": 0.8})

    # 网络多源
    matched = {"title": "", "artist": ""}
    try:
        from sources.bilibili import get_lyrics_multi
        lyrics = get_lyrics_multi(artist, title, duration)
        matched = getattr(get_lyrics_multi, "last_matched", None) or {"title": "", "artist": ""}
    except Exception:
        lyrics = []

    # 纯音乐/空词/占位词不算歌词（宁可显示"暂无"，也不把"此歌曲为纯音乐"当歌词）
    try:
        from core.lyricmatch import is_useless_lyrics, lyric_confidence
        if lyrics and is_useless_lyrics(lyrics):
            lyrics = []
        conf = lyric_confidence(matched, title, artist) if lyrics else 0.0
    except Exception:
        conf = 0.0

    if lyrics:
        if bvid:
            try:
                save_cached_lyrics(bvid, "", title, artist, lyrics)
            except Exception:
                pass
        return jsonify({"success": True, "lyrics": lyrics, "source": "netease", "msg": "",
                        "matched_title": matched.get("title", ""),
                        "matched_artist": matched.get("artist", ""),
                        "confidence": conf})

    return jsonify({"success": False, "lyrics": [], "source": "", "msg": "未找到匹配歌词",
                    "matched_title": "", "matched_artist": "", "confidence": 0.0})


@bp.route("/api/lyrics/feedback", methods=["POST"])
def api_lyrics_feedback():
    """用户反馈歌词错了：清掉该 bvid 的缓存，下次加载会重新搜索。"""
    from routes.common import _check_rate_limit

    rate_err = _check_rate_limit()
    if rate_err:
        return rate_err
    data = request.get_json(silent=True) or {}
    song_id = str(data.get("song_id") or "")
    if not song_id:
        return jsonify({"success": False, "msg": "缺少 song_id"}), 400
    bvid = _extract_bvid(song_id)
    deleted = False
    try:
        from core.database import delete_cached_lyrics
        deleted = delete_cached_lyrics(bvid)
    except Exception:
        pass
    return jsonify({"success": True, "deleted": bool(deleted), "msg": "已清除缓存，下次播放将重新匹配"})
