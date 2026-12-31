# v2.0.0 Phase 1：UI 整页重写 + P0 功能 + 移动端适配 实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 按深色极简设计重写整个前端布局（顶栏搜索 / 220px 纯导航侧栏 / 全宽底部播放条 / SVG 图标），上线 P0 功能（⋯菜单、队列面板、快捷键、继续听、封面模糊背景、播完停止、迷你播放器），移动端 375px 达到硬性验收标准。

**Architecture:** HTML 结构重排 + `style.css` 全新 token 化重写；`app.v8.js` 尽量不动（所有现有元素 id 保留），新交互全部放新文件 `static/js/ui.v2.js`（事件委托，加载于 app.v8.js 之后）；`tests/frontend/run.js` 受布局影响的组同步改写并新增功能组与 375px 移动组。

**Tech Stack:** 原生 HTML/CSS/JS（无构建链）、Flask 静态托管、CDP 真浏览器测试（Node >= 22）。

**Spec:** `docs/superpowers/specs/2026-12-30-v2-ui-rewrite-and-features-design.md`（另读 `2026-12-26-ui-redesign-and-roadmap-proposal.md` 第二节视觉规范）

## Global Constraints

- 所有现有元素 id 一律保留（`btnPlay`/`searchBox`/`songList`/`vizCanvas` 等全部沿用）；新增元素用新 id。`.quick-link[data-view]`、`.song-card`、`.action-btn` 等 class 名被测试依赖，改动前先查 `tests/frontend/run.js`。
- `app.v8.js`（2100+ 行）含 GBK 乱码注释：任何编辑用**纯 ASCII 锚点**（函数名/变量名/英文代码行）；每次改完 `node --check static/js/app.v8.js`。
- 测试基线每任务全绿才准提交：`python -m pytest tests/ -q -m "not live"`（当前 203 passed）+ `node tests/frontend/run.js`。允许改写断言与新增组，**不允许删除组**。
- 图标按钮一律内联 SVG sprite（`<svg class="ic"><use href="#i-play"/></svg>`，sprite 集中放 index.html 顶部 `display:none` 的 `<svg>` 里）+ `aria-label`/`title`；不用 emoji。
- 可点目标 ≥44×44px；375px 视口无横向滚动。
- 不动：`启动服务.bat`（GBK）、音源层、下载后端、`music-desktop.spec`、`release.yml`。
- 移动端优先用 CSS 断点（<768px），JS 仅抽屉/底部面板开关。

## Review Focus

1. **移动端 375px 溢出**：任何视图不得出现横向滚动、控件不得小于 44px → Task 7 `mobile` 组断言 `document.documentElement.scrollWidth <= 375`。
2. **SVG 替换破坏按钮语义**：图标按钮必须有 `aria-label` 或 `title`，测试不能再依赖 textContent 判断图标 → Task 1 重写 init 组断言。
3. **app.v8.js 乱码区编辑静默失败**：锚点必须 ASCII，改完必跑 `node --check` → 每个触碰它的任务的验证步骤。
4. **播放器控件移位后事件绑定丢失**：v8 直绑 `getElementById` 的控件（progressBar/volumeSlider/btnPlay…）id 不变即不丢；新弹层内控件（倍速/睡眠/AB/增益）移位后必须复测 `b6-*` 四组全绿 → Task 1、Task 6 验证步骤。
5. **HTML5 拖拽在触屏不触发**：队列排序除 draggable 外必须有按钮上下移 fallback → Task 3 断言。

---

## File Structure

| 文件 | 动作 | 职责 |
|---|---|---|
| `web/templates/index.html` | 重排 | 新骨架：topbar / sidebar / main / playerBar / 弹层（songMenu、settingsPop、playerMorePop、npSheet）+ SVG sprite |
| `static/css/style.css` | 全重写 | design token（:root 变量，深浅两套）+ 桌面/移动布局 + 组件样式；删除 `style_server.css`、`static/payment_qr/` |
| `static/js/ui.v2.js` | 新建 | P0 新交互：歌曲 ⋯ 菜单、队列面板（增删/排序/插播）、快捷键、继续听、模糊背景、迷你模式、抽屉与全屏播放页开关。对外 `window.UIv2 = {...}` |
| `static/js/app.v8.js` | 小改 | 睡眠定时新档（F11）、队列数据暴露（state.queue 已有，加 insertNext 钩子）、继续听数据接入、删除死引用（用户区）。其余不动 |
| `tests/frontend/cdp.js` | 小改 | 支持 `CDP_VW`/`CDP_VH` 环境变量 → `Emulation.setDeviceMetricsOverride`（供 375px 组） |
| `tests/frontend/run.js` | 改写+新增 | 改：init/views/schedule/dl-vis/nedl/player；新增：songmenu/gridlist/queue/continue/kbd/sleep/mini/mobile |

