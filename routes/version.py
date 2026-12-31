# -*- coding: utf-8 -*-
"""版本与更新检查：GET /api/version/latest → {current, latest, has_update, url, notes}

打包版（exe/APK）没有 git，靠这个检查 GitHub Releases 的最新 tag。
服务端代理 GitHub API（带缓存），国内客户端不必直连 github.com。
"""
import time

import requests
from flask import Blueprint, jsonify

from routes.common import _check_rate_limit

bp = Blueprint("version", __name__)

CURRENT_VERSION = "2.0.0"          # 与 release tag 一致（不带 v）
REPO = "liudongyan13701205717-source/music-player"
_API = f"https://api.github.com/repos/{REPO}/releases/latest"
_PAGE = f"https://github.com/{REPO}/releases"
_CACHE = {"ts": 0.0, "data": None}
_TTL = 3600                          # 1 小时


def _parse(tag):
    """'v2.1.3' → (2,1,3)；解析失败返回 None。"""
    t = str(tag or "").strip().lstrip("vV")
    parts = []
    for p in t.split(".")[:3]:
        # 允许 "3-beta" 这类预发布后缀：只取前导数字
        import re as _re
        m = _re.match(r"\d+", p)
        if not m:
            return None
        parts.append(int(m.group(0)))
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts)


def _fetch_latest():
    now = time.time()
    if _CACHE["data"] and now - _CACHE["ts"] < _TTL:
        return _CACHE["data"]
    try:
        r = requests.get(_API, timeout=4, headers={"Accept": "application/vnd.github+json",
                                                   "User-Agent": "music-aggregator-version-check"})
        d = r.json() if r.ok else {}
        tag = d.get("tag_name") or ""
        _CACHE["data"] = {"tag": tag, "url": d.get("html_url") or _PAGE,
                          "notes": (d.get("body") or "")[:600]}
    except Exception:
        _CACHE["data"] = None
    _CACHE["ts"] = now
    return _CACHE["data"]


@bp.route("/api/version/latest")
def api_version_latest():
    err = _check_rate_limit()
    if err:
        return err
    latest = _fetch_latest()
    cur = _parse(CURRENT_VERSION)
    lat = _parse(latest["tag"]) if latest else None
    has_update = bool(lat and cur and lat > cur)
    return jsonify({
        "current": CURRENT_VERSION,
        "latest": latest["tag"] if latest else "",
        "has_update": has_update,
        "url": (latest or {}).get("url") or _PAGE,
        "notes": (latest or {}).get("notes") or "",
        "checked": bool(latest),
    })
