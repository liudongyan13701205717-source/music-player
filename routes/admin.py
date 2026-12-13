"""管理后台端点：用户管理、下载项管理、文件上传、搜索健康"""
import os
import re
import logging

from flask import Blueprint, jsonify, request

from core.database import get_db, delete_user_by_email, get_stats
from routes.common import log, _check_admin, _check_rate_limit
from routes.search import _SEARCH_STATS, _SEARCH_STATS_LOCK

bp = Blueprint("admin", __name__)
project_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# ===== 管理后台 =====
@bp.route("/admin")
def admin_page():
    from flask import render_template
    return render_template("admin.html")


@bp.route("/api/admin/reset-password", methods=["POST"])
def api_admin_reset_password():
    """管理员重置用户密码（无邮箱服务时的密码找回方案）"""
    err = _check_admin()
    if err: return err
    data = request.get_json() or {}
    email = str(data.get("email", "")).strip().lower()
    new_password = str(data.get("new_password", ""))
    if not email or len(new_password) < 6:
        return jsonify({"success": False, "error": "邮箱和至少6位新密码必填"}), 400
    from core.database import reset_user_password
    result = reset_user_password(email, new_password)
    return jsonify(result), 200 if result.get("success") else 404


@bp.route("/api/admin/stats")
def api_admin_stats():
    err = _check_admin()
    if err: return err
    return jsonify(get_stats())


@bp.route("/api/admin/search-health")
def api_admin_search_health():
    """搜索失败率监控：总量/成功/失败/失败原因/失败率"""
    err = _check_admin()
    if err: return err
    with _SEARCH_STATS_LOCK:
        total = _SEARCH_STATS["total"]
        failed = _SEARCH_STATS["failed"]
        ok = _SEARCH_STATS["ok"]
        reasons = dict(_SEARCH_STATS["fail_reasons"])
    return jsonify({
        "total": total,
        "ok": ok,
        "failed": failed,
        "failure_rate": round(failed / total, 4) if total else 0,
        "fail_reasons": reasons,
        "since": "进程启动至今"
    })


@bp.route("/api/admin/users")
def api_admin_users():
    rate_err = _check_rate_limit()
    if rate_err: return rate_err
    err = _check_admin()
    if err: return err
    try:
        conn = get_db()
        rows = conn.execute("SELECT u.id as user_id, u.email, u.created_at FROM users u ORDER BY u.created_at DESC").fetchall()
        conn.close()
        users = [dict(r) for r in rows]
        return jsonify({"users": users})
    except Exception as e:
        return jsonify({"users": [], "error": str(e)}), 500


@bp.route("/api/admin/delete-user", methods=["POST"])
def api_admin_delete_user():
    err = _check_admin()
    if err: return err
    data = request.get_json() or {}
    email = data.get("email", "")
    if not email:
        return jsonify({"success": False, "error": "缺少邮箱"}), 400
    result = delete_user_by_email(email)
    return jsonify(result)


@bp.route("/api/admin/batch-delete-users", methods=["POST"])
def api_admin_batch_delete_users():
    err = _check_admin()
    if err: return err
    data = request.get_json() or {}
    emails = data.get("emails", [])
    if not emails or not isinstance(emails, list):
        return jsonify({"success": False, "error": "缺少用户列表"}), 400
    results = {"success": 0, "failed": 0, "errors": []}
    for email in emails:
        r = delete_user_by_email(email)
        if r.get("success"):
            results["success"] += 1
        else:
            results["failed"] += 1
            results["errors"].append(f"{email}: {r.get('error', '未知错误')}")
    results["success_flag"] = results["failed"] == 0
    return jsonify(results)


# ===== 下载软件管理API =====
@bp.route("/api/admin/downloads", methods=["GET"])
def api_admin_downloads_list():
    """管理员：获取所有下载项"""
    err = _check_admin()
    if err: return err
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT id, name, description, platform, download_url, file_size, file_hash, icon_url, category, sort_order, is_active, created_at FROM downloads ORDER BY sort_order DESC, id DESC"
        ).fetchall()
        items = []
        for r in rows:
            items.append({
                "id": r[0], "name": r[1], "description": r[2], "platform": r[3],
                "download_url": r[4], "file_size": r[5], "file_hash": r[6],
                "icon_url": r[7], "category": r[8], "sort_order": r[9],
                "is_active": bool(r[10]), "created_at": r[11]
            })
        return jsonify({"downloads": items})
    finally:
        conn.close()

