# -*- coding: utf-8 -*-
"""F6 跨端数据导出/导入（匿名，按设备桶隔离）。

- GET  /api/v1/export?format=json  全部设备数据（收藏/歌单/播放记录）
- GET  /api/v1/export?format=m3u   仅收藏，格式与 /api/export/m3u 一致
- POST /api/v1/import              JSON（同构）或 multipart file（.json / .m3u）

安全约束：所有查询都带 user_id 过滤（设备桶），导出绝不跨桶泄漏。
导入方同 id 会 INSERT OR REPLACE 到自己的桶——这是既有 schema 行为
（favorites.id 为全局主键），不做跨桶迁移。
"""
import io
import json
import time
import urllib.parse

from flask import Blueprint, Response, jsonify, request

from core.database import (
    add_favorite, add_playlist_song, create_playlist, get_db, get_favorites,
    get_playlist_songs, get_playlists, is_favorite,
)
from routes.common import _check_rate_limit, _get_user_id_from_request

bp = Blueprint("sync", __name__)

_MAX_BODY = 5 * 1024 * 1024  # 5MB


def _uid():
    return _get_user_id_from_request() or "default"


def _canonical_sid(platform, sid):
    """规范化 song_id：缺平台前缀时补上（收藏/播放记录统一形如 netease_123）。"""
    sid = str(sid or "").strip()
    platform = str(platform or "").strip()
    if not sid:
        return ""
    if platform and not sid.startswith(platform + "_"):
        return f"{platform}_{sid}"
    return sid


def _collect(user_id):
    """汇总该设备桶的全部可导出数据。"""
    conn = get_db()
    try:
        favs = [dict(r) for r in conn.execute(
            "SELECT id, title, artist, album, duration, cover_url, platform, platform_name, added_at "
            "FROM favorites WHERE user_id=? ORDER BY added_at ASC", (user_id,)).fetchall()]
        plays = [dict(r) for r in conn.execute(
            "SELECT song_id, title, artist, cover_url, duration, played_at "
            "FROM play_stats WHERE user_id=? ORDER BY played_at ASC", (user_id,)).fetchall()]
        pls = [dict(r) for r in conn.execute(
            "SELECT id, name FROM playlists WHERE user_id=? ORDER BY id ASC", (user_id,)).fetchall()]
        out_pls = []
        for p in pls:
            songs = [dict(r) for r in conn.execute(
                "SELECT song_id, title, artist, cover_url, duration, position "
                "FROM playlist_songs WHERE playlist_id=? ORDER BY position ASC", (p["id"],)).fetchall()]
            out_pls.append({"name": p["name"], "songs": songs})
    finally:
        conn.close()
    return favs, plays, out_pls


def _m3u(favs):
    lines = ["#EXTM3U"]
    for f in favs:
        dur = int(f.get("duration") or 0)
        title = f.get("title") or ""
        artist = f.get("artist") or ""
        label = f"{artist} - {title}" if artist else title
        lines.append(f"#EXTINF:{dur},{label}")
        sid = f.get("id") or ""
        if sid.startswith("bilibili_"):
            bvid = sid[len("bilibili_"):]
            lines.append(f"https://www.bilibili.com/video/{bvid}")
        else:
            lines.append(f"/api/stream/{sid}")
    return "\n".join(lines) + "\n"


@bp.route("/api/v1/export")
def api_v1_export():
    err = _check_rate_limit()
    if err:
        return err
    uid = _uid()
    fmt = (request.args.get("format") or "json").lower()
    favs, plays, pls = _collect(uid)
    if fmt == "m3u":
        body = _m3u(favs)
        return Response(body, mimetype="audio/x-mpegurl",
                        headers={"Content-Disposition": "attachment; filename=music-export.m3u"})
    if fmt != "json":
        return jsonify({"error": "不支持的格式"}), 400
    return jsonify({
        "version": 1,
        "exported_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "device_id": uid,
        "favorites": favs,
        "playlists": pls,
        "play_stats": plays,
    })


