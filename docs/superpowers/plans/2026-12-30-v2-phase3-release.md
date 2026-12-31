# v2.0.0 Phase 3：P2 后端功能（F6 跨端同步 / B-11 缓存管理 / F12 通知栏歌词）+ 服务器部署 + v2.0.0 发版 实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 完成 P2 三个功能域（F6 设备数据导出/导入、B-11 离线缓存管理、F12 通知栏歌词），刷新下载页文案对齐 v2.0.0，新增 paramiko 服务器部署脚本，最后走完 v2.0.0 发版全流程（本机冒烟 → tag → CI 全绿 → Release 资产 URL 逐一验证）。

**Architecture:** 新增独立蓝图 `routes/sync.py`（export/import，零登录、X-Device-Id 分桶）；缓存管理复用 `routes/downloads.py` 的 `MP4_TMP_DIR`（tmp_downloads 目录）；F12 在 `app.v8.js` 既有 `setupMediaKeys()`/`updateTime()` 的 ASCII 锚点处增量补 MediaSession position state，开关与歌词行逻辑放 `ui.v2.js`；部署脚本沿用 `deploy_free.py` 的 paramiko SFTP + `systemctl restart gunicorn-music` 模式（凭据只从 `deploy_config.py` 读取）。

**Tech Stack:** 原生 HTML/CSS/JS（无构建链）、Flask 蓝图、pytest（`-m "not live"`）、CDP 真浏览器测试（Node >= 22）、paramiko、GitHub Actions + `gh` CLI。

**Spec:** `docs/superpowers/specs/2026-12-30-v2-ui-rewrite-and-features-design.md` 第四节 P2 表（F6/B-11/F12）+ 第六节交付与部署 + 第七节测试策略。前置：Phase 1 计划（`2026-12-30-v2-phase1-ui-rewrite.md`）与 Phase 2 计划的 Interfaces（Phase 2 计划落盘后按其弹层/设置项 id 命名对齐，见 Global Constraints 最后一条）。

## Global Constraints

- **零登录**：本计划所有新端点匿名可用，绝不返回 401；个人数据一律经 `_get_user_id_from_request()` 分桶（`X-Device-Id` 白名单校验失败回落 `default` 桶）。
- **导出不得跨设备泄漏**：export 只读出请求者桶（user_id/device bucket）内的行；无 `X-Device-Id` 时就是 `default` 桶——只导 default 桶自己的数据，任何情况下不得把其他设备桶的行拼进响应（pytest 必须覆盖）。
- **favorites 全局主键陷阱**：`favorites.id` 是全局 TEXT PRIMARY KEY + `INSERT OR REPLACE`，同 song_id 跨设备只能一行（`test_default_bucket_count_and_claim` 已注明此既有行为）。import 去重必须先查 `is_favorite(id, requester_bucket)` 再写入，且测试需注明"导入同 id 会把该行归属挪到导入方桶"是既有 schema 行为。
- **测试基线每任务全绿才准提交**：`python -m pytest tests/ -q -m "not live"` + `node tests/frontend/run.js`。允许新增组与断言，不允许删除组。
- **`app.v8.js`（2100+ 行，含 GBK 乱码注释）**：任何编辑用**纯 ASCII 锚点**（`function setupMediaKeys`、`function updateTime` 等），改完必跑 `node --check static/js/app.v8.js`。
- **服务器部署只在本地全量回归通过后执行**；v2.0.0 tag 只在 Phase 1 + Phase 2 + Phase 3 全部任务完成并通过审查后打。
- **凭据零落盘**：`deploy_v2.py` 只 `from deploy_config import HOST, PORT, USER, PASSWORD`（该文件已被 .gitignore 排除）；脚本与提交里不得出现任何主机/密码字面量，输出不得打印连接参数。
- **GitHub 网络时通时断**（spec 第八节）：push/tag 失败重试 2-3 次（间隔递增），仍失败则后台稍后再试、不阻塞其他任务；CI 失败先读日志再决定 rerun，不盲目重跑。
- **不动**：`启动服务.bat`（GBK）、音源层、`music-desktop.spec`、`release.yml`、`scripts/release_assets.py` 的 ASSETS 键名（下载页直链与 CI 稳定文件名的唯一来源）。
- **Phase 2 依赖**：本计划 Task 1/3 会往 `#settingsPop` 加设置项。Phase 2（EQ/悬浮歌词/分享导出等）也往同一弹层加条目。执行前若 Phase 2 计划已落盘，沿用其 id 命名约定（`#<feature>Toggle` 风格）避免冲突；若未落盘，用本计划定义的 `#syncExportBtn`/`#syncImportBtn`/`#notifLyricsToggle`，Phase 2 计划须绕开这三个 id。

