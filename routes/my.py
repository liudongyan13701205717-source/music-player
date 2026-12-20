"""B-3 播放统计扩展：个人播放汇总（次数/时长/歌手榜/趋势）

供 /api/my/stats/summary 端点与 /api/my/music 的追加字段共用。
"""
import datetime as _dt

from flask import Blueprint, jsonify

from core.database import get_db
from routes.common import _check_rate_limit, _get_user_id_from_request

bp = Blueprint("my", __name__)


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