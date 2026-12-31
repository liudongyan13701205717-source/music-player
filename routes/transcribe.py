# -*- coding: utf-8 -*-
"""可选本地歌词转写（用户选择"做可选开关"）。

设计原则：
- 完全可选：只有安装了 faster-whisper（pip install faster-whisper）才可用；
  没装时 /api/transcribe/status 报 available:false，前端开关禁用并提示。
- 用户设备承担计算：默认关闭，模型按需下载（tiny/base/small），首次用会下载几十到几百 MB。
- 中文歌准确率有限（人声叠伴奏），只作为"所有歌词库都没有"时的兜底，
  结果标注 source:"local-asr"，与歌词库来源区分。
"""
import os
import threading

from flask import Blueprint, jsonify, request

from routes.common import _check_rate_limit

bp = Blueprint("transcribe", __name__)

_STATE = {"busy": False, "last": None}
_LOCK = threading.Lock()
_MODEL = {"name": None, "obj": None}
_MODEL_DIR = os.path.join(os.path.expanduser("~"), ".cache", "music-aggregator", "whisper")


def _available():
    try:
        import faster_whisper  # noqa: F401
        return True
    except Exception:
        return False


def _get_model(name):
    """按需加载并缓存模型（线程安全）。name ∈ tiny/base/small"""
    if _MODEL["obj"] is not None and _MODEL["name"] == name:
        return _MODEL["obj"]
    from faster_whisper import WhisperModel
    os.makedirs(_MODEL_DIR, exist_ok=True)
    obj = WhisperModel(name, device="cpu", compute_type="int8", download_root=_MODEL_DIR)
    _MODEL.update({"name": name, "obj": obj})
    return obj


@bp.route("/api/transcribe/status")
def api_transcribe_status():
    err = _check_rate_limit()
    if err:
        return err
    return jsonify({
        "available": _available(),
        "busy": _STATE["busy"],
        "model_loaded": _MODEL["name"],
        "note": "" if _available() else "未安装本地转写组件（pip install faster-whisper）",
    })


@bp.route("/api/transcribe", methods=["POST"])
def api_transcribe():
    """本地转写当前音频 → 伪歌词 [{time,text}]。body: {url, model?}
    url 必须是本站 /api/stream/... 或 /static/...（防 SSRF）。同步执行，可能耗时数十秒。"""
    err = _check_rate_limit()
    if err:
        return err
    if not _available():
        return jsonify({"error": "本地转写组件未安装", "available": False}), 503
    data = request.get_json(silent=True) or {}
    url = str(data.get("url") or "")
    if not (url.startswith("/api/stream/") or url.startswith("/static/")):
        return jsonify({"error": "只支持本站音频流"}), 400
    model_name = data.get("model") if data.get("model") in ("tiny", "base", "small") else "base"
    with _LOCK:
        if _STATE["busy"]:
            return jsonify({"error": "正在转写另一首，请稍候"}), 429
        _STATE["busy"] = True
    try:
        import requests as _rq
        import tempfile, time as _t
        # 1) 把音频拉到临时文件（走本机服务自己）
        port = os.environ.get("PORT", "5050")
        full = f"http://127.0.0.1:{port}{url}"
        with _rq.get(full, stream=True, timeout=(5, 60)) as r:
            r.raise_for_status()
            with tempfile.NamedTemporaryFile(suffix=".audio", delete=False) as f:
                tmp = f.name
                for chunk in r.iter_content(262144):
                    if chunk:
                        f.write(chunk)
        # 2) 转写
        model = _get_model(model_name)
        segments, info = model.transcribe(tmp, language="zh", vad_filter=True, beam_size=1)
        lines = []
        for seg in segments:
            text = (seg.text or "").strip()
            if text:
                lines.append({"time": round(seg.start, 2), "text": text})
        try:
            os.unlink(tmp)
        except Exception:
            pass
        _STATE["last"] = {"model": model_name, "lines": len(lines), "lang": getattr(info, "language", "zh")}
        return jsonify({"success": True, "lyrics": lines, "source": "local-asr", "model": model_name,
                        "note": "本地转写结果，仅供兜底参考（准确率有限）"})
    except Exception as e:  # noqa: BLE001
        return jsonify({"error": "转写失败：%s" % str(e)[:120]}), 500
    finally:
        with _LOCK:
            _STATE["busy"] = False