---

### Task 1: 新布局骨架 + token 化 CSS + 删「本机数据」

**Files:**
- Modify: `web/templates/index.html`（整页重排）
- Modify: `static/css/style.css`（全重写；删 `static/css/style_server.css`、`static/payment_qr/`）
- Modify: `static/js/app.v8.js`（仅删用户区死引用，若有）
- Modify: `tests/frontend/run.js`（init/views 两组断言改写）

**Interfaces:**
- Produces（后续任务依赖的骨架 id/class）：
  - 布局：`#topbar`（内含 `#menuBtn`、logo、`#searchBox`+`#searchSuggest`、`#settingsBtn`）、`#sidebar`（`.nav-group > .quick-link[data-view]`）、`#mainContent`（`#viewHead` 内含 `#sectionTitle`、`#multiSelectToggle`、新增 `#viewToggleGrid`）、`#playerBar`（底部全宽）
  - 弹层：`#settingsPop`（含 themeBtnDark/Light/System、`[data-accent]` 色板、`#sourceToggles`、`.sched-section` 定时播放）、`#playerMorePop`（低频控件：btnMode/btnSpeed/btnSleep/btnLyrics/btnABLoop/abLoopBar/gainSlider/gainLabel）
  - 播放条常驻区：nowCover/eqBars/nowTitle/nowArtist/progressBar/currentTime/duration/btnPrev/btnPlay/btnNext/volumeSlider + 新增 `#moreBtn`（开 playerMorePop）、`#miniToggle`、`#npExpand`
  - 删除：`.user-section`（本机数据块）、`.player-capsule`/`.player-panels`/`.panel-switcher`（滑动面板机制；`switchPlayerPanel()` 函数保留改为封面点击切换 viz，vizPanel/vizCanvas 全部 id 保留并移入 playerBar 的可切换层）
- app.v8.js 对外已有：`switchView/switchPlayerPanel/renderSongs/playSong/state.queue`

- [ ] **Step 1: 改写 init/views 组断言（先红）**

  init 组改为断言：`ids` 清单不变（同现有 16 个 id）+ 新增 `['topbar','sidebar','playerBar','moreBtn','settingsBtn']` 无 missing；`btnPlay` 断言从 `textContent === '▶'` 改为 `btnPlay.querySelector('use') && btnPlay.getAttribute('aria-label')`；`modeBtn` 断言改 `aria-label` 非空。
  views 组不变（`.quick-link[data-view]` 保留）。

- [ ] **Step 2: 跑 `node tests/frontend/run.js init views` 确认 FAIL**（旧页面无 topbar）

- [ ] **Step 3: 重排 index.html + 重写 style.css**

  按 File Structure 的骨架与 spec 第五节 token 表落地：`#0b0b0d/#141416/#232326/#f4f4f5/#a1a1aa`、强调 `#22c55e`、圆角 8/12px、字号 12/13/14/16/20/28、系统字体栈；浅色模式为完整 `[data-theme="light"]` token 集（无 `!important`）。删除 `.user-section`、style_server.css、payment_qr/；侧栏分组：发现（搜索/每日推荐）、我的音乐（收藏/歌单/下载记录）。

- [ ] **Step 4: 跑 `node tests/frontend/run.js` 全量**（此时只更新 init/views，其余组允许受影响？——不允许：player/dl 等组依赖的 id 都在，只有 panel 切换相关的无测试。预期全绿）
  预期：PASS。若 `schedule` 组红（`.sched-section` 移入 settingsPop 后 display:none 不影响 querySelector），修断言不改结构。

- [ ] **Step 5: `node --check static/js/app.v8.js` + pytest 全量 + commit**

  ```bash
  git add -A web/templates/index.html static/css static/js/app.v8.js tests/frontend/run.js
  git commit -m "feat(ui): v2 dark-minimal layout skeleton, design tokens, drop local-data badge"
  ```

### Task 2: 歌曲列表改造：⋯菜单（F2）+ 网格/列表双模式

