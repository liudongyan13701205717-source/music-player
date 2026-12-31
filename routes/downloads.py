"""下载端点：MP3同步下载、MP4异步下载（X-Accel-Redirect）、批量下载"""
import os
import re
import time
import secrets
import threading
import logging

from flask import Blueprint, jsonify, request, Response, send_file as flask_send_file
import requests

from core.helpers import log, _mark_song_unplayable
from core import paths
from routes.common import _check_rate_limit, _get_user_id_from_request

bp = Blueprint("downloads", __name__)


# ===== B-8 下载格式/音质/信息 =====
@bp.route("/api/download/format")
def api_download_format():
    """可选下载格式（音频/视频）与音质枚举；供前端下载对话框展示"""
    rate_err = _check_rate_limit()
    if rate_err: return rate_err
    return jsonify({
        "formats": [
            {"id": "mp3", "name": "MP3 音频", "type": "audio"},
            {"id": "mp4", "name": "MP4 视频", "type": "video"},
        ],
        "qualities": [
            {"id": "128k", "name": "标准 128kbps"},
            {"id": "192k", "name": "高清 192kbps"},
            {"id": "320k", "name": "极高 320kbps"},
        ],
    })


@bp.route("/api/download/info")
def api_download_info():
    """查询歌曲时长/可用尺寸信息（供下载前预览）"""
    rate_err = _check_rate_limit()
    if rate_err: return rate_err
    song_id = request.args.get("song_id", "")
    if not song_id:
        return jsonify({"error": "缺少 song_id"}), 400
    try:
        from yt_dlp import YoutubeDL
    except Exception:
        return jsonify({"song_id": song_id, "available": False, "error": "下载组件缺失"})
    url = "https://www.bilibili.com/video/" + song_id.replace("bilibili_", "") if song_id.startswith("bilibili_") else song_id
    try:
        with YoutubeDL({"quiet": True, "no_warnings": True, "skip_download": True}) as ydl:
            info = ydl.extract_info(url, download=False)
        return jsonify({
            "song_id": song_id,
            "available": True,
            "title": info.get("title", ""),
            "duration": info.get("duration", 0),
            "formats": [f.get("format_id", "") for f in info.get("formats", [])][:10],
        })
    except Exception as e:
        return jsonify({"song_id": song_id, "available": False, "error": str(e)[:200]})


# ===== 下载端点 =====
@bp.route("/api/download", methods=["GET", "POST"])
def api_download():
    """MP3同步下载（小文件），MP4走异步prepare/status/file"""
    rate_err = _check_rate_limit()
    if rate_err: return rate_err
    user_id = _get_user_id_from_request()
    platform = request.args.get("platform", "")
    song_id = request.args.get("song_id", "")
    title = request.args.get("title", "")
    dl_type = request.args.get("type", "mp3")
    quality = request.args.get("quality", "192")
    if not platform or not song_id:
        return jsonify({"error": "Missing platform or song_id"}), 400
    if platform == "bilibili":
        if dl_type == "mp3":
            return _download_via_ytdlp(song_id, title, is_video=False, quality=quality)
        if dl_type == "mp4":
            return _download_via_ytdlp(song_id, title, is_video=True)
        return jsonify({"error": "不支持的下载类型"}), 400
    if platform in ("netease", "migu"):
        # 直链类音源：resolve_audio 返回 MP3 直链，服务端转发即可，无 MP4
        if dl_type != "mp3":
            return jsonify({"error": "该音源仅支持 MP3 下载"}), 400
        return _download_direct(platform, song_id, title)
    return jsonify({"error": "不支持的平台"}), 400


_YTDLP_QUALITY = {"128": "128", "192": "192", "320": "320"}


