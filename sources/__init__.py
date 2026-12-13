"""
音源注册中心：管理所有音乐平台源
"""
from typing import List, Dict, Callable

_sources = {}

def register_source(name: str, display_name: str, search_fn: Callable, enabled: bool = True):
    """注册一个音乐源"""
    _sources[name] = {
        "name": name,
        "display_name": display_name,
        "search_fn": search_fn,
        "enabled": enabled
    }

def get_all_sources() -> List[str]:
    """获取所有启用的音源名称"""
    return [s for s, cfg in _sources.items() if cfg["enabled"]]

def search_source(source_name: str, query: str, limit: int = 10) -> List[Dict]:
    """在指定音源搜索"""
    if source_name not in _sources:
        return []
    cfg = _sources[source_name]
    if not cfg["enabled"]:
        return []
    try:
        return cfg["search_fn"](query, limit)
    except Exception as e:
        print(f"[Source:{source_name}] Error: {e}")
        return []

# 延迟导入各音源模块以触发注册
# 注：QQ音乐和酷狗已停用（需要登录，不符合免登录要求）
def _load_sources():
    try:
        from sources import bilibili
    except Exception as e:
        print(f"[Sources] Failed to load bilibili: {e}")
    # 其他音源已禁用——需要登录或无法免登播放完整歌曲
    # netease: 待本地匿名登录API修复后启用
    # spotify: 仅30秒试听
    # migu: 播放端点全封
    # QQ音乐/酷狗: 强制扫码登录
    # 泡椒音乐: Cloudflare全网阻断不可达


_load_sources()
