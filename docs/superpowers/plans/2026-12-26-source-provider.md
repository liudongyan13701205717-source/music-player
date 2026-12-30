# 音源接口抽象 + 网易云接入 实施计划

**Goal:** 定义统一音源接口 `SourceProvider`，B 站改写为第一个 provider（行为不变），新增网易云为第二个 provider，搜索结果两源轮转合并，播放失败自动回退到另一源，用户可关闭某个音源。

**Spec:** `docs/superpowers/specs/2026-12-26-source-provider-design.md`（用户已确认全部设计选择：流代理 / 轮转合并 / 自动回退 / 可关闭音源）。调研依据见 `docs/superpowers/specs/2026-12-26-multi-source-research.md`。

**架构:** `sources/base.py`（接口）+ `sources/__init__.py`（注册表与自动发现）+ `sources/bilibili.py`、`sources/netease.py`（两个实现）。路由层只与注册表打交道，不再出现 `if platform == "bilibili"`。

**Tech Stack:** Python / Flask / SQLite / requests。前端原生 JS。测试：pytest（全部打桩）+ `tests/frontend/run.js`（真实浏览器）。

## Global Constraints

- **B 站行为不得改变**：搜索结果字段、缓存键（bvid，不带前缀）、`/api/stream/bilibili` 路径、`register_source` / `search_source` / `get_all_sources` 的签名——全部保持。Task 1 的回归测试钉住这一点。
- **song.id 规范形式** `<provider>_<平台内ID>`（`bilibili_BV1xx`、`netease_1945895728`）。前端有 4 处按 `bilibili_` 前缀判断平台，新音源必须沿用。
- **所有 provider 的网络异常都捕获为 `[]` / `None`**，不向上抛。一个源挂了不影响另一个。
- **测试不依赖网络**：全部用 `monkeypatch` 打桩 `requests`。联网冒烟单独手动跑。
- 每个任务完成后跑 `python -m pytest tests/test_core_flow.py -q`（Windows Git Bash），保持全绿再提交；涉及前端的任务另跑 `node tests/frontend/run.js`。
- 不触碰 `启动服务.bat`、管理员认证、设备 ID 机制。

## Review Focus

- **静默过滤**：`_is_song_playable` 原先无 bvid 即返回 `False`。改完后，网易云的歌必须能通过预检；B 站的歌行为不变。（Task 3 的回归测试专门钉这个）
- **旧路径兼容**：`/api/stream/bilibili` 被 PWA Service Worker 与前端缓存引用，必须继续可用。
- **回退不递归**：备选也失败时返回原错误，不能无限尝试。
- **关闭的源要彻底**：关闭网易云后，它既不参与搜索、也不参与回退、预检也不会去调它。

---

### Task 1: SourceProvider 接口 + 注册表 + B 站 provider

**Files:**
- Create: `sources/base.py`
- Modify: `sources/__init__.py`、`sources/bilibili.py`（仅末尾注册处）
- Test: `tests/test_sources.py`（新建）

**Interfaces:**
- Produces: `SourceProvider` 基类（`name` / `display_name` / `enabled` / `search` / `get_stream_url` / `resolve_audio` / `proxy_headers`）。
- Produces: `register_provider(p)` / `get_providers(enabled_only=True)` / `get_provider(name)`。保留 `register_source` / `search_source` / `get_all_sources` 作为薄封装。
- B 站 provider：`name="bilibili"`，`get_stream_url(bvid) -> "/api/stream/bilibili?bvid=<bvid>"`，`resolve_audio(bvid) -> get_bilibili_audio(bvid)`。

- [x] **Step 1: 失败测试**：`from sources import get_provider` → ImportError（红）。
- [x] **Step 2: 回归测试**：`get_provider("bilibili").search(q, 3)` 的返回与 `search_bilibili(q, 3)` **同一个对象/相等**；`get_stream_url("BV1x")` 形如 `/api/stream/bilibili?bvid=BV1x`；`get_all_sources() == ["bilibili"]`；`search_source("bilibili", ...)` 仍可用。
- [x] **Step 3: 实现** → 通过 → **Step 4: Commit** `refactor(sources): introduce SourceProvider; bilibili as first provider`

---

### Task 2: 网易云 provider（搜索 / 解析 / 请求头）

**Files:**
- Create: `sources/netease.py`
- Test: `tests/test_sources.py`