**Files:**
- Modify: `static/js/app.v8.js`（`renderSongs`：行内只留 播放/收藏/⋯ 三按钮 + `data-song-idx`；`window.downloadSong` 等函数保留）
- Create: `static/js/ui.v2.js`（`UIv2.openSongMenu(song, anchor)`：菜单项 下载MP3/下载MP4/歌曲信息/加入歌单/插入下一首；桌面锚定弹层，移动端底部动作面板；`UIv2.toggleGrid()`）
- Modify: `web/templates/index.html`（`#songMenu` 骨架 + `#viewToggleGrid` 绑定）
- Modify: `tests/frontend/run.js`（改写 `dl-vis`/`nedl` 组；新增 `songmenu`/`gridlist` 组）

**Interfaces:**
- Consumes: Task 1 的 `#songMenu` 骨架、`.song-card`
- Produces: `UIv2.openSongMenu(song, anchor)`、`UIv2.closeSongMenu()`、`UIv2.toggleGrid()`；`.song-menu-btn`（行内第三按钮）、`.menu-item[data-action]`（值：`download-mp3`/`download-mp4`/`info`/`insert-next`/`playlist`）；`#songList.grid` 为网格模式

- [ ] **Step 1: 写 songmenu/gridlist 组 + 改写 dl-vis/nedl（先红）**

  songmenu 组：`renderSongs([NETEASE_SONG, BILIBILI_SONG])` → 每卡有 `.song-menu-btn`；点开后 `#songMenu` 内 `.menu-item[data-action="download-mp3"]` 对 netease 存在、`download-mp4` 不存在、对 bilibili 两者存在（原 dl-vis 语义平移到菜单）；`info` 项点击后 `#songInfoPanel` 可见。
  dl-vis/nedl 组中"卡片 MP3/MP4 按钮"断言全部改为菜单项断言；`nedl` 的 `_doDownload` 直调与 URL 断言保留。
  gridlist 组：`UIv2.toggleGrid()` → `#songList` 含 `grid` class 且 localStorage `music_view_mode === 'grid'`；再切回列表断言反转。

- [ ] **Step 2: 跑 `node tests/frontend/run.js songmenu gridlist dl-vis nedl` 确认 FAIL**

- [ ] **Step 3: 实现 renderSongs 改造 + ui.v2.js 菜单与网格切换**

  菜单动作分发：`download-mp3/mp4` → 既有 `window.downloadSong(song, type)`；`info` → 既有 `showSongInfo(song)`；`insert-next` → Task 3 的 `UIv2.insertNext`（本任务先留空实现，Task 3 接管）。

- [ ] **Step 4: 跑 `node tests/frontend/run.js` 全量 + `node --check` 两个 js + pytest 全量**

- [ ] **Step 5: Commit** `feat(ui): per-song overflow menu + grid/list view toggle`

### Task 3: 播放队列面板（F1）

**Files:**
- Modify: `web/templates/index.html`（`#queuePanel` 改为右侧滑出正式面板：头部 + `#queueList`）
- Modify: `static/js/ui.v2.js`（`UIv2.toggleQueue()`、`renderQueue()`、`insertNext(song)`、`removeQueued(i)`、`moveQueued(from,to)`；桌面 draggable + 移动端 ↑↓ 按钮 fallback）
- Modify: `static/js/app.v8.js`（ASCII 锚点：`playNext/playPrev` 后调用 `UIv2.renderQueue()`；暴露 `state`）
- Modify: `tests/frontend/run.js`（新增 `queue` 组）

**Interfaces:**
- Consumes: `app.v8.js` 的 `state.queue`（数组，元素为 song 对象）、`state.currentIndex`、`playAtIndex(i)`
- Produces: `UIv2.toggleQueue()`、`UIv2.renderQueue()`、`UIv2.insertNext(song)`（插到 currentIndex+1）、`.queue-item[data-idx]`、`[data-queue-up]/[data-queue-down]/[data-queue-remove]`

- [ ] **Step 1: 写 queue 组（先红）**：向 `state.queue` push 3 首歌 → `UIv2.toggleQueue()` 后 `#queuePanel.open` 且 3 个 `.queue-item`；`removeQueued(1)` 后剩 2；`moveQueued(1,0)` 后首项 title 变化；`insertNext(song)` 落在 currentIndex+1。
- [ ] **Step 2: 跑 `node tests/frontend/run.js queue` 确认 FAIL**
- [ ] **Step 3: 实现**（渲染 + 排序 + 拖拽 dataTransfer + 触屏按钮）
- [ ] **Step 4: 全量 run.js + node --check + pytest**
- [ ] **Step 5: Commit** `feat(player): visible play queue with reorder/remove/insert-next`

### Task 4: 继续听（F7）+ 封面模糊背景（F8）

