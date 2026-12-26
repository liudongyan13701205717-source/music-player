"""
管理后台已彻底删除（2026-12-26，用户决定）：
- /admin 页面、/api/admin/* 端点、/api/downloads（原 admin.py 内的公开下载列表，前端未使用）
- 管理员认证（MUSIC_ADMIN_PASSWORD_HASH、X-Admin-Token、sessions 表的 admin 用途）
不受影响：/ 首页、/download 软件下载页、/api/my/downloads（下载记录视图）。
运行：pytest tests/test_admin_removed.py -v
"""
import os


import pytest  # noqa: E402

from app import app  # noqa: E402


@pytest.fixture()
def client():
    return app.test_client()


class TestAdminRoutesRemoved:
    def test_admin_page_gone(self, client):
        assert client.get("/admin").status_code == 404

    def test_admin_auth_endpoint_gone(self, client):
        assert client.post("/api/admin/auth", json={"password": "x"}).status_code == 404

    def test_admin_stats_gone(self, client):
        assert client.get("/api/admin/stats").status_code == 404

    def test_admin_search_health_gone(self, client):
        assert client.get("/api/admin/search-health").status_code == 404

    def test_public_downloads_list_gone(self, client):
        """/api/downloads 曾在 admin.py 里（前端未使用），随管理后台一起删除"""
        assert client.get("/api/downloads").status_code == 404


class TestUnaffected:
    def test_home_still_works(self, client):
        r = client.get("/")
        assert r.status_code == 200
        assert "text/html" in r.headers.get("Content-Type", "")

    def test_download_page_kept(self, client):
        """/download 是桌面客户端下载页，与管理后台无关，保留"""
        assert client.get("/download").status_code == 200

    def test_my_downloads_kept(self, client):
        """下载记录视图走 /api/my/downloads（设备ID），不受影响"""
        r = client.get("/api/my/downloads?limit=10", headers={"X-Device-Id": "adminrm-test-device-01"})
        assert r.status_code == 200, r.get_json()
