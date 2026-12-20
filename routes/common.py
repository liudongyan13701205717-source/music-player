"""Flask共享状态：安全钩子、全局限流、管理员认证、设备ID身份解析（供各路由模块使用）"""
import os
import re
import time
import logging
import secrets
import bcrypt
from collections import defaultdict

from flask import jsonify, request

from core.database import validate_session

log = logging.getLogger("routes.common")


# ── 敏感路径拦截（Linux正斜杠，正则用 / 而不是 \\） ──
_SENSITIVE_PATTERNS = [
    r'\.git', r'\.env', r'\.svn', r'\.hg',
    r'\.DS_Store', r'thumbs\.db',
    r'\.sql$', r'\.sql\.gz$', r'\.bak$', r'\.backup$',
    r'\.tar\.gz$', r'\.zip$', r'\.rar$',
    r'phpmyadmin', r'adminer\.php', r'/wp-admin',
    r'\.htaccess', r'web\.config', r'web\.xml',
    r'composer\.json', r'package-lock\.json',
    r'docker-compose\.ya?ml$', r'Dockerfile$',
    # /static/pay.png 是VIP收款码，需要给前端展示；禁止拦截。
]

def _block_sensitive_paths():
    """拦截敏感文件请求"""
    path_lower = request.path.lower()
    for pattern in _SENSITIVE_PATTERNS:
        if re.search(pattern, path_lower):
            return jsonify({"error": "Not Found"}), 404

def _apply_security_headers(resp):
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["X-XSS-Protection"] = "1; mode=block"
    resp.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline'; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: https:; "
        "media-src 'self' https: blob:; "
        "connect-src 'self' https:; "
        "frame-ancestors 'none'"
    )
    resp.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    resp.headers["Permissions-Policy"] = "camera=(), microphone=(self), geolocation=()"
    return resp

def _security_headers(resp):
    """安全响应头"""
    return _apply_security_headers(resp)

def _block_data_access():
    """拦截对data目录、SSL密钥、备份文件的直接访问"""
    path_lower = request.path.lower()
    if any(p in path_lower for p in ('/data/', '/ssl/', '/backups/', '.db', '.pem', '.key')):
        # 白名单：静态资源可以访问
        if not (path_lower.startswith('/static/') or path_lower == '/favicon.ico'):
            return jsonify({"error": "Not Found"}), 404

def register_security_hooks(app):
    """注册全局before/after_request安全钩子"""
    app.before_request(_block_sensitive_paths)
    app.before_request(_block_data_access)
    app.after_request(_security_headers)


# ── 全局限流 ──
_RATE_LIMIT_WINDOW = 60  # 1分钟窗口
_RATE_LIMIT_MAX = 100    # 最多100个请求
_RATE_BUCKETS = defaultdict(list)

def _check_rate_limit():
    """IP级别全局速率限制"""
    ip = request.remote_addr or "127.0.0.1"
    now = time.time()
    bucket = _RATE_BUCKETS[ip]
    # 清理过期记录
    bucket[:] = [t for t in bucket if now - t < _RATE_LIMIT_WINDOW]
    if len(bucket) >= _RATE_LIMIT_MAX:
        return jsonify({"error": "请求过于频繁，请稍后再试"}), 429
    bucket.append(now)
    return None

_ADMIN_RATE = defaultdict(list)

def _check_admin_rate():
    """管理员接口速率限制（更严格）"""
    ip = request.remote_addr or "127.0.0.1"
    now = time.time()
    bucket = _ADMIN_RATE[ip]
    bucket[:] = [t for t in bucket if now - t < 300]  # 5分钟窗口
    if len(bucket) >= 20:
        return jsonify({"error": "管理员操作过于频繁", "success": False}), 429
    bucket.append(now)
    return None


# ── 管理员认证 ──
# 管理密码哈希只从环境变量读取（公开仓库不内置任何凭据）；
# 未配置时生成随机哈希并告警 = 管理员登录禁用，服务正常启动
ADMIN_PASSWORD_HASH = os.environ.get("MUSIC_ADMIN_PASSWORD_HASH", "")
if not ADMIN_PASSWORD_HASH:
    ADMIN_PASSWORD_HASH = bcrypt.hashpw(secrets.token_urlsafe(32).encode(), bcrypt.gensalt()).decode()
    log.warning("MUSIC_ADMIN_PASSWORD_HASH 未配置，管理员登录已禁用")
_ADMIN_AUTH_RATE = {}  # IP -> (last_attempt_time, count)

def _check_admin():
    """检查管理员会话token（仅Header传递，禁止query/body泄露）"""
    rate_err = _check_admin_rate()
    if rate_err:
        return rate_err
    token = request.headers.get("X-Admin-Token", "")
    if not token:
        return jsonify({"error": "缺少管理员认证", "success": False}), 401
    uid = validate_session(token)
    if uid != -1:
        log.warning("Admin session INVALID from %s", request.remote_addr)
        return jsonify({"error": "管理员认证失败", "success": False}), 403
    log.info("%s %s from %s", request.method, request.path, request.remote_addr)
    return None


# ── 身份解析：设备ID（公开版无登录；设备ID仅用于数据分桶，非安全边界） ──
_DEVICE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")

def _get_device_id():
    """读 X-Device-Id 头并做白名单校验；合法返回原串，否则 None（回落 default 桶）"""
    raw = (request.headers.get("X-Device-Id") or "").strip()
    if raw and _DEVICE_ID_RE.fullmatch(raw):
        return raw
    return None

def _get_user_id_from_request():
    """个人数据身份：设备ID，缺省回落 'default' 桶（个人端点永不 401）"""
    return _get_device_id() or "default"
