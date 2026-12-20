"""管理员认证端点（公开版无用户登录）"""
import time
import secrets
import datetime
import logging
import bcrypt

from flask import Blueprint, jsonify, request

from core.database import get_db
from routes.common import log, _check_rate_limit, ADMIN_PASSWORD_HASH, _ADMIN_AUTH_RATE

bp = Blueprint("auth", __name__)


# ===== 管理员认证端点（替代前端明文密码） =====
@bp.route("/api/admin/auth", methods=["POST"])
def api_admin_auth():
    """管理员密码验证，返回会话token"""
    rate_err = _check_rate_limit()
    if rate_err: return rate_err
    # === 管理员专用限流：暴力破解防护 ===
    _admin_lock_key = request.remote_addr or "127.0.0.1"
    now = time.time()
    _admin_lockout_window = 900  # 5分钟窗口
    if _admin_lock_key in _ADMIN_AUTH_RATE:
        _admin_lockout_time, _admin_lockout_count = _ADMIN_AUTH_RATE[_admin_lock_key]
        if now - _admin_lockout_time < _admin_lockout_window:
            if _admin_lockout_count >= 5:
                remaining = _admin_lockout_window - (now - _admin_lockout_time)
                return jsonify({"success": False, "error": f"尝试次数过多，请{(remaining/60)+1:.0f}分钟后重试"}), 429
            _ADMIN_AUTH_RATE[_admin_lock_key] = (_admin_lockout_time, _admin_lockout_count + 1)
        else:
            _ADMIN_AUTH_RATE[_admin_lock_key] = (now, 1)
    else:
        _ADMIN_AUTH_RATE[_admin_lock_key] = (now, 1)

    data = request.get_json(silent=True) or {}
    password = data.get("password", "")
    if not bcrypt.checkpw(password.encode('utf-8'), ADMIN_PASSWORD_HASH.encode('utf-8')):
        log.warning("Admin login FAIL from %s (%s)", request.remote_addr, request.headers.get('User-Agent','')[:50])
        return jsonify({"success": False, "error": "密码错误"}), 401
    _ADMIN_AUTH_RATE.pop(_admin_lock_key, None)
    token = secrets.token_urlsafe(48)
    expires = datetime.datetime.now() + datetime.timedelta(hours=24)
    conn = get_db()
    try:
        conn.execute("INSERT INTO sessions (token, user_id, expires_at) VALUES (?, ?, ?)",
            (token, -1, expires.isoformat()))  # user_id=-1 表示管理员会话
        conn.commit()
    finally:
        conn.close()
    log.info("Admin Login OK from %s", request.remote_addr)
    return jsonify({"success": True, "token": token})


@bp.route("/api/admin/check")
def api_admin_check():
    """检查管理员会话是否有效"""
    token = request.headers.get("X-Admin-Token", "")
    if not token:
        return jsonify({"valid": False}), 401
    conn = get_db()
    try:
        row = conn.execute("SELECT expires_at FROM sessions WHERE token=? AND user_id=-1", (token,)).fetchone()
        if row and datetime.datetime.fromisoformat(row["expires_at"]) > datetime.datetime.now():
            return jsonify({"valid": True})
        return jsonify({"valid": False}), 401
    finally:
        conn.close()


@bp.route("/api/admin/logout", methods=["POST"])
def api_admin_logout():
    """管理员退出"""
    token = request.headers.get("X-Admin-Token", "")
    if token:
        conn = get_db()
        try:
            conn.execute("DELETE FROM sessions WHERE token=? AND user_id=-1", (token,))
            conn.commit()
        finally:
            conn.close()
    return jsonify({"success": True})
