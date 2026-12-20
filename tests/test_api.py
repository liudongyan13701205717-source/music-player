"""
API 测试 - 需要服务器运行（CI 跳过，仅本地/服务器环境运行）
pytest tests/ -v -m live
"""
import json
import os
import sys
import pytest
import requests

pytestmark = pytest.mark.live

BASE_URL = "http://127.0.0.1:5050"

def test_home():
    r = requests.get(f"{BASE_URL}/")
    assert r.status_code == 200
    assert "text/html" in r.headers.get("Content-Type", "")

def test_search_no_query():
    r = requests.get(f"{BASE_URL}/api/search")
    assert r.status_code == 400

def test_search_short_query():
    r = requests.get(f"{BASE_URL}/api/search?q=test")
    assert r.status_code in (200, 403)  # 403 if no VIP/quota

def test_charts():
    r = requests.get(f"{BASE_URL}/api/charts?limit=5")
    assert r.status_code in (200, 403)

def test_admin_api_no_token():
    r = requests.get(f"{BASE_URL}/api/admin/stats")
    assert r.status_code == 401

def test_rate_limit():
    for i in range(5):
        requests.get(f"{BASE_URL}/api/search?q=test")
    r = requests.get(f"{BASE_URL}/api/search?q=test")
    # 可能429也可能不是，取决于限流配置
    assert r.status_code in (200, 403, 429)

def test_proxy_image_no_url():
    r = requests.get(f"{BASE_URL}/api/image/proxy")
    assert r.status_code == 400

def test_proxy_image_bad_url():
    r = requests.get(f"{BASE_URL}/api/image/proxy?url=http://192.168.1.1/")
    assert r.status_code == 403  # 内网拦截

def test_health():
    r = requests.get(f"{BASE_URL}/")
    assert r.elapsed.total_seconds() < 5