## Review Focus

1. **import 合并时音源前缀变化的歌**：song_id 归一化——导入数据里的 id 可能是 `netease_25906124` 也可能是裸 `25906124`（旧收藏/旧导出文件），合并去重必须按规范形式 `<platform>_<id>` 对齐（模式同 `routes/downloads.py` 里 `song_id.startswith(_prefix)` 的写法），否则同首歌会重复入收藏。
2. **export 跨设备泄漏**：无 `X-Device-Id` 头时 `_get_user_id_from_request()` 返回 `default`——导出必须严格按该桶过滤（SQL WHERE user_id=?），测试用两个设备桶互查断言零泄漏。
3. **缓存清理撞上正在流式下载**：`clear` 不得删除 `_mp4_tasks` 中 status 为 `preparing`/`ready` 的任务 `path`，且 Windows 上删除正被发送的文件会抛 OSError——逐文件 try/except 跳过并统计 skipped，不让一个失败中断整批。
4. **CI 无缓存 PyInstaller 时长与 windows-arm64 缺席**：矩阵里 windows-arm64 是 `continue-on-error: true` 可缺席，验证资产清单时按 `release_assets.py` 的 5 个稳定名核对，不把 arm64 缺席当失败；`gh run watch` 长时间 pending 是常态，设轮询上限。
5. **tag push 遇网络不可达**：`git push origin main --tags` 失败重试 2-3 次；推送"成功"但 tag 未上远端时（网络断在 tag 对象后），先 `git ls-remote --tags origin` 核实再盯 CI，避免对着本地 tag 干等。

---

## File Structure

| 文件 | 动作 | 职责 |
|---|---|---|
| `routes/sync.py` | 新建 | F6：`GET /api/v1/export?format=json\|m3u` + `POST /api/v1/import`（JSON body 或 m3u 文件），桶内过滤与合并去重 |
| `routes/downloads.py` | 小改 | B-11：追加 `GET /api/my/cache`、`POST /api/my/cache/clear`（复用 MP4_TMP_DIR 与 `_mp4_tasks`） |
| `routes/__init__.py` | 一行 | 注册 `bp_sync` |
| `static/js/ui.v2.js` | 增量 | F6 前端（导出/导入按钮）、B-11 前端（缓存大小+清理）、F12（开关+歌词行+position state）、`UIv2.refreshCacheInfo()` |
| `static/js/app.v8.js` | 小改 | F12：`updateTime` 锚点处补 `setPositionState` 调用（受 localStorage 开关控制，默认关） |
| `web/templates/index.html` | 小改 | `#settingsPop` 内新增同步区（`#syncExportBtn`/`#syncImportBtn`/`#importFileInput`）与 `#notifLyricsToggle` |
| `web/templates/download.html` | 改文案 | v2.0.0 版本说明与卡片描述更新（直链 URL 与文件名不变） |
| `scripts/deploy_v2.py` | 新建 | paramiko 上传变更文件 → 服务器 py_compile → 重启 gunicorn-music → curl 冒烟 |
| `tests/test_v2_phase3.py` | 新建 | F6/B-11 的 pytest TDD（模式同 `test_core_flow.py`：`client` fixture + `X-Device-Id` 头） |
| `tests/frontend/run.js` | 改+增 | `AUDIO_STUB` 的 mediaSession 桩补 `setPositionState` 记录；新增 `sync`/`cache`/`notiflrc` 三组 |

---

### Task 1: F6 跨端同步 —— `GET /api/v1/export` + `POST /api/v1/import`（后端 TDD + 设置弹层入口）

**Files:**
- Create: `routes/sync.py`
- Modify: `routes/__init__.py`（import + 注册 bp_sync）
- Create: `tests/test_v2_phase3.py`
- Modify: `web/templates/index.html`（`#settingsPop` 加同步区）
- Modify: `static/js/ui.v2.js`（按钮行为：导出下载 JSON、导入传文件+toast 结果）

