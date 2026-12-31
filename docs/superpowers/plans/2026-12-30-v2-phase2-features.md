# v2.0.0 Phase 2：P1 功能域（F10/F4/B-10/B-14/F5/B-12）实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在 Phase 1 新 UI 骨架上落地 P1 六个功能域：可视化新样式（F10）、均衡器（F4）、分享与导出（B-10）、应用内悬浮歌词（B-14）、智能播放列表（F5）、笔记与标签（B-12）。

**Architecture:** 前端全部挂在 Phase 1 的 `static/js/ui.v2.js`（`window.UIv2`）与既有 `app.v8.js` 共享音频图（audio → source → gain → analyser）上；仅 B-12 新增后端（`core/database.py` 新表 + `routes/my.py` CRUD，沿用 `_check_rate_limit`/`_get_user_id_from_request` 蓝图模式），其余五域零后端。

**Tech Stack:** 原生 HTML/CSS/JS（无构建链）、Flask + sqlite、CDP 真浏览器测试（Node >= 22）、pytest。

**Spec:** `docs/superpowers/specs/2026-12-30-v2-ui-rewrite-and-features-design.md` 第四节 P1 表；B-10/B-14 详细定义见 `2026-12-20-remove-login-and-feature-enhancements-design.md`；前置 `plans/2026-12-30-v2-phase1-ui-rewrite.md`（骨架 id：topbar/sidebar/playerBar/moreBtn/settingsPop/playerMorePop；`UIv2`；歌曲 ⋯ 菜单 `.menu-item[data-action]` 机制）。

## Global Constraints（继承 Phase 1）

- 所有现有元素 id 一律保留；新增元素用新 id。`app.v8.js`（2100+ 行，GBK 乱码注释）任何编辑用**纯 ASCII 锚点**，改完必跑 `node --check static/js/app.v8.js`。
- 每任务提交前全绿：`node tests/frontend/run.js`（全量）+ `python -m pytest tests/ -q -m "not live"`（当前 203 passed）。run.js 只允许新增组/改写断言，**不允许删除组**。
- 图标一律内联 SVG sprite + `aria-label`/`title`，不用 emoji；可点目标 ≥44×44px；新增 UI 控件必须过 Phase 1 的 375px `mobile` 组（无横向滚动）。
- 不动：`启动服务.bat`、音源层、下载后端、`music-desktop.spec`、`release.yml`、`/api/export/m3u` 与 `exportM3U/importM3U` 既有行为。
- B-12 是唯一动数据库与路由的任务；F10/F4/B-10/B-14/F5 均零后端，不许顺手加端点。

## Review Focus

1. **AudioContext 缺失（WebView 被禁/创建抛错）→ EQ 必须静默 no-op 不抛错、播放不中断** → Task 2（F4）。
2. **CJK/emoji 标签与画布文本**：tag 规范化不得破坏 emoji 代理对与中文，canvas 分享图文本用 CJK 字体栈 fallback → Task 3（B-10）文本断言、Task 6（B-12）tag 断言。
3. **localStorage JSON 损坏**：EQ 预设、可视化模式、智能歌单规则、悬浮窗位置的读取全部 try/catch 回落默认值，损坏输入不得抛错 → Task 1/2/4/5 各断言一次。
4. **歌词时间戳漂移**：悬浮歌词每个 tick 用 `audio.currentTime` 与行时间全量比较定位，不做增量推进；seek 后一个 tick 内纠正 → Task 4（B-14）。
5. **canvas 导出的移动端内存**：分享画布不入 DOM、用后置 null、`createObjectURL` 用后 revoke、尺寸封顶 1080×1440 → Task 3（B-10）断言 canvas 未挂到 document。

## File Structure

