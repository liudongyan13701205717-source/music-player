# 设计：删除用户登录 + 设备ID身份 + 功能增强（2026-12-20）

## 意图与动机
当前仓库已免费化、已公开、已发布 v1.0.0 全平台客户端。用户提出两点新需求：

1. **完全删除用户登录**：收藏、下载、歌单、个人统计等个性化功能不再要求注册/登录，
   匿名访客即可使用全部个人功能。管理员认证（管理后台）保留，与用户登录相互独立。
2. **大幅增强个性化与功能性**：在已确认的六大类（个人歌单与收藏、播放统计与个人排行、
   下载管理、播放体验、推荐与定时播放、歌词）之外，再加八项新功能（搜索增强、主题与皮肤、
   播放进阶、歌曲信息与相关推荐、分享与导出、离线缓存管理、笔记与标签、迷你播放器/桌面歌词）。

本文档是这两件事的合并设计：先把"删登录 + 设备ID身份"这个地基打牢（Part A），
再在其上实现 14 个功能域（Part B）。所有开放问题已由用户拍板（见文末"已确认决策"），
交付方式：**一次全做完，统一验收**。

## 目标
- 删除全部用户注册/登录/会话/验证码代码与端点，匿名即可收藏、下载、建歌单、看个人统计。
- 个人数据按**设备ID**隔离（前端生成 UUID，请求带 `X-Device-Id` 头，服务端当作 `user_id`）。
- 管理员认证完整保留（`/api/admin/auth`、`X-Admin-Token`、`sessions` 表 `user_id=-1`）。
- 实现 14 个功能域（见 Part B），一次全做完，统一验收。
- 回归测试（`tests/test_core_flow.py`，非 live）全绿；`test_api.py`（live）同步更新。
- 桌面/安卓/iOS(PWA) 三端行为一致；`启动服务.bat` 仍 GBK+CRLF 可用。

## 非目标
- 不做账号体系、不做跨设备同步、不做云备份（设备ID隔离意味着各设备数据独立）。
- 不保留旧账号数据的迁移（见 A4：default 桶可认领，旧账号数据不可见）。
- 不改管理后台的认证方式（密码哈希 + 会话 token 不变）。
- 不引入新的付费/额度机制（维持免费）。
- 不做真正的操作系统级"桌面歌词悬浮窗"（Web/PWA 无法做到，降级为应用内悬浮歌词，见 Part B-14）。

## 访问策略（改后）
| 操作 | 匿名（无设备ID） | 带设备ID（正常前端） |
|---|---|---|
| 搜索/排行榜/每日推荐 | ✅（favorited 全 false） | ✅（favorited 标记） |
| 播放/音频流 | ✅ | ✅ |
| 收藏/歌单/M3U 导入导出 | ✅（落到 `default` 桶） | ✅（落到该设备桶） |
| MP3/MP4 下载、批量下载 | ✅ | ✅ |
| 下载记录/缓存/笔记/标签 | ✅ | ✅ |
| 管理后台 | 密码+token，不变 | — |

> 关键变化：**所有个人端点不再返回 401**。缺设备ID时回落到 `"default"` 桶（不阻断），
> 正常前端始终带设备ID，因此实际上每个设备一份独立数据。

---

# Part A：删除用户登录 + 设备ID身份（地基）

## A1. 身份方案：设备ID
- **前端**：首次加载时 `localStorage.getItem('music_device_id')`；缺失则生成 UUID
  （`crypto.randomUUID()`，不可用时用 `Math.random`+`Date.now` 兜底拼一个），写回 localStorage。
  所有 API 请求统一带请求头 `X-Device-Id: <uuid>`（在 `apiFetch` 里集中注入）。
- **后端**：`routes/common.py` 新增 `_get_device_id()`：
  - 读 `X-Device-Id` 头，`strip()` 后做白名单校验（仅 `[A-Za-z0-9_-]`，长度 8~64）；
  - 合法则返回该字符串，否则返回 `None`。
- **`_get_user_id_from_request()` 重写**：不再解析 Bearer/session_token/cookie，
  直接 `return _get_device_id() or "default"`。返回的永远是字符串，个人端点永不 401。
- **安全说明**：设备ID不是安全边界（任何人可伪造），只用于数据分桶。个人数据本身不敏感
  （收藏/歌单/统计），因此可接受。管理员认证仍走独立的密码+token，不受影响。