**Interfaces:**
- Consumes: `routes/common.py` 的 `_check_rate_limit`/`_get_user_id_from_request`；`core/database.py` 的 `get_db`/`get_favorites`/`add_favorite`/`is_favorite`/`get_playlists`/`get_playlist_songs`/`create_playlist`/`add_playlist_song`/`record_play`；既有 `routes/favorites.py` 的 M3U 生成/解析逻辑（格式基准，不改动该文件）
- Produces:
  - `GET /api/v1/export?format=json` → `{"version": 1, "exported_at": iso, "device_id": <桶名>, "favorites": [song dict...], "playlists": [{"name": str, "songs": [song dict...]}], "play_stats": [{"song_id","title","artist","cover_url","duration","played_at"}...]}`
  - `GET /api/v1/export?format=m3u` → `audio/x-mpegurl` 附件（仅收藏，格式与既有 `/api/export/m3u` 一致，可被旧版导入）
  - `POST /api/v1/import`：JSON body = export 同构（playlists 按 name 合并、歌内按规范 song_id 去重）；或 multipart `file`（.m3u 走既有 bilibili 链接解析规则）。响应 `{"success": true, "imported": {"favorites": n, "playlists": n, "play_stats": n}, "skipped": n}`
  - 前端：`#settingsPop` 内 `#syncExportBtn`（触发下载 `music-export.json`）、`#syncImportBtn`（打开 `#importFileInput`，accept `.json,.m3u`）；`UIv2.exportData()`/`UIv2.importData(file)`

- [ ] **Step 1: 写 pytest（先红）** `tests/test_v2_phase3.py`，fixture 模式照抄 `test_core_flow.py`（`from app import app` + `client`）：
  - `test_export_json_shape_and_bucket`：设备 A 加 2 收藏 + 1 歌单(2 歌) + 3 条播放记录（`record_play(..., user_id=uid)`）→ `GET /api/v1/export?format=json` 带 A 的头 → 三段数据齐全且条数正确；`device_id` 等于 A 的桶名。
  - `test_export_no_cross_device_leak`：设备 B 造 1 收藏 1 播放 → 无头（default 桶）导出 → B 的 song_id 不出现；带 B 头导出 → A 的 song_id 不出现（两桶互查）。
  - `test_import_json_merge_dedupe`：A 导入刚才的 export JSON 两次 → 第二次 `imported.favorites == 0`（全 skip）；换设备 C 导入同一份 → C 桶出现同量收藏；歌单同名合并不重复建（`get_playlists` 只 1 个同名、歌曲不重复）。
  - `test_import_platform_prefix_normalized`：导入 JSON 里收藏 id 给裸 `25906124` + `"platform": "netease"` → 落库为 `netease_25906124`（与收藏规范形式一致）；同首歌先给规范 id 再给裸 id 导入 → 只 1 条。
  - `test_export_m3u_roundtrip`：A 导出 m3u → 对 A `POST /api/v1/import`（multipart file）→ imported.favorites >= 1。
  - `test_import_rejects_oversize_and_bad_json`：>5MB body 400；非 JSON 非 m3u 400。
  - 运行确认 FAIL（404）。
- [ ] **Step 2: 实现 `routes/sync.py` + 注册蓝图**
  - 桶过滤：所有 SELECT 带 `WHERE user_id=?`（favorites/play_stats/playlists/playlist_songs 经 playlist id 归属校验，模式同 `_own_playlist`）。
  - 归一化：`_canonical_sid(platform, sid)`——`sid.startswith(platform + "_")` 则原样，否则拼前缀。
  - 合并：收藏先 `is_favorite` 判重；歌单按 name 找既有则只补歌（`add_playlist_song` 自带 INSERT OR IGNORE）；play_stats 直接 INSERT（无唯一键，天然可重复，导入侧按 `(song_id, played_at)` 去重）。
  - import 收藏走 `add_favorite`（注意 Review Focus 1：导入方同 id 会 REPLAC 掉他桶同 id 行——这是既有 schema 行为，docstring 注明即可，不做跨桶迁移）。