| 文件 | 动作 | 职责 |
|---|---|---|
| `web/templates/index.html` | Modify | `#playerMorePop` 追加 EQ 控件与悬浮歌词开关；新增 `#floatLyric`、`#noteTagPanel`、`#tagFilterRow`、`#smartRow`、收藏/歌单头部分享按钮 |
| `static/css/style.css` | Modify | viz 模式提示、EQ 滑杆、悬浮歌词窗、笔记/标签面板、智能歌单 chips、分享按钮样式（含 <768px 适配） |
| `static/js/app.v8.js` | Modify | F10 `drawViz` 多模式；F4 共享音频图插 BiquadFilterNode 链；新增对外 `window.musicViz`/`window.musicEq`（ASCII 锚点） |
| `static/js/ui.v2.js` | Modify | F10/F4 的 UI 绑定 + B-10/B-14/F5/B-12 全部交互；songMenu 借既有 `.menu-item[data-action]` 机制加 `note-tag` 动作 |
| `core/database.py` | Modify（仅 Task 6） | init_db 追加 song_notes/song_tags 两表 + 6 个 CRUD 函数 |
| `routes/my.py` | Modify（仅 Task 6） | /api/my/notes 与 /api/my/tags 各 GET/POST/DELETE 共 6 端点 |
| `tests/frontend/run.js` | Modify | 新增组：viz2 / eq / share / flyric / smart / notetag |
| `tests/test_notes_tags.py` | Create（仅 Task 6） | 笔记/标签 pytest（设备隔离、CJK/emoji、幂等、400 路径） |

---

### Task 1: 可视化新样式（F10）

**Files:**
- Modify: `static/js/app.v8.js`（`drawViz` 按 mode 分支；新增 `window.musicViz`）
- Modify: `static/js/ui.v2.js`（#vizCanvas 点击循环模式绑定）
- Modify: `web/templates/index.html`（#vizCanvas 补 aria-label/cursor；位置沿用 Phase 1 已移入 playerBar 的可切换层）
- Modify: `tests/frontend/run.js`（新增 `viz2` 组）

**Interfaces:**
- Consumes: 既有共享音频图 `analyser`（app.v8.js ~2009 行区域）、`#vizCanvas`、AUDIO_STUB
- Produces: `window.musicViz = { setVizMode(mode), getVizMode() }`；mode ∈ `'bars'|'wave'|'ring'|'particle'`；持久化 localStorage `music_viz_mode`；点击 #vizCanvas 按上序循环切换

- [ ] **Step 1: 写 viz2 组（先红）**：`musicViz.setVizMode('wave')` → `getVizMode()==='wave'` 且 localStorage 写入；`'ring'`/`'particle'` 同理；`setVizMode('nope')` → 回落 `'bars'` 且不抛错；预置损坏 `music_viz_mode='{oops'` 后 reload → 回落 `'bars'` 无异常；连续点击 #vizCanvas 4 次 → getVizMode 回到初值。
- [ ] **Step 2: 跑 `node tests/frontend/run.js viz2` 确认 FAIL**
- [ ] **Step 3: 实现**：wave=`getByteTimeDomainData` 折线、ring=频率数据绕圆心、particle=峰值点带速度/衰减；analyser 为 null（图未建）时仅清屏复用现状；模式状态与持久化收在 app.v8.js，UI 只调 `musicViz`。
- [ ] **Step 4: 全量 run.js + `node --check` + pytest**
- [ ] **Step 5: Commit** `feat(viz): wave/ring/particle modes on shared analyser canvas`

### Task 2: 均衡器 EQ（F4）

**Files:**
- Modify: `static/js/app.v8.js`（建图处串入 3 段 BiquadFilterNode；新增 `window.musicEq`）
- Modify: `static/js/ui.v2.js`（EQ 控件绑定；localStorage `music_eq`）
- Modify: `web/templates/index.html`（`#playerMorePop` 内加 `#eqPreset` select、`#eqLow/#eqMid/#eqHigh` 滑杆、`#eqReset`）
- Modify: `tests/frontend/run.js`（新增 `eq` 组）

**Interfaces:**
- Consumes: 既有共享音频图（`audioCtx/audioGainNode/analyser`，ASCII 锚点 `function ensureAudioGraph` 区域）；`#playerMorePop`（Phase 1 Task 1）
- Produces: `window.musicEq = { setPreset(name), setBand(band, gainDb), getBands(), reset() }`；bands=`{low,mid,high}` 各 -12..+12 dB（越界 clamp）；预设 `流行/古典/人声/低音增强/自定义`（自定义=flat 起点）；图内链路变为 `source → eq3 → gain → analyser → destination`
- JSON（localStorage `music_eq`）: `{"preset":"pop","low":4,"mid":-1,"high":2}`