**Interfaces:**
- `NeteaseProvider.name = "netease"`，`display_name = "网易云音乐"`。
- `search(query, limit)` → 调 `GET https://music.163.com/api/search/get`（`type=1, limit, s`），归一化为统一结构：`id="netease_<id>"`、`platform="netease"`、`source_name="netease"`、`title`、`artist`（多个歌手用 `/` 连接）、`album`、`duration`（毫秒→秒，int）、`cover_url`（`album.picUrl`）、`play_url=""`。
- `resolve_audio(song_id)` → 调 `GET https://music.163.com/api/song/enhance/player/url`（`ids=[<id>]`, `br=320000`）；`data[0].url` 非空→返回之；`code!=200` 或无 url → `None`。`song_id` 可带或不带 `netease_` 前缀。
- `get_stream_url(song_id) -> "/api/stream/netease?id=<id>"`。
- `proxy_headers()` → `{"User-Agent": <Chrome UA>, "Referer": "https://music.163.com/"}`。

- [x] **Step 1: 失败测试**（打桩搜索响应，含 1 首 3 歌手的歌、1 首 `duration` 为毫秒）→ 断言归一化字段。红。
- [x] **Step 2: 失败测试**（打桩 `player/url`：一条 `url` 非空、一条 `code=-110`、一条 `url: null`）→ `resolve_audio` 分别返回 URL / None / None。红。
- [x] **Step 3: 失败测试**：`requests.get` 抛异常 → `search` 返回 `[]`，`resolve_audio` 返回 `None`（不抛）。
- [x] **Step 4: 实现** → 通过 → **Step 5: Commit** `feat(sources): add NetEase Cloud Music provider`

---

### Task 3: 按平台分发——预检、播放地址、流代理

**Files:**
- Modify: `core/helpers.py`（`_is_song_playable`、新增 `_song_ref`）、`routes/player.py`

**Interfaces:**
- Produces: `core.helpers._song_ref(song) -> (provider_name, platform_id, full_id) | None`。从 `song["id"]`（`<provider>_<id>`）解析；无前缀但 `song.get("platform")` 存在时按 platform + id 组合；都没有 → `None`。
- `_is_song_playable(song)`：按 `_song_ref` 找 provider → `resolve_audio`；缓存键：B 站用 **bvid（不带前缀）**，其他用 `full_id`。找不到 provider → `False`。
- `api_get_play_url`：删掉 `if platform == "bilibili"`；改为 provider 分发；找不到 provider → 400 `不支持的平台`。`record_play` 调用保持。
- 新增通用流端点 `/api/stream/<provider_name>`：按 provider 分发，复用现有代理逻辑（URL 缓存、Range、上游头、错误处理）。`/api/stream/bilibili` **保留为原路径**，内部转调同一函数。

- [x] **Step 1: 回归测试**：B 站歌曲经 `_is_song_playable` 的缓存键仍是 bvid（`_cache_get_playable("BV1x")` 能命中，`_cache_get_playable("bilibili_BV1x")` 不命中）。
- [x] **Step 2: 失败测试（核心回归）**：一首 `{"id":"netease_123","platform":"netease"}` 的歌，打桩 `NeteaseProvider.resolve_audio` 返回 URL → `_is_song_playable` 为 `True`。**改之前它是 `False`**——先跑一次确认红。
- [x] **Step 3: 失败测试**：`POST /api/player/url` 传网易云歌 → `{"url": "/api/stream/netease?id=123"}`；传 `{"platform":"unknown"}` → 400；传 B 站歌 → `{"url": "/api/stream/bilibili?bvid=..."}`（不变）。
- [x] **Step 4: 失败测试**：`GET /api/stream/netease?id=123` 打桩上游 → 200，带 `Accept-Ranges`、`Content-Type`；`GET /api/stream/bilibili?bvid=...` 仍 200（旧路径）。
- [x] **Step 5: 实现** → 通过 → **Step 6: Commit** `feat(player): dispatch playable check, play URL and stream by provider`

---

### Task 4: 搜索多源轮转合并 + 去重 + alt_sources

**Files:**
- Modify: `core/aggregator.py`

**Interfaces:**
- `search_all(query, limit)`：对每个启用的 provider 各取 `limit` 条；**轮转合并**（b 站#1、网易云#1、b 站#2…）；按 `(归一化标题, 归一化歌手)` 去重，先出现的保留，后被去掉的在保留项的 `alt_sources` 列表里追加其 `id`；最终不超过 `limit`。
- 归一化：去空白、转小写、去掉 `[]()（）【】` 及其内容、去掉 `-·` 两侧空格。
- 返回 `{"results": [...], "total": n}`（结构不变）。仍剥掉 `play_url`。

- [x] **Step 1: 失败测试**：两个假 provider 各返回 3 条互不相同的歌 → 结果 6 条，顺序为 A1,B1,A2,B2,A3,B3。**改之前是 A1,A2,A3,B1,B2,B3**——先确认红。
- [x] **Step 2: 失败测试**：A 返回 `("夜曲","周杰伦")`，B 返回 `("夜曲","周杰伦")`、`("晴天","周杰伦")` → 结果 2 条；第一条 `alt_sources == ["<B的那首id>"]`。
- [x] **Step 3: 失败测试**：关闭 B → 结果只含 A 的歌。
- [x] **Step 4: 实现** → 通过 → **Step 5: Commit** `feat(search): round-robin merge across providers with alt_sources`