- [ ] **Step 3: 跑 `python -m pytest tests/test_v2_phase3.py -q` 全绿 + 全量 pytest 无回归**
- [ ] **Step 4: 前端接入**：index.html `#settingsPop` 加"数据同步"小节（SVG 图标 + aria-label）；ui.v2.js 实现 `UIv2.exportData()`（fetch 带 `getDeviceId()` 头 → Blob 下载）与 `UIv2.importData(file)`（FormData POST → toast "导入成功 n 条/跳过 n 条"）。run.js 新增 `sync` 组：开 `#settingsPop` → 两按钮存在且 `aria-label` 非空 → `UIv2.exportData()` 不抛异常。
- [ ] **Step 5: 全量 run.js + `node --check` 两个 js + 全量 pytest**
- [ ] **Step 6: Commit** `feat(sync): device data export/import API (json+m3u) with merge dedupe`

### Task 2: B-11 离线缓存管理 —— `GET /api/my/cache` + `POST /api/my/cache/clear`（后端 TDD + 下载记录视图头部）

**Files:**
- Modify: `routes/downloads.py`（追加两端点）
- Modify: `tests/test_v2_phase3.py`（追加用例）
- Modify: `web/templates/index.html`（下载记录视图头部加 `#cacheSizeLabel`、`#cacheClearBtn`）
- Modify: `static/js/ui.v2.js`（`UIv2.refreshCacheInfo()`：切到下载记录视图时刷新大小；清理按钮确认后调 clear）
- Modify: `tests/frontend/run.js`（新增 `cache` 组）

**Interfaces:**
- Consumes: `routes/downloads.py` 既有 `MP4_TMP_DIR`、`_mp4_tasks`（活动任务保护）、`_get_user_id_from_request`/`_check_rate_limit`
- Produces:
  - `GET /api/my/cache` → `{"files": [{"name", "size", "mtime"}...], "total_bytes": n, "count": n}`
  - `POST /api/my/cache/clear` → `{"ok": true, "deleted": n, "skipped": n}`；保护规则：跳过 `_mp4_tasks` 中 `preparing`/`ready` 任务的 `path`；逐文件 try/except OSError 计入 skipped
  - 前端：`#cacheSizeLabel`（人类可读总大小，如 "3.2 MB"）、`#cacheClearBtn`；`UIv2.refreshCacheInfo()`

- [ ] **Step 1: 追加 pytest（先红）**：`test_cache_list_and_total`（monkeypatch `rd.MP4_TMP_DIR` 为临时目录、预置 2 文件 → files 条数/total_bytes 正确）；`test_cache_clear_skips_active_tasks`（`_mp4_tasks` 预置一个 ready 任务指向其中一个文件 → clear 后该文件仍在、另一文件已删、skipped==1）；`test_cache_clear_oserror_tolerated`（预置一个只读锁文件场景/monkeypatch os.unlink 抛 OSError → 响应仍 200 且 skipped 计数）；`test_cache_endpoints_anonymous`（无头 200 非 401）。运行 FAIL。
- [ ] **Step 2: 实现两端点**（签名与断言同上；list 只列 `isfile`；clear 遍历删除，活动任务路径跳过；响应字段固定四件套）。
- [ ] **Step 3: 跑 `pytest tests/test_v2_phase3.py -q` + 全量 pytest** 全绿。
- [ ] **Step 4: 前端**：下载记录视图头部渲染 `#cacheSizeLabel`（空目录显示 "0 B"）；`#cacheClearBtn` 点击 → 二次确认 → POST clear → 刷新 label + toast "已清理 n 个文件"。run.js `cache` 组：预置临时文件后 `UIv2.refreshCacheInfo()` → label 非 "0 B"；点按钮（stub confirm=true）→ label 回 "0 B"。
- [ ] **Step 5: 全量 run.js + `node --check` + 全量 pytest**
- [ ] **Step 6: Commit** `feat(cache): offline cache inventory and safe clear endpoints`

### Task 3: F12 通知栏歌词 —— MediaSession position state + 可选通知（开关默认关）

**Files:**
- Modify: `static/js/app.v8.js`（ASCII 锚点：`function updateTime` 内部末尾、`function setupMediaKeys` 之后各一小段；无中文锚点）
- Modify: `static/js/ui.v2.js`（`UIv2.initNotifLyrics()`：开关读取、歌词行计算、`setPositionState` 与可选 `Notification`）
- Modify: `web/templates/index.html`（`#settingsPop` 加 `#notifLyricsToggle`（checkbox），默认不勾选）
- Modify: `tests/frontend/run.js`（`AUDIO_STUB` 的 `mk()` 桩补 `setPositionState(s){window.__msPos=s}` 记录；新增 `notiflrc` 组）