- [ ] **Step 1: 写 eq 组（先红）**：`setPreset('vocal')` → `getBands()` 与预设表一致；`setBand('low', 8)` → preset 变 `'custom'`；`setBand('low', 99)` → clamp 为 12；stub `window.AudioContext=undefined` 后 `setPreset/setBand` 不抛错且 localStorage 照写（no-op 静默）；损坏 `music_eq='{x'` reload → 回 flat 无异常；`#eqPreset` 含 5 个 option 且有 aria-label。
- [ ] **Step 2: 跑 `node tests/frontend/run.js eq` 确认 FAIL**
- [ ] **Step 3: 实现**：三只 BiquadFilterNode（lowshelf/peaking/highshelf，frequency 200/1000/4000）在建图时串入、图已存在时补插；无 AudioContext 只写 localStorage，建图时读回应用。
- [ ] **Step 4: 全量 run.js（重点 `b6-gain`/`b6-abloop`/`b6-fade` 等音频图组不回归）+ `node --check` + pytest**
- [ ] **Step 5: Commit** `feat(eq): 3-band biquad EQ in shared audio graph with presets`

### Task 3: 分享与导出（B-10，纯前端）

**Files:**
- Modify: `static/js/ui.v2.js`（`UIv2.exportText(songs)`、`UIv2.shareImage(songs, title)`）
- Modify: `web/templates/index.html`（收藏视图与歌单详情头部加 `#exportTextBtn`、`#shareImgBtn`）
- Modify: `static/css/style.css`（按钮样式）
- Modify: `tests/frontend/run.js`（新增 `share` 组）

**Interfaces:**
- Consumes: 当前列表数据（renderSongs 所用 song 数组 `{title, artist, cover_url, ...}`）；既有 `exportM3U`（语义不动）
- Produces: `UIv2.exportText(songs): string` —— 每行 `歌名 - 歌手`，无歌手时只有歌名；剪贴板 `navigator.clipboard.writeText` 优先，失败回退下载 .txt。`UIv2.shareImage(songs, title): Promise<Blob>` —— canvas 1080×1440 封面拼图（≤9 格）+ 标题 + CJK 字体栈；`navigator.canShare({files})` 为真走 `navigator.share`，否则 `toBlob` 下载 `分享图.png`；封面加载失败画色块占位不阻塞

- [ ] **Step 1: 写 share 组（先红）**：`exportText([{title:'晴天',artist:'周杰伦'},{title:'ночь',artist:''}])` 返回 `'晴天 - 周杰伦\nночь'`（CJK/西里尔原样）且 clipboard mock 收到该串；`shareImage` 用 4 张 1×1 dataURL 封面 + 标题'我的收藏' → 返回 Blob 且 size>0、document 未新增 canvas、`createObjectURL` 对应的 `revokeObjectURL` 已被调；mock `navigator.canShare` 为真 → `navigator.share` 被调且 `files[0].name` 含 'png'；canShare 缺席 → 走下载分支（`a.download==='分享图.png'`）。
- [ ] **Step 2: 跑 `node tests/frontend/run.js share` 确认 FAIL**
- [ ] **Step 3: 实现**（画布 `createElement` 后不入 DOM，导出完成置 null；文本导出按钮 title 标注"复制/下载"）
- [ ] **Step 4: 全量 run.js + pytest**
- [ ] **Step 5: Commit** `feat(share): text export + canvas share image + Web Share API fallback`

### Task 4: 应用内悬浮歌词（B-14，非 OS 级）

**Files:**
- Modify: `static/js/ui.v2.js`（`UIv2.toggleFloatLyric()`、`UIv2._flyricTick()`）
- Modify: `web/templates/index.html`（`#playerMorePop` 加 `#floatLyricBtn`；页面尾部加 `#floatLyric` 骨架）
- Modify: `static/css/style.css`（悬浮窗：fixed、z-index 高于弹层、半透明底、圆角；<768px 同样可用且不挡 npSheet）
- Modify: `tests/frontend/run.js`（新增 `flyric` 组）