## A2. 删除清单（用户登录相关，全部移除）
**后端路由**
- `routes/auth.py`：删除用户认证四端点 `/api/auth/register`、`/api/auth/login`、
  `/api/auth/logout`、`/api/auth/status`。**保留**管理员三端点 `/api/admin/auth`、
  `/api/admin/check`、`/api/admin/logout`（可把该文件改名为 `routes/admin_auth.py` 或就地保留，
  只删用户部分）。
- `routes/admin.py`：删除用户管理端点 `/api/admin/users`、`/api/admin/delete-user`、
  `/api/admin/batch-delete-users`、`/api/admin/reset-password`（都依赖 users 表）。
  **保留**：admin 页、stats、search-health、downloads 增删改查、upload-icon、upload-file、
  download-files、delete-file、公开 `/api/downloads`。
- `routes/favorites.py`、`routes/downloads.py`：去掉所有 `if not user_id: return 401` 登录墙
  （`_get_user_id_from_request()` 现在总返回字符串，判断恒假，直接删这些分支）。
- `routes/__init__.py`：`bp_auth` 仍注册（因管理员端点还在该蓝图），无需改；若拆分蓝图则同步。

**后端数据库（core/database.py）**
- 删除函数：`register_user`、`login_user`、`destroy_session`、`destroy_all_sessions`、
  `check_login_rate`、`record_login_attempt`、`delete_user_by_email`、`reset_user_password`、
  `_migrate_passwords_to_bcrypt`、`_hash_password`、`_verify_password`。
- **保留** `create_session`/`validate_session`（管理员会话仍用 sessions 表）；
  `validate_session` 仅被 `_check_admin` 使用。
- 删除建表：`users`、`login_attempts`、`verification_codes`。**保留** `sessions`（管理员用，
  `user_id=-1`；去掉对 users 的外键约束语句，SQLite 未启用 FK 本就不强制，但删掉更干净）。
- `get_stats()`：`total_users` 改为 `COUNT(DISTINCT user_id) FROM play_stats`（或直接删该字段，
  前端 admin.html 同步去掉"用户数"卡片）。
- 收藏/歌单/播放统计/歌词缓存函数**不动**（已按 `user_id` TEXT 隔离，默认 `'default'`）。

**前端（web/templates/index.html + static/js/app.v8.js）**
- index.html：删除登录模态框 `#authModal`（含验证码 canvas）、侧栏 `#userInfo`/`#btnLogin`/
  `#quotaDisplay`/`#btnLogout`。侧栏用户区改显示设备标识或留空（见 A3）。
- app.v8.js：删除 `state.user`、`showAuthModal`、注册/登录/登出事件、验证码逻辑、
  `require_login`/401 弹登录框的分支、`localStorage music_user/session_token` 读写。
  `apiFetch` 改为注入 `X-Device-Id`（并移除 `Authorization: Bearer`）。
  所有 `if (!state.user) { showAuthModal('login'); return; }` 的拦截删除（个人功能直接可用）。
- web/templates/admin.html：**小改**（管理后台是独立模板，走管理员认证，认证本身不动）：
  删除"👥 用户管理"面板（用户列表/删除/批量删除/重置密码，调用的正是被删端点）、
  统计卡里的"总用户"卡片（`total_users` 字段已改语义），
  以及对应的 JS（userList 渲染、deleteUser、resetPassword、批量删除、事件委托）。
  下载管理、上传、搜索健康、统计其余部分不动。

**测试**
- `tests/test_core_flow.py`：删除/改写依赖注册登录的用例（见 A5）。
- `tests/test_api.py`（live）：删除 `test_auth_status_no_session`、`test_register`、
  `test_register_dup`、`test_login_bad_password`、`test_vip_status_no_login`。

## A3. 侧栏用户区的替代显示
删掉登录后，侧栏原"用户信息"区改为一个**设备/数据面板**：显示"本机数据"标识 +
入口按钮（歌单、下载记录、缓存、笔记）。不显示任何账号信息。主题切换按钮保留在原位。

