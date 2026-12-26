"""
音源注册表：管理所有音乐平台源。

新音源接入方式：在 ``sources/`` 下新建模块，提供模块级 ``PROVIDER``（SourceProvider 实例），
启动时会被自动发现并注册——不需要改这里的代码，也不需要改路由。

兼容层：``register_source`` / ``search_source`` / ``get_all_sources`` 是早期只支持"搜索"的接口，
保留为薄封装，内部转调 provider，签名与行为不变。
"""
from typing import Callable, Dict, List, Optional

from sources.base import SourceProvider

_providers: Dict[str, SourceProvider] = {}
_order: List[str] = []


def register_provider(provider: SourceProvider) -> SourceProvider:
    """注册一个音源。同名则覆盖（保持原有位置）。"""
    if not provider.name:
        raise ValueError("provider.name 不能为空")
    if provider.name not in _providers:
        _order.append(provider.name)
    _providers[provider.name] = provider
    return provider


def get_provider(name: str) -> Optional[SourceProvider]:
    """按名字取音源；不存在返回 None。"""
    return _providers.get(name)


def get_providers(enabled_only: bool = True) -> List[SourceProvider]:
    """全部音源，按注册顺序。enabled_only=True 时只返回启用的。"""
    ps = [_providers[n] for n in _order if n in _providers]
    if enabled_only:
        ps = [p for p in ps if p.enabled]
    return ps


def provider_names() -> List[str]:
    return [p.name for p in get_providers(enabled_only=False)]


# ---------------------------------------------------------------------------
# 兼容层（早期接口，勿改签名）
# ---------------------------------------------------------------------------
def register_source(name: str, display_name: str, search_fn: Callable, enabled: bool = True):
    """兼容：把一个搜索函数注册为简单音源。内部转成 provider。"""
    class _FnProvider(SourceProvider):
        def search(self, query, limit=10):
            try:
                return search_fn(query, limit) or []
            except Exception as e:  # noqa: BLE001
                print(f"[Source:{name}] Error: {e}")
                return []

        def resolve_audio(self, song_id):
            return None

        def get_stream_url(self, song_id):
            return None

    p = _FnProvider()
    p.name, p.display_name, p.enabled = name, display_name, enabled
    return register_provider(p)


def get_all_sources() -> List[str]:
    """兼容：所有启用的音源名。"""
    return [p.name for p in get_providers(enabled_only=True)]


def search_source(source_name: str, query: str, limit: int = 10) -> List[dict]:
    """兼容：在指定音源搜索。出错返回 []。"""
    p = _providers.get(source_name)
    if p is None or not p.enabled:
        return []
    try:
        return p.search(query, limit) or []
    except Exception as e:  # noqa: BLE001
        print(f"[Source:{source_name}] Error: {e}")
        return []


# ---------------------------------------------------------------------------
# 自动发现：导入 sources 下的音源模块，收集模块级 PROVIDER
# ---------------------------------------------------------------------------
def _load_sources():
    import importlib
    import pkgutil
    import sources as pkg

    for m in pkgutil.iter_modules(pkg.__path__):
        if m.name in ("base", "__init__"):
            continue
        try:
            mod = importlib.import_module("sources." + m.name)
        except Exception as e:  # noqa: BLE001
            print(f"[Sources] Failed to load {m.name}: {e}")
            continue
        prov = getattr(mod, "PROVIDER", None)
        if isinstance(prov, SourceProvider):
            register_provider(prov)


_load_sources()
