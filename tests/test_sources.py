"""
音源接口测试（不依赖网络）
覆盖：SourceProvider 注册表 / B 站 provider 行为不变 / 网易云 provider 归一化与解析
运行：pytest tests/test_sources.py -v
"""
import os
import tempfile

# === 必须在导入 app / sources 之前设置测试环境变量（与 test_core_flow.py 一致）===
_test_dir = tempfile.mkdtemp(prefix="music_sources_test_")
os.environ.setdefault("MUSIC_DB_PATH", os.path.join(_test_dir, "test.db"))
os.environ.setdefault("MUSIC_ADMIN_PASSWORD_HASH", "$2b$04$abcdefghijklmnopqrstuvabcdefghijklmnopqrstuvwxyz012345")

import pytest  # noqa: E402


# ---------------------------------------------------------------------------
# Task 1: SourceProvider 接口 + 注册表 + B 站 provider
# ---------------------------------------------------------------------------
class TestProviderRegistry:
    def test_provider_module_exports_registry(self):
        from sources import get_provider, get_providers, register_provider  # noqa: F401

    def test_bilibili_is_registered_as_provider(self):
        from sources import get_provider
        p = get_provider("bilibili")
        assert p is not None
        assert p.name == "bilibili"
        assert p.display_name == "哔哩哔哩"
        assert p.enabled is True

    def test_unknown_provider_returns_none(self):
        from sources import get_provider
        assert get_provider("no_such_source") is None

    def test_get_providers_lists_bilibili(self):
        from sources import get_providers
        names = [p.name for p in get_providers()]
        assert "bilibili" in names

    def test_legacy_registry_functions_still_work(self):
        """回归：register_source / search_source / get_all_sources 签名与行为不变。
        get_all_sources 必须返回所有已启用源的名字（含 bilibili）——源的数量随接入变化，不写死。"""
        from sources import get_all_sources, get_providers, search_source
        all_names = get_all_sources()
        assert "bilibili" in all_names
        assert all_names == [p.name for p in get_providers(enabled_only=True)]
        assert callable(search_source)


class TestBilibiliProviderBehaviourUnchanged:
    """回归：改写为 provider 后，B 站的搜索结果必须与直接调用 search_bilibili 完全一致"""

    def test_search_delegates_to_search_bilibili(self, monkeypatch):
        import sources.bilibili as blib
        from sources import get_provider
        sentinel = [{"id": "bilibili_BV1sentinel", "title": "哨兵", "artist": "a"}]
        captured = {}

        def fake_search(query, limit=10):
            captured["query"], captured["limit"] = query, limit
            return sentinel

        monkeypatch.setattr(blib, "search_bilibili", fake_search)
        p = get_provider("bilibili")
        assert p.search("夜曲", 5) == sentinel
        assert captured == {"query": "夜曲", "limit": 5}

    def test_stream_url_uses_legacy_path(self):
        from sources import get_provider
        p = get_provider("bilibili")
        assert p.get_stream_url("BV1xx411c7mD") == "/api/stream/bilibili?bvid=BV1xx411c7mD"

    def test_stream_url_strips_provider_prefix(self):
        from sources import get_provider
        p = get_provider("bilibili")
        assert p.get_stream_url("bilibili_BV1xx411c7mD") == "/api/stream/bilibili?bvid=BV1xx411c7mD"

    def test_resolve_audio_delegates_to_get_bilibili_audio(self, monkeypatch):
        import sources.bilibili as blib
        from sources import get_provider
        monkeypatch.setattr(blib, "get_bilibili_audio", lambda bvid: "https://upstream/audio.m4s" if bvid == "BV1ok" else None)
        p = get_provider("bilibili")
        assert p.resolve_audio("BV1ok") == "https://upstream/audio.m4s"
        assert p.resolve_audio("BV1bad") is None

    def test_proxy_headers_include_user_agent(self):
        from sources import get_provider
        h = get_provider("bilibili").proxy_headers()
        assert "User-Agent" in h and h["User-Agent"]

    def test_provider_search_swallows_exceptions(self):
        """约定：provider 的网络异常不得向上抛"""
        import sources.bilibili as blib
        from sources import get_provider

        real = blib.search_bilibili
        try:
            blib.search_bilibili = lambda q, limit=10: (_ for _ in ()).throw(RuntimeError("boom"))
            assert get_provider("bilibili").search("x", 3) == []
        finally:
            blib.search_bilibili = real