**Interfaces:**
- Consumes: `GET /api/lyrics?song_id=&platform=`（app.v8.js 歌词同端点，返回 `{success, lyrics:[{time,text}]}`）；`state.queue[state.currentIndex]`；`audio.currentTime`（AUDIO_STUB）
- Produces: `UIv2.toggleFloatLyric()` —— 开：拉歌词 + setInterval 250ms tick；关：clearInterval 并隐藏。`#floatLyric` 显示当前对齐行文本（无歌词显示"暂无歌词"）；pointer 事件拖动，位置存 localStorage `music_flyric_pos`，load 时 clamp 回视口内

- [ ] **Step 1: 写 flyric 组（先红）**：按 run.js 现有 mock 方式预置 /api/lyrics 响应 → `toggleFloatLyric()` 后 `#floatLyric` 可见；AUDIO_STUB `currentTime=42.3` → 手动调 `UIv2._flyricTick()` → 窗内文本 = time∈[40,45) 行；把 currentTime 拨到 100 再 tick → 文本即时变化（验证无增量漂移）；pointerdown/move/up 拖动 → `style.left/top` 变化且 localStorage 持久化；预置越界 `{left:9999}` 后 reload → 位置 clamp 回视口内；再 toggle → 隐藏且 timer 清空。
- [ ] **Step 2: 跑 `node tests/frontend/run.js flyric` 确认 FAIL**
- [ ] **Step 3: 实现**（歌词请求失败静默重试一次不弹 toast；拖动用 `setPointerCapture`；切歌时复用同一 timer 重新拉词）
- [ ] **Step 4: 全量 run.js + pytest**
- [ ] **Step 5: Commit** `feat(lyrics): draggable in-app floating lyric window synced to current line`

### Task 5: 智能播放列表（F5，零后端）

**Files:**
- Modify: `static/js/ui.v2.js`（`UIv2.initSmart()`、`UIv2.buildSmart(ruleId)`）
- Modify: `web/templates/index.html`（侧栏"我的音乐"组加 `.quick-link[data-view="smart"]`；`#mainContent` 内 `#smartRow` 规则 chips）
- Modify: `static/css/style.css`（chips 样式）
- Modify: `tests/frontend/run.js`（新增 `smart` 组）

**Interfaces:**
- Consumes: `GET /api/my/music` → `{top:[{id,title,artist,cover_url,plays}], recent:[...含 last_played], top_artists:[{artist,plays}]}`；`GET /api/my/stats/summary` → `{trends:{d7},...}`；`GET /api/favorites`（既有端点）；渲染走既有 `renderSongs`
- Produces: 规则 3 条 —— `recent7`：recent 中 last_played 距今 ≤7 天，按 plays 降序，≤30 首；`artist`：取 top_artists 前 3 生成 chips，点 chip → top+recent 中该 artist 全部歌曲；`fav-unplayed`：收藏中在 play_stats 无播放记录的歌。选中规则存 localStorage `music_smart_rule`；生成列表只读展示，行内按钮沿用。
- **零后端决定：否（不新增端点）** —— 三条规则全部可由既有三端点在客户端拼出，数据为设备本桶 ≤100 行，无聚合压力。

- [ ] **Step 1: 写 smart 组（先红）**：sqlite 预置 play_stats（1 行 3 天前、1 行 30 天前，模式照 continue/downloads 组）+ favorites 预置 1 首无播放记录的歌 → 进 smart 视图：`buildSmart('recent7')` 只渲染 3 天前那首；`buildSmart('fav-unplayed')` 渲染收藏那首；`buildSmart('artist')` 出 top_artists chips 且点击后列表全为该 artist；损坏 `music_smart_rule='{x'` → 回落 `'recent7'` 不抛错；切规则后 localStorage 更新。
- [ ] **Step 2: 跑 `node tests/frontend/run.js smart` 确认 FAIL**
- [ ] **Step 3: 实现**（last_played 为 ISO 串直接与 `Date.now()-7d` 比较；favorites 响应本任务内缓存复用）
- [ ] **Step 4: 全量 run.js + pytest**
- [ ] **Step 5: Commit** `feat(smart): rule-based smart playlists from existing stats endpoints`