**Interfaces:**
- Consumes: `GET /api/lyrics`（既有端点，`[{time,text}]`）、`app.v8.js` 的 `audio.currentTime/audio.duration`、`updateTime()` timeupdate 处理、`window.__msHandlers`/`window.__ms` 桩
- Produces:
  - localStorage 键 `music_notif_lyrics`（"1" 开；缺省 = 关）
  - `audio.timeupdate` 且开关开时：`navigator.mediaSession.setPositionState({duration, playbackRate, position})`（duration 有效才调）；当前歌词行变化时置一次 `mediaSession.metadata` 追加该行到 artist 前缀（或 `Notification`，仅桌面已授权时）——两路径都不抛异常
  - 开关关时：不调 setPositionState、不发通知（断言 `window.__msPos` 为 undefined）
  - `UIv2.initNotifLyrics()` 幂等（重复调用不重复绑事件）

- [ ] **Step 1: run.js 先红**：`notiflrc` 组三个断言——①默认关：stub 播放 + `__stub.tick()` 后 `window.__msPos === undefined`；②`localStorage.setItem('music_notif_lyrics','1')` + 重载 + tick → `__msPos` 有 `duration` 字段且无异常；③开关写回：点 `#notifLyricsToggle` → localStorage 变化且刷新后 checkbox 状态保持。运行 FAIL（toggle 不存在）。
- [ ] **Step 2: 实现开关 + index.html toggle**（ASCII 锚点改 app.v8.js；lyrics 拉取节流：同一首歌只 fetch 一次，`song_id` 变化时重拉）。
- [ ] **Step 3: `node tests/frontend/run.js notiflrc b6-mediakeys`** 全绿（媒体键组必须不回归——桩补了 setPositionState 但既有 7 个 handler 断言不动）。
- [ ] **Step 4: `node --check static/js/app.v8.js` + 全量 run.js + 全量 pytest**。
- [ ] **Step 5: Commit** `feat(player): opt-in notification lyrics via MediaSession position state`

### Task 4: download.html 文案对齐 v2.0.0（资产名不动）

**Files:**
- Modify: `web/templates/download.html`（头部说明与各卡片 `card-desc` 更新；直链 URL、文件名、`#officialGrid` 结构不变）
- Modify: `tests/test_core_flow.py` 不动（`test_download_page_assets_consistent` 应保持绿，作为验收）

**Interfaces:**
- Consumes: `scripts/release_assets.py` 的 `ASSETS`（5 个稳定名，**不新增不改名**）
- Produces: 页面文案含 "v2.0.0"；5 条直链与 ASSETS 键名逐一对应不变

- [ ] **Step 1: 先跑 `pytest tests/test_core_flow.py::test_download_page_assets_consistent -q` 记录基线绿**。
- [ ] **Step 2: 改文案**：标题区加 "v2.0.0 全新界面"一行；各卡片描述补充 v2 特性关键词（深色界面/移动端适配/跨端导出导入），删过时描述；iOS 卡片保留 "添加到主屏幕" 字样（测试断言依赖）。
- [ ] **Step 3: 跑该测试 + 全量 pytest** 全绿（资产名断言通过即证明直链未漂移）。
- [ ] **Step 4: Commit** `docs(web): refresh download page copy for v2.0.0`

### Task 5: 服务器部署脚本 `scripts/deploy_v2.py`（paramiko 模式 + 冒烟）

**Files:**
- Create: `scripts/deploy_v2.py`（沿用 `deploy_free.py` 的 scmd/sftp.put 结构；凭据仅 `from deploy_config import HOST, PORT, USER, PASSWORD`）
- Modify: `.gitignore` 不动（deploy_config.py 已被排除；脚本落地前确认 `git status` 不含任何凭据文件）

