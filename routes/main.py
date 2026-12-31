"""页面路由 + 图片代理"""
import os
import time
import hashlib
import logging

from flask import Blueprint, jsonify, request, Response, make_response, render_template, send_file as flask_send_file

from core.helpers import _is_safe_url, _get_img_session, _IMAGE_PROXY_USER_AGENTS, _BILI_CDN_HOSTS
from core import paths

bp = Blueprint("main", __name__)
log = logging.getLogger(__name__)
project_dir = paths.base_dir()


@bp.route("/api/capabilities")
def api_capabilities():
    """客户端能力标志。

    v2.0.2 起打包版也能下载：MP3 直下 m4a（不需要 ffmpeg），MP4 优先走 B 站
    durl 单文件流（也不需要 ffmpeg）；安装包还内置了 ffmpeg（imageio-ffmpeg），
    分离流的合并也能做。downloads 一律为 true；ffmpeg 字段告知前端是否有合并能力。
    """
    try:
        from core.ffmpeg import has_ffmpeg
        ff = has_ffmpeg()
    except Exception:
        ff = False
    return jsonify({"downloads": True, "ffmpeg": ff})


# ===== 首页 =====
@bp.route("/")
def index():
    resp = make_response(render_template("index.html"))
    resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    resp.headers["Pragma"] = "no-cache"
    resp.headers["Expires"] = "0"
    return resp


# ===== 下载页面 =====
@bp.route("/download")
def download_page():
    return render_template("download.html")


# ===== 浏览器favicon请求（避免404噪音） =====
@bp.route("/favicon.ico")
def favicon():
    return "", 204


@bp.route("/api/image/proxy")
def api_image_proxy():
    """代理B站图片——反检测UA轮换+Session复用+CDN轮换+7天缓存"""
    url = request.args.get("url", "")
    if not url:
        return "No URL", 400
    if not _is_safe_url(url):
        return jsonify({"error": "不允许代理该地址"}), 403

    import random as _random

    if url.startswith("http"):
        img_url = url

        # 缓存（7天有效期，封面图几乎不变）
        cache_key = hashlib.sha256(img_url.encode()).hexdigest()[:32]
        cache_dir = os.path.join(paths.data_dir(), "data", "image_cache")
        os.makedirs(cache_dir, exist_ok=True)
        cache_path = os.path.join(cache_dir, cache_key)

        def _send_cached_image(path, ct):
            resp = flask_send_file(path, mimetype=ct)
            resp.headers["Cache-Control"] = "public, max-age=86400"
            resp.headers["Vary"] = "Accept-Encoding"
            return resp

        if os.path.exists(cache_path) and (time.time() - os.path.getmtime(cache_path)) < 604800:
            return _send_cached_image(cache_path, 'image/jpeg')

        # 构建真实浏览器级别的请求头
        ua = _random.choice(_IMAGE_PROXY_USER_AGENTS)
        req_headers = {
            "User-Agent": ua,
            "Accept": "image/avif,image/webp,image/apng,image/svg+xml,image/*,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8,zh-TW;q=0.7",
            "Accept-Encoding": "gzip, deflate, br",
            "Referer": "https://www.bilibili.com/",
            "Origin": "https://www.bilibili.com",
            "Sec-Fetch-Dest": "image",
            "Sec-Fetch-Mode": "no-cors",
            "Sec-Fetch-Site": "cross-site",
            "DNT": "1",
            "Cache-Control": "max-age=0",
            "Connection": "keep-alive",
        }

        # 如果有B站Cookie，加入（增强反反爬）
        bili_cookie = os.environ.get("BILI_COOKIE", "")
        if bili_cookie:
            req_headers["Cookie"] = bili_cookie

        # CDN域名轮换：同一个图片路径尝试不同CDN节点
        urls_to_try = [img_url]
        for host in _BILI_CDN_HOSTS:
            if host in img_url:
                # 用其他CDN节点生成备选URL
                for alt_host in _BILI_CDN_HOSTS:
                    if alt_host != host:
                        alt_url = img_url.replace(host, alt_host, 1)
                        urls_to_try.append(alt_url)
                break

        # 最多试3个URL
        session = _get_img_session()
        for try_url in urls_to_try[:3]:
            try:
                resp = session.get(try_url, headers=req_headers, timeout=8, stream=True)
                if resp.status_code == 200:
                    # 确定Content-Type
                    ct = resp.headers.get("Content-Type", "image/jpeg")
                    if not ct.startswith("image/"):
                        ct = "image/jpeg"
                    # 先写入临时文件，确保完整下载后再mv到缓存，避免损坏缓存
                    tmp_cache = cache_path + ".tmp"
                    with open(tmp_cache, "wb") as f:
                        for chunk in resp.iter_content(16384):
                            f.write(chunk)
                    # 完整下载后覆盖缓存
                    import shutil as _shutil
                    _shutil.move(tmp_cache, cache_path)
                    return _send_cached_image(cache_path, ct)
            except Exception:
                continue

        # 所有URL都失败，返回透明占位
        return Response(b'R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7',
                       mimetype='image/gif', status=200,
                       headers={"Cache-Control": "no-cache"})

    return "Invalid URL", 400
