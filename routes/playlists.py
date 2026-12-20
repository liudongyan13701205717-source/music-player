"""B-1 个人歌单（设备ID分桶，无登录墙；越权一律 404）"""
from flask import Blueprint, jsonify, request

from core.database import (
    get_playlists, create_playlist, rename_playlist, delete_playlist,
    get_playlist_songs, add_playlist_song, remove_playlist_song, reorder_playlist,
)
from routes.common import _get_user_id_from_request

bp = Blueprint("playlists", __name__)


def _uid():
    return _get_user_id_from_request()


@bp.route("/api/playlists")
def api_list_playlists():
    return jsonify({"playlists": get_playlists(_uid())})


@bp.route("/api/playlists", methods=["POST"])
def api_create_playlist():
    data = request.get_json() or {}
    name = (data.get("name") or "").strip()
    if not name:
        return jsonify({"success": False, "error": "歌单名不能为空"}), 400
    pid = create_playlist(_uid(), name)
    return jsonify({"success": True, "id": pid})


@bp.route("/api/playlists/rename", methods=["POST"])
def api_rename_playlist():
    data = request.get_json() or {}
    pid, name = data.get("id"), (data.get("name") or "").strip()
    if pid is None or not name:
        return jsonify({"success": False, "error": "缺少参数"}), 400
    if not rename_playlist(pid, _uid(), name):
        return jsonify({"success": False, "error": "歌单不存在"}), 404
    return jsonify({"success": True})


@bp.route("/api/playlists/delete", methods=["POST"])
def api_delete_playlist():
    data = request.get_json() or {}
    pid = data.get("id")
    if pid is None:
        return jsonify({"success": False, "error": "缺少参数"}), 400
    if not delete_playlist(pid, _uid()):
        return jsonify({"success": False, "error": "歌单不存在"}), 404
    return jsonify({"success": True})


@bp.route("/api/playlists/<int:pid>")
def api_get_playlist(pid):
    songs = get_playlist_songs(pid, _uid())
    if songs is None:
        return jsonify({"success": False, "error": "歌单不存在"}), 404
    return jsonify({"songs": songs})


@bp.route("/api/playlists/add", methods=["POST"])
def api_add_song():
    data = request.get_json() or {}
    pid, song = data.get("id"), data.get("song") or {}
    if pid is None or not song.get("id"):
        return jsonify({"success": False, "error": "缺少参数"}), 400
    if not add_playlist_song(pid, _uid(), song):
        return jsonify({"success": False, "error": "歌单不存在"}), 404
    return jsonify({"success": True})


@bp.route("/api/playlists/remove", methods=["POST"])
def api_remove_song():
    data = request.get_json() or {}
    pid, song_id = data.get("id"), data.get("song_id")
    if pid is None or not song_id:
        return jsonify({"success": False, "error": "缺少参数"}), 400
    if not remove_playlist_song(pid, _uid(), song_id):
        return jsonify({"success": False, "error": "歌单不存在"}), 404
    return jsonify({"success": True})


@bp.route("/api/playlists/reorder", methods=["POST"])
def api_reorder():
    data = request.get_json() or {}
    pid, positions = data.get("id"), data.get("positions")
    if pid is None or not isinstance(positions, list):
        return jsonify({"success": False, "error": "缺少参数"}), 400
    if not reorder_playlist(pid, _uid(), positions):
        return jsonify({"success": False, "error": "歌单不存在"}), 404
    return jsonify({"success": True})