**Files:**
- Create/Modify: `static/js/ui.v2.js`（`UIv2.initContinue()`、`UIv2.applyBgBlur(song)`）
- Modify: `web/templates/index.html`（`#continueRow`（search 视图顶部）、`#bgBlur`（fixed 模糊层））
- Modify: `static/js/app.v8.js`（ASCII 锚点：`playSong` 成功后调 `UIv2.applyBgBlur`；`switchView('search')` 时若未渲染过则调 `initContinue`）
- Modify: `tests/frontend/run.js`（新增 `continue` 组）

**Interfaces:**
- Consumes: `GET /api/my/music` → `{recent: [{id,title,artist,cover_url,platform,_bvid?}], top_artists: [{artist,plays}], top: [...]}`（已有端点，零后端改动）
- Produces: `#continueRow`（"继续上次"第一首 + "常听歌手"标签点击即搜该歌手）；`#bgBlur` 背景图为当前封面（无封面时透明）

- [ ] **Step 1: 写 continue 组（先红）**：用 sqlite 直接预置 `play_stats`（模式同 downloads 组：临时库路径写 3 行含 title/artist/cover_url/user_id='default'）→ 页面加载后 `#continueRow` 显示"继续上次"及 recent[0].title；点击后 `#nowTitle` 变化。`UIv2.applyBgBlur({cover_url:'x'})` → `#bgBlur.style.backgroundImage` 含 'x'。
- [ ] **Step 2: 跑 `node tests/frontend/run.js continue` 确认 FAIL**
- [ ] **Step 3: 实现**（fetch /api/my/music 渲染；封面经既有 `fixCoverUrl`）
- [ ] **Step 4: 全量 run.js + node --check + pytest**
- [ ] **Step 5: Commit** `feat(ui): continue-listening row + ambient cover blur`

### Task 5: 键盘快捷键（F3）

**Files:**
- Modify: `static/js/ui.v2.js`（`UIv2.initShortcuts()`：space/←→/↑↓/N/P/L/F；`e.target` 为 input/textarea/select 或 `isContentEditable` 时跳过；space 阻止默认滚动）
- Modify: `tests/frontend/run.js`（新增 `kbd` 组）

**Interfaces:**
- Consumes: `app.v8.js` 的 `togglePlay/playNext/playPrev/toggleLyricsPanel/toggleFavorite`、当前歌曲（`state.queue[state.currentIndex]`）
- Produces: `UIv2.initShortcuts()`（init 即自动执行）

- [ ] **Step 1: 写 kbd 组（先红）**：`document.body.dispatchEvent(new KeyboardEvent('keydown',{key:' ',...}))`（用 AUDIO_STUB）→ paused 翻转；`ArrowRight` → currentTime +10；`n` → nexttrack 效果（观察 audio src 或 toast）；焦点在 `#searchBox` 时按 space **不**触发播放。
- [ ] **Step 2: 跑 `node tests/frontend/run.js kbd` 确认 FAIL**
- [ ] **Step 3: 实现**（keydown 委托在 document 上；重复触发 keydown 的自动重复 key `e.repeat` 跳过 space）
- [ ] **Step 4: 全量 run.js + pytest**
- [ ] **Step 5: Commit** `feat(player): keyboard shortcuts (space/arrows/n/p/l/f)`

### Task 6: 睡眠定时"播完停止"（F11）+ 迷你播放器（B-13）

**Files:**
- Modify: `static/js/app.v8.js`（ASCII 锚点改 `cycleSleepTimer/setSleepTimer`：档位循环 [关,15,30,45,60,播完当前曲]；`after-track` 模式存 localStorage `music_sleep_mode`，在既有 ended 处理处先检查该模式：命中则停止播放并清除，不走 playNext）
- Modify: `static/js/ui.v2.js`（`UIv2.toggleMini()`：`#playerBar` 加 `compact` class → CSS 收起为封面+标题+上一首/播放/下一首一条，其余控件 display:none；状态存 localStorage `music_mini`，加载时恢复）
- Modify: `web/templates/index.html`（`#miniToggle` 已在 Task 1；确认即可）
- Modify: `tests/frontend/run.js`（新增 `sleep` 组；`player` 组倍速断言不变）

**Interfaces:**
- Consumes: 既有 `setSleepTimer(minutes)`、AUDIO_STUB 的 `window.__stub.ended()`
- Produces: sleep 档位含 `after-track`（toast 文案含"播完当前"）；`UIv2.toggleMini()` ↔ `#playerBar.compact`

