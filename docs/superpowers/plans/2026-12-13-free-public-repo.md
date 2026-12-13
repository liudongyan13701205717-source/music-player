# 免费化改造 + 仓库公开 实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 删除全部 VIP/支付/额度机制，匿名可搜可播，仓库安全转公开并部署。

**Architecture:** Flask 工厂 + 蓝图（app.py + routes/）。删除 routes/vip_pay.py 与 core/wechat_pay.py，清空 common.py 的额度/VIP闸，前端删 VIP UI。管理密码改为仅环境变量。

**Tech Stack:** Python 3.15 / Flask 3.1 / pytest / vanilla JS 前端 / sqlite

**Spec:** docs/superpowers/specs/2026-12-13-free-public-repo-design.md

## Global Constraints
- 服务器上已有数据表（vip/orders/payment_notifications）保留，不写 DROP
- gunicorn 入口保持 `app:app`（app.py 工厂）
- 全局限流、安全响应头、敏感路径拦截逻辑不动
- 收藏/M3U/下载保留 401 登录墙；搜索/播放/排行榜匿名放行
- 新管理员密码只存服务器 systemd env 与本地 deploy_config 旁（均不入库）
- 测试不打真实网络：mock `routes.search.search_all`、`routes.search._filter_playable_songs`、`routes.search.enrich_covers`