### Task 6: 笔记与标签（B-12，唯一后端任务）

**Files:**
- Create: `tests/test_notes_tags.py`
- Modify: `core/database.py`（init_db 追加两表；新增 6 个 CRUD 函数）
- Modify: `routes/my.py`（6 端点）
- Modify: `web/templates/index.html`（`#noteTagPanel` 弹层 + "我的音乐"视图 `#tagFilterRow`）
- Modify: `static/js/ui.v2.js`（songMenu 加 `.menu-item[data-action="note-tag"]`；`UIv2.openNoteTag(song)`、`UIv2.applyTagFilter(tag)`）
- Modify: `tests/frontend/run.js`（新增 `notetag` 组）

**Interfaces:**
- 表（init_db `CREATE TABLE IF NOT EXISTS`，模式照 downloads 表）:
  - `song_notes(device_id TEXT DEFAULT 'default', song_id TEXT, note TEXT, updated_at TEXT, PRIMARY KEY(device_id, song_id))`
  - `song_tags(device_id TEXT DEFAULT 'default', song_id TEXT, tag TEXT, PRIMARY KEY(device_id, song_id, tag))`
- 端点（routes/my.py，皆走 `_check_rate_limit()` + `_get_user_id_from_request()`，缺 song_id 或类型非法 → 400 `{"error":…}`）:
  - `GET /api/my/notes?song_id=` → `{"notes":[{"song_id","note","updated_at"}]}`；缺 song_id → 本设备全量
  - `POST /api/my/notes` body `{"song_id":"netease_1","note":"…"}` → upsert → `{"success":true,"note":{...}}`
  - `DELETE /api/my/notes?song_id=` → `{"success":true}`（不存在也 success）
  - `GET /api/my/tags[?song_id=]` → `{"tags":[{"tag","count","song_ids":[…]}]}`；带 song_id → 单曲 `{"tags":[…]}`；tag 规范化：strip+空白折叠、≤32 字符、空 → 400（emoji/CJK 原样保留）
  - `POST /api/my/tags` body `{"song_id","tag"}` → `{"success":true,"tags":[…]}`（重复幂等）；`DELETE /api/my/tags?song_id=&tag=` → `{"success":true}`
- 前端：⋯ 菜单 `note-tag` → `#noteTagPanel`（note textarea + tag chips 输入，回车添加）；`#tagFilterRow` 选中 tag 后列表仅剩命中 song_ids 的歌。

- [ ] **Step 1: pytest（先红）** tests/test_notes_tags.py：`test_note_upsert_get_delete`（两次 POST 覆盖、updated_at 变化、CJK 保留）、`test_note_missing_song_id_400`、`test_tags_add_list_delete_count`（song_ids 映射正确）、`test_tag_normalize_and_400`（纯空格 tag 400；emoji tag 正常存取）、`test_device_isolation`（X-Device-Id A/B 互不可见）。跑 `pytest tests/test_notes_tags.py -q` 确认 FAIL。
- [ ] **Step 2: 实现后端**：database.py 两表 + `upsert_note/get_notes/delete_note/add_tag/remove_tag/list_tags`；my.py 6 端点按蓝图模式。跑 `pytest tests/test_notes_tags.py -q` 确认 PASS。
- [ ] **Step 3: 写 run.js notetag 组（先红）**：songMenu 出现 `note-tag` 项；`openNoteTag(song)` 提交 note 后面板回显；添加 tag '粤语' 后 chip 出现；`#tagFilterRow` 点 '粤语' → renderSongs 输出仅剩命中歌。
- [ ] **Step 4: 实现前端，跑全量 run.js + pytest 全绿**
- [ ] **Step 5: Commit** `feat(notes-tags): song notes and tags — tables, CRUD endpoints, editor UI, tag filter`