def _download_via_ytdlp(song_id: str, title: str, is_video: bool = False, quality: str = "192"):
    """B 站音视频下载：yt-dlp 抽取 → ffmpeg 转 MP3（写 ID3 标签 + 内嵌歌词）/ 直接 MP4。

    该函数在重试层重构（180001b）时被误删，调用点仍在，导致 B 站 MP3/MP4 下载
    全部 500（NameError）。此处按根提交实现恢复，并补上调用点已传的 quality 参数、
    ID3 标签写入与下载后临时文件清理。
    """
    try:
        from yt_dlp import YoutubeDL
    except Exception as e:
        return jsonify({"error": f"下载组件缺失: {e}"}), 500
    url = f"https://www.bilibili.com/video/{song_id}"
    cookie_str = ""
    try:
        from sources.bilibili import get_cookie_string as _gcs
        cookie_str = _gcs() or ""
    except Exception:
        pass
    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "overwrites": True,
        "noplaylist": True,
        "geo_bypass": True,
        "referer": "https://www.bilibili.com/",
        "http_headers": {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        },
        "merge_output_format": "mp4",
    }
    if cookie_str:
        ydl_opts["http_headers"]["Cookie"] = cookie_str
    if is_video:
        ydl_opts.update({
            "format": "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best",
            "outtmpl": os.path.join(MP4_TMP_DIR, f"{song_id}.%(ext)s"),
        })
    else:
        # 不转码：直接下 B 站音频流（m4a/aac），零 ffmpeg 依赖。
        # 之前要求 FFmpegExtractAudio 转 MP3，在无 ffmpeg 的环境（本机/打包版）
        # 直接报 "ffmpeg not found" 下载失败；m4a 浏览器与播放器都能播，
        # 标签由 core.tags 写 MP4 atoms。
        ydl_opts.update({
            "format": "bestaudio[ext=m4a]/bestaudio/best",
            "outtmpl": os.path.join(MP4_TMP_DIR, f"{song_id}.%(ext)s"),
        })
    safe_title = (title or song_id).replace(" ", "_")
    safe_title = re.sub(r"[^\w\-_\. ]", "", safe_title)[:50] or song_id
    out_path = None
    try:
        with YoutubeDL(ydl_opts) as ydl:
            ydl.extract_info(url, download=True)
            # 后处理后扩展名可能变化：按 song_id 前缀找最新文件
            cands = [f for f in os.listdir(MP4_TMP_DIR) if f.startswith(song_id)]
            if not cands:
                return jsonify({"error": "文件生成失败"}), 502
            if is_video:
                vids = [f for f in cands if f.lower().endswith(".mp4")] or cands
                out_path = os.path.join(MP4_TMP_DIR, max(vids, key=lambda f: os.path.getmtime(os.path.join(MP4_TMP_DIR, f))))
            else:
                audios = [f for f in cands if f.lower().endswith((".mp3", ".m4a", ".aac", ".opus", ".webm"))]
                if not audios:
                    return jsonify({"error": "未找到下载的音频文件"}), 502
                out_path = os.path.join(MP4_TMP_DIR, max(audios, key=lambda f: os.path.getmtime(os.path.join(MP4_TMP_DIR, f))))
    except Exception as e:
        return jsonify({"error": f"下载失败: {str(e)[:160]}"}), 502
    if not out_path or not os.path.exists(out_path):
        return jsonify({"error": "文件生成失败"}), 502

    ext = os.path.splitext(out_path)[1].lower()
    if not is_video:
        # ID3 标签：标题用清洗后的歌名（B 站标题噪音大），歌手用解析出的真歌手
        try:
            from core.tags import write_audio_tags
            from core.lyricmatch import parse_video_title
            artist_hint = request.args.get("artist", "")
            clean_t, clean_a = parse_video_title(title or "", artist_hint)
            lyrics_lines = None
            try:
                from sources.bilibili import get_lyrics_multi
                lyrics_lines = get_lyrics_multi(clean_a or artist_hint, clean_t) or None
            except Exception:
                lyrics_lines = None
            cover_bytes, cover_mime = None, "image/jpeg"
            cover_url = request.args.get("cover_url", "")
            if cover_url:
                try:
                    if cover_url.startswith("//"):
                        cover_url = "https:" + cover_url
                    r = requests.get(cover_url, timeout=6, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://www.bilibili.com/"})
                    if r.ok and r.headers.get("Content-Type", "").startswith("image/"):
                        cover_bytes, cover_mime = r.content, r.headers.get("Content-Type")
                except Exception:
                    cover_bytes = None
            write_audio_tags(out_path, clean_t or title, clean_a or artist_hint, lyrics_lines, cover_bytes, cover_mime)
        except Exception:
            pass

    mime = {"mp4": "video/mp4", "m4a": "audio/mp4", "aac": "audio/aac",
            "opus": "audio/opus", "webm": "audio/webm"}.get(ext.lstrip("."), "audio/mpeg")
    final_name = f"{safe_title}{ext}"
    resp = flask_send_file(out_path, mimetype=mime, as_attachment=True, download_name=final_name)
    # 发送完再清理（90s 延迟支持断线重试）
    try:
        _schedule_cleanup(out_path, "dl-" + secrets.token_hex(6), delay=90)
    except Exception:
        pass
    return resp


def _download_direct(platform: str, song_id: str, title: str):
    """网易云 MP3 下载：解析直链 → 服务端拉流 → attachment 回传（记录下载）"""
    from sources import get_provider
    provider = get_provider(platform)
    if provider is None or not provider.enabled:
        return jsonify({"error": "音源未启用"}), 404
    sid = provider.strip_prefix(song_id)
    if not sid:
        return jsonify({"error": "缺少歌曲ID"}), 400
    url = provider.resolve_audio(sid)
    if not url:
        return jsonify({"error": "无法获取音频，该歌曲可能需要版权授权"}), 404
    try:
        upstream = requests.get(url, headers=provider.proxy_headers(), stream=True, timeout=30)
        upstream.raise_for_status()
    except Exception as e:  # noqa: BLE001
        log.warning("%s download upstream failed for %s: %s", platform, sid, e)
        return jsonify({"error": "音频源连接失败，请稍后重试"}), 502

    # Content-Type 防护：直链若是错误页（text/html 等）绝不落盘成 mp3
    _ct = (upstream.headers.get("Content-Type") or "").lower()
    if _ct and not (_ct.startswith("audio/") or "octet-stream" in _ct):
        log.warning("%s download got non-audio content-type %s for %s", platform, _ct, sid)
        return jsonify({"error": "音频源返回异常内容，请重试"}), 502

    safe_title = re.sub(r"[^\w\-_\. ]", "", (title or sid).replace(" ", "_"))[:50] or sid
    final_name = safe_title + ".mp3"

    # 落临时文件再写标签（流式转发无法后处理）；完成后延迟删除
    tmp_path = os.path.join(MP4_TMP_DIR, "%s_%s.mp3" % (platform, sid))
    try:
        with open(tmp_path, "wb") as fp:
            for chunk in upstream.iter_content(chunk_size=262144):
                if chunk:
                    fp.write(chunk)
    except Exception as e:  # noqa: BLE001
        log.warning("%s download stream failed for %s: %s", platform, sid, e)
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        return jsonify({"error": "音频下载中断，请重试"}), 502

    try:
        from core.tags import write_audio_tags
        from sources.bilibili import get_lyrics_multi
        _lines = get_lyrics_multi(request.args.get("artist", ""), title or "")
        _cover = None
        _cover_url = request.args.get("cover_url", "")
        if _cover_url:
            try:
                _cr = requests.get(_cover_url, timeout=10)
                _cr.raise_for_status()
                _cover = _cr.content
            except Exception:
                _cover = None
        write_audio_tags(tmp_path, title=title or safe_title, artist=request.args.get("artist", ""), lyrics_lines=_lines, cover_bytes=_cover)
    except Exception:
        pass

    # B-9: 下载记录（设备桶）；song_id 存规范形式 <platform>_<id>，与收藏/歌单一致
    try:
        from core.database import add_download_record
        _dev = _get_user_id_from_request() or "default"
        _prefix = platform + "_"
        _sid = str(song_id) if str(song_id).startswith(_prefix) else _prefix + str(sid)
        add_download_record(_dev, _sid, request.args.get("title", "") or title,
                            request.args.get("artist", ""), "mp3", os.path.getsize(tmp_path), "done")
    except Exception:
        pass
    _schedule_cleanup(tmp_path, "%s_%s" % (platform, sid), delay=90)   # 发送后 90 秒删除临时文件
    return flask_send_file(
        tmp_path,
        mimetype="audio/mpeg",
        as_attachment=True,
        download_name=final_name,
    )


# ===== MP4异步下载（Nginx X-Accel-Redirect 大文件零拷贝）=====
_mp4_tasks = {}
_MP4_TASK_TTL = 3600  # 任务1小时后自动过期
_PREPARE_ACTIVE = 0
_PREPARE_MAX = 2       # 最多同时2个prepare线程
_PREPARE_LOCK = threading.Lock()

# 临时文件目录——Nginx需要alias到这里
MP4_TMP_DIR = os.path.join(paths.data_dir(), "tmp_downloads")
os.makedirs(MP4_TMP_DIR, exist_ok=True)

def _schedule_cleanup(file_path, task_id, delay=90):
    """延迟清理：下载完成后等90秒再删文件（支持断线重试）"""
    def _do():
        time.sleep(delay)
        try: os.unlink(file_path)
        except: pass
        try: del _mp4_tasks[task_id]
        except: pass
    threading.Thread(target=_do, daemon=True).start()

def _cleanup_mp4_files():
    """清理tmp_downloads目录中超过1小时的残留文件"""
    now = time.time()
    try:
        for f in os.listdir(MP4_TMP_DIR):
            fp = os.path.join(MP4_TMP_DIR, f)
            if os.path.isfile(fp) and now - os.path.getmtime(fp) > 3600:
                try: os.unlink(fp)
                except: pass
    except: pass

def _cleanup_mp4_tasks():
    """清理过期的MP4下载任务"""
    now = time.time()
    expired = [k for k, v in _mp4_tasks.items() if now - v.get("_created", 0) > _MP4_TASK_TTL]
    for k in expired:
        _mp4_tasks.pop(k, None)

def _mp4_cleanup_thread():
    """后台定时清理MP4任务和临时文件（每5分钟）"""
    while True:
        time.sleep(300)
        try:
            _cleanup_mp4_tasks()
            _cleanup_mp4_files()
        except Exception:
            pass

def start_cleanup_thread():
    """启动后台清理线程（每worker一次）"""
    threading.Thread(target=_mp4_cleanup_thread, daemon=True).start()


@bp.route("/api/download/prepare", methods=["GET", "POST"])
def api_download_prepare():
    """MP4异步下载第一步：创建下载任务（最多2个并发prepare）"""
    rate_err = _check_rate_limit()
    if rate_err: return rate_err
    user_id = _get_user_id_from_request()

    import uuid
    from sources.bilibili import get_bilibili_video

    platform = request.args.get("platform") or request.values.get("platform") or "bilibili"
    song_id = request.args.get("song_id") or request.values.get("song_id")
    title = request.args.get("title") or request.values.get("title") or ""
    if not song_id:
        return jsonify({"error": "缺少song_id参数"}), 400
    if song_id.startswith("bilibili_"):
        song_id = song_id.replace("bilibili_", "", 1)

    task_id = str(uuid.uuid4())[:8]
    file_token = secrets.token_urlsafe(24)
    _mp4_tasks[task_id] = {"status": "preparing", "path": None, "error": None, "title": title, "song_id": song_id, "user_id": str(user_id), "file_token": file_token, "_created": time.time()}

    # 并发限制：最多2个prepare同时运行（在锁内完成检查和递增）
    global _PREPARE_ACTIVE
    with _PREPARE_LOCK:
        if _PREPARE_ACTIVE >= _PREPARE_MAX:
            return jsonify({"error": "服务器繁忙，请稍后重试"}), 503
        _PREPARE_ACTIVE += 1
    def _bg_prepare():
        global _PREPARE_ACTIVE
        import requests as _req
        import tempfile as _tempfile
        import subprocess as _sp
        v_tmp = None
        a_tmp = None
        merged_path = None
        try:
            data = get_bilibili_video(song_id, want_both=True)
            if not data:
                _mark_song_unplayable(song_id, "MP4解析失败")
                _mp4_tasks[task_id]["status"] = "error"
                _mp4_tasks[task_id]["error"] = "这首歌已下架或暂时无法下载，请换一首"
                return
            durl_video_url = data.get("durl_video", "")
            dash_audio_url = data.get("dash_audio", "")
            # 使用带Cookie的Session下载CDN（B站CDN验证SESSDATA cookie）
            bili_session = None
            try:
                from sources.bilibili import _make_session as _bili_session_fn
                bili_session = _bili_session_fn()
                bili_session.headers.update({
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                    "Referer": "https://www.bilibili.com/"
                })
            except Exception:
                bili_session = _req.Session()
                bili_session.headers.update({
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                    "Referer": "https://www.bilibili.com/"
                })
            # 磁盘空间保护：tmp_downloads超过2GB时只下音频
            tmp_size = sum(os.path.getsize(os.path.join(MP4_TMP_DIR, f))
                           for f in os.listdir(MP4_TMP_DIR)
                           if os.path.isfile(os.path.join(MP4_TMP_DIR, f))) if os.path.isdir(MP4_TMP_DIR) else 0
            skip_video = tmp_size > 2 * 1024 * 1024 * 1024
            if skip_video:
                log.info("MP4 Prepare: tmp_downloads >2GB (%dMB), skipping video", tmp_size//1048576)
            video_ok = False
            if durl_video_url and not skip_video:
                log.info("MP4 Prepare: downloading video for %s...", song_id)
                v_resp = bili_session.get(durl_video_url, timeout=(10, 45), stream=True)
                if v_resp.status_code in (200, 206):
                    total = int(v_resp.headers.get("Content-Length") or 0)
                    if total and total > 120 * 1024 * 1024:
                        log.info("MP4 Prepare: video too large (%d bytes), skipping", total)
                    else:
                        v_tmp = _tempfile.NamedTemporaryFile(suffix=".mp4", delete=False, dir=MP4_TMP_DIR)
                        downloaded = 0
                        for chunk in v_resp.iter_content(262144):
                            if not chunk:
                                continue
                            v_tmp.write(chunk)
                            downloaded += len(chunk)
                            if downloaded > 120 * 1024 * 1024:
                                _mp4_tasks[task_id]["status"] = "error"
                                _mp4_tasks[task_id]["error"] = "视频文件过大，请换一首或下载MP3"
                                return
                        v_tmp.close()
                        video_ok = True
                        log.info("MP4 Prepare: video downloaded: %d bytes", downloaded)
                        # durl 是 B 站合成好的完整 mp4（音画合一）。没有 ffmpeg 时直接用它当成品，
                        # 不再去下 dash 音频做合并（合并依赖 ffmpeg，缺失就报"找不到文件"）。
                        import shutil as _sh0
                        from core.ffmpeg import has_ffmpeg as _has_ff0
                        if not _has_ff0():
                            final_name0 = f"{task_id}.mp4"
                            final_path0 = os.path.join(MP4_TMP_DIR, final_name0)
                            _sh0.copyfile(v_tmp.name, final_path0)
                            try: os.unlink(v_tmp.name)
                            except Exception: pass
                            _mp4_tasks[task_id]["status"] = "ready"
                            _mp4_tasks[task_id]["path"] = final_path0
                            _mp4_tasks[task_id]["is_audio"] = False
                            log.info("MP4 Prepare: durl used directly (no ffmpeg needed): %s", final_name0)
                            return
                else:
                    log.info("MP4 Prepare: video %d, will use audio only", v_resp.status_code)
            if dash_audio_url:
                log.info("MP4 Prepare: downloading audio for %s...", song_id)
                a_resp = bili_session.get(dash_audio_url, timeout=(10, 45), stream=True)
                if a_resp.status_code not in (200, 206):
                    _mp4_tasks[task_id]["status"] = "error"
                    _mp4_tasks[task_id]["error"] = "音频下载失败，链接可能已过期"
                    return
                a_tmp = _tempfile.NamedTemporaryFile(suffix=".m4a", delete=False, dir=MP4_TMP_DIR)
                for chunk in a_resp.iter_content(262144):
                    if chunk:
                        a_tmp.write(chunk)
                a_tmp.close()
            if a_tmp and not v_tmp:
                import shutil as _shutil
                final_name = f"{task_id}.mp4"
                final_path = os.path.join(MP4_TMP_DIR, final_name)
                _shutil.copyfile(a_tmp.name, final_path)
                try: os.unlink(a_tmp.name)
                except: pass
                _mp4_tasks[task_id]["status"] = "ready"
                _mp4_tasks[task_id]["path"] = final_path
                _mp4_tasks[task_id]["is_audio"] = True
                log.info("MP4 Prepare: audio only ready: %s", final_name)
                return

            final_name = f"{task_id}.mp4"
            merged_path = os.path.join(MP4_TMP_DIR, final_name)
            cmd = []
            if v_tmp and a_tmp:
                from core.ffmpeg import find_ffmpeg as _find_ff
                _ff = _find_ff() or "ffmpeg"
                cmd = [_ff, "-y", "-i", v_tmp.name, "-i", a_tmp.name, "-c:v", "copy", "-c:a", "copy", "-map", "0:v:0", "-map", "1:a:0", "-movflags", "+faststart", merged_path]
            elif v_tmp:
                cmd = [_ff, "-y", "-i", v_tmp.name, "-c:v", "copy", "-movflags", "+faststart", merged_path]
            if cmd:
                from core.ffmpeg import has_ffmpeg as _has_ff1
                if not _has_ff1():
                    _mp4_tasks[task_id]["status"] = "error"
                    _mp4_tasks[task_id]["error"] = "该视频是分离音视频流，合并需要 ffmpeg；请下载 MP3 或换一个视频"
                    for _f in (v_tmp, a_tmp):
                        try:
                            if _f: os.unlink(_f.name)
                        except Exception:
                            pass
                    return
                log.info("MP4 Prepare: running ffmpeg for %s...", song_id)
                result = _sp.run(cmd, capture_output=True, timeout=180, creationflags=_sp.CREATE_NO_WINDOW if os.name == "nt" else 0)
                if result.returncode == 0 and os.path.exists(merged_path) and os.path.getsize(merged_path) > 1000:
                    _mp4_tasks[task_id]["status"] = "ready"
                    _mp4_tasks[task_id]["path"] = merged_path
                    for f in [v_tmp, a_tmp]:
                        if f:
                            try: os.unlink(f.name)
                            except: pass
                    return
                else:
                    if a_tmp and os.path.exists(a_tmp.name) and os.path.getsize(a_tmp.name) > 1000:
                        import shutil as _shutil
                        _shutil.copyfile(a_tmp.name, merged_path)
                        _mp4_tasks[task_id]["status"] = "ready"
                        _mp4_tasks[task_id]["path"] = merged_path
                        _mp4_tasks[task_id]["is_audio"] = True
                        for f in [v_tmp, a_tmp]:
                            if f:
                                try: os.unlink(f.name)
                                except: pass
                        return
            _mp4_tasks[task_id]["status"] = "error"
            _mp4_tasks[task_id]["error"] = "视频合成失败，请重试"
        except Exception as e:
            log.error("MP4 Prepare error: %s", e)
            _mp4_tasks[task_id]["status"] = "error"
            _mp4_tasks[task_id]["error"] = str(e)
        finally:
            # 清理临时文件（视频/音频原始流）
            for f in [v_tmp, a_tmp]:
                if f:
                    try: os.unlink(f.name)
                    except: pass
            # 递减并发计数
            with _PREPARE_LOCK:
                _PREPARE_ACTIVE -= 1
            # 如果仍然preparing（超时），标记为error
            if _mp4_tasks.get(task_id, {}).get("status") == "preparing":
                _mp4_tasks[task_id]["status"] = "error"
                _mp4_tasks[task_id]["error"] = "视频下载超时，请重试"
                try:
                    if merged_path and os.path.exists(merged_path):
                        os.unlink(merged_path)
                except: pass

    t = threading.Thread(target=_bg_prepare, daemon=True)
    t.start()
    return jsonify({"task_id": task_id, "status": "preparing"})


@bp.route("/api/download/status")
def api_download_status():
    """MP4异步下载第二步：查询任务状态"""
    user_id = _get_user_id_from_request()
    task_id = request.args.get("task_id")
    if not task_id or task_id not in _mp4_tasks:
        return jsonify({"error": "无效的任务ID"}), 404
    task = _mp4_tasks[task_id]
    result = {"status": task["status"]}
    if task["status"] == "error":
        result["error"] = task.get("error", "未知错误")
    if task["status"] == "ready":
        result["is_audio"] = task.get("is_audio", False)
        result["file_token"] = task.get("file_token", "")
    return jsonify(result)


@bp.route("/api/download/file")
def api_download_file():
    """MP4异步下载第三步：鉴权后由Nginx X-Accel-Redirect零拷贝发送文件"""
    user_id = _get_user_id_from_request()
    from urllib.parse import quote as _urlquote
    task_id = request.args.get("task_id")
    if not task_id or task_id not in _mp4_tasks:
        return jsonify({"error": "无效的任务ID"}), 404
    task = _mp4_tasks[task_id]
    file_token = request.args.get("file_token", "")
    if str(user_id) != str(task.get("user_id")) and file_token != task.get("file_token", ""):
        return jsonify({"error": "无权下载该文件"}), 403
    if task["status"] != "ready":
        return jsonify({"error": "文件尚未准备完成"}), 400
    file_path = task.get("path")
    if not file_path or not os.path.exists(file_path):
        return jsonify({"error": "文件已过期，请重新下载"}), 404
    is_audio = task.get("is_audio", False)
    safe_title = (task.get("title") or "download").replace(" ", "_")[:50]
    if is_audio:
        ext = "m4a"
        mime = "audio/mp4"
    else:
        ext = "mp4"
        mime = "video/mp4"
    encoded_title = _urlquote(safe_title, safe="!#$&+-.^_`|~")
    # 有 nginx 反代（带 X-Forwarded-For）→ X-Accel-Redirect 零拷贝；
    # 直连（本地源码/打包版，无 nginx）→ Flask 自己发文件，否则浏览器拿到 0 字节。
    if request.headers.get("X-Forwarded-For"):
        filename = os.path.basename(file_path)
        response = Response("")
        response.headers["X-Accel-Redirect"] = f"/protected_downloads/{filename}"
        response.headers["Content-Disposition"] = f"attachment; filename*=UTF-8''{encoded_title}.{ext}"
        response.headers["Content-Type"] = mime
    else:
        response = flask_send_file(file_path, mimetype=mime, as_attachment=True,
                                   download_name=f"{safe_title}.{ext}")
    # 延迟清理：90秒后删文件+task（Nginx此时已发送完毕，断线重试也来得及）
    _schedule_cleanup(file_path, task_id, delay=90)
    # B-9: 记录下载（设备桶）。浏览器用 <a> 直接触发本端点，这里是 MP4 流程唯一的成功点
    try:
        from core.database import add_download_record
        add_download_record(
            user_id or "default",
            "bilibili_" + str(task.get("song_id") or ""),
            task.get("title") or "", task.get("artist", "") or "",
            "mp4",
            os.path.getsize(file_path) if os.path.exists(file_path) else 0,
            "done",
        )
    except Exception:
        pass
    return response


# ===== 批量下载API =====
@bp.route("/api/batch-download")
def api_batch_download():
    """批量下载：支持格式选择(mp3/mp4/both)，song_ids用逗号分隔"""
    rate_err = _check_rate_limit()
    if rate_err: return rate_err
    user_id = _get_user_id_from_request()

    song_ids = request.args.get("song_ids", "")
    dl_type = request.args.get("type", "mp3")  # mp3, mp4, both

    if not song_ids:
        return jsonify({"error": "请选择歌曲"}), 400

    ids = song_ids.split(",")
    results = []
    from sources.bilibili import get_bilibili_audio, get_bilibili_video

    for sid in ids:
        sid = sid.strip()
        if not sid:
            continue
        try:
            info = {"id": sid}
            if dl_type in ("mp3", "both"):
                audio_url = get_bilibili_audio(sid)
                if audio_url:
                    info["mp3"] = audio_url
            if dl_type in ("mp4", "both"):
                video_data = get_bilibili_video(sid, want_both=True)
                if video_data:
                    info["mp4"] = video_data.get("durl_video", "") or video_data.get("dash_video", "")
            if info.get("mp3") or info.get("mp4"):
                results.append(info)
        except Exception as e:
            results.append({"id": sid, "error": str(e)})

    return jsonify({"results": results, "count": len(results)})


# ===== B-9 下载记录端点（设备桶） =====

@bp.route("/api/my/downloads")
def api_my_downloads():
    """本设备下载记录列表"""
    rate_err = _check_rate_limit()
    if rate_err:
        return rate_err
    user_id = _get_user_id_from_request() or "default"
    from core.database import get_download_records
    limit = min(request.args.get("limit", 200, type=int), 500)
    return jsonify({"records": get_download_records(user_id, limit)})


@bp.route("/api/my/downloads/<int:record_id>", methods=["DELETE"])
def api_delete_download_record(record_id):
    """删除本设备一条下载记录"""
    rate_err = _check_rate_limit()
    if rate_err:
        return rate_err
    user_id = _get_user_id_from_request() or "default"
    from core.database import delete_download_record
    ok = delete_download_record(record_id, user_id)
    if not ok:
        return jsonify({"error": "记录不存在"}), 404
    return jsonify({"ok": True})


@bp.route("/api/my/downloads/clear", methods=["POST"])
def api_clear_download_records():
    """清空本设备下载记录"""
    rate_err = _check_rate_limit()
    if rate_err:
        return rate_err
    user_id = _get_user_id_from_request() or "default"
    from core.database import clear_download_records
    n = clear_download_records(user_id)
    return jsonify({"ok": True, "deleted": n})


# ===== B-11 离线缓存管理 =====
@bp.route("/api/my/cache")
def api_my_cache():
    """列出缓存目录里的文件与总大小（匿名）"""
    err = _check_rate_limit()
    if err:
        return err
    files = []
    total = 0
    try:
        for name in os.listdir(MP4_TMP_DIR):
            path = os.path.join(MP4_TMP_DIR, name)
            if not os.path.isfile(path):
                continue
            try:
                st = os.stat(path)
            except OSError:
                continue
            files.append({"name": name, "size": st.st_size, "mtime": st.st_mtime})
            total += st.st_size
    except OSError:
        pass
    files.sort(key=lambda x: -x["mtime"])
    return jsonify({"files": files, "total_bytes": total, "count": len(files)})


@bp.route("/api/my/cache/clear", methods=["POST"])
def api_my_cache_clear():
    """清理缓存：跳过正在进行的下载任务，删除其余文件"""
    err = _check_rate_limit()
    if err:
        return err
    active = set()
    try:
        for t in list(_mp4_tasks.values()):
            if isinstance(t, dict) and t.get("status") in ("preparing", "ready") and t.get("path"):
                active.add(os.path.normpath(t["path"]))
    except Exception:
        pass
    deleted = 0
    skipped = 0
    try:
        for name in os.listdir(MP4_TMP_DIR):
            path = os.path.normpath(os.path.join(MP4_TMP_DIR, name))
            if not os.path.isfile(path):
                continue
            if path in active:
                skipped += 1
                continue
            try:
                os.unlink(path)
                deleted += 1
            except OSError:
                skipped += 1
    except OSError:
        pass
    return jsonify({"ok": True, "deleted": deleted, "skipped": skipped})