## A4. 旧数据："认领 default 桶"能力（用户已确认要做）
- 旧库里 `user_id='default'` 的数据（未登录时期攒的收藏/歌单/播放统计）不自动丢弃，
  提供**一次性认领**：
  - `GET /api/my/claim-default/check`：返回 default 桶各表的数据量（favorites/playlists/
    play_stats 条数），供前端判断是否弹提示。
  - `POST /api/my/claim-default`：把 default 桶数据**转移**（UPDATE user_id）到调用方设备ID。
    幂等：default 桶已空时返回成功但 transferred=0。
  - 冲突处理：目标设备已有同 song_id 收藏时跳过该条（不重复插入）。
  - 注意：多个设备都点认领会把同一份数据转移走，先到先得——UI 提示里写明。
- **前端**：首次加载（localStorage 无 `claim_prompted` 标记）时调 check，default 桶有数据则
  弹一次性提示"发现本机未登录时期的数据 N 条，是否导入到本设备？"；确认后调 claim；
  无论选什么，写入 `claim_prompted` 不再提示。旧整数 user_id（旧账号）数据仍不可见（不迁移）。
- **测试**：造 default 桶数据 → check 返回条数 → claim 后数据 user_id 变为设备ID → 再 claim 返回 0。

## A5. 测试改写要点（test_core_flow.py）
- 删除 `_new_user`/`_auth`/`_my_uid`（基于注册与 sessions）。
- 新增 `_device(headers)` helper：返回 `{"X-Device-Id": "testdev_<uuid>"}`。
- 改写用例：
  - `test_register_login_status`/`test_login_wrong_password` → 删除，替换为
    `test_user_auth_endpoints_removed`：`/api/auth/register`、`/api/auth/login` 返回 404。
  - `test_favorites_requires_login` → 改为 `test_favorites_no_login_needed`：
    带设备ID `GET /api/favorites` 返回 200（空列表），**不带**设备ID也返回 200（default 桶）。
  - `test_favorites_add_list_remove`/`test_m3u_export_import` → 用 `_device()` 头替代 Bearer。
  - `test_download_requires_login` → 改为 `test_download_no_login_needed`：不带登录也非 401
    （缺 yt_dlp 时可能 500/502，断言 `status_code != 401` 即可，或 monkeypatch）。
  - `test_my_music_top_and_recent` → 用固定设备ID字符串直接 `record_play(..., user_id=dev)`，
    `GET /api/my/music` 带 `_device()` 头。
  - `test_register_no_free_vip` → 删除（无注册）。保留 `test_vip_endpoint_removed`。
  - `test_verify_password_legacy_sha256` → 删除（`_verify_password` 已删）。
  - `test_admin_users_no_vip_table` → 改为 `test_admin_users_endpoint_removed`（404）
    或改断言 `/api/admin/stats` 仍 200。
- 保留不动：admin 认证、search-health、capabilities、路径冻结、镜像同步、安全头、
  敏感路径、image proxy、`/api/top-charts` 404、下载页直链一致性。

---

# Part B：功能增强（14 个功能域，一次全做完）

> 约定：所有新端点都走 `_get_user_id_from_request()`（即设备ID），无登录墙。
> 新表都在 `init_db()` 里 `CREATE TABLE IF NOT EXISTS`，旧库自动升级。
> 前端统一在 `app.v8.js` 扩展，新视图用 `switchView()` 已有的切换机制。

## 第一组：高价值低风险（实现顺序建议）

### B-1 个人歌单与收藏（在现有收藏上扩展）
- **现状**：收藏已可用（`favorites` 表）。`playlists`/`playlist_songs` 表已建但**无路由无UI**。
- **后端** `routes/playlists.py`（新蓝图）：
  - `GET /api/playlists` 列出本设备歌单（含歌曲数）
  - `POST /api/playlists` 新建（name）
  - `POST /api/playlists/rename` / `POST /api/playlists/delete`
  - `POST /api/playlists/add`（playlist_id, song）、`/remove`、`/reorder`（position 数组）
  - `GET /api/playlists/<id>` 歌单详情（歌曲列表）
- **DB**：复用 `playlists`/`playlist_songs`，补 `get_playlists(user_id)` 等函数。
- **前端**：侧栏"我的收藏"下加"我的歌单"；歌单卡片可新建/重命名/删除/批量加歌（复用多选下载的多选态）。
- **可行性**：高。表和字段都在，纯补路由+UI。