@bp.route("/api/admin/downloads", methods=["POST"])
def api_admin_downloads_add():
    """管理员：添加下载项"""
    err = _check_admin()
    if err: return err
    data = request.get_json() or {}
    name = data.get("name", "").strip()
    platform = data.get("platform", "").strip()
    download_url = data.get("download_url", "").strip()
    if not name or not platform or not download_url:
        return jsonify({"success": False, "error": "名称、平台和下载链接不能为空"}), 400
    conn = get_db()
    try:
        conn.execute(
            """INSERT INTO downloads (name, description, platform, download_url, file_size, file_hash, icon_url, category, sort_order, is_active)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1)""",
            (name, data.get("description", ""), platform, download_url,
             data.get("file_size", ""), data.get("file_hash", ""),
             data.get("icon_url", ""), data.get("category", "tool"),
             data.get("sort_order", 0))
        )
        conn.commit()
        return jsonify({"success": True, "id": conn.execute("SELECT last_insert_rowid()").fetchone()[0]})
    finally:
        conn.close()

@bp.route("/api/admin/downloads/<int:did>", methods=["PUT"])
def api_admin_downloads_update(did):
    """管理员：更新下载项"""
    err = _check_admin()
    if err: return err
    data = request.get_json() or {}
    conn = get_db()
    try:
        fields = []
        vals = []
        for key in ("name", "description", "platform", "download_url", "file_size", "file_hash", "icon_url", "category", "sort_order"):
            if key in data:
                fields.append(key + "=?")
                vals.append(data[key])
        if "is_active" in data:
            fields.append("is_active=?")
            vals.append(1 if data["is_active"] else 0)
        if not fields:
            return jsonify({"success": False, "error": "没有更新字段"}), 400
        vals.append(did)
        conn.execute("UPDATE downloads SET " + ", ".join(fields) + " WHERE id=?", vals)
        conn.commit()
        return jsonify({"success": True})
    finally:
        conn.close()

@bp.route("/api/admin/downloads/<int:did>", methods=["DELETE"])
def api_admin_downloads_delete(did):
    """管理员：删除下载项"""
    err = _check_admin()
    if err: return err
    conn = get_db()
    try:
        conn.execute("DELETE FROM downloads WHERE id=?", (did,))
        conn.commit()
        return jsonify({"success": True})
    finally:
        conn.close()

# ===== 公开下载列表API（无需认证） =====
@bp.route("/api/downloads")
def api_downloads_public():
    """获取所有公开的下载项列表"""
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT id, name, description, platform, download_url, file_size, file_hash, icon_url, category, sort_order, is_active, created_at FROM downloads WHERE is_active=1 ORDER BY sort_order DESC, id DESC"
        ).fetchall()
        items = []
        for r in rows:
            items.append({
                "id": r[0], "name": r[1], "description": r[2], "platform": r[3],
                "download_url": r[4], "file_size": r[5], "file_hash": r[6],
                "icon_url": r[7], "category": r[8], "sort_order": r[9],
                "is_active": bool(r[10]), "created_at": r[11]
            })
        return jsonify({"downloads": items})
    finally:
        conn.close()

# ===== 软件图标/安装包上传 =====
ICON_UPLOAD_DIR = os.path.join(project_dir, "static", "icons")
os.makedirs(ICON_UPLOAD_DIR, exist_ok=True)
ALLOWED_ICON_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'svg', 'webp', 'ico'}