## Review Focus
- 匿名用户点收藏 → 前端应弹登录提示而非报错（test: test_favorites_requires_login 保留 401 断言）
- 匿名搜索结果 favorited 全为 false（test: 新增 test_anonymous_search，断言 results 内 favorited==False）
- 新库（无 vip 表）上 /api/admin/users 不得 500（test: test_admin_users_no_vip_table）
- 未配置 MUSIC_ADMIN_PASSWORD_HASH 时服务仍能启动、管理员登录不可用但不崩（本地 pytest 即验证此路径）
- VIP 端点删除后前端不得残留对 /api/vip/* 的调用（grep 检查步骤固定在 Task 3/4）

---

### Task 1: 后端去VIP闸 + 删支付模块

**Files:**
- Modify: `routes/common.py`、`routes/__init__.py`、`routes/search.py`、`routes/player.py`、`routes/favorites.py`、`routes/downloads.py`、`routes/admin.py`
- Delete: `routes/vip_pay.py`
- Test: `tests/test_core_flow.py`

**Interfaces:**
- Produces: 匿名可用 `GET /api/search?q=`、`GET /api/top-charts`、`GET /api/daily-recommend`、`POST /api/player/url`、`GET /api/stream/bilibili?bvid=`；收藏/下载仍 401；`_check_vip_or_block` 等符号不复存在

- [ ] **Step 1: 在 tests/test_core_flow.py 增加匿名行为测试（先失败）**

```python
def test_anonymous_search_allowed(client, monkeypatch):
    import routes.search as rs
    fake = [{"id": "bilibili_BV1anon", "title": "t", "artist": "a",
             "cover_url": "http://x/c.jpg", "platform": "bilibili"}]
    monkeypatch.setattr(rs, "search_all", lambda q, n: {"results": list(fake)})
    monkeypatch.setattr(rs, "_filter_playable_songs", lambda songs, target_limit=20, max_workers=6: list(songs)[:target_limit])
    monkeypatch.setattr(rs, "enrich_covers", lambda songs, max_workers=8: None)
    r = client.get("/api/search?q=hello")
    assert r.status_code == 200
    body = r.get_json()
    assert body["results"] and all(s["favorited"] is False for s in body["results"])

def test_anonymous_play_url_allowed(client):
    song = {"id": "bilibili_BV1anon", "title": "t", "artist": "a",
            "platform": "bilibili", "play_url": "https://www.bilibili.com/video/BV1anon"}
    r = client.post("/api/player/url", json={"song": song})
    assert r.status_code == 200
    assert r.get_json()["url"] == song["play_url"]
```

并在文件头删除对 VIP 用例的依赖说明；删除用例：`test_admin_grant_vip_flow`、`test_payment_notify_approve_flow`、`test_payment_notify_rate_limit`、`test_vip_status_requires_login` 中的 VIP 语义（改为断言 `/api/vip/status` 返回 404）。

- [ ] **Step 2: 运行确认失败**

Run: `python -m pytest tests/test_core_flow.py -m "not live" -v`
Expected: 新增两用例 FAIL（401），VIP 用例中 grant-vip 仍存在故 PASS

- [ ] **Step 3: 改 routes/common.py**

删除：`_FREE_DAILY_LIMITS`、`_daily_usage`、`_daily_usage_lock`、`_get_usage_key`、`_check_daily_quota`、`get_remaining_quota`、`_check_vip_or_block` 整段。
`ADMIN_PASSWORD_HASH` 改为：

```python
ADMIN_PASSWORD_HASH = os.environ.get("MUSIC_ADMIN_PASSWORD_HASH", "")
if not ADMIN_PASSWORD_HASH:
    ADMIN_PASSWORD_HASH = bcrypt.hashpw(secrets.token_urlsafe(32).encode(), bcrypt.gensalt()).decode()
    log.warning("MUSIC_ADMIN_PASSWORD_HASH 未配置，管理员登录已禁用")
```

（common.py 顶部补 `import bcrypt`；`secrets` 已可用则复用）

- [ ] **Step 4: 放开各路由的闸**

- `routes/search.py`：三处路由删除 `vip_err = _check_vip_or_block(...)` 及其 return；import 里去掉 `_check_vip_or_block`
- `routes/player.py`：`api_get_play_url` 删除"请先登录"401 与 `_check_vip_or_block` 块；`record_play(..., user_id=user_id)` 保留（user_id 可为 None）；import 清理
- `routes/favorites.py`：三处 `vip_err = _check_vip_or_block(user_id, action=...)` 改为 `if not user_id: return jsonify({"error": "请先登录", "require_login": True}), 401`；import 清理
- `routes/downloads.py`：`api_download`/`api_download_prepare`/`api_batch_download` 删除 `block = _check_vip_or_block(user_id)` 块（保留登录 401）；import 清理
- `routes/admin.py`：删除 `api_admin_grant_vip`、`api_admin_grant_vip_by_email` 两个函数；`from core.database import ... grant_vip ...` 去掉 grant_vip
- `routes/__init__.py`：删 `from routes.vip_pay import bp as bp_vip_pay` 及注册元组中的 `bp_vip_pay`
- 删除文件 `routes/vip_pay.py`

- [ ] **Step 5: 全部测试通过**

Run: `python -m pytest tests/test_core_flow.py -m "not live" -v`
Expected: 全 PASS（含新增匿名用例、/api/vip/status==404）

- [ ] **Step 6: Commit**

```bash
git add -A routes/ tests/
git commit -m "后端去VIP：删除支付模块与额度闸，匿名可搜索播放"
```

---

### Task 2: core/database.py 去 VIP/订单/付款通知

**Files:**
- Modify: `core/database.py`
- Delete: `core/wechat_pay.py`
- Test: `tests/test_core_flow.py`

**Interfaces:**
- Consumes: Task 1 后 admin.py 不再 import grant_vip
- Produces: database.py 不再定义/引用 vip、orders、payment_notifications；`get_stats()` 返回不含 pending_payments；`register_user` 不插 vip 行；`delete_user_by_email` 不触碰 vip 表

- [ ] **Step 1: 加失败测试**

```python
def test_admin_users_no_vip_table(client, admin_token):
    r = client.get("/api/admin/users", headers={"X-Admin-Token": admin_token})
    assert r.status_code == 200
    assert isinstance(r.get_json()["users"], list)

def test_register_no_free_vip(client):
    import uuid as _u
    email = f"novip_{_u.uuid4().hex[:8]}@example.com"
    r = client.post("/api/auth/register", json={"email": email, "password": "test123"})
    token = r.get_json()["token"]
    from core.database import get_db
    conn = get_db()
    try:
        uid = conn.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone()[0]
        tables = [row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
    finally:
        conn.close()
    assert "vip" not in tables  # 新库不再建 vip 表
```

- [ ] **Step 2: 运行确认失败**（当前 init_db 建 vip 表 → FAIL）

Run: `python -m pytest tests/test_core_flow.py::test_register_no_free_vip tests/test_core_flow.py::test_admin_users_no_vip_table -m "not live" -v`

- [ ] **Step 3: 清理 core/database.py**

- init_db：删除 vip、orders、payment_notifications 三张表的 CREATE（若存在 orders/payment_notifications 建表语句）
- 删函数：`get_vip_status`、`activate_vip`、`grant_vip`（及 `grant_vip = activate_vip` 别名）、`create_order`、`update_order`、`get_order`、`get_orders_by_user`、`add_payment_notification`、`list_payment_notifications`、`set_payment_notification_status`
- `register_user`：删除"送7天VIP"两行（expires 计算 + INSERT INTO vip）
- `delete_user_by_email`：删除对 vip/orders/payment_notifications/sessions 中 vip 相关 DELETE（sessions 保留）
- `get_stats`：删除 pending_payments 及任何 vip/orders/payment_notifications 查询
- 删除 `core/wechat_pay.py` 文件；`grep -rn "wechat_pay\|grant_vip\|get_vip_status\|activate_vip\|create_order\|payment_notification" core/ routes/ app.py` 必须为空（docs/ 除外）

- [ ] **Step 4: 全部测试通过**

Run: `python -m pytest -m "not live" -v`　Expected: 全 PASS

- [ ] **Step 5: Commit**

```bash
git add -A core/ tests/
git commit -m "数据库层去VIP：删vip/orders/payment_notifications，注册不再送试用"
```

---

### Task 3: 前端去VIP（用户页）

**Files:**
- Modify: `web/templates/index.html`、`static/js/app_server_latest.js`

**Interfaces:**
- Consumes: 后端已无 /api/vip/*、/api/payment/*
- Produces: 页面无任何 VIP 元素；apiFetch 遇 401 弹登录（原逻辑保留）

- [ ] **Step 1: index.html 删除**

- 行54-56 附近的 `quick-link vip-btn`（开通VIP入口）
- 行194 的"新用户注册即送7天VIP"横幅
- 行197 起 `#vipOverlay` 整个全屏付费页区块（到其闭合标签）

- [ ] **Step 2: app_server_latest.js 删除**

- `state_vip` 变量及所有引用（checkVipStatus、avatarCrown、vipQuickLink 更新、到期 toast、今日免费额度行）
- `showVipModal/closeVipModal/highlightVipMonth/updateVipUserEmail/updateVipAmount` 及付款二维码加载、"我已付款"提交（notify-paid）逻辑
- `apiFetch` 中 `if (b.require_vip) { showVipModal(); ... }` 分支（require_login 分支保留）
- [ ] **Step 3: 残留检查**

Run: `grep -n -i "vip\|notify-paid\|收款" web/templates/index.html static/js/app_server_latest.js`
Expected: 无输出（qrcode.min.js 不查）

- [ ] **Step 4: Commit**

```bash
git add web/templates/index.html static/js/app_server_latest.js
git commit -m "前端去VIP：删付费页/额度显示/付款弹窗"
```

---

### Task 4: 管理后台去VIP

**Files:**
- Modify: `web/templates/admin.html`

- [ ] **Step 1: 删除三块 UI + 对应 JS**

- "👑 VIP开通处理"（quick-vip-box + grantVip()）
- "付款通知"列表区块及加载/审批/驳回 JS
- "📱 收款码管理"区块及上传 JS
- 用户表格中 VIP 状态列（.vip-active/.vip-expired/.no-vip 相关渲染与样式）
- [ ] **Step 2: 残留检查**

Run: `grep -n -i "vip\|payment\|收款\|grantVip" web/templates/admin.html`　Expected: 无输出

- [ ] **Step 3: Commit**

```bash
git add web/templates/admin.html
git commit -m "管理后台去VIP：删开通处理/付款通知/收款码管理"
```

---

### Task 5: README 重写 + 杂项清理

**Files:**
- Modify: `README.md`、`启动服务.bat`

- [ ] **Step 1: README 重写**

去掉服务器 IP/SSH 端口/root 字样与部署凭据描述；内容改为：项目简介、免费说明、本地运行（pip install -r requirements.txt; python app.py 或 gunicorn app:app）、环境变量表（MUSIC_DB_PATH/MUSIC_ADMIN_PASSWORD_HASH/MUSIC_BCRYPT_ROUNDS/BILI_COOKIE/PORT）、测试（pytest -m "not live"）。

- [ ] **Step 2: 启动服务.bat 修正**

`cd /mnt/f/音乐聚合器/music-player` 改为脚本所在盘符路径的通用写法（wsl 路径按 D:\音乐聚合器 → /mnt/d/音乐聚合器）；去掉远程地址行中的域名（可选保留 localhost）。

- [ ] **Step 3: Commit**

```bash
git add README.md "启动服务.bat"
git commit -m "README重写：免费说明+本地运行指南，去除服务器信息"
```

---

### Task 6: 全量验证

- [ ] **Step 1:** `python -m pytest -m "not live" -v` → 全 PASS
- [ ] **Step 2:** `python -m py_compile app.py routes/*.py core/*.py` → 无输出
- [ ] **Step 3:** 本地起服务冒烟：`MUSIC_DB_PATH=临时路径 python app.py` 后台起，curl 首页200、匿名搜索200（mock不可用时接受真实B站慢响应，跳过）、`/api/vip/status` 404；验证后停掉并删临时库

---

### Task 7: 部署 + 管理密码轮换

**Files:**
- Create: `scripts/deploy_free.py`（仿 deploy_split.py 的 paramiko 模式，凭据从 deploy_config 导入）

- [ ] **Step 1: 本地生成新管理密码**

`python -c "import secrets; print(secrets.token_urlsafe(18))"` → 明文密码保存到 `scripts/deploy_config.py` 同目录旁的 `admin_password.txt`（该目录已 gitignore？——**否**，scripts/ 入库！改为存 `conf/admin_password.txt`，并把 `conf/` 加入 .gitignore）；同时算 bcrypt 哈希备用。

- [ ] **Step 2: deploy_free.py 流程**

1. 上传：app.py、routes/*.py、core/database.py、core/helpers.py、web/templates/index.html、web/templates/admin.html、static/js/app_server_latest.js、README.md
2. 服务器删除：`rm /opt/music-player/routes/vip_pay.py /opt/music-player/core/wechat_pay.py`
3. systemd 写入管理密码 env：用 drop-in `systemctl edit gunicorn-music`（写入 `[Service]\nEnvironment=MUSIC_ADMIN_PASSWORD_HASH=<hash>`），`daemon-reload`
4. 重启 `gunicorn-music`，`is-active` 确认
5. 冒烟：首页200；匿名 `GET /api/search?q=test` 200（真实B站）；`GET /api/vip/status` 404；收藏匿名 401；`POST /api/admin/auth` 用**新密码**拿 token → `GET /api/admin/search-health` 200；`GET /api/admin/users` 200
6. 旧密码登录必须 401

- [ ] **Step 3: Commit**

```bash
git add scripts/deploy_free.py .gitignore
git commit -m "部署脚本：免费版发布+管理密码轮换到systemd环境变量"
```

---

### Task 8: 历史压缩 + 强推 + 转公开

- [ ] **Step 1: 孤儿提交压缩历史**

```bash
git checkout --orphan fresh-main
git add -A
git commit -m "音乐聚合播放器（免费公开版）：Flask聚合播放器，匿名可搜可播，收藏需登录"
git branch -D main
git branch -m main
```

- [ ] **Step 2: 确认新历史无泄漏**

`git grep -n -E "36\.138\.|2b\\\$12" $(git rev-parse HEAD)` → 无输出；`git log --oneline` 仅1条

- [ ] **Step 3: 强推**

`git push -f origin main`（失败重试，网络问题如实报告）

- [ ] **Step 4: 转公开**

优先：`git credential fill` 取凭据调 `PATCH /repos/liudongyan13701205717-source/music-player {"private": false}`；凭据无权限或失败 → 停下请用户在 GitHub 网页 Settings → General → Danger Zone → Change visibility 操作。

- [ ] **Step 5: 最终验证**

匿名访问 `https://github.com/.../music-player` 可达（webfetch 验证）；确认 CI 已在新提交上触发。