**Interfaces:**
- Consumes: `deploy_config.py`（本机机密）、服务器 `/opt/music-player/` 目录结构、`systemctl restart gunicorn-music`
- Produces: 可重复执行的部署流程，步骤输出全部 UTF-8 打印（`sys.stdout.reconfigure(encoding='utf-8')`），**任何 print 不含 HOST/USER/PASSWORD 值**
- 上传清单（v2 实际变更面）：`web/templates/index.html`、`web/templates/download.html`、`static/js/app.v8.js`、`static/js/ui.v2.js`、`static/css/style.css`、`routes/` 全部 .py、`core/database.py`

- [ ] **Step 1: 写脚本**：①sftp.put 上传清单（相对本地 `D:\音乐聚合器`）②服务器 `python3 -m py_compile app.py routes/*.py core/*.py` 非 0 即中止 ③`rm -f /opt/music-player/static/css/style_server.css`（若在）④`systemctl restart gunicorn-music` + `systemctl is-active` 确认 active ⑤sleep 5 后冒烟：首页 200、`/api/capabilities` 含 downloads:true、`/api/search?q=test&limit=3` 返回 results、`/api/v1/export?format=json` 200、`/api/my/cache` 200；任一失败打印 FAIL 并以非 0 退出。
- [ ] **Step 2: 本地干跑校验**：`python -m py_compile scripts/deploy_v2.py`；grep 脚本源码确认无凭据字面量（只允许 import 行引用）。
- [ ] **Step 3: 全量 pytest + run.js 最后一遍全绿**（Global Constraint：部署只在回归后执行）。
- [ ] **Step 4: 实际执行** `python scripts/deploy_v2.py` → 冒烟全 OK；服务器公开 URL 抽验一次首页与下载页。
- [ ] **Step 5: Commit** `chore(deploy): paramiko v2 server deploy script with endpoint smoke`

### Task 6: v2.0.0 发版（回归 → 冒烟 → tag → CI → 资产验证）

**Files:**
- Modify: `docs/superpowers/plans/2026-12-30-v2-phase3-release.md`（勾完本计划所有 checkbox）
- Modify: `.superpowers/sdd/2026-12-26-source-provider/progress.md`（Phase 3 + 发版记录）
- 产物：远端 tag `v2.0.0` → GitHub Release 5 资产

**Interfaces:**
- Consumes: `.github/workflows/release.yml`（tag `v*` 触发；windows-arm64 为 continue-on-error 可缺席）、`scripts/release_assets.py` 的 `latest_url(name)`
- Produces: `git tag v2.0.0` 上远端；CI 全绿；`https://github.com/liudongyan13701205717-source/music-player/releases/latest/download/<name>` 五个 URL 逐一 200

- [ ] **Step 1: 前置门禁**：确认 Phase 1 + Phase 2 + Phase 3 全部 checkbox 已勾且审查通过（任一未完 → 停，不打 tag）。
- [ ] **Step 2: 全量回归**：`python -m pytest tests/ -q -m "not live"` + `node tests/frontend/run.js` 全绿；`node --check` 三个 js。
- [ ] **Step 3: 本机 PyInstaller 冒烟**：`pyinstaller --noconfirm music-desktop.spec` → 跑 `dist/MusicAggregator/MusicAggregator.exe` → curl 首页 200 + `/api/capabilities` + `/api/v1/export?format=json` 200 → 数据目录在 exe 旁 → 完成后清理 dist/build。
- [ ] **Step 4: 打 tag**：`git tag v2.0.0 && git push origin main --tags`；失败重试 2-3 次（间隔递增）；成功后 `git ls-remote --tags origin` 核实 tag 在远端（Review Focus 5）。
- [ ] **Step 5: 盯 CI**：`gh run list --limit 3` 找到 Release run → `gh run watch <id> --exit-status`；pending 轮询上限 60 分钟；失败先 `gh run view <id> --log-failed` 读日志，可修则修后重 tag，瞬时网络/runner 抖动则 `gh run rerun`；windows-arm64 缺席不算失败。
- [ ] **Step 6: 资产验证**：对 ASSETS 五个稳定名逐一 `curl -sI` 断言 200 且 `content-length > 0`；任一 404 → 回 Step 5 查 release job 日志。
- [ ] **Step 7: 收尾**：更新 progress.md 记录发版时间与 run id；`git commit` 文档 + push（网络不通则后台重试）。
- [ ] **Commit** `chore(release): tag v2.0.0 and verify CI assets`