def _allowed_icon(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_ICON_EXTENSIONS

@bp.route("/api/admin/upload-icon", methods=["POST"])
def api_admin_upload_icon():
    """管理员上传软件图标，支持通过download_id自动关联"""
    err = _check_admin()
    if err: return err
    download_id = request.args.get('download_id', '')
    if 'icon' not in request.files:
        return jsonify({"success": False, "error": "未选择文件"}), 400
    file = request.files['icon']
    if file.filename == '':
        return jsonify({"success": False, "error": "未选择文件"}), 400
    if not _allowed_icon(file.filename):
        return jsonify({"success": False, "error": "不支持的图标格式"}), 400
    import uuid
    ext = os.path.splitext(file.filename)[1].lower()
    safe_name = re.sub(r'[^a-zA-Z0-9._-]', '_', file.filename)
    filename = str(uuid.uuid4()) + ext
    filepath = os.path.join(ICON_UPLOAD_DIR, filename)
    file.save(filepath)
    url = f"/static/icons/{filename}"

    result = {"success": True, "filename": filename, "url": url}

    # 如果传了download_id，自动关联图标
    if download_id:
        conn = get_db()
        try:
            conn.execute(
                "UPDATE downloads SET icon_url=? WHERE id=?",
                (url, int(download_id))
            )
            conn.commit()
            result["updated"] = True
        except Exception as e:
            result["error"] = str(e)
            conn.rollback()
        finally:
            conn.close()

    return jsonify(result)

# ===== 软件文件直传上传 =====
ALLOWED_EXTENSIONS = {'exe', 'dmg', 'apk', 'deb', 'rpm', 'zip', 'rar', '7z', 'tar.gz', 'appimage', 'app', 'tar', 'pkg', 'msi', 'sitx', 'run', 'bin', 'gz'}
UPLOAD_DIR = os.path.join(project_dir, "static", "downloads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

def _allowed_file(filename):
    lower_name = filename.lower()
    for ext in ALLOWED_EXTENSIONS:
        if lower_name.endswith('.' + ext):
            return True
    return False

@bp.route("/api/admin/upload-file", methods=["POST"])
def api_admin_upload_file():
    """管理员上传软件安装包文件，支持通过download_id覆盖现有下载项"""
    err = _check_admin()
    if err: return err
    download_id = request.args.get('download_id', '')
    if 'file' not in request.files:
        return jsonify({"success": False, "error": "未选择文件"}), 400
    file = request.files['file']
    if file.filename == '':
        return jsonify({"success": False, "error": "未选择文件"}), 400
    if not _allowed_file(file.filename):
        return jsonify({"success": False, "error": "不支持的文件类型"}), 400
    file.seek(0, 2)
    size = file.tell()
    file.seek(0)
    if size > 2 * 1024 * 1024 * 1024:
        return jsonify({"success": False, "error": "文件大小不能超过2GB"}), 400
    import uuid
    ext = os.path.splitext(file.filename)[1].lower()
    safe_name = re.sub(r'[^a-zA-Z0-9._-]', '_', file.filename)
    filename = str(uuid.uuid4()) + ext
    filepath = os.path.join(UPLOAD_DIR, filename)
    file.save(filepath)
    url = f"/static/downloads/{filename}"

    result = {"success": True, "filename": filename, "url": url}

    # 如果传了download_id，自动关联
    if download_id:
        conn = get_db()
        try:
            conn.execute(
                "UPDATE downloads SET download_url=? WHERE id=?",
                (url, int(download_id))
            )
            conn.commit()
            result["updated"] = True
        except Exception as e:
            result["error"] = str(e)
            conn.rollback()
        finally:
            conn.close()

    return jsonify(result)

@bp.route("/api/admin/download-files")
def api_admin_list_files():
    """管理员列出已上传的文件"""
    err = _check_admin()
    if err: return err
    files = []
    if os.path.exists(UPLOAD_DIR):
        for f in os.listdir(UPLOAD_DIR):
            fp = os.path.join(UPLOAD_DIR, f)
            if os.path.isfile(fp):
                files.append({"name": f, "url": f"/static/downloads/{f}"})
    return jsonify({"files": files})

@bp.route("/api/admin/delete-file/<filename>", methods=["DELETE"])
def api_admin_delete_file(filename):
    """管理员删除上传的文件"""
    err = _check_admin()
    if err: return err
    safe_name = os.path.basename(filename)
    if safe_name != filename:
        return jsonify({"error": "不支持的文件名"}), 400
    filepath = os.path.join(UPLOAD_DIR, safe_name)
    if os.path.exists(filepath):
        os.unlink(filepath)
    return jsonify({"success": True})