- [ ] **Step 1: 写 sleep 组（先红）**：`btnSleep` 连点 6 次遍历档位，第 6 次 toast 含"播完"；置 `after-track` 后 `window.__stub.ended()` → audio paused 且 localStorage 已清除、未触发下一首（观察 `#nowTitle` 不变）。mini：`toggleMini()` → `#playerBar` 含 compact 且 localStorage 写入；再调还原。
- [ ] **Step 2: 跑 `node tests/frontend/run.js sleep player b6-fade` 确认 FAIL（仅 sleep 新断言）**
- [ ] **Step 3: 实现**（注意：ended 处理在 v8 里既有逻辑之后插入 after-track 检查，锚点用 `function playNext`）
- [ ] **Step 4: 全量 run.js + node --check + pytest**
- [ ] **Step 5: Commit** `feat(player): stop-after-current-track sleep mode + mini player`

### Task 7: 移动端适配（硬性验收）

**Files:**
- Modify: `static/css/style.css`（<768px 断点：侧栏变抽屉 `#sidebar.open`、顶栏只留 Logo+搜索图标+汉堡、`#songMenu`/`#playerMorePop`/`#settingsPop` 变底部动作面板、歌曲行高 ≥44px、播放条可点区 ≥44px、`#viewHead` 不换行溢出省略）
- Modify: `static/js/ui.v2.js`（`UIv2.toggleDrawer()`、`UIv2.openNpSheet()/closeNpSheet()`：`#npSheet` 全屏"正在播放"页 = `#npExpand` 上滑展开/下滑关闭，内含大封面+歌词（`#lyricsContent` 移动端克隆显示））
- Modify: `web/templates/index.html`（`#npSheet` 骨架 + `#menuBtn`/`#npExpand` 绑定）
- Modify: `tests/frontend/cdp.js`（读后小改：支持 `CDP_VW`/`CDP_VH` 环境变量 → `Emulation.setDeviceMetricsOverride`）
- Modify: `tests/frontend/run.js`（新增 `mobile` 组，运行时设 `process.env.CDP_VW='375'; CDP_VH='667'`）

**Interfaces:**
- Consumes: Task 1 全部骨架 id；`switchView()`（抽屉内点导航后应自动收起抽屉——在 ui.v2.js 里给 `.quick-link` 加委托）
- Produces: `UIv2.toggleDrawer/openNpSheet/closeNpSheet`；375px 下 `document.documentElement.scrollWidth <= 375`

- [ ] **Step 1: 改 cdp.js + 写 mobile 组（先红）**
  cdp.js：启动页面前若 `process.env.CDP_VW` 存在则发 `Emulation.setDeviceMetricsOverride {width:+CDP_VW, height:+CDP_VH, deviceScaleFactor:2, mobile:true}`（先读文件找 CDP 会话建立处）。
  mobile 组断言：375px 下五个视图（search/favorites/mymusic/playlists/recommend）`scrollWidth <= 375`；`#menuBtn` 可见且点击后 `#sidebar.open`；点一个 `.quick-link` 后抽屉自动收起；`#npExpand` 点击后 `#npSheet` 可见且含 `#npTitle`；渲染 3 张卡后每张卡的高度 ≥ 44；`.quick-link` 高度 ≥ 44。
- [ ] **Step 2: 跑 `node tests/frontend/run.js mobile` 确认 FAIL**
- [ ] **Step 3: 实现断点 CSS + 抽屉/全屏播放页 JS**
- [ ] **Step 4: 桌面全量 run.js（确认桌面组不回归）+ mobile 组 + pytest**
- [ ] **Step 5: Commit** `feat(ui): mobile-first adaptation: drawer nav, bottom sheets, full-screen now-playing`

### Task 8: 收尾回归 + 文档 + 推送

- [ ] **Step 1: 全量回归**：`python -m pytest tests/ -q -m "not live"` + `node tests/frontend/run.js`（全部组含新增 7 组）全绿；`node --check` 三个 js。
- [ ] **Step 2: 本机打包冒烟**：`pyinstaller --noconfirm music-desktop.spec` → 运行 `dist/MusicAggregator/MusicAggregator.exe` → curl 首页 200 + `/api/capabilities` → 确认新 UI 在 WebView 正常 + 375px 小窗口无溢出 → 清理 dist/build。
- [ ] **Step 3: 更新账本** `.superpowers/sdd/2026-12-26-source-provider/progress.md`（Phase 1 记录）+ 需要则更新 README 界面描述。
- [ ] **Step 4: Commit + push**（网络不通则后台重试，不阻塞）：`git commit -m "feat(ui): v2 phase 1 complete — layout, P0 features, mobile adaptation"`
