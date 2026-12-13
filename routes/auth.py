"""用户认证 + 管理员认证端点"""
import json
import time
import secrets
import datetime
import logging
import bcrypt

from flask import Blueprint, jsonify, request

from core.database import (
    get_db, register_user, login_user, create_session, destroy_session,
    validate_session
)
from routes.common import (
    log, _check_rate_limit, _get_user_id_from_request,
    ADMIN_PASSWORD_HASH, _ADMIN_AUTH_RATE
)

bp = Blueprint("auth", __name__)


# ===== 用户认证 =====
@bp.route("/api/auth/register", methods=["POST"])
def api_register():
    rate_err = _check_rate_limit()
    if rate_err: return rate_err
    data = request.get_json()
    email = data.get("email", "").strip()
    password = data.get("password", "")
    if not email or not password:
        return jsonify({"success": False, "error": "请填写邮箱和密码"}), 400
    if len(password) < 6:
        return jsonify({"success": False, "error": "密码至少6位"}), 400
    result = register_user(email, password)
    # 统一响应：无论邮箱是否已注册，返回相同格式，防止邮箱枚举
    if result.get("success"):
        token = create_session(result["user_id"])
        resp = jsonify({"success": True, "message": "注册成功", "user_id": result["user_id"], "email": email})
        if token:
            resp.data = json.dumps({"success": True, "message": "注册成功", "user_id": result["user_id"], "email": email, "token": token}, ensure_ascii=False).encode()
            secure = request.is_secure or request.headers.get('X-Forwarded-Proto', '').lower() == 'https'
            resp.set_cookie("session_token", token, httponly=True, samesite="Lax", max_age=604800, secure=secure)
        return resp
    # 已注册邮箱也返回成功格式，不泄露邮箱是否已存在
    return jsonify({"success": True, "message": "注册成功"}), 200


@bp.route("/api/auth/login", methods=["POST"])
def api_login():
    rate_err = _check_rate_limit()
    if rate_err: return rate_err
    data = request.get_json()
    email = data.get("email", "").strip()
    password = data.get("password", "")
    if not email or not password:
        return jsonify({"success": False, "error": "请输入邮箱和密码"}), 400
    result = login_user(email, password)
    if result.get("success"):
        token = result.get("token", "")
        resp = jsonify({"success": True, "user_id": result["user_id"], "email": result["email"], "token": token})
        if token:
            secure = request.is_secure or request.headers.get('X-Forwarded-Proto', '').lower() == 'https'
            resp.set_cookie("session_token", token, httponly=True, samesite="Lax", max_age=604800, secure=secure)
        return resp
    # 统一响应，不区分邮箱不存在/密码错误/速率限制
    return jsonify({"success": False, "error": "邮箱或密码错误"}), 401


@bp.route("/api/auth/logout", methods=["POST"])
def api_logout():
    token = request.cookies.get("session_token", "")
    if token:
        destroy_session(token)
    resp = jsonify({"success": True, "message": "已退出登录"})
    resp.delete_cookie("session_token")
    return resp


@bp.route("/api/auth/status")
def api_auth_status():
    user_id = _get_user_id_from_request()
    if user_id:
        conn = get_db()
        try:
            user = conn.execute("SELECT email FROM users WHERE id=?", (user_id,)).fetchone()
            if user:
                return jsonify({"logged_in": True, "email": user["email"], "user_id": user_id})
        finally:
            conn.close()
    return jsonify({"logged_in": False, "email": None})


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
