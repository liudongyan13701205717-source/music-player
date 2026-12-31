# -*- coding: utf-8 -*-
"""歌曲评论区：公开、按歌曲聚合、匿名昵称（设备桶），只能删自己的。

替换掉原来的"笔记与标签"（用户要求：改为评论区）。
"""
import re
import time

from flask import Blueprint, jsonify, request

from core.database import get_db
from routes.common import _check_rate_limit, _get_user_id_from_request

bp = Blueprint("comments", __name__)

_CONTENT_MAX = 300
_NICK_MAX = 16
_RATE = {}  # device_id -> [timestamps]
_RATE_MAX = 10      # 每设备每分钟最多 10 条
_RATE_WIN = 60


def _norm_song_id(sid):
    sid = str(sid or "").strip()
    return sid if 0 < len(sid) <= 128 else ""


def _norm_nick(raw, device_id):
    s = re.sub(r"\s+", " ", str(raw or "")).strip()
    return s[:_NICK_MAX] if s else ("听众" + device_id[-4:] if device_id else "匿名听众")


def _spawn_table():
    conn = get_db()
    try:
        conn.execute("""CREATE TABLE IF NOT EXISTS song_comments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            song_id TEXT NOT NULL,
            device_id TEXT,
            nickname TEXT,
            content TEXT NOT NULL,
            created_at REAL
        )""")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_song_comments_song ON song_comments(song_id, id)")
        conn.commit()
    finally:
        conn.close()


@bp.route("/api/songs/<path:sid>/comments")
def list_comments(sid):
    err = _check_rate_limit()
    if err:
        return err
    sid = _norm_song_id(sid)
    if not sid:
        return jsonify({"error": "缺少歌曲"}), 400
    me = _get_user_id_from_request() or ""
    _spawn_table()
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT id, device_id, nickname, content, created_at FROM song_comments WHERE song_id=? ORDER BY id DESC LIMIT 200",
            (sid,)).fetchall()
    finally:
        conn.close()
    out = []
    for r in rows:
        d = dict(r)
        d["mine"] = bool(me) and d.get("device_id") == me
        d.pop("device_id", None)
        out.append(d)
    return jsonify({"comments": out, "count": len(out)})


@bp.route("/api/songs/<path:sid>/comments", methods=["POST"])
def post_comment(sid):
    err = _check_rate_limit()
    if err:
        return err
    sid = _norm_song_id(sid)
    if not sid:
        return jsonify({"error": "缺少歌曲"}), 400
    me = _get_user_id_from_request() or ""
    data = request.get_json(silent=True) or {}
    content = re.sub(r"\s+", " ", str(data.get("content") or "")).strip()
    if not content:
        return jsonify({"error": "评论不能为空"}), 400
    if len(content) > _CONTENT_MAX:
        return jsonify({"error": "评论过长（上限 %d 字）" % _CONTENT_MAX}), 400
    # 简单限流：每设备每分钟 N 条
    now = time.time()
    bucket = [t for t in _RATE.get(me, []) if now - t < _RATE_WIN]
    if len(bucket) >= _RATE_MAX:
        return jsonify({"error": "评论太频繁，稍后再试"}), 429
    bucket.append(now)
    _RATE[me] = bucket
    nick = _norm_nick(data.get("nickname"), me)
    _spawn_table()
    conn = get_db()
    try:
        cur = conn.execute(
            "INSERT INTO song_comments (song_id, device_id, nickname, content, created_at) VALUES (?,?,?,?,?)",
            (sid, me, nick, content, now))
        conn.commit()
        cid = cur.lastrowid
    finally:
        conn.close()
    return jsonify({"success": True, "comment": {"id": cid, "nickname": nick, "content": content, "created_at": now, "mine": True}})


@bp.route("/api/comments/<int:cid>", methods=["DELETE"])
def delete_comment(cid):
    err = _check_rate_limit()
    if err:
        return err
    me = _get_user_id_from_request() or ""
    conn = get_db()
    try:
        cur = conn.execute("DELETE FROM song_comments WHERE id=? AND device_id=?", (cid, me))
        conn.commit()
        n = cur.rowcount
    finally:
        conn.close()
    if not n:
        return jsonify({"error": "只能删除自己的评论"}), 403
    return jsonify({"success": True})