---

### Task 5: 播放回退

**Files:**
- Modify: `routes/player.py`、`core/helpers.py`（新增 `_find_alternative`）

**Interfaces:**
- `api_get_play_url`：若目标 provider 的 `resolve_audio` 为 `None`，且 `MUSIC_SOURCE_FALLBACK != "0"`：
  1. 优先用请求里 `song.alt_sources` 中的其他 provider 的 id（逐个试，跳过被关闭的）；
  2. 若没有 `alt_sources`，按 `title + artist` 在其他启用的 provider 里 `search`，取第一条标题与歌手都归一化相等的；
  3. 命中 → 返回 `{"url": <备选的 stream_url>, "fallback": true, "fallback_from": <原provider>, "song": {备选的完整歌曲对象}}`。
  4. 全部失败 → 返回原错误 `{"error": "这首歌已下架或暂时无法播放"}`, 404。
- **最多回退一层**：备选的 `alt_sources` 不再展开。
- `record_play` 记录的是**实际播放的那一条**（备选）。

- [x] **Step 1: 失败测试**：B 站歌 `resolve_audio` → None，`alt_sources=["netease_9"]`，网易云 `resolve_audio("9")` → URL → 响应 `fallback: true`、`url` 为网易云流地址、`fallback_from == "bilibili"`。
- [x] **Step 2: 失败测试**：无 `alt_sources`，但网易云 search 能搜到同名同歌手 → 回退成功。
- [x] **Step 3: 失败测试**：备选也失败 → 404，响应里无 `fallback`。
- [x] **Step 4: 失败测试**：`MUSIC_SOURCE_FALLBACK=0` → 不回退，404。
- [x] **Step 5: 失败测试**：备选 provider 被关闭 → 跳过它（不调用其 `resolve_audio`）。
- [x] **Step 6: 实现** → 通过 → **Step 7: Commit** `feat(player): fall back to another provider when a song cannot play`

---

### Task 6: 音源设置端点 + 前端平台标签 / 回退提示

**Files:**
- Modify: `core/database.py`（新表 `app_settings`）、新建 `routes/sources.py`（或并入 `routes/search.py`）、`static/js/app.v8.js`、`web/templates/index.html`

**Interfaces:**
- 表：`app_settings(key TEXT PRIMARY KEY, value TEXT)`。
- `GET /api/sources` → `{"sources": [{"name","display_name","enabled"}]}`。
- `POST /api/sources/<name>/toggle` → 翻转 `enabled`，持久化到 `app_settings`（key=`source.<name>.enabled`），返回新状态。未知 name → 404。至少保留一个启用的源（全部关闭时拒绝，400）。
- 启动时从 `app_settings` 恢复各 provider 的 `enabled`。
- 前端：歌曲卡片按 `song.platform` 显示音源标签（B 站不显示标签以保持原样；网易云显示"网易云"）。`/api/player/url` 响应含 `fallback: true` 时 `showToast('已自动切换到<显示名>')`。侧栏「本机数据」附近增加音源开关（极简：每个非默认源一个复选框）。

- [x] **Step 1: 失败测试**：`GET /api/sources` 含两项且 `enabled` 为真。
- [x] **Step 2: 失败测试**：`POST /api/sources/netease/toggle` → `enabled` 变 False；再 toggle → True。重新 `init_db()` 后状态保持。
- [x] **Step 3: 失败测试**：尝试关闭最后一个启用的源 → 400。
- [x] **Step 4: 实现 + 前端**。
- [x] **Step 5: 前端真实浏览器测试**：网易云歌显示"网易云"标签、B 站歌无标签；mock `fallback:true` 时出现提示；关闭网易云后搜索结果不含它。
- [x] **Step 6: Commit** `feat(web): source toggles, platform label and fallback notice`

---

### Task 7: 联网冒烟 + 文档

**Files:**
- Modify: `README.md`（能力说明：新增网易云音源、约一半可播、自动回退、可关闭）

- [x] **Step 1: 联网冒烟（手动）**：真实搜索「夜曲 周杰伦」→ 两源都有结果、顺序交替；网易云的歌 `/api/player/url` 返回 netease 流地址；`GET /api/stream/netease?id=...` 返回 200 且 `Content-Type` 为 audio；搜索「平凡之路 朴树」（网易云 `fee=1` 播不了）→ 结果里只有 B 站的，无网易云的（预检生效）。
- [x] **Step 2: 全量回归**：pytest + `node tests/frontend/run.js`。
- [x] **Step 3: README** → **Step 4: Commit** `docs: document multi-source behaviour`