### B-2 歌词（后端已备齐，只差端点+UI）
- **现状**：`sources/bilibili.py` 有 `get_lyrics_multi`（QQ/网易源）、`get_bilibili_lyrics`；
  `core/recognition.py` 有 AI 转写+对齐；`lyrics_cache` 表+`get/save_cached_lyrics` 都在。
  **缺**：`/api/lyrics` 端点、前端歌词面板。
- **后端** `routes/lyrics.py`（新蓝图）：`GET /api/lyrics?song_id=&artist=&title=`
  - 先查 `lyrics_cache`（按 bvid）；未命中则 `get_lyrics_multi(artist,title)`，命中则
    `save_cached_lyrics` 回写；仍为空可标记"暂无歌词"。AI 转写默认**不**在此端点跑（太慢），
    留作可选异步任务。
- **前端**：播放器面板加"歌词"切换（第三块 player-panel 或右侧抽屉）；按当前时间高亮滚动
  （`audio.currentTime` 对齐 `lyrics[].time`）。纯文本/已对齐两种渲染。
- **可行性**：高。后端现成，主要是端点+前端滚动同步。

### B-3 播放统计与个人排行（扩展 /api/my/music）
- **现状**：`/api/my/music` 已返回 top（按播放次数）+ recent。`play_stats` 表完整。
- **后端**：扩展 `/api/my/music` 增字段：总播放次数、总时长（duration 求和）、
  歌手排行（top artists）、近7天/30天趋势；新增 `GET /api/my/stats/summary`。
- **前端**："我的音乐"页加统计卡片（总播放/总时长/最爱歌手）+ 歌手榜 + 趋势条。
- **可行性**：高。纯查询扩展。

### B-4 搜索增强（历史/联想/过滤）
- **搜索历史**：纯前端 localStorage（最近 20 条），搜索框 focus 时下拉展示，可单条删/清空。
- **联想/热搜**：`GET /api/search/suggest?q=`（轻量，返回补全词；可先用历史+热门词，
  不引外部依赖）；热搜可基于 `play_stats` 全站聚合（`GET /api/search/hot`）。
- **过滤/排序**：搜索结果加"时长（短/中/长）""平台"过滤与"按热度/时长"排序（前端对已返回结果
  过滤即可，无需后端改动；如需全站排序再议）。
- **可行性**：高。历史纯前端；suggest/hot 轻量端点。

### B-5 主题与皮肤（在现有主题切换上扩展）
- **现状**：已有 `initTheme/toggleTheme/applyTheme`（深/浅两态）。
- **方案**：主题枚举改为 `dark/light/system`（system 用 `prefers-color-scheme` 监听）；
  皮肤=accent 色板（樱粉/青柠/天蓝/琥珀/默认紫），通过 CSS 变量 `--accent` 切换，
  localStorage 记忆。侧栏加主题选择器（下拉/小色块）。
- **可行性**：高。纯前端 CSS 变量。

### B-6 播放进阶（淡入淡出/A-B循环/音量增强/媒体键）
- **淡入淡出**：`audio.volume` 渐变（切歌/暂停/恢复 200–500ms 渐变）。
- **A-B循环**：进度条上加 A/B 标记按钮，`timeupdate` 判断回跳到 A。
- **音量增强**：Web Audio API `GainNode`（>100% 到 200%），注意削波提示。
- **媒体键**：`navigator.mediaSession` 补 action handlers
  （play/pause/previoustrack/nexttrack/seekbackward/seekforward，现状只设了 metadata）。
- **可行性**：高。全部前端。

### B-7 推荐与定时播放
- **推荐打通**：`/api/daily-recommend` 现在对匿名返回空。设备ID改造后天然有 user_id（设备），
  直接复用 `get_daily_recommendations`，推荐即可用，零新后端代码。
- **定时播放**：侧栏加"定时"：定时停止（已有睡眠定时器）+ 定时开始
  （到点自动播放某歌单/推荐，本地 setTimeout；PWA 后台被系统挂起时不可靠，如实标注）。
- **可行性**：高。

### B-8 歌曲信息与相关推荐
- **歌曲信息面板**：点击歌名/封面弹详情（平台、时长、专辑、BV号、原始链接）。
- **相关/相似歌曲**：`GET /api/related?song_id=`——基于 `play_stats` 同歌手歌曲 +
  同标题关键词歌曲（全站统计），在信息面板展示"相似歌曲"。
  （无外部推荐源，用本地统计做轻量相似度，免费可行。）