def _import_json(uid, payload):
    imported = {"favorites": 0, "playlists": 0, "play_stats": 0, "playlist_songs": 0}
    skipped = 0

    favs = payload.get("favorites") or []
    for f in favs:
        if not isinstance(f, dict):
            skipped += 1
            continue
        sid = _canonical_sid(f.get("platform"), f.get("id"))
        if not sid:
            skipped += 1
            continue
        if is_favorite(sid, uid):
            skipped += 1
            continue
        add_favorite({"id": sid, "title": f.get("title", ""), "artist": f.get("artist", ""),
                      "album": f.get("album", ""), "duration": f.get("duration", 0),
                      "cover_url": f.get("cover_url", ""), "platform": f.get("platform", ""),
                      "platform_name": f.get("platform_name", "")}, uid)
        imported["favorites"] += 1

    # 歌单：按 name 合并（同名不新建，只补歌）
    existing = {p["name"]: p["id"] for p in get_playlists(uid)}
    for p in (payload.get("playlists") or []):
        if not isinstance(p, dict) or not p.get("name"):
            skipped += 1
            continue
        name = p["name"]
        pid = existing.get(name)
        if pid is None:
            pid = create_playlist(uid, name)
            existing[name] = pid
            imported["playlists"] += 1
        for s in (p.get("songs") or []):
            if not isinstance(s, dict):
                continue
            sid = _canonical_sid(s.get("platform"), s.get("song_id") or s.get("id"))
            if not sid:
                continue
            before = len(get_playlist_songs(pid, uid) or [])
            add_playlist_song(pid, uid, {"id": sid, "title": s.get("title", ""),
                                         "artist": s.get("artist", ""),
                                         "cover_url": s.get("cover_url", ""),
                                         "duration": s.get("duration", 0)})
            after = len(get_playlist_songs(pid, uid) or [])
            if after > before:
                imported["playlist_songs"] = imported.get("playlist_songs", 0) + 1

    # 播放记录：无唯一键，按 (song_id, played_at) 去重后插入
    conn = get_db()
    try:
        for s in (payload.get("play_stats") or []):
            if not isinstance(s, dict):
                continue
            sid = str(s.get("song_id") or "")
            if not sid:
                skipped += 1
                continue
            played_at = s.get("played_at")
            if played_at:
                dup = conn.execute(
                    "SELECT 1 FROM play_stats WHERE user_id=? AND song_id=? AND played_at=?",
                    (uid, sid, played_at)).fetchone()
                if dup:
                    skipped += 1
                    continue
            conn.execute(
                "INSERT INTO play_stats (song_id, title, artist, cover_url, duration, user_id, played_at) "
                "VALUES (?,?,?,?,?,?,?)",
                (sid, s.get("title", ""), s.get("artist", ""), s.get("cover_url", ""),
                 float(s.get("duration") or 0), uid, played_at or time.strftime("%Y-%m-%d %H:%M:%S")))
            imported["play_stats"] += 1
        conn.commit()
    finally:
        conn.close()
    return imported, skipped


def _import_m3u(uid, text):
    imported = {"favorites": 0, "playlists": 0, "play_stats": 0, "playlist_songs": 0}
    skipped = 0
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    pending_title = ""
    for ln in lines:
        if ln.startswith("#EXTINF"):
            pending_title = ln.split(",", 1)[1].strip() if "," in ln else ""
            continue
        if ln.startswith("#"):
            continue
        sid = ""
        if "bilibili.com/video/" in ln:
            bvid = ln.split("bilibili.com/video/", 1)[1].split("?")[0].strip("/")
            sid = f"bilibili_{bvid}" if bvid else ""
        elif ln.startswith("/api/stream/"):
            sid = ln[len("/api/stream/"):].split("?")[0]
        if not sid:
            skipped += 1
            continue
        if is_favorite(sid, uid):
            skipped += 1
            continue
        title, artist = pending_title, ""
        if " - " in pending_title:
            artist, title = [x.strip() for x in pending_title.split(" - ", 1)]
        add_favorite({"id": sid, "title": title, "artist": artist}, uid)
        imported["favorites"] += 1
        pending_title = ""
    return imported, skipped


@bp.route("/api/v1/import", methods=["POST"])
def api_v1_import():
    err = _check_rate_limit()
    if err:
        return err
    uid = _uid()
    # multipart 文件
    f = request.files.get("file")
    if f is not None:
        raw = f.read()
        if len(raw) > _MAX_BODY:
            return jsonify({"error": "文件过大（上限 5MB）"}), 400
        text = raw.decode("utf-8", "replace")
        name = (f.filename or "").lower()
        if name.endswith(".m3u") or name.endswith(".m3u8") or text.lstrip().startswith("#EXTM3U"):
            imported, skipped = _import_m3u(uid, text)
            return jsonify({"success": True, "imported": imported, "skipped": skipped})
        try:
            payload = json.loads(text)
        except Exception:
            return jsonify({"error": "无法解析的导入文件"}), 400
        imported, skipped = _import_json(uid, payload)
        return jsonify({"success": True, "imported": imported, "skipped": skipped})
    # JSON body
    raw = request.get_data(cache=False)
    if len(raw) > _MAX_BODY:
        return jsonify({"error": "文件过大（上限 5MB）"}), 400
    try:
        payload = json.loads(raw.decode("utf-8")) if raw else None
    except Exception:
        return jsonify({"error": "无法解析的 JSON"}), 400
    if not isinstance(payload, dict):
        return jsonify({"error": "导入内容必须是导出文件同构的 JSON"}), 400
    imported, skipped = _import_json(uid, payload)
    return jsonify({"success": True, "imported": imported, "skipped": skipped})


# ===== 一键清空（F：用户"一键清空等等，比如一键清空播放列表"）=====
_CLEARERS = {
    "favorites": "clear_favorites",
    "playlists": "clear_playlists",
    "history": "clear_play_history",
    "notes": "clear_notes",
    "tags": "clear_tags",
}


@bp.route("/api/v1/clear", methods=["POST"])
def api_v1_clear():
    """清空当前设备桶的某一类数据。body: {"what": "favorites|playlists|history|notes|tags|all"}"""
    err = _check_rate_limit()
    if err:
        return err
    uid = _uid()
    data = request.get_json(silent=True) or {}
    what = str(data.get("what") or "").strip().lower()
    import core.database as _db
    targets = list(_CLEARERS) if what == "all" else ([what] if what in _CLEARERS else [])
    if not targets:
        return jsonify({"error": "未知的清空目标"}), 400
    result = {}
    for key in targets:
        try:
            result[key] = getattr(_db, _CLEARERS[key])(uid)
        except Exception:
            result[key] = 0
    return jsonify({"success": True, "cleared": result, "what": what})
