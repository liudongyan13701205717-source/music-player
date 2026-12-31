"""B-3 播放统计扩展：个人播放汇总（次数/时长/歌手榜/趋势）

供 /api/my/stats/summary 端点与 /api/my/music 的追加字段共用。

B-12 笔记与标签：/api/my/notes 与 /api/my/tags 的 GET/POST/DELETE（设备ID分桶）。
"""
import datetime as _dt

from flask import Blueprint, jsonify, request

from core.database import (
    get_db,
    upsert_note, get_notes, delete_note,
    add_tag, remove_tag, list_tags,
)
from routes.common import _check_rate_limit, _get_user_id_from_request

bp = Blueprint("my", __name__)

# B-12 长度上限（超出 400；标签上限按需求规格 ≤32 字符，笔记 5000）
_NOTE_MAX = 5000
_TAG_MAX = 32
_SONG_ID_MAX = 256


def _norm_tag(raw):
    """标签规范化：strip + 连续空白折叠为单个空格；空/非字符串返回 None。
    emoji/中日韩字符原样保留（不做大小写折叠）"""
    if not isinstance(raw, str):
        return None
    return " ".join(raw.split()) or None


def _valid_song_id(song_id):
    """song_id 必须是非空字符串且不超长"""
    return isinstance(song_id, str) and song_id and len(song_id) <= _SONG_ID_MAX


def compute_my_stats(user_id):
    """汇总某用户的播放统计。

    返回 dict：
      - total_plays: 总播放次数
      - total_duration_sec: 总时长（秒，REAL 求和）
      - top_artists: 歌手榜 [{"artist": str, "plays": n}]，按次数降序，≤5
      - trends: {"d7": n, "d30": n} 近7天/30天播放次数
    """
    conn = get_db()
    try:
        uid = str(user_id or "default")
        total_plays = conn.execute(
            "SELECT COUNT(*) FROM play_stats WHERE user_id=?", (uid,)).fetchone()[0]
        total_duration = conn.execute(
            "SELECT COALESCE(SUM(duration), 0) FROM play_stats WHERE user_id=?", (uid,)).fetchone()[0]
        artist_rows = conn.execute(
            "SELECT artist, COUNT(*) as plays FROM play_stats "
            "WHERE user_id=? AND artist != '' GROUP BY artist ORDER BY plays DESC LIMIT 5",
            (uid,)).fetchall()
        now = _dt.datetime.now()
        d7 = (now - _dt.timedelta(days=7)).isoformat(sep=" ", timespec="milliseconds")
        d30 = (now - _dt.timedelta(days=30)).isoformat(sep=" ", timespec="milliseconds")
        d7_n = conn.execute(
            "SELECT COUNT(*) FROM play_stats WHERE user_id=? AND played_at >= ?", (uid, d7)).fetchone()[0]
        d30_n = conn.execute(
            "SELECT COUNT(*) FROM play_stats WHERE user_id=? AND played_at >= ?", (uid, d30)).fetchone()[0]
    finally:
        conn.close()
    return {
        "total_plays": int(total_plays or 0),
        "total_duration_sec": round(float(total_duration or 0), 2),
        "top_artists": [{"artist": r["artist"], "plays": int(r["plays"])} for r in artist_rows],
        "trends": {"d7": int(d7_n), "d30": int(d30_n)},
    }


@bp.route("/api/my/stats/summary")
def api_my_stats_summary():
    rate_err = _check_rate_limit()
    if rate_err:
        return rate_err
    user_id = _get_user_id_from_request() or "default"
    return jsonify(compute_my_stats(user_id))


# ===== B-12 笔记与标签（设备ID分桶，皆走限流；查询串删除，CJK 标签 URL 编码安全） =====

@bp.route("/api/my/notes", methods=["GET"])
def api_my_notes_get():
    rate_err = _check_rate_limit()
    if rate_err:
        return rate_err
    user_id = _get_user_id_from_request() or "default"
    song_id = request.args.get("song_id")
    return jsonify({"notes": get_notes(user_id, song_id)})


@bp.route("/api/my/notes", methods=["POST"])
def api_my_notes_upsert():
    rate_err = _check_rate_limit()
    if rate_err:
        return rate_err
    user_id = _get_user_id_from_request() or "default"
    data = request.get_json(silent=True) or {}
    song_id, note = data.get("song_id"), data.get("note")
    if not _valid_song_id(song_id):
        return jsonify({"error": "缺少 song_id"}), 400
    if not isinstance(note, str):
        return jsonify({"error": "缺少 note"}), 400
    if not note.strip():
        # 约定：空笔记 = 清除该歌笔记
        delete_note(user_id, song_id)
        return jsonify({"success": True, "note": None})
    if len(note) > _NOTE_MAX:
        return jsonify({"error": "笔记过长"}), 400
    return jsonify({"success": True, "note": upsert_note(user_id, song_id, note)})


@bp.route("/api/my/notes", methods=["DELETE"])
def api_my_notes_delete():
    rate_err = _check_rate_limit()
    if rate_err:
        return rate_err
    user_id = _get_user_id_from_request() or "default"
    song_id = request.args.get("song_id") or ""
    if not song_id:
        return jsonify({"error": "缺少 song_id"}), 400
    delete_note(user_id, song_id)
    return jsonify({"success": True})


@bp.route("/api/my/tags", methods=["GET"])
def api_my_tags_get():
    rate_err = _check_rate_limit()
    if rate_err:
        return rate_err
    user_id = _get_user_id_from_request() or "default"
    song_id = request.args.get("song_id")
    return jsonify({"tags": list_tags(user_id, song_id)})


@bp.route("/api/my/tags", methods=["POST"])
def api_my_tags_add():
    rate_err = _check_rate_limit()
    if rate_err:
        return rate_err
    user_id = _get_user_id_from_request() or "default"
    data = request.get_json(silent=True) or {}
    song_id, tag = data.get("song_id"), _norm_tag(data.get("tag"))
    if not _valid_song_id(song_id):
        return jsonify({"error": "缺少 song_id"}), 400
    if not tag:
        return jsonify({"error": "标签不能为空"}), 400
    if len(tag) > _TAG_MAX:
        return jsonify({"error": "标签过长"}), 400
    return jsonify({"success": True, "tags": add_tag(user_id, song_id, tag)})


@bp.route("/api/my/tags", methods=["DELETE"])
def api_my_tags_delete():
    rate_err = _check_rate_limit()
    if rate_err:
        return rate_err
    user_id = _get_user_id_from_request() or "default"
    song_id = request.args.get("song_id") or ""
    tag = _norm_tag(request.args.get("tag"))
    if not song_id or not tag:
        return jsonify({"error": "缺少 song_id 或 tag"}), 400
    remove_tag(user_id, song_id, tag)
    return jsonify({"success": True})