# 删登录 + 设备ID + 14 功能域 + 桌面打包升级 实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 完全删除用户登录（保留管理员认证），个人数据改设备ID分桶（含认领 default 桶），实现 14 个功能域增强，桌面三平台打包 yt_dlp+ffmpeg 启用 MP3/MP4 下载。

**Architecture:** 后端 Flask 蓝图（routes/）+ SQLite（core/database.py）；身份从 session token 改为 `X-Device-Id` 请求头（`_get_user_id_from_request()` 恒返回字符串，缺省 `"default"` 桶）。前端单页 `web/templates/index.html` + `static/js/app.v8.js`。打包用 PyInstaller（desktop），CI 在 release.yml 里下载各平台 ffmpeg 静态包。

**Tech Stack:** Flask / SQLite / yt-dlp / ffmpeg（静态二进制）/ PyInstaller / Chaquopy(Android，不引入 ffmpeg) / 原生 JS

**Spec:** `docs/superpowers/specs/2026-12-20-remove-login-and-feature-enhancements-design.md`（已含用户全部决策：一次全做完、认领 default 桶、纯前端分享、打包 yt_dlp+ffmpeg）

## Global Constraints
- 管理员认证不动：`_check_admin()`（routes/common.py:113）、`/api/admin/auth`、`X-Admin-Token`、`sessions` 表 `user_id=-1` 全保留。
- 所有个人端点**永不 401**：缺设备ID回落 `"default"` 桶。
- `sessions` 表去掉对 `users` 的外键；`users`/`login_attempts`/`verification_codes` 建表删除（旧库不 DROP，只是不再创建）。
- `启动服务.bat` 保持 GBK/CP936 + CRLF + `chcp 936`。
- 安卓端维持 `MUSIC_CLIENT_MODE=1`、无 ffmpeg/yt_dlp、无下载入口。
- 桌面端 ffmpeg 定位顺序：环境变量 `MUSIC_FFMPEG` → 打包目录（`sys._MEIPASS`/exe 同目录 `_internal/ffmpeg/`）→ 系统 PATH。
- 无付费/额度逻辑；不新增重依赖（后端新增依赖仅 `yt-dlp`）。
- 每个后端任务完成后跑 `python -m pytest tests/test_core_flow.py -q`（Windows Git Bash 下运行），保持全绿再提交。

## Review Focus
- **无 `X-Device-Id` 头的请求**：个人端点必须 200 且落 `default` 桶，绝不 401/500（Task 1 测试钉住）。
- **非法设备ID**（超长/特殊字符/空串）：`_get_device_id()` 返回 None → 落 default 桶，不抛异常（Task 1）。
- **旧库升级**：已有 `users`/`login_attempts` 表的旧 data/*.db 打开时不报错、服务正常启动（Task 2 用旧结构库文件测试 init_db）。
- **frozen 环境找不到 ffmpeg**：`resolve_ffmpeg()` 返回 None 时 `/api/capabilities` 报 `downloads:false`、下载端点返回明确错误而非裸 500（Task 18）。
- **认领竞态**：default 桶被另一设备认领后再认领 → 200 且 transferred=0，不重复、不报错（Task 6）。

---

# Part A：删登录 + 设备ID 地基

### Task 1: 设备ID身份（routes/common.py）

**Files:**
- Modify: `routes/common.py`
- Test: `tests/test_core_flow.py`（新增用例）

**Interfaces:**
- Produces: `_get_device_id() -> str | None`（读 `X-Device-Id` 头，`strip()` 后正则 `^[A-Za-z0-9_-]{8,64}$` 校验，合法返回原串否则 None）；`_get_user_id_from_request() -> str`（`return _get_device_id() or "default"`）。删除原 Bearer/cookie 解析逻辑与 `from core.database import validate_session` 中对该函数的依赖（`validate_session` 仍被 `_check_admin` 用，import 保留）。
- Consumes: 无。

- [ ] **Step 1: 写失败测试**（tests/test_core_flow.py 追加）：

```python
def test_device_id_fallback_to_default(client):
    r = client.get("/api/favorites")  # 无任何头
    assert r.status_code == 200
def test_device_id_invalid_falls_back(client):
    r = client.get("/api/favorites", headers={"X-Device-Id": "bad id!!<script>"})
    assert r.status_code == 200
def test_device_id_two_buckets_isolated(client):
    h1 = {"X-Device-Id": "dev1111111111"}; h2 = {"X-Device-Id": "dev2222222222"}
    song = {"song_id": "s1", "title": "t", "artist": "a"}
    client.post("/api/favorites", json={"song": song}, headers=h1)  # 以现有收藏接口实际形状为准
    assert len(client.get("/api/favorites", headers=h2).get_json()) == 0
    assert len(client.get("/api/favorites", headers=h1).get_json()) == 1
```

- [ ] **Step 2: 跑测试确认失败**：`python -m pytest tests/test_core_flow.py -k device_id -q`（现行为：无头 401）。
- [ ] **Step 3: 实现**：改 `routes/common.py`——新增 `_DEVICE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")` 与 `_get_device_id()`；`_get_user_id_from_request()` 重写为一行回落。文件头注释同步改。
- [ ] **Step 4: 跑测试通过** + `python -m pytest tests/test_core_flow.py -q`（此时旧 auth 用例会红——属预期，Task 9 统一改写；本任务只需新用例绿）。
- [ ] **Step 5: Commit** `git commit -m "feat(identity): device-id based user identity, no-login fallback to default bucket"`

### Task 2: 数据库清理（core/database.py）

**Files:**
- Modify: `core/database.py`
- Test: `tests/test_core_flow.py`

**Interfaces:**
- 删除函数：`register_user` `login_user` `delete_user_by_email` `reset_user_password` `_migrate_passwords_to_bcrypt` `_hash_password` `_verify_password` `check_login_rate` `record_login_attempt`。
- 保留：`create_session` `validate_session` `destroy_session` `destroy_all_sessions`（管理员用）。
- init_db()：删 `users`/`login_attempts`/`verification_codes` 三段 CREATE 与相关索引；`sessions` 表去掉 `FOREIGN KEY (user_id) REFERENCES users(id)` 一行；删 `_migrate_passwords_to_bcrypt(c)` 调用。
- `get_stats()`：`total_users` 改为 `SELECT COUNT(DISTINCT user_id) FROM play_stats`（保留字段名，前端 admin.html 由 Task 8 同步）。
- Produces（Task 6 依赖）：`count_default_bucket() -> dict`（键 `favorites/playlists/play_stats`，值为 `user_id='default'` 条数）；`claim_default_bucket(target_user_id: str) -> dict`（键 `favorites/playlists/play_stats` 为各自转移条数；favorites 转移前查 `target` 已有同 `song_id` 集合并跳过）。

- [ ] **Step 1: 写失败测试**：

```python
def test_old_db_with_users_table_opens(tmp_path, monkeypatch):
    # 用 sqlite3 在 tmp_path 造一个含 users/login_attempts/verification_codes 旧结构 + favorites 的库，
    # monkeypatch database 的库路径后调 init_db() 与 get_stats()，断言不抛异常
def test_default_bucket_count_and_claim(client):
    # 直接用 database 模块造 2 条 favorites(user_id='default') + 1 条该设备已有同 song_id
    counts = count_default_bucket(); assert counts["favorites"] >= 1
    moved = claim_default_bucket("devclaim00001")
    assert moved["favorites"] == 1  # 重复的被跳过
    assert all(v == 0 for v in claim_default_bucket("devclaim00002").values())  # 幂等
```

- [ ] **Step 2: 跑确认失败**（ImportError）。
- [ ] **Step 3: 实现删函数 + 新增两个 claim 函数**。
- [ ] **Step 4: 跑通过**；再用本机真实 `data/*.db`（若存在）手工跑一次 `init_db()` 冒烟。
- [ ] **Step 5: Commit** `git commit -m "refactor(db): remove user auth tables/functions, add default-bucket claim"`

### Task 3: 删用户认证端点（routes/auth.py）

**Files:**
- Modify: `routes/auth.py`（删除文件头部用户四端点，行 24-91 区域；保留 admin 三端点）
- Modify: `routes/__init__.py`（确认 `bp_auth` 注册保留，更新蓝图 docstring）
- Test: `tests/test_core_flow.py`

**Interfaces:**
- Produces: `POST /api/auth/register|login|logout`、`GET /api/auth/status` → **404**；`/api/admin/auth|check|logout` 行为不变。

- [ ] **Step 1: 写失败测试**：`test_user_auth_endpoints_removed`：对四端点各发请求断言 `status_code == 404`。
- [ ] **Step 2: 跑确认失败**（现在返回 200/400/401 而非 404）。
- [ ] **Step 3: 实现**：删四端点函数与验证码相关 import；admin 三端点与其引用的 `_check_admin`、`create_session` 等保持原样。
- [ ] **Step 4: 跑通过**。
- [ ] **Step 5: Commit** `git commit -m "feat!: remove user register/login/logout/status endpoints, keep admin auth"`

### Task 4: 删管理端用户管理端点（routes/admin.py）

**Files:**
- Modify: `routes/admin.py`
- Test: `tests/test_core_flow.py`

**Interfaces:**
- 删除：`/api/admin/users`、`/api/admin/delete-user`、`/api/admin/batch-delete-users`、`/api/admin/reset-password`。
- 保留：admin 页、`/api/admin/stats`、search-health、downloads CRUD、upload-icon、upload-file、download-files、delete-file、公开 `/api/downloads`。

- [ ] **Step 1: 写失败测试**：`test_admin_users_endpoint_removed`（GET `/api/admin/users` 带有效 admin token → 404；`/api/admin/stats` 仍 200）。admin token 获取方式沿用测试文件现有的 admin 认证 helper（若无则按 `MUSIC_ADMIN_PASSWORD_HASH` 测试配置的既有做法）。
- [ ] **Step 2-5: 失败→删四个端点→通过→Commit** `git commit -m "feat!: remove admin user-management endpoints"`

### Task 5: 去掉收藏/下载的登录墙（routes/favorites.py、routes/downloads.py）

**Files:**
- Modify: `routes/favorites.py`（删 5 处 `if not user_id: return 401`）
- Modify: `routes/downloads.py`（删 5 处登录墙，行号见 recon：24-26/175-177/350-352/369/410-412）
- Test: `tests/test_core_flow.py`

**Interfaces:**
- Produces: 所有 `/api/favorites*`、`/api/download*` 端点无头也可访问（落 default 桶）。

- [ ] **Step 1: 写失败测试**：`test_favorites_no_login_needed`（无头 GET/POST/DELETE 全 200/非401）；`test_download_prepare_no_login`（无头请求 `/api/download/prepare?...` 断言 `!= 401`，无 yt_dlp 环境可能 5xx，允许）。
- [ ] **Step 2-5: 失败→删登录墙分支→通过→Commit** `git commit -m "feat!: drop login walls on favorites/downloads (device-id buckets)"`

### Task 6: 认领 default 桶端点

**Files:**
- Modify: `routes/favorites.py`（或新建 `routes/my.py` 若 favorites.py 过大——实现者按现有蓝图结构选择，端点路径固定）
- Test: `tests/test_core_flow.py`

**Interfaces:**
- Produces: `GET /api/my/claim-default/check` → `{"favorites": n, "playlists": n, "play_stats": n, "total": n}`；`POST /api/my/claim-default` → `{"success": true, "transferred": {...}, "skipped": n}`。两端点都走 `_get_user_id_from_request()`。

- [ ] **Step 1: 写失败测试**（用 Task 2 的 `claim_default_bucket` + Flask test client 造 default 数据 → check 返回条数 → POST 后 `user_id` 变设备ID → 再 POST transferred 全 0）。
- [ ] **Step 2-5: 失败→实现两端点→通过→Commit** `git commit -m "feat(my): claim-default-bucket endpoints"`

### Task 7: 前端删登录 + 设备ID注入 + 认领提示

**Files:**
- Modify: `web/templates/index.html`（删 `#authModal` 整块（行 162-192）与侧栏 `#userInfo`/`#btnLogin`/`#quotaDisplay`/`#btnLogout`（行 30-39）；原位置放"本机数据"标识，无账号信息）
- Modify: `static/js/app.v8.js`

**Interfaces:**
- app.v8.js 改动点：
  - 新增 `getDeviceId()`（localStorage `music_device_id`，缺失用 `crypto.randomUUID()` 兜底 `Math.random`+`Date.now` 拼 32 位串）；`apiFetch` 统一注入 `X-Device-Id` 头，删除 `Authorization: Bearer` 与 401→showAuthModal 分支。
  - 删除：`state.user`、`showAuthModal`、注册/登录/登出事件绑定、验证码 canvas 逻辑、`music_user`/`session_token` localStorage 读写、所有 `if (!state.user)` 拦截。
  - 新增：首次加载时 `localStorage.claim_prompted` 未设置 → `GET /api/my/claim-default/check`，`total>0` 时 `confirm("发现本机未登录时期的数据 N 条，是否导入到本设备？")` → 确认则 POST claim 并刷新当前视图；无论结果写 `claim_prompted`。

- [ ] **Step 1: 按 Interfaces 清单逐项修改**。
- [ ] **Step 2: 手动冒烟**：起服务（`python app.py` 或现有启动方式），浏览器无痕窗口：①无登录框出现；②收藏/歌单可用；③localStorage 有 `music_device_id`；④F12 看请求带 `X-Device-Id`。
- [ ] **Step 3: 跑全量回归** `python -m pytest tests/test_core_flow.py -q`。
- [ ] **Step 4: Commit** `git commit -m "feat(web): remove auth UI, inject X-Device-Id, one-time default-bucket claim prompt"`

### Task 8: admin.html 删用户管理面板

**Files:**
- Modify: `web/templates/admin.html`

**Interfaces:**
- 删除：行 66-73 用户管理面板 HTML、行 192/210-214/228/249-351 对应 JS（用户列表渲染、deleteUser、resetPassword、批量删除、事件委托）、统计卡"总用户"卡片（`total_users` 卡；其余统计卡保留——后端 `get_stats()` 仍返回该字段但语义已变，删除卡片避免误导）。

- [ ] **Step 1: 按行号区域删除对应 HTML/JS**。
- [ ] **Step 2: 手动冒烟**：配置 `MUSIC_ADMIN_PASSWORD_HASH` 起 admin 页，登录后确认：统计/下载管理/上传/搜索健康正常，无用户管理入口、无 JS 报错。
- [ ] **Step 3: Commit** `git commit -m "feat(admin): remove user-management panel"**

### Task 9: 测试套件对齐（test_core_flow.py + test_api.py）

**Files:**
- Modify: `tests/test_core_flow.py`、`tests/test_api.py`

**Interfaces:**
- test_core_flow.py：删 `_new_user`/`_auth`/`_my_uid`；按设计 A5 清单逐条改写（`test_user_auth_endpoints_removed`、`test_favorites_no_login_needed`、`test_download_no_login_needed`、`test_my_music_top_and_recent` 用固定设备ID串、删 `test_register_no_free_vip`/`test_verify_password_legacy_sha256`、`test_admin_users_endpoint_removed`）；保留 admin/search-health/capabilities/路径冻结/镜像同步/安全头/敏感路径/image proxy/`/api/top-charts` 404/下载页直链用例。
- test_api.py（live）：删 `test_auth_status_no_session`/`test_register`/`test_register_dup`/`test_login_bad_password`/`test_vip_status_no_login`。
- 新增 A4 用例已在 Task 2/6 完成，此处只做去重与命名核对。

- [ ] **Step 1: 按 Interfaces 清单改写**。
- [ ] **Step 2: `python -m pytest tests/test_core_flow.py -q` 全绿（预期 29+ 新增数）**。
- [ ] **Step 3: Commit** `git commit -m "test: align suite with no-login device-id flow"`

---

# Part B：功能增强（14 个功能域）

### Task 10: B-1 个人歌单（后端）

**Files:**
- Create: `routes/playlists.py`（新蓝图）
- Modify: `routes/__init__.py`（注册 bp_playlists）、`core/database.py`（新增查询函数）
- Test: `tests/test_core_flow.py`

**Interfaces:**
- Produces（DB 函数，core/database.py）：`get_playlists(user_id) -> list[dict]`（含 song_count）、`create_playlist(user_id, name) -> int`、`rename_playlist(pid, user_id, name) -> bool`、`delete_playlist(pid, user_id) -> bool`、`get_playlist_songs(pid, user_id) -> list[dict]`、`add_playlist_song(pid, user_id, song: dict) -> bool`（song 含 song_id/title/artist/cover_url/duration）、`remove_playlist_song(pid, user_id, song_id) -> bool`、`reorder_playlist(pid, user_id, positions: list[str]) -> bool`。
- Produces（端点，全部无登录墙）：`GET /api/playlists`、`POST /api/playlists {name}`、`POST /api/playlists/rename {id,name}`、`POST /api/playlists/delete {id}`、`GET /api/playlists/<int:id>`、`POST /api/playlists/add {id, song}`、`POST /api/playlists/remove {id, song_id}`、`POST /api/playlists/reorder {id, positions}`。越权（歌单不属于该 user_id）一律 404。

- [ ] **Step 1: 写失败测试**：设备A建歌单→加歌→改名→列表见 song_count=1→设备B看不到该歌单→越权 add 404。
- [ ] **Step 2: 跑确认失败** → **Step 3: 实现** → **Step 4: 通过** → **Step 5: Commit** `git commit -m "feat(playlists): playlist CRUD API"`

### Task 11: B-1 歌单前端

**Files:**
- Modify: `web/templates/index.html`、`static/js/app.v8.js`

**Interfaces:**
- 侧栏"我的收藏"下新增"我的歌单"视图（`switchView` 机制）：歌单卡片列表（名称+歌数+删除/重命名按钮）、新建歌单按钮、点入歌单详情（歌曲行 + 移除按钮 + 上移/下移）。歌曲行加"添加到歌单"下拉（复用多选态数据）。

- [ ] **Step 1: 实现 UI + 接线**。
- [ ] **Step 2: 手动冒烟**：建歌单→加歌→排序→刷新后状态保持→删除。
- [ ] **Step 3: 回归 + Commit** `git commit -m "feat(web): playlists UI"`

### Task 12: B-2 歌词（后端）

**Files:**
- Create: `routes/lyrics.py`（新蓝图）
- Modify: `routes/__init__.py`
- Test: `tests/test_core_flow.py`

**Interfaces:**
- Produces: `GET /api/lyrics?song_id=&artist=&title=` → `{"success": true, "lyrics": [{"time": 秒(float), "text": str}], "source": "cache|netease|qq|bilibili", "msg": ""}`；未找到时 `{"success": false, "msg": "暂无歌词"}` 且 HTTP 200。优先 `get_cached_lyrics(bvid)`（song_id 即 bvid），未命中调 `sources.bilibili.get_lyrics_multi(artist, title)`，成功则 `save_cached_lyrics` 回写。测试用 monkeypatch 替换 `get_lyrics_multi` 返回固定对齐歌词。

- [ ] **Step 1-5: TDD（monkeypatch 源）→ Commit** `git commit -m "feat(lyrics): /api/lyrics endpoint with cache fallback"`

### Task 13: B-2 歌词前端

**Files:**
- Modify: `web/templates/index.html`、`static/js/app.v8.js`

**Interfaces:**
- 播放器区加"歌词"切换按钮；歌词面板显示当前对齐行，`timeupdate` 里按 `audio.currentTime` 高亮并滚动；纯文本（无 time）整段显示；"暂无歌词"提示。

- [ ] **Step 1: 实现** → **Step 2: 冒烟**（播放一首已知有歌词的歌，看滚动）→ **Step 3: 回归 + Commit** `git commit -m "feat(web): lyrics panel with synced highlight"`

### Task 14: B-3 播放统计扩展

**Files:**
- Modify: `routes/my.py`（Task 6 所在文件；若 Task 6 放在 favorites.py 则同处）、`core/database.py`、`tests/test_core_flow.py`

**Interfaces:**
- Produces: `GET /api/my/stats/summary` → `{"total_plays": n, "total_duration_sec": n, "top_artists": [{"artist": str, "plays": n}](≤5), "trends": {"d7": n, "d30": n}}`；`/api/my/music` 现有响应**追加**字段 `total_plays`/`total_duration_sec`/`top_artists`（向后兼容，不改已有键）。

- [ ] **Step 1: 写失败测试**（record_play 多条 → summary 数字正确、趋势窗口正确）→ **Step 2-4: 实现→通过** → **Step 5: Commit** `git commit -m "feat(stats): my stats summary + top artists"`

### Task 15: B-3 统计前端 + B-4 搜索增强前端

**Files:**
- Modify: `web/templates/index.html`、`static/js/app.v8.js`

**Interfaces:**
- "我的音乐"页加统计卡片行（总播放/总时长/最爱歌手）+ 歌手榜 + 近7天/30天趋势条。
- 搜索历史：localStorage `search_history`（最近 20，去重），搜索框 focus 下拉展示，单条删/清空。
- 联想/热搜：`GET /api/search/suggest?q=` 与 `GET /api/search/hot`（后端放 `routes/search.py`，轻量实现：hot 基于 play_stats 全站 COUNT 聚合 top10；suggest 先查历史词+hot 词前缀匹配，空则回退 `[]`）。测试：mock record_play 后 hot 返回该歌手。

- [ ] **Step 1: 写 suggest/hot 失败测试** → **Step 2: 实现后端** → **Step 3: 前端三块（统计卡/搜索历史/联想）** → **Step 4: 冒烟+回归** → **Step 5: Commit** `git commit -m "feat(web): stats cards, search history and suggest"`

### Task 16: B-5 主题与皮肤（纯前端）

**Files:**
- Modify: `static/js/app.v8.js`、`web/templates/index.html`（或现有 CSS 变量所在文件——实现者定位 `--accent` 类变量定义处）

**Interfaces:**
- 主题枚举 `dark/light/system`（system 用 `matchMedia('(prefers-color-scheme: dark)')` + change 监听）；accent 色板 5 色（樱粉/青柠/天蓝/琥珀/默认紫）经 CSS 变量 `--accent` 切换；两者都存 localStorage（`music_theme`、`music_accent`）；侧栏加主题选择器。

- [ ] **Step 1: 实现** → **Step 2: 冒烟**（切 system 跟随系统、切 accent 全局变色、刷新保持）→ **Step 3: Commit** `git commit -m "feat(web): theme mode and accent palette"**

### Task 17: B-6 播放进阶（纯前端）

**Files:**
- Modify: `static/js/app.v8.js`

**Interfaces:**
- 淡入淡出：切歌/暂停/恢复时 `audio.volume` 用 rAF 渐变 300ms。
- A-B 循环：进度条加 A/B 设定点按钮，`timeupdate` 里 `currentTime >= B` 回跳 A；清除按钮取消。
- 音量增强：`AudioContext` + `GainNode` 串进 audio 元素流（`createMediaElementSource`），增益滑杆 100%~200%，>150% 显示削波警示文案。注意：`createMediaElementSource` 后该元素音频必须经 audio graph 输出，一次性初始化。
- 媒体键：`navigator.mediaSession.setActionHandler` 补 play/pause/previoustrack/nexttrack/seekbackward/seekforward（现状只设 metadata）。

- [ ] **Step 1: 实现四项** → **Step 2: 冒烟**（每项单独验证）→ **Step 3: Commit** `git commit -m "feat(player): fade, A-B loop, gain boost, media keys"**

### Task 18: B-7 推荐与定时播放

**Files:**
- Modify: `static/js/app.v8.js`（推荐打通可能零后端改动——`/api/daily-recommend` 走 `_get_user_id_from_request()` 后天然有数据，实测确认）

**Interfaces:**
- 定时停止：复用现有睡眠定时器 UI；定时开始：侧栏"定时播放"输入时间 + 选择歌单/推荐 → `setTimeout` 到点 `switchView` + 播放该列表第一首；PWA 后台不可靠处加说明文案。

- [ ] **Step 1: 实测 daily-recommend 匿名可用性**（curl 无头请求确认非空）→ **Step 2: 实现定时开始** → **Step 3: 冒烟+Commit** `git commit -m "feat(web): daily recommendations wired, scheduled start"`

### Task 19: B-8 歌曲信息与相关推荐

**Files:**
- Modify: `routes/search.py`（或 my.py）、`core/database.py`、`static/js/app.v8.js`、`web/templates/index.html`
- Test: `tests/test_core_flow.py`

**Interfaces:**
- Produces: `GET /api/related?song_id=` → `[{"song_id","title","artist","cover_url",...}]`（≤10）：同 artist 的 play_stats 聚合 top + 标题去停用词后关键词匹配（全站 play_stats）。无结果返回 `[]`。
- 前端：点歌名/封面弹信息面板（平台、时长、专辑、BV 号、原始链接、"相似歌曲"列表）。

- [ ] **Step 1: related 失败测试**（同歌手两条 + 不同歌手一条 → 只回同歌手）→ **Step 2: 实现** → **Step 3: 前端面板** → **Step 4: 冒烟+回归** → **Step 5: Commit** `git commit -m "feat(my): related songs from local stats + info panel"`

### Task 20: B-9 下载管理后端（记录 + 端点）

**Files:**
- Modify: `core/database.py`（新表 `download_records`）、`routes/downloads.py`、`tests/test_core_flow.py`

**Interfaces:**
- Produces（表）：`download_records(id INTEGER PK, device_id TEXT, song_id TEXT, title TEXT, artist TEXT, type TEXT, size INTEGER, status TEXT, created_at TIMESTAMP)`，索引 `idx_dl_records_device`。
- Produces（端点）：`GET /api/my/downloads`（本设备记录，含分页参数可选）、`DELETE /api/my/downloads/<int:id>`、`POST /api/my/downloads/clear`。现有下载成功路径（`routes/downloads.py` 中写文件完成处）插入一条记录（type=mp3/mp4，status=done）。

- [ ] **Step 1: 写失败测试**（插入记录→列表可见→按设备隔离→单删→清空）。
- [ ] **Step 2-4: 实现→通过** → **Step 5: Commit** `git commit -m "feat(my): download records API"`

### Task 21: B-9 前端下载管理 + 下载入口

**Files:**
- Modify: `web/templates/index.html`、`static/js/app.v8.js`

**Interfaces:**
- 侧栏"下载记录"视图：列表（标题/类型/时间/状态）、按类型过滤、单删、清空。歌曲行下载按钮按 `/api/capabilities` 显示 MP3/MP4 选项。

- [ ] **Step 1: 实现** → **Step 2: 冒烟**（capabilities true 时两格式可选；下载完记录出现）→ **Step 3: Commit** `git commit -m "feat(web): download records UI and mp3/mp4 entry"`

### Task 22: B-10 分享与导出（纯前端）

**Files:**
- Modify: `static/js/app.v8.js`、`web/templates/index.html`

**Interfaces:**
- 歌单/收藏菜单加：导出文本（`歌名 - 歌手` 每行一条，`navigator.clipboard.writeText` 失败则 Blob 下载 .txt）、生成分享图（canvas 封面拼图 ≤3×3，下载 PNG）、移动端 `navigator.share()` 可用时优先调原生分享。不新增任何后端端点。

- [ ] **Step 1: 实现三项** → **Step 2: 冒烟**（桌面复制成功、手机 share 面板、PNG 下载）→ **Step 3: Commit** `git commit -m "feat(web): text export, share image, web-share"`

### Task 23: B-11 离线缓存

**Files:**
- Modify: `routes/downloads.py`（cache 端点）、`static/js/app.v8.js`、`web/static/sw.js`（或现有 Service Worker 文件——实现者定位）、`web/templates/index.html`
- Test: `tests/test_core_flow.py`

**Interfaces:**
- Produces: `GET /api/my/cache` → `{"files": [{"name","size"}], "total_size": n}`（扫描下载缓存目录）；`POST /api/my/cache/clear` → 清空该目录下载文件并返回删除数。PWA：SW 对 `/api/stream/bilibili` 响应写 Cache Storage，LRU 上限 500MB，设置区显示占用（`navigator.storage.estimate()`）+ 清空按钮。

- [ ] **Step 1: cache 端点失败测试** → **Step 2: 实现** → **Step 3: SW 缓存** → **Step 4: 冒烟**（PWA 二次播放同曲无网络请求；占用显示）→ **Step 5: Commit** `git commit -m "feat(my): download cache management and SW audio cache"`

### Task 24: B-12 笔记与标签

**Files:**
- Modify: `core/database.py`（新表 `song_notes(device_id TEXT, song_id TEXT, note TEXT, updated_at TIMESTAMP, UNIQUE(device_id, song_id))`、`song_tags(device_id TEXT, song_id TEXT, tag TEXT, UNIQUE(device_id, song_id, tag))`）、新建 `routes/my_notes.py` 或并入 my 蓝图、`static/js/app.v8.js`、`web/templates/index.html`
- Test: `tests/test_core_flow.py`

**Interfaces:**
- Produces: `GET/POST/DELETE /api/my/notes`、`GET/POST/DELETE /api/my/tags`（POST `{song_id, note|tag}`，DELETE `{song_id}` 或 `{song_id, tag}`）；"我的音乐"加标签筛选 chip 与"有笔记"过滤。

- [ ] **Step 1: CRUD 失败测试（含设备隔离）** → **Step 2: 实现** → **Step 3: 前端（右键/长按编辑 + 筛选）** → **Step 4: 冒烟+回归** → **Step 5: Commit** `git commit -m "feat(my): song notes and tags"`

### Task 25: B-13 迷你播放器 + B-14 悬浮歌词（纯前端）

**Files:**
- Modify: `static/js/app.v8.js`、`web/templates/index.html`

**Interfaces:**
- 迷你模式：播放器折叠为紧凑控制条（封面+标题+上一首/播放/下一首），可拖拽（pointer events），点展开恢复；状态存 localStorage `music_mini_mode`。
- 悬浮歌词：独立可拖动小窗，显示当前对齐歌词行（复用 Task 13 的歌词数据与时间同步）；与迷你模式可同开；z-index 高于内容区。

- [ ] **Step 1: 实现** → **Step 2: 冒烟**（拖拽、刷新保持、歌词同步）→ **Step 3: 回归** → **Step 4: Commit** `git commit -m "feat(web): mini player and floating lyrics"`

---

# Part C：打包（桌面三平台 yt_dlp + ffmpeg）

### Task 26: resolve_ffmpeg + capabilities 改造

**Files:**
- Modify: `routes/downloads.py`、`routes/main.py`、`core/paths.py`（或新建 `core/ffmpeg.py`——实现者按现有模块组织选择）
- Test: `tests/test_core_flow.py`

**Interfaces:**
- Produces: `resolve_ffmpeg() -> str | None`：① `os.environ.get("MUSIC_FFMPEG")` 且文件存在 → 用之；② frozen（`getattr(sys, "frozen", False)`）时查 `sys._MEIPASS/ffmpeg/ffmpeg(.exe)` 与 exe 同目录 `_internal/ffmpeg/ffmpeg(.exe)`；③ `shutil.which("ffmpeg")`。下载端点开头调用：为 None → `jsonify({"error": "未找到 ffmpeg，无法下载"}), 503`。`/api/capabilities` 改为 `{"downloads": resolve_ffmpeg() is not None and (非客户端模式或已打包)}`——安卓 `MUSIC_CLIENT_MODE=1` 恒 false；桌面/服务器模式随 ffmpeg 探测。`routes/downloads.py` 三处 `subprocess` 的 `"ffmpeg"` 字面量改为解析结果变量。

- [ ] **Step 1: 写失败测试**：monkeypatch 清 PATH + 删 MUSIC_FFMPEG → resolve_ffmpeg None → `/api/capabilities` downloads false、`/api/download/prepare` 503；设 `MUSIC_FFMPEG` 指向存在的文件 → true。
- [ ] **Step 2-4: 实现→通过** → **Step 5: Commit** `git commit -m "feat(downloads): resolve_ffmpeg with bundled-binary support"`

### Task 27: PyInstaller spec + requirements 加 yt_dlp

**Files:**
- Modify: `music-desktop.spec`、`requirements.txt`
- Test: 本机 `pip install yt-dlp` + `python -c "import yt_dlp; print(yt_dlp.version.__version__)"`

**Interfaces:**
- requirements.txt 追加 `yt-dlp>=2026.12.12`（服务器模式部署者 pip install 即可启用下载）。
- spec：`hiddenimports` 加 `'yt_dlp'`；`datas` 无需写 ffmpeg（Task 28 由 CI 放到 `_internal/ffmpeg/`，spec 的 COLLECT 自动收录同目录内容——实现者验证 PyInstaller onedir 行为，必要时在 spec 显式加 `('ffmpeg/', 'ffmpeg')` 映射）。

- [ ] **Step 1: 改两文件 + 本机验证 import**。
- [ ] **Step 2: Commit** `git commit -m "build: add yt-dlp dependency and PyInstaller collection"`

### Task 28: release.yml 三平台 ffmpeg 集成

**Files:**
- Modify: `.github/workflows/release.yml`
- 验证：push 后 Actions 全绿、Release 资产齐

**Interfaces:**
- Windows job：下载 `https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip`（2026-12-20 实测可用，GPLv3），解压取 `bin/ffmpeg.exe`、`bin/ffprobe.exe` → 放 `_internal/ffmpeg/`。macOS job：evermeet.cx（或等效 BtbN macOS 构建）取 `ffmpeg`/`ffprobe` 二进制 → `_internal/ffmpeg/`。Linux AppImage/deb job：johnvansickle 静态构建 → 产物内 `ffmpeg/` 目录。Release notes 追加一行 ffmpeg 许可说明（GPLv3 构建来源链接）。
- 安卓 job 不动（无 ffmpeg，维持 MUSIC_CLIENT_MODE=1）。

- [ ] **Step 1: 改 workflow** → **Step 2: push 观察 Actions** → **Step 3: 全绿后手动/自动发版**（按现有 release 流程）。
- [ ] **Step 4: Commit** `git commit -m "ci(desktop): bundle ffmpeg static builds per platform"`

### Task 29: 端到端验收 + 文档

**Files:**
- Modify: `README.md`（或现有用户文档：能力说明更新——桌面端可 MP3/MP4 下载、体积+~55MB、ffmpeg 许可）
- 验证清单：

- [ ] **Step 1: `python -m pytest tests/test_core_flow.py -q` 全绿**。
- [ ] **Step 2: 手动冒烟全链路**：搜索→播放→收藏→建歌单→歌词→统计→笔记→下载 MP3→下载记录→导出文本→认领提示。
- [ ] **Step 3: `启动服务.bat` 双击验证**（GBK 中文正常、服务可达）。
- [ ] **Step 4: 下载新 Release 资产**：Windows zip 解压运行，确认 `_internal/ffmpeg/ffmpeg.exe` 存在、页面下载 MP3 成功。
- [ ] **Step 5: 最终 Commit + push**。
