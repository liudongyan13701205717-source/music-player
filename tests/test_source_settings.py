"""
音源设置端点（不依赖网络）
GET  /api/sources                 → 音源列表及启用状态
POST /api/sources/<name>/toggle   → 翻转启用状态并持久化；至少保留一个启用的源
运行：pytest tests/test_source_settings.py -v
"""
import os
import tempfile

_test_dir = tempfile.mkdtemp(prefix="music_srcset_test_")
os.environ.setdefault("MUSIC_DB_PATH", os.path.join(_test_dir, "test.db"))
os.environ.setdefault("MUSIC_ADMIN_PASSWORD_HASH", "$2b$04$abcdefghijklmnopqrstuvabcdefghijklmnopqrstuvwxyz012345")

import pytest  # noqa: E402

from app import app  # noqa: E402
import core.database as db  # noqa: E402
from sources import get_provider, get_providers  # noqa: E402


@pytest.fixture()
def client():
    return app.test_client()


@pytest.fixture(autouse=True)
def _restore_flags():
    """每个测试后把所有 provider 恢复为启用，并清掉设置表里的音源开关"""
    yield
    for p in get_providers(enabled_only=False):
        p.enabled = True
    conn = db.get_db()
    try:
        conn.execute("DELETE FROM app_settings WHERE key LIKE 'source.%'")
        conn.commit()
    except Exception:  # noqa: BLE001 — 表在实现之前不存在；实现之后不应走到这里
        pass
    finally:
        conn.close()


class TestListSources:
    def test_lists_every_registered_source(self, client):
        r = client.get("/api/sources")
        assert r.status_code == 200
        d = r.get_json()
        names = [s["name"] for s in d["sources"]]
        assert names == [p.name for p in get_providers(enabled_only=False)]
        assert "bilibili" in names and "netease" in names

    def test_shape(self, client):
        s = client.get("/api/sources").get_json()["sources"][0]
        assert set(s.keys()) == {"name", "display_name", "enabled"}
        assert isinstance(s["enabled"], bool)

    def test_all_enabled_by_default(self, client):
        assert all(s["enabled"] for s in client.get("/api/sources").get_json()["sources"])

    def test_no_login_required(self, client):
        """个人/公开端点永不 401"""
        assert client.get("/api/sources").status_code != 401


class TestToggle:
    def test_toggle_turns_off_then_on(self, client):
        assert client.post("/api/sources/netease/toggle").get_json()["enabled"] is False
        assert get_provider("netease").enabled is False
        assert client.post("/api/sources/netease/toggle").get_json()["enabled"] is True
        assert get_provider("netease").enabled is True

    def test_toggle_persists_across_init_db(self, client):
        """关闭状态写进数据库；重新初始化（模拟重启）后仍然关闭"""
        client.post("/api/sources/netease/toggle")
        db.init_db()
        assert get_provider("netease").enabled is False
        assert [s for s in client.get("/api/sources").get_json()["sources"] if s["name"] == "netease"][0]["enabled"] is False

    def test_last_enabled_source_cannot_be_disabled(self, client):
        """至少保留一个启用的源"""
        client.post("/api/sources/netease/toggle")                 # 关掉网易云，只剩 B 站
        r = client.post("/api/sources/bilibili/toggle")
        assert r.status_code == 400
        assert get_provider("bilibili").enabled is True

    def test_unknown_source_404(self, client):
        assert client.post("/api/sources/kugou/toggle").status_code == 404

    def test_response_shape(self, client):
        d = client.post("/api/sources/bilibili/toggle").get_json()
        assert d == {"name": "bilibili", "enabled": False}

    def test_disabled_source_disappears_from_enabled_list(self, client):
        client.post("/api/sources/netease/toggle")
        assert [p.name for p in get_providers(enabled_only=True)] == ["bilibili"]
        # 完整列表仍然包含它（只是 enabled=False）
        assert "netease" in [p.name for p in get_providers(enabled_only=False)]
