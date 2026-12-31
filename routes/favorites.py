"""收藏 + M3U 导入/导出"""
import re

from flask import Blueprint, jsonify, request, Response

from core.database import get_favorites, add_favorite, remove_favorite, is_favorite
from routes.common import _get_user_id_from_request

bp = Blueprint("favorites", __name__)


# ===== 收藏端点 =====
@bp.route("/api/favorites")
def api_favorites():
    user_id = _get_user_id_from_request()
    favs = get_favorites(user_id)
    return jsonify({"favorites": favs})

@bp.route("/api/favorites/add", methods=["POST"])
def api_add_favorite():
    user_id = _get_user_id_from_request()
    data = request.get_json() or {}
    song = dict(data.get("song") or {})
    song_id = data.get("song_id") or song.get("id", "")
    if not song_id:
        return jsonify({"success": False, "error": "缺少歌曲信息"}), 400
    # 修复：此前只读 song_id 却把原始 song（可能没有 id）传给 add_favorite，
    # 落库 id 为空字符串，收藏条目失去标识（导出/去重/回退全坏）。
    song.setdefault("id", song_id)
    if data.get("title"):
        song.setdefault("title", data["title"])
    if data.get("artist"):
        song.setdefault("artist", data["artist"])
    if data.get("cover_url"):
        song.setdefault("cover_url", data["cover_url"])
    if data.get("duration") is not None:
        song.setdefault("duration", data["duration"])
    if data.get("platform"):
        song.setdefault("platform", data["platform"])
    success = add_favorite(song, user_id)
    return jsonify({"success": success})

@bp.route("/api/favorites/remove", methods=["POST"])
def api_remove_favorite():
    user_id = _get_user_id_from_request()
    data = request.get_json()
    song_id = data.get("song_id", "")
    if not song_id:
        return jsonify({"success": False, "error": "缺少song_id"}), 400
    success = remove_favorite(song_id, user_id)
    return jsonify({"success": success})


# ===== M3U 播放列表导入/导出 =====
@bp.route("/api/export/m3u")
def api_export_m3u():
    """导出收藏为M3U文件（需登录）"""
    user_id = _get_user_id_from_request()
    favs = get_favorites(user_id)
    lines = ["#EXTM3U"]
    for f in favs:
        title = f"{f.get('artist') or ''} - {f.get('title') or ''}".strip(" -")
        duration = f.get("duration") or -1
        lines.append(f"#EXTINF:{duration},{title}")
        lines.append(f.get("play_url") or "")
    m3u = "\n".join(lines)
    resp = Response(m3u, mimetype="audio/x-mpegurl")
    resp.headers["Content-Disposition"] = 'attachment; filename="favorites.m3u"'
    return resp


@bp.route("/api/import/m3u", methods=["POST"])
def api_import_m3u():
    """上传M3U文件导入到收藏（需登录，仅导入哔哩哔哩链接）"""
    user_id = _get_user_id_from_request()
    if "file" not in request.files:
        return jsonify({"success": False, "error": "未选择文件"}), 400
    file = request.files["file"]
    raw = file.read().decode("utf-8", errors="replace")
    if len(raw) > 5 * 1024 * 1024:
        return jsonify({"success": False, "error": "文件过大"}), 400
    lines = raw.splitlines()
    current_title, current_artist, current_duration = "", "", None
    imported, skipped = 0, 0
    for line in lines:
        line = line.strip()
        if line.startswith("#EXTINF:"):
            meta = line[len("#EXTINF:"):].split(",", 1)
            try:
                current_duration = int(float(meta[0])) if meta[0].strip("-") != "" else None
            except Exception:
                current_duration = None
            if len(meta) > 1:
                parts = meta[1].split(" - ", 1)
                current_artist = parts[0].strip() if len(parts) > 1 else ""
                current_title = parts[-1].strip()
            continue
        if line.startswith("#"):
            continue
        if "bilibili.com" in line and line.startswith("http"):
            try:
                from urllib.parse import urlparse, parse_qs
                query = parse_qs(urlparse(line).query)
                bvid = query.get("bvid", [""])[0]
                if not bvid:
                    m = re.search(r"/(BV[0-9A-Za-z]+)", line)
                    bvid = m.group(1) if m else ""
                if not bvid:
                    skipped += 1
                    continue
                song_id = f"bilibili_{bvid}"
                if is_favorite(song_id, user_id):
                    skipped += 1
                    continue
                add_favorite({
                    "id": song_id, "title": current_title or bvid,
                    "artist": current_artist or "", "duration": current_duration or 0,
                    "play_url": line, "platform": "bilibili",
                    "platform_name": "哔哩哔哩"
                }, user_id)
                imported += 1
            except Exception:
                skipped += 1
    return jsonify({"success": True, "imported": imported, "skipped": skipped})


# ===== 认领 default 桶（公开版升级：未登录时期数据一次性转移到设备ID） =====
@bp.route("/api/my/claim-default/check")
def api_claim_default_check():
    from core.database import count_default_bucket
    counts = count_default_bucket()
    return jsonify({**counts, "total": sum(counts.values())})

@bp.route("/api/my/claim-default", methods=["POST"])
def api_claim_default():
    from core.database import claim_default_bucket
    user_id = _get_user_id_from_request()
    transferred = claim_default_bucket(user_id)
    return jsonify({"success": True, "transferred": transferred,
                    "skipped": 0})