- **可行性**：中高。

## 第二组：管理与分享

### B-9 下载管理（用户已确认：打包 yt_dlp + ffmpeg，MP3+MP4 全启用）
- **打包变更（推翻 2026-12-15"不打包 ffmpeg/yt_dlp"决定）**：
  - 桌面三平台（Windows/macOS/Linux）随客户端打包：
    - `yt_dlp`（pip 依赖，纯 Python，~20MB，PyInstaller 可直接收集）；
    - ffmpeg 静态二进制（每平台一份，~30-55MB：Windows 用 BtbN/gyan.dev 构建，
      Linux 用 johnvansickle 静态构建，macOS 用 evermeet.cx 构建；许可需在
      Release 说明注明，LGPL 构建优先）。
  - 关键事实（2026-12-20 实测）：**MP3 下载也依赖 ffmpeg**（`FFmpegExtractAudio`
    后处理器），不打包 ffmpeg 则桌面端连 MP3 都下不了——打包 ffmpeg 是启用下载的前提。
  - CI（release.yml）各平台任务下载对应 ffmpeg 静态包，二进制放进打包产物
    （PyInstaller spec 收进 `_internal/ffmpeg/`）；运行时 `resolve_ffmpeg()`：
    先查环境变量 `MUSIC_FFMPEG`，再查打包目录（`sys._MEIPASS`/可执行文件目录），
    最后回退系统 PATH（服务器模式行为不变）。
  - `routes/downloads.py` 里直接 `subprocess` 调 `"ffmpeg"` 的三处改为 `resolve_ffmpeg()`。
  - `/api/capabilities`：改为检测 ffmpeg 可用性（`shutil.which(resolve_ffmpeg())`），
    桌面打包后恒 true；安卓 `MUSIC_CLIENT_MODE=1` 维持，下载入口隐藏
    （Chaquopy 无 ffmpeg wheel，yt_dlp 也不稳定，不引入）。
  - 产物体积增加约 55MB/平台，Release 说明注明。
- **下载管理本身**：
  - 新表 `download_records`（id, device_id, song_id, title, artist, type, size,
    status, created_at）；下载成功后自动插记录；`GET /api/my/downloads`（列表）、
    `DELETE /api/my/downloads/<id>`、`POST /api/my/downloads/clear`。
  - 前端：侧栏"下载记录"视图；清空、单条删除、按类型过滤；MP3/MP4 格式选择入口
    （桌面端两格式全开）。
- **可行性**：中。技术路线已验证，主要工作量在 CI 集成与三平台路径处理。

### B-10 分享与导出（纯前端，用户已确认不做服务端分享链接）
- M3U 导出已有。新增：
  - **文本导出**：歌单/收藏导出为 `歌名 - 歌手` 文本（剪贴板或下载 .txt）。
  - **分享图**：canvas 生成封面拼图（纯前端，不存服务端）。
  - **Web Share API**：移动端/支持的浏览器调 `navigator.share()`。
- 不做服务端分享链接（无 shares 表、无 `/api/share` 端点、无分享页）。
- **可行性**：高。纯前端。

### B-11 离线缓存管理
- **范围**：
  - **桌面/服务器模式**：下载文件落本地缓存目录；`GET /api/my/cache`（列出+大小）、
    `POST /api/my/cache/clear`；常听歌曲提示"可离线缓存"。（桌面端打包 yt_dlp+ffmpeg
    后下载可用，见 B-9，因此桌面端也有下载缓存可管理。）
  - **网页/PWA**：Service Worker 拦截音频流写 Cache Storage（LRU 上限如 500MB），
    设置里显示占用与"清空缓存"。音频流走同源代理 `/api/stream/bilibili`，可缓存。
  - **安卓客户端**：无下载能力（见 B-9），显示"此端无缓存"。
- **可行性**：中。PWA 缓存受浏览器配额限制。

### B-12 笔记与标签
- **后端**：新表 `song_notes`（device_id, song_id, note, updated_at）、
  `song_tags`（device_id, song_id, tag）；CRUD 端点 `/api/my/notes`、`/api/my/tags`。
