"""音源设置端点：列出音源、开关某个音源。"""
from flask import Blueprint, jsonify

from routes.common import _check_rate_limit

bp = Blueprint("sources", __name__)

_SETTING_KEY = "source.%s.enabled"


def _persist_enabled(name, enabled):
    from core.database import set_setting
    set_setting(_SETTING_KEY % name, "1" if enabled else "0")


def load_source_settings():
    """启动时从数据库恢复各音源的启用状态。没有记录的保持默认（启用）。
    不会把所有源都关掉：若数据库里全部为关闭，保留第一个。"""
    from core.database import get_setting
    from sources import get_providers
    providers = get_providers(enabled_only=False)
    for p in providers:
        v = get_setting(_SETTING_KEY % p.name)
        if v is not None:
            p.enabled = (v == "1")
    if providers and not any(p.enabled for p in providers):
        providers[0].enabled = True


@bp.route("/api/sources")
def api_list_sources():
    rate_err = _check_rate_limit()
    if rate_err:
        return rate_err
    from sources import get_providers
    return jsonify({"sources": [{"name": p.name, "display_name": p.display_name, "enabled": bool(p.enabled)}
                                for p in get_providers(enabled_only=False)]})


@bp.route("/api/sources/<name>/toggle", methods=["POST"])
def api_toggle_source(name):
    rate_err = _check_rate_limit()
    if rate_err:
        return rate_err
    from sources import get_provider, get_providers
    p = get_provider(name)
    if p is None:
        return jsonify({"error": "未知的音源"}), 404
    new_enabled = not p.enabled
    if not new_enabled:
        # 至少保留一个启用的音源
        others = [x for x in get_providers(enabled_only=True) if x.name != name]
        if not others:
            return jsonify({"error": "至少需要保留一个启用的音源"}), 400
    p.enabled = new_enabled
    try:
        _persist_enabled(name, new_enabled)
    except Exception:  # noqa: BLE001 — 持久化失败不应阻止本次切换（重启后恢复默认）
        pass
    return jsonify({"name": name, "enabled": new_enabled})