- **前端**：歌曲行长按/右键弹"笔记/标签"编辑；"我的音乐"可按标签/笔记筛选。
- **可行性**：中高。

## 第三组：呈现层增强

### B-13 迷你播放器
- **方案**：纯前端"迷你模式"——播放器胶囊折叠为一条紧凑控制条（封面+标题+上一首/播放/下一首），
  可拖到角落；再点展开回完整面板。状态存 localStorage。
- **可行性**：高。纯前端。

### B-14 桌面歌词（降级为应用内悬浮歌词）
- **诚实约束**：真正的操作系统级悬浮歌词需要原生窗口（Web/PWA 做不到；PyInstaller 桌面端
  理论上可开第二个置顶窗口，但跨三端不一致且复杂，本期不做）。
- **降级方案**：应用内"悬浮歌词"——一个可拖动、始终在页面内容之上的小窗，
  显示当前对齐歌词行（复用 B-2 的歌词数据与滚动逻辑）。迷你模式可联动。
- **可行性**：中。应用内悬浮窗可行；OS 级桌面歌词明确不做。

---

# 实施计划（用户已确认：一次全做完，不分波）

> 交付方式：Part A + 全部 14 功能域**一次实现、统一验收**。实现顺序仍按下面
> 依赖链推进（地基→功能域→呈现层），但不做中途分波验收。

| 步骤 | 内容 | 依赖 | 验证 |
|---|---|---|---|
| **1（地基）** | Part A：删登录 + 设备ID + 认领 default 桶 + 改测试 + 改 admin | 无 | test_core_flow 全绿 |
| **2（功能域）** | B-1～B-12（含 B-9 打包 yt_dlp+ffmpeg） | 步骤 1 | 关键端点测试 |
| **3（呈现层）** | B-13 迷你播放器、B-14 悬浮歌词 | B-2 歌词 | 手动冒烟 |
| **4（打包）** | release.yml 三平台 ffmpeg、spec 更新、Release 重发 | B-9 | Actions 构建绿 + 资产可下载 |

> 每完成一个功能域跑一次 `pytest tests/test_core_flow.py`，保持回归绿。

# 测试策略
- **新增非 live 测试**（test_core_flow.py）：
  - 设备ID：带/不带 `X-Device-Id` 时个人端点都 200；两个不同设备ID数据互不可见。
  - 歌单 CRUD、歌词端点（mock 源）、统计汇总、下载记录、笔记/标签 CRUD、认领 default 桶。
  - 用户认证端点 `/api/auth/*` 返回 404；admin 端点不受影响仍 401/200。
- **live 测试**（test_api.py）：删除注册/登录/VIP 用例，保留搜索/播放/代理/健康。
- **手动冒烟**：桌面端 `启动服务.bat` 起服务，浏览器走一遍搜索→播放→收藏→建歌单→看歌词→下载→分享。

# 风险与诚实标注
- **设备ID可伪造**：仅数据分桶，非安全边界；个人数据不敏感，可接受。
- **旧账号数据不可见**：删登录后旧 user_id 数据留在库中但 UI 不可达（见 A4）。
- **PWA 离线缓存受配额限制**：浏览器可能回收，UI 需显示占用并允许清理。
- **定时播放后台不可靠**：移动端/系统休眠时 setTimeout 会停，如实提示用户。
- **桌面歌词非 OS 级**：本期只做应用内悬浮歌词（B-14）。
- **歌词外部源稳定性**：QQ/网易接口可能变动或失效，已有 lyrics_cache 兜底；AI 转写默认不启用。
- **工作量**：Part A + 14 功能域 + 三平台打包是较大工程；用户已确认一次全做完，
  实现中每完成一个功能域即跑回归，避免一次性大改难回归。

# 已确认决策（2026-12-20，用户逐项拍板）
1. **范围**：Part A + 全部 14 功能域，**一次全做完**，统一验收。
2. **旧账号数据**：做"认领 default 桶"能力（A4）；旧整数 user_id（账号）数据不可见不迁移。
3. **分享**：纯前端导出（文本/图/剪贴板），**不做**服务端分享链接。
4. **打包**：桌面三平台打包 yt_dlp + ffmpeg，MP3+MP4 全启用（推翻 2026-12-15
   不打包决定）；安卓维持无下载。
