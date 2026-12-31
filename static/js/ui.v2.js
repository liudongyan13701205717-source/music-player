// ui.v2.js — v2 UI 交互（加载于 app.v8.js 之后）
// Task 1 范围：设置弹层 / 播放条更多弹层的开关、A-B 控件自动展开弹层、
// 播放条封面点击在控制层与可视化层之间切换（沿用 switchPlayerPanel）。
// Task 2 范围：歌曲行内 ⋯ 菜单（openSongMenu/closeSongMenu，桌面锚定弹层 + 移动端底部动作面板）、
// 网格/列表双模式（toggleGrid + localStorage 持久化）；insert-next 留空壳待 Task 3。
// 后续任务（queue / kbd / mini / mobile）在此文件扩展。
(function () {
  'use strict';

  var POPS = ['settingsPop', 'playerMorePop'];

  function isOpen(id) {
    var p = document.getElementById(id);
    return !!p && !p.hasAttribute('hidden');
  }

  function openPop(id) {
    var p = document.getElementById(id);
    if (!p) return;
    p.removeAttribute('hidden');
    POPS.forEach(function (other) {
      if (other === id) return;
      var o = document.getElementById(other);
      if (o) o.setAttribute('hidden', '');
    });
  }

  function closePops() {
    POPS.forEach(function (id) {
      var p = document.getElementById(id);
      if (p) p.setAttribute('hidden', '');
    });
  }

  function toggleSettings(popId) {
    if (isOpen(popId)) closePops();
    else openPop(popId);
  }

  // 抽屉 / 全屏正在播放页（Task 7 移动端，函数定义在后，声明提前到委托处使用）
  function closeDrawer() {
    var sb = document.getElementById('sidebar');
    if (sb) sb.classList.remove('open');
    var bk = document.getElementById('drawerBackdrop');
    if (bk) bk.classList.remove('show');
  }
  function isDrawerOpen() {
    var sb = document.getElementById('sidebar');
    return !!sb && sb.classList.contains('open');
  }
  function closeNpSheet() {
    var sheet = document.getElementById('npSheet');
    // 从未打开 / 已关闭：完全 no-op（Escape 不得误关用户自己开着的歌词面板）
    if (!sheet || sheet.hasAttribute('hidden')) return;
    sheet.setAttribute('hidden', '');
    if (_npSyncTimer) { clearInterval(_npSyncTimer); _npSyncTimer = null; }
    // 打开时我们主动拉过歌词面板：关闭时把面板恢复到打开前的状态
    if (!_npLyricsWasOpen && typeof window.toggleLyricsPanel === 'function') {
      try { window.toggleLyricsPanel(false); } catch (e) {}
    }
    _npLyricsWasOpen = false;
  }

  // 点击弹层 / 开关按钮之外的区域关闭所有弹层（含歌曲 ⋯ 菜单、队列面板）
  document.addEventListener('click', function (e) {
    if (!e.target || !e.target.closest) return;
    if (e.target.closest('#drawerBackdrop')) { closeDrawer(); return; }
    // 抽屉内点导航 → 视图切换的同时自动收起抽屉（内联 onclick 照常触发）
    if (isDrawerOpen() && e.target.closest('#sidebar .quick-link[data-view]')) closeDrawer();
    if (e.target.closest('#settingsPop, #playerMorePop, #settingsBtn, #moreBtn, #songMenu, .song-menu-btn, #queueBtn, #queuePanel, #npSheet, #npExpand')) return;
    closePops();
    closeSongMenu();
    closeQueue();
  });

  // Escape 关闭（含移动端抽屉与全屏正在播放页）
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape') {
      closePops(); closeSongMenu(); closeQueue();
      closeDrawer(); closeNpSheet();
    }
  });

  // A-B 控件（btnABLoop/btnSetA/btnSetB）点击时先展开更多弹层，
  // 再让 app.v8.js 自己的处理器运行——document 捕获阶段先于按钮上的监听器。
  document.addEventListener('click', function (e) {
    if (e.target && e.target.closest &&
        e.target.closest('#btnABLoop, #btnSetA, #btnSetB')) {
      openPop('playerMorePop');
    }
  }, true);

  function bindToggle(btnId, popId) {
    var b = document.getElementById(btnId);
    if (b) b.addEventListener('click', function () { toggleSettings(popId); });
  }
  bindToggle('settingsBtn', 'settingsPop');
  bindToggle('moreBtn', 'playerMorePop');

  // 弹层头部关闭按钮：与 Escape/点击外部一致地关闭对应弹层
  function bindPopClose(btnId, popId) {
    var c = document.getElementById(btnId);
    if (c) c.addEventListener('click', function (e) {
      e.stopPropagation();
      var p = document.getElementById(popId);
      if (p) p.setAttribute('hidden', '');
    });
  }
  bindPopClose('morePopClose', 'playerMorePop');
  bindPopClose('settingsPopClose', 'settingsPop');

  // ===== F2 歌曲行内 ⋯ 菜单 =====
  // 桌面端：锚定在 ⋯ 按钮旁的弹层；移动端（<768px）：底部动作面板（.mobile 类切换）。
  // 菜单项按音源动态重建：B站（或无平台前缀）有 MP3+MP4，网易云/咪咕仅 MP3。
  var _menuSong = null;
  var _menuAnchor = null;
  // 下载能力开关：app.v8.js 把 _downloadsEnabled 镜像到 window.__downloadsEnabled
  // （打包版 /api/capabilities downloads:false → 不渲染任何下载菜单项）
  function downloadsEnabled() {
    return window.__downloadsEnabled !== false;
  }
  var _MENU_DEFS = [
    { action: 'download-mp3', label: '下载 MP3', icon: '#i-download', test: function (s) { return downloadsEnabled() && (!s.platform || s.platform === 'bilibili' || s.platform === 'netease' || s.platform === 'migu'); } },
    { action: 'download-mp4', label: '下载 MP4', icon: '#i-download', test: function (s) { return downloadsEnabled() && (!s.platform || s.platform === 'bilibili'); } },
    { action: 'info', label: '歌曲信息', icon: '#i-info', test: function () { return true; } },
    { action: 'insert-next', label: '插入下一首', icon: '#i-next', test: function () { return true; } },
    { action: 'playlist', label: '加入歌单', icon: '#i-folder', test: function () { return true; } },
    { action: 'comments', label: '评论', icon: '#i-lyrics', test: function () { return true; } },
  ];

  function isMobileViewport() {
    return window.matchMedia('(max-width: 767px)').matches;
  }

  function closeSongMenu() {
    var menu = document.getElementById('songMenu');
    if (menu) menu.setAttribute('hidden', '');
    _menuSong = null;
    _menuAnchor = null;
  }

  function openSongMenu(song, anchor) {
    var menu = document.getElementById('songMenu');
    if (!menu || !song) return;
    // 同一个 ⋯ 按钮再点一次 → 收起
    if (!menu.hasAttribute('hidden') && anchor && anchor === _menuAnchor) {
      closeSongMenu();
      return;
    }
    _menuSong = song;
    _menuAnchor = anchor || null;
    // 按音源重建菜单项（不适用项直接不渲染）
    menu.innerHTML = '';
    _MENU_DEFS.forEach(function (def) {
      if (!def.test(song)) return;
      var item = document.createElement('button');
      item.className = 'menu-item';
      item.setAttribute('data-action', def.action);
      item.innerHTML = '<svg class="ic"><use href="' + def.icon + '"/></svg><span>' + def.label + '</span>';
      menu.appendChild(item);
    });
    // 移动端底部动作面板 / 桌面端锚定弹层
    if (isMobileViewport()) {
      menu.classList.add('mobile');
    } else {
      menu.classList.remove('mobile');
      var r = anchor && anchor.getBoundingClientRect ? anchor.getBoundingClientRect() : { right: window.innerWidth - 12, bottom: 80 };
      var left = Math.max(8, Math.min(r.right - 190, window.innerWidth - 200));
      var top = Math.min(r.bottom + 6, window.innerHeight - 240);
      menu.style.left = left + 'px';
      menu.style.top = top + 'px';
    }
    menu.removeAttribute('hidden');
    // 打开歌曲菜单时收起设置/播放更多弹层
    closePops();
  }

  // 菜单项动作分发（事件委托）
  function dispatchSongMenu(action) {
    var song = _menuSong;
    closeSongMenu();
    if (!song) return;
    if ((action === 'download-mp3' || action === 'download-mp4') && !downloadsEnabled()) {
      if (typeof window.showToast === 'function') window.showToast('当前版本不支持下载功能');
      return;
    }
    if (action === 'download-mp3' && typeof window.downloadSong === 'function') window.downloadSong(song, 'mp3');
    else if (action === 'download-mp4' && typeof window.downloadSong === 'function') window.downloadSong(song, 'mp4');
    else if (action === 'info' && typeof window.showSongInfo === 'function') window.showSongInfo(song);
    else if (action === 'insert-next') UIv2.insertNext(song);
    else if (action === 'comments') UIv2.openComments(song);
    else if (action === 'playlist' && typeof window.addSongToPlaylist === 'function') {
      window.addSongToPlaylist({ id: song._bvid ? 'bilibili_' + song._bvid : song.id, title: song.title || '', artist: song.artist || '', cover_url: song.cover_url || '', duration: song.duration || 0 });
    }
  }

  var menuEl = document.getElementById('songMenu');
  if (menuEl) {
    menuEl.addEventListener('click', function (e) {
      var item = e.target && e.target.closest ? e.target.closest('.menu-item') : null;
      if (!item) return;
      dispatchSongMenu(item.getAttribute('data-action'));
    });
  }

  // ===== 网格/列表双模式 =====
  // #songList.grid = 封面网格卡片；localStorage music_view_mode 持久化。
  function applyGrid(on) {
    var list = document.getElementById('songList');
    if (list) list.classList.toggle('grid', !!on);
    var btn = document.getElementById('viewToggleGrid');
    if (btn) {
      var use = btn.querySelector('use');
      if (use) use.setAttribute('href', on ? '#i-view-list' : '#i-view-module');
      btn.setAttribute('aria-label', on ? '切换为列表视图' : '切换为网格视图');
      btn.setAttribute('title', on ? '切换为列表视图' : '切换为网格视图');
    }
  }

  function toggleGrid() {
    var list = document.getElementById('songList');
    var on = list ? !list.classList.contains('grid') : false;
    applyGrid(on);
    try { localStorage.setItem('music_view_mode', on ? 'grid' : 'list'); } catch (e) {}
  }

  // 启动时恢复上次的视图模式
  var savedMode = 'list';
  try { savedMode = localStorage.getItem('music_view_mode') || 'list'; } catch (e) {}
  applyGrid(savedMode === 'grid');
  var gridBtn = document.getElementById('viewToggleGrid');
  if (gridBtn) gridBtn.addEventListener('click', toggleGrid);

  // 播放条封面点击：控制层 <-> 可视化层（旧滑动面板机制收编为两层切换）
  function flipPanel() {
    if (typeof window.switchPlayerPanel !== 'function') return;
    var cur = (typeof window.currentPlayerPanel === 'number') ? window.currentPlayerPanel : 0;
    window.switchPlayerPanel((cur + 1) % 2);
  }
  ['nowCover', 'vizCover'].forEach(function (id) {
    var el = document.getElementById(id);
    if (el) el.addEventListener('click', flipPanel);
  });

  // F10 可视化样式：点击可视化画布按 bars → wave → ring → particle 循环
  // （模式状态与 localStorage 持久化收在 app.v8.js 的 window.musicViz，UI 只调它）
  var vizCanvasEl = document.getElementById('vizCanvas');
  if (vizCanvasEl) vizCanvasEl.addEventListener('click', function () {
    if (window.musicViz && typeof window.musicViz.cycleVizMode === 'function') window.musicViz.cycleVizMode();
  });
  // 设置弹层里的可视化选择器：选中即切换，并同步回写（与点击画布循环共用状态）
  var vizSel = document.getElementById('vizModeSelect');
  if (vizSel) {
    vizSel.addEventListener('change', function () {
      if (window.musicViz && typeof window.musicViz.setVizMode === 'function') window.musicViz.setVizMode(vizSel.value);
    });
  }
  function vizSyncUi() {
    if (vizSel && window.musicViz && typeof window.musicViz.getVizMode === 'function') {
      vizSel.value = window.musicViz.getVizMode();
    }
  }
  if (vizSel) {
    // 点击画布循环切换时，设置里的下拉框也要跟着变
    if (vizCanvasEl) vizCanvasEl.addEventListener('click', vizSyncUi);
    // 打开设置弹层时同步一次
    var settingsBtnViz = document.getElementById('settingsBtn');
    if (settingsBtnViz) settingsBtnViz.addEventListener('click', vizSyncUi);
    vizSyncUi();
  }

  // F4 均衡器：预设下拉 + 三段滑杆 + 重置（状态与持久化收在 app.v8.js 的 window.musicEq）。
  // 手动动滑杆 → 预设翻回「自定义」；打开弹层/页面加载时把存储值同步到控件。
  var EQ_BANDS = [['eqLow', 'low'], ['eqMid', 'mid'], ['eqHigh', 'high']];
  function eqSyncUi() {
    var eq = window.musicEq;
    var sel = document.getElementById('eqPreset');
    if (!eq || !sel) return;
    sel.value = typeof eq.getPreset === 'function' ? eq.getPreset() : 'custom';
    var bands = typeof eq.getBands === 'function' ? eq.getBands() : { low: 0, mid: 0, high: 0 };
    EQ_BANDS.forEach(function (p) {
      var el = document.getElementById(p[0]);
      if (el) el.value = String(bands[p[1]]);
      var val = document.getElementById(p[0] + 'Val');
      if (val) {
        var v = Number(bands[p[1]]) || 0;
        val.textContent = (v > 0 ? '+' : '') + v + 'dB';
      }
    });
  }
  var eqPresetEl = document.getElementById('eqPreset');
  if (eqPresetEl) eqPresetEl.addEventListener('change', function () {
    if (window.musicEq && typeof window.musicEq.setPreset === 'function') window.musicEq.setPreset(eqPresetEl.value);
    eqSyncUi();
  });
  EQ_BANDS.forEach(function (p) {
    var el = document.getElementById(p[0]);
    if (!el) return;
    el.addEventListener('input', function () {
      if (window.musicEq && typeof window.musicEq.setBand === 'function') window.musicEq.setBand(p[1], parseFloat(el.value));
      eqSyncUi();
    });
  });
  var eqResetEl = document.getElementById('eqReset');
  if (eqResetEl) eqResetEl.addEventListener('click', function () {
    if (window.musicEq && typeof window.musicEq.reset === 'function') window.musicEq.reset();
    eqSyncUi();
  });
  eqSyncUi();

  // ===== F1 播放队列面板 =====
  // 直接渲染 window.state.queue（additive：只读展示 + 行内增删排序，不改播放逻辑）。
  // data-idx = state.queue 里的真实下标；currentIndex 对应项标 .current。
  // 桌面端 HTML5 draggable 拖拽排序；移动端用每行的 上移/下移 按钮 fallback。
  function isQueueOpen() {
    var p = document.getElementById('queuePanel');
    return !!p && p.classList.contains('open');
  }

  function renderQueue() {
    var list = document.getElementById('queueList');
    if (!list) return;
    var st = window.state || {};
    var queue = Array.isArray(st.queue) ? st.queue : [];
    var cur = (typeof st.currentIndex === 'number') ? st.currentIndex : -1;
    list.textContent = '';
    if (!queue.length) {
      var empty = document.createElement('div');
      empty.className = 'queue-empty';
      empty.textContent = '队列为空，播放一首歌试试';
      list.appendChild(empty);
      return;
    }
    queue.forEach(function (song, i) {
      var item = document.createElement('div');
      item.className = 'queue-item' + (i === cur ? ' current' : '');
      item.setAttribute('data-idx', String(i));
      item.setAttribute('draggable', 'true');
      var no = document.createElement('span');
      no.className = 'qidx';
      no.textContent = String(i + 1);
      var meta = document.createElement('span');
      meta.className = 'qmeta';
      var title = document.createElement('span');
      title.className = 'qtitle';
      title.textContent = song.title || '未知';
      var artist = document.createElement('span');
      artist.className = 'qartist';
      artist.textContent = song.artist || '';
      meta.appendChild(title);
      meta.appendChild(artist);
      var acts = document.createElement('span');
      acts.className = 'qacts';
      [['data-queue-up', '#i-up', '上移'],
       ['data-queue-down', '#i-down', '下移'],
       ['data-queue-remove', '#i-close', '移出队列']].forEach(function (def) {
        var b = document.createElement('button');
        b.className = 'qbtn';
        b.setAttribute(def[0], '');
        b.setAttribute('aria-label', def[2]);
        b.setAttribute('title', def[2]);
        b.innerHTML = '<svg class="ic"><use href="' + def[1] + '"/></svg>';
        acts.appendChild(b);
      });
      item.appendChild(no);
      item.appendChild(meta);
      item.appendChild(acts);
      list.appendChild(item);
    });
  }

  function openQueue() {
    var p = document.getElementById('queuePanel');
    if (!p) return;
    renderQueue();
    p.classList.add('open');
    closePops();
    closeSongMenu();
  }

  function closeQueue() {
    var p = document.getElementById('queuePanel');
    if (p) p.classList.remove('open');
  }

  function toggleQueue() {
    if (isQueueOpen()) closeQueue();
    else openQueue();
  }

  function persistQueue() {
    try {
      var st = window.state;
      if (st && Array.isArray(st.queue)) localStorage.setItem('music_queue', JSON.stringify(st.queue));
    } catch (e) {}
  }

  // 插到当前播放项之后（未播放时插到队首）；返回插入下标
  function insertNext(song) {
    if (!song) return -1;
    var st = window.state;
    if (!st || !Array.isArray(st.queue)) return -1;
    var at = (typeof st.currentIndex === 'number' && st.currentIndex >= 0) ? st.currentIndex + 1 : 0;
    st.queue.splice(at, 0, song);
    renderQueue();
    persistQueue();
    if (typeof window.showToast === 'function') window.showToast('已插入下一首：' + (song.title || '未知'));
    return at;
  }

  // 从队列移除；currentIndex 在被移除项之前则前移，正好是被移除项则指向前一项（不打断当前播放）
  function removeQueued(i) {
    var st = window.state;
    if (!st || !Array.isArray(st.queue)) return;
    i = Number(i);
    if (!(i >= 0) || i >= st.queue.length) return;
    st.queue.splice(i, 1);
    if (typeof st.currentIndex === 'number') {
      if (i < st.currentIndex) st.currentIndex -= 1;
      else if (i === st.currentIndex) st.currentIndex = Math.min(i - 1, st.queue.length - 1);
    }
    renderQueue();
    persistQueue();
  }

  // 队列内排序（含 currentIndex 跟随）；越界自动收敛到有效区间
  function moveQueued(from, to) {
    var st = window.state;
    if (!st || !Array.isArray(st.queue)) return;
    from = Number(from); to = Number(to);
    if (!(from >= 0) || from >= st.queue.length) return;
    if (!(to >= 0)) to = 0;
    if (to > st.queue.length - 1) to = st.queue.length - 1;
    if (from === to) return;
    var moved = st.queue.splice(from, 1)[0];
    st.queue.splice(to, 0, moved);
    var cur = st.currentIndex;
    if (typeof cur === 'number') {
      if (cur === from) st.currentIndex = to;
      else if (from < cur && to >= cur) st.currentIndex = cur - 1;
      else if (from > cur && to <= cur) st.currentIndex = cur + 1;
    }
    renderQueue();
    persistQueue();
  }

  // 列表交互：点行播放 / 行内按钮增删排序 / HTML5 拖拽排序（事件委托）
  var queueListEl = document.getElementById('queueList');
  if (queueListEl) {
    queueListEl.addEventListener('click', function (e) {
      // 行内交互期间 renderQueue 会重建列表（原 target 脱离文档），
      // 事件不得再冒泡到 document 的“点击外部关闭”处理器，否则面板被误关。
      e.stopPropagation();
      if (!e.target || !e.target.closest) return;
      var btn = e.target.closest('[data-queue-remove], [data-queue-up], [data-queue-down]');
      var item = e.target.closest('.queue-item');
      if (!item) return;
      var idx = Number(item.getAttribute('data-idx'));
      if (btn) {
        if (btn.hasAttribute('data-queue-remove')) UIv2.removeQueued(idx);
        else if (btn.hasAttribute('data-queue-up')) UIv2.moveQueued(idx, idx - 1);
        else UIv2.moveQueued(idx, idx + 1);
        return;
      }
      if (typeof window.playAtIndex === 'function') window.playAtIndex(idx);
    });
    var dragFrom = -1;
    queueListEl.addEventListener('dragstart', function (e) {
      var item = e.target && e.target.closest ? e.target.closest('.queue-item') : null;
      if (!item) return;
      dragFrom = Number(item.getAttribute('data-idx'));
      item.classList.add('dragging');
      if (e.dataTransfer) e.dataTransfer.setData('text/plain', String(dragFrom));
    });
    queueListEl.addEventListener('dragend', function (e) {
      var item = e.target && e.target.closest ? e.target.closest('.queue-item') : null;
      if (item) item.classList.remove('dragging');
      dragFrom = -1;
    });
    queueListEl.addEventListener('dragover', function (e) { e.preventDefault(); });
    queueListEl.addEventListener('drop', function (e) {
      e.preventDefault();
      var item = e.target && e.target.closest ? e.target.closest('.queue-item') : null;
      if (!item || dragFrom < 0) return;
      UIv2.moveQueued(dragFrom, Number(item.getAttribute('data-idx')));
      dragFrom = -1;
    });
  }

  // 面板关闭按钮 + 播放条入口按钮
  var queueCloseEl = document.getElementById('queueCloseBtn');
  if (queueCloseEl) queueCloseEl.addEventListener('click', closeQueue);
  var queueBtnEl = document.getElementById('queueBtn');
  if (queueBtnEl) queueBtnEl.addEventListener('click', toggleQueue);

  // ===== F7 继续听行 =====
  // 数据来自 GET /api/my/music（recent + top_artists，设备分桶由 app.v8.js 的 apiFetch 带 X-Device-Id）。
  // 每个会话只拉取一次并缓存；切走视图隐藏、切回搜索视图用缓存数据恢复，不重复请求。
  var _continueData = null;      // 缓存的 /api/my/music 载荷
  var _continueFetching = false; // 防并发

  function applyBgBlur(song) {
    var el = document.getElementById('bgBlur');
    if (!el) return;
    var cover = song && song.cover_url ? String(song.cover_url) : '';
    var fixed = cover;
    if (fixed && typeof window.fixCoverUrl === 'function') {
      try { fixed = window.fixCoverUrl(fixed) || ''; } catch (e) { /* 保持原值 */ }
    }
    if (!fixed) {
      el.style.backgroundImage = '';
      el.style.opacity = '0';
      return;
    }
    el.style.backgroundImage = 'url("' + fixed.replace(/"/g, '%22') + '")';
    // 深色主题下更明显，浅色主题保持低调
    var light = document.documentElement.getAttribute('data-theme') === 'light';
    el.style.opacity = light ? '0.18' : '0.25';
  }

  // 当前搜索视图已显示同一首歌时不重复提示（例如刚搜索过 recent[0]）
  function _searchViewShows(title) {
    var list = document.getElementById('songList');
    if (!list) return false;
    var titles = list.querySelectorAll('.song-title');
    for (var i = 0; i < titles.length; i++) {
      if (titles[i].textContent === title) return true;
    }
    return false;
  }

  function renderContinueRow(data) {
    var row = document.getElementById('continueRow');
    if (!row) return;
    var recent = (data && Array.isArray(data.recent)) ? data.recent : [];
    var artists = (data && Array.isArray(data.top_artists)) ? data.top_artists.slice(0, 3) : [];
    var first = recent[0] || null;
    row.textContent = '';
    if (!first || _searchViewShows(first.title || '')) {
      row.style.display = 'none';
      return;
    }
    // 「继续上次」：点击续播 recent[0]
    var label = document.createElement('span');
    label.className = 'continue-label';
    label.textContent = '继续上次';
    row.appendChild(label);
    var chip = document.createElement('button');
    chip.className = 'continue-chip';
    chip.setAttribute('aria-label', '继续播放上次听到的' + (first.title || '未知'));
    chip.setAttribute('title', '继续播放：' + (first.title || '未知'));
    chip.innerHTML = '<svg class="ic"><use href="#i-play"/></svg>';
    var chipText = document.createElement('span');
    chipText.textContent = first.title || '未知';
    chip.appendChild(chipText);
    chip.addEventListener('click', function () {
      if (typeof window.playSong === 'function') window.playSong(first);
    });
    row.appendChild(chip);
    // 「常听歌手」：点击填入搜索框并搜索该歌手
    if (artists.length) {
      var aLabel = document.createElement('span');
      aLabel.className = 'continue-label';
      aLabel.textContent = '常听歌手';
      row.appendChild(aLabel);
      artists.forEach(function (a) {
        if (!a || !a.artist) return;
        var ab = document.createElement('button');
        ab.className = 'continue-chip';
        ab.setAttribute('aria-label', '搜索歌手' + a.artist);
        ab.setAttribute('title', '搜索：' + a.artist);
        var abText = document.createElement('span');
        abText.textContent = a.artist;
        ab.appendChild(abText);
        ab.addEventListener('click', function () {
          var box = document.getElementById('searchBox');
          if (box) box.value = a.artist;
          if (typeof window.performSearch === 'function') window.performSearch();
        });
        row.appendChild(ab);
      });
    }
    row.style.display = 'flex';
  }

  function initContinue() {
    var row = document.getElementById('continueRow');
    if (!row) return;
    if (_continueData) { renderContinueRow(_continueData); return; }  // 已有缓存：直接重渲染
    if (_continueFetching) return;
    if (typeof window.apiFetch !== 'function') return;
    _continueFetching = true;
    window.apiFetch('/api/my/music?limit=30').then(function (r) { return r.json(); }).then(function (d) {
      _continueFetching = false;
      _continueData = d || { recent: [], top_artists: [] };
      renderContinueRow(_continueData);
    }).catch(function () {
      _continueFetching = false;   // 拉取失败不缓存，下次进搜索视图重试
    });
  }

  // 切到非搜索视图时收起继续听行（切回搜索视图由 app.v8.js 的 switchView 钩子恢复）
  document.addEventListener('click', function (e) {
    if (!e.target || !e.target.closest) return;
    var link = e.target.closest('.quick-link[data-view]');
    if (!link) return;
    var view = link.getAttribute('data-view');
    if (view !== 'search') {
      var row = document.getElementById('continueRow');
      if (row) row.style.display = 'none';
    }
  });

  // ===== F3 键盘快捷键 =====
  // space 播放/暂停；←/→ 快退/快进 10s；↑/↓ 音量 ±5%；N 下一首；P 上一首；L 歌词面板；F 收藏当前曲。
  // 焦点在 input/textarea/select 或可编辑元素时整体跳过（打字不误触）。
  // space 忽略自动重复（e.repeat，按住不连发）但始终阻止页面滚动；带 Ctrl/Alt/Meta 的组合键不接管（留给浏览器）。
  // 音量与 seek 走 app.v8.js 的既有权威链路：#volumeSlider 的 input 事件（淡入淡出系统的 _userVol 同步、
  // 进行中淡变作废），不在本文件直写 audio.volume。
  function _isEditable(t) {
    if (!t) return false;
    var tag = (t.tagName || '').toUpperCase();
    return tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || !!t.isContentEditable;
  }

  // 当前播放中的歌曲（无则 null）
  function _currentSong() {
    var st = window.state;
    if (!st || !Array.isArray(st.queue)) return null;
    if (typeof st.currentIndex !== 'number' || st.currentIndex < 0) return null;
    return st.queue[st.currentIndex] || null;
  }

  // 找当前曲在已渲染列表里的收藏按钮（按 'f' 后按钮文案同步刷新）；列表未渲染时返回 null
  function _findFavBtnFor(song) {
    var st = window.state;
    var songs = (st && st._currentRenderSongs) || null;
    if (!songs || !Array.isArray(songs) || !song) return null;
    var sid = song._bvid || song.id || '';
    var idx = -1;
    for (var i = 0; i < songs.length; i++) {
      var s = songs[i] || {};
      if ((s._bvid || s.id || '') === sid) { idx = i; break; }
    }
    if (idx < 0) return null;
    var card = document.querySelector('#songList .song-card[data-song-idx="' + idx + '"]');
    if (!card) return null;
    var btns = card.querySelectorAll('.action-btn');
    for (var j = 0; j < btns.length; j++) {
      if ((btns[j].textContent || '').indexOf('收藏') !== -1) return btns[j];
    }
    return null;
  }

  function initShortcuts() {
    document.addEventListener('keydown', function (e) {
      if (!e || e.ctrlKey || e.metaKey || e.altKey) return;
      if (_isEditable(e.target)) return;
      var key = e.key;
      var a = document.getElementById('audio');
      if (key === ' ') {
        e.preventDefault();                       // 阻止页面滚动（按住空格的自动重复同样不滚）
        if (e.repeat) return;                     // 自动重复不连发暂停/播放
        if (typeof window.togglePlay === 'function') window.togglePlay();
        return;
      }
      if (key === 'ArrowLeft' || key === 'ArrowRight') {
        if (!a) return;
        e.preventDefault();                       // 阻止页面横向滚动/滑块改动
        var dur = a.duration;
        var to = (a.currentTime || 0) + (key === 'ArrowRight' ? 10 : -10);
        if (isFinite(dur) && dur > 0) to = Math.min(dur, Math.max(0, to));
        else to = Math.max(0, to);
        a.currentTime = to;
        return;
      }
      if (key === 'ArrowUp' || key === 'ArrowDown') {
        var vs = document.getElementById('volumeSlider');
        if (!vs) return;
        e.preventDefault();
        var v = Math.min(100, Math.max(0, (parseFloat(vs.value) || 0) + (key === 'ArrowUp' ? 5 : -5)));
        vs.value = String(v);
        vs.dispatchEvent(new Event('input', { bubbles: true }));   // 淡入淡出系统保持权威
        return;
      }
      if (key === 'n' || key === 'N') {
        if (typeof window.playNext === 'function') window.playNext();
        return;
      }
      if (key === 'p' || key === 'P') {
        if (typeof window.playPrev === 'function') window.playPrev();
        return;
      }
      if (key === 'l' || key === 'L') {
        if (typeof window.toggleLyricsPanel === 'function') window.toggleLyricsPanel();
        return;
      }
      if (key === 'f' || key === 'F') {
        var song = _currentSong();
        if (!song || typeof window.toggleFavorite !== 'function') return;
        window.toggleFavorite(song, _findFavBtnFor(song) || document.createElement('button'));
      }
    });
  }
  initShortcuts();

  // 落地视图即搜索视图：加载后拉一次（后续 switchView('search') 复用缓存）
  initContinue();

  // ===== 迷你播放器（B-13）：#playerBar.compact 收起为一条 slim strip =====
  function applyMini(on) {
    var bar = document.getElementById('playerBar');
    if (!bar) return;
    if (on) bar.classList.add('compact');
    else bar.classList.remove('compact');
    try { localStorage.setItem('music_mini', on ? '1' : '0'); } catch (e) {}
    var mt = document.getElementById('miniToggle');
    if (mt) {
      var label = on ? '退出迷你模式' : '迷你模式';
      mt.setAttribute('aria-label', label);
      mt.setAttribute('title', label);
    }
  }
  function toggleMini() {
    var bar = document.getElementById('playerBar');
    if (!bar) return;
    applyMini(!bar.classList.contains('compact'));
  }
  function restoreMini() {
    try {
      if (localStorage.getItem('music_mini') === '1') applyMini(true);
    } catch (e) {}
  }
  restoreMini();
  // 绑定迷你模式按钮（B-13）：与其他按钮一致，脚本加载时直绑
  var _miniToggleBtn = document.getElementById('miniToggle');
  if (_miniToggleBtn) _miniToggleBtn.addEventListener('click', toggleMini);

  // ===== Task 7 移动端：抽屉导航 + 全屏正在播放页 =====
  function openDrawer() {
    var sb = document.getElementById('sidebar');
    if (!sb) return;
    sb.classList.add('open');
    var bk = document.getElementById('drawerBackdrop');
    if (bk) bk.classList.add('show');
  }
  function toggleDrawer() {
    if (isDrawerOpen()) closeDrawer();
    else openDrawer();
  }

  // #npLyrics 镜像 #lyricsContent（移动端克隆显示歌词）
  function mirrorLyrics() {
    var np = document.getElementById('npLyrics');
    var src = document.getElementById('lyricsContent');
    if (!np || !src) return;
    np.innerHTML = src.innerHTML;
  }

  // 从当前播放状态填充封面/标题/歌手
  function populateNpSheet() {
    var st = window.state || {};
    var song = (Array.isArray(st.queue) && typeof st.currentIndex === 'number' && st.currentIndex >= 0)
      ? (st.queue[st.currentIndex] || null) : null;
    var cover = document.getElementById('npCover');
    var title = document.getElementById('npTitle');
    var artist = document.getElementById('npArtist');
    if (!cover || !title || !artist) return;
    var fixed = song && song.cover_url ? String(song.cover_url) : '';
    if (fixed && typeof window.fixCoverUrl === 'function') {
      try { fixed = window.fixCoverUrl(fixed) || ''; } catch (e) { /* 保持原值 */ }
    }
    var sheetEl = document.getElementById('npSheet');
    if (fixed) { cover.src = fixed; cover.style.display = ''; if (sheetEl) sheetEl.classList.add('has-cover'); }
    else { cover.removeAttribute('src'); cover.style.display = 'none'; if (sheetEl) sheetEl.classList.remove('has-cover'); }
    title.textContent = song ? (song.title || '未知') : (document.getElementById('nowTitle') || { textContent: '未播放' }).textContent;
    artist.textContent = song ? (song.artist || '—') : (document.getElementById('nowArtist') || { textContent: '—' }).textContent;
  }

  // 打开时若歌词面板未开则复用 app.v8.js 的 toggleLyricsPanel(true) 拉歌词，
  // 内容异步到达后由轻量 interval 镜像进 #npLyrics（面板打开期间每 800ms 一次）
  var _npSyncTimer = null;
  var _npLyricsWasOpen = false;
  // 歌词入口统一：桌面「歌词」按钮也打开全屏歌词页（#npSheet），点歌词页里的封面/标题区可切回
  (function lyricsEntry() {
    var btn = document.getElementById('btnLyrics');
    if (btn && !btn.__npBound) {
      btn.__npBound = true;
      btn.addEventListener('click', function (e) {
        // Shift+点击 → 旧的右下角小浮窗（给想要边看列表边看歌词的人）
        if (e.shiftKey) return;
        e.preventDefault(); e.stopImmediatePropagation();
        // 旧的小浮窗若被 app.v8.js 的处理器打开，立即收起（歌词只留全屏页 + 悬浮窗）
        setTimeout(function () { var lp = document.getElementById('lyricsPanel'); if (lp && lp.style.display === 'block') lp.style.display = 'none'; }, 0);
        openNpSheet();
      }, true);   // capture：抢在 app.v8.js 的 toggleLyricsPanel 之前
    }
  })();

  function openNpSheet() {
    var sheet = document.getElementById('npSheet');
    if (!sheet) return;
    populateNpSheet();
    sheet.removeAttribute('hidden');
    closeDrawer();
    closePops();
    closeSongMenu();
    closeQueue();
    var panel = document.getElementById('lyricsPanel');
    _npLyricsWasOpen = !!panel && panel.style.display === 'block';
    if (!_npLyricsWasOpen && typeof window.toggleLyricsPanel === 'function') {
      try { window.toggleLyricsPanel(true); } catch (e) { /* 歌词拉取失败不阻塞面板 */ }
    }
    mirrorLyrics();   // 先镜像现有内容（异步歌词到达后由 interval 补上）
    if (_npSyncTimer) clearInterval(_npSyncTimer);
    _npSyncTimer = setInterval(function () {
      var s2 = document.getElementById('npSheet');
      if (!s2 || s2.hasAttribute('hidden')) { clearInterval(_npSyncTimer); _npSyncTimer = null; return; }
      mirrorLyrics();
    }, 800);
  }

  // 绑定：汉堡菜单 / 全屏播放页开关与关闭
  var menuBtnEl = document.getElementById('menuBtn');
  if (menuBtnEl) menuBtnEl.addEventListener('click', toggleDrawer);
  var npExpandBtn = document.getElementById('npExpand');
  if (npExpandBtn) npExpandBtn.addEventListener('click', openNpSheet);
  // 手机迷你条：点标题区展开全屏播放页；顶部细进度线跟随播放
  (function miniBar() {
    var np = document.querySelector('#playerBar .now-playing');
    if (np) np.addEventListener('click', function (e) {
      if (window.matchMedia && window.matchMedia('(max-width: 767px)').matches) openNpSheet();
    });
    var a = document.getElementById('audio');
    var bar = document.getElementById('playerBar');
    if (a && bar) a.addEventListener('timeupdate', function () {
      if (!isFinite(a.duration) || a.duration <= 0) return;
      bar.style.setProperty('--mini-progress', (a.currentTime / a.duration * 100).toFixed(2) + '%');
    });
  })();
  var npCloseBtn = document.getElementById('npCloseBtn');
  if (npCloseBtn) npCloseBtn.addEventListener('click', closeNpSheet);

  // ===== B-10 分享与导出 =====
  // 数据：我的收藏 / 歌单（由 shareSource 选择）；输出：文本（下载 + 剪贴板）、
  // 封面拼图分享图（canvas，封面失败走占位块）、系统分享（Web Share API，不支持则隐藏）。
  function buildShareText(songs) {
    return (songs || []).map(function (s) { var t = s.title || ''; var a = s.artist || ''; return a ? t + ' - ' + a : t; }).join('\n');
  }

  function _toast(msg) { if (typeof window.showToast === 'function') window.showToast(msg); }

  function _downloadBlob(blob, filename) {
    var url = URL.createObjectURL(blob);
    var a = document.createElement('a');
    a.href = url; a.download = filename; a.style.display = 'none';
    document.body.appendChild(a); a.click();
    setTimeout(function () { try { document.body.removeChild(a); URL.revokeObjectURL(url); } catch (e) {} }, 1000);
  }

  function _copyText(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      return navigator.clipboard.writeText(text).catch(function () { return _copyTextFallback(text); });
    }
    return Promise.resolve(_copyTextFallback(text));
  }
  function _copyTextFallback(text) {
    try {
      var ta = document.createElement('textarea'); ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0';
      document.body.appendChild(ta); var ok = false;
      try { ta.select(); ok = document.execCommand('copy'); } finally { document.body.removeChild(ta); }
      return ok;
    } catch (e) { return false; }
  }

  function exportText(songs, name) {
    var text = buildShareText(songs);
    var safe = (name || '歌单').replace(/[\\/:*?"<>|]/g, '_');
    _downloadBlob(new Blob([text], { type: 'text/plain;charset=utf-8' }), safe + '.txt');
    return _copyText(text).then(function (ok) { _toast(ok === false ? '已导出文本（剪贴板不可用）' : '已导出并复制到剪贴板'); return ok; });
  }

  function _shareSongs() {
    var sel = document.getElementById('shareSource');
    var v = sel ? sel.value : 'favorites';
    var name = sel && sel.selectedIndex >= 0 ? sel.options[sel.selectedIndex].textContent : '我的收藏';
    var fetchFn = (typeof window.apiFetch === 'function') ? window.apiFetch : function (u) { return fetch(u); };
    var p;
    if (v === 'favorites') {
      p = fetchFn('/api/favorites').then(function (r) { return r.json(); }).then(function (d) { return (d && d.favorites) || []; });
    } else {
      p = fetchFn('/api/playlists/' + v).then(function (r) { return r.json(); }).then(function (d) { return (d && d.songs) || []; });
    }
    return p.then(function (songs) { return { songs: songs, name: name }; }).catch(function () { return { songs: [], name: name }; });
  }

  function _refreshShareSources() {
    var sel = document.getElementById('shareSource');
    if (!sel || typeof window.apiFetch !== 'function') return;
    window.apiFetch('/api/playlists').then(function (r) { return r.json(); }).then(function (d) {
      var lists = (d && (d.playlists || d)) || [];
      if (!Array.isArray(lists)) return;
      var cur = sel.value;
      sel.innerHTML = '';
      var fav = document.createElement('option'); fav.value = 'favorites'; fav.textContent = '我的收藏'; sel.appendChild(fav);
      lists.forEach(function (pl) { if (!pl || pl.id === undefined) return; var o = document.createElement('option'); o.value = String(pl.id); o.textContent = pl.name || ('歌单 ' + pl.id); sel.appendChild(o); });
      sel.value = cur && sel.querySelector('option[value="' + cur + '"]') ? cur : 'favorites';
    }).catch(function () {});
  }

  var shareSection = document.getElementById('shareSection');
  if (shareSection) {
    _refreshShareSources();
    // 设置弹层每次打开时刷新歌单列表（新建歌单后能选到）
    var settingsBtn = document.getElementById('settingsBtn');
    if (settingsBtn) settingsBtn.addEventListener('click', function () { _refreshShareSources(); });
    var bExport = document.getElementById('btnExportText');
    if (bExport) bExport.addEventListener('click', function () { _shareSongs().then(function (r) { if (!r.songs.length) return _toast('没有可导出的歌曲'); return exportText(r.songs, r.name); }); });
  }

  // ===== B-14 悬浮歌词 =====
  // 应用内可拖动小窗：显示当前对齐的歌词行（复用 #lyricsContent .lyric-line 的数据）。
  // 不是系统级桌面悬浮窗（Web 做不到），按设计文档降级为应用内悬浮。
  var floatLyricsEl = document.getElementById('floatLyrics');
  var floatTimer = null;
  var floatState = { on: false, x: null, y: null };

  function floatCurrentLine() {
    var active = document.querySelector('#lyricsContent .lyric-line.lyric-active');
    if (active) return (active.textContent || '').trim();
    // 没有高亮行（未播放/无歌词）→ 取第一行歌词或提示
    var first = document.querySelector('#lyricsContent .lyric-line');
    return first ? (first.textContent || '').trim() : '暂无歌词';
  }

  function floatTick() {
    if (!floatState.on) return;
    var t = document.getElementById('floatLyricsText');
    if (t) t.textContent = floatCurrentLine() || '—';
    if (floatTimer) clearTimeout(floatTimer);
    floatTimer = setTimeout(floatTick, 200);
  }

  function applyFloatPos() {
    if (!floatLyricsEl) return;
    if (floatState.x !== null) {
      floatLyricsEl.style.left = floatState.x + 'px';
      floatLyricsEl.style.top = floatState.y + 'px';
      floatLyricsEl.style.right = 'auto';
      floatLyricsEl.style.bottom = 'auto';
    }
  }

  function toggleFloatLyrics(force) {
    if (!floatLyricsEl) return;
    var next = (force === undefined) ? !floatState.on : !!force;
    floatState.on = next;
    floatLyricsEl.hidden = !next;
    if (next) {
      applyFloatPos();
      floatTick();
      // 打开时若歌词面板没开，先确保歌词数据在（不弹面板）
      try { if (window.toggleLyricsPanel && typeof window.toggleLyricsPanel === 'function') {} } catch (e) {}
    } else if (floatTimer) { clearTimeout(floatTimer); floatTimer = null; }
    try { localStorage.setItem('music_float_lyrics', next ? '1' : '0'); } catch (e) {}
  }

  if (floatLyricsEl) {
    var flBtn = document.getElementById('btnFloatLyrics');
    if (flBtn) flBtn.addEventListener('click', function () { toggleFloatLyrics(); });
    var flClose = document.getElementById('floatLyricsClose');
    if (flClose) flClose.addEventListener('click', function () { toggleFloatLyrics(false); });
    // 拖动：只允许从 handle 拖，位置存 localStorage（关闭再开还在原位）
    var handle = document.getElementById('floatLyricsHandle');
    var drag = { on: false, dx: 0, dy: 0 };
    function onMove(e) {
      if (!drag.on) return;
      var p = e.touches ? e.touches[0] : e;
      var nx = p.clientX - drag.dx, ny = p.clientY - drag.dy;
      var maxX = window.innerWidth - 60, maxY = window.innerHeight - 40;
      floatState.x = Math.max(0, Math.min(maxX, nx));
      floatState.y = Math.max(0, Math.min(maxY, ny));
      applyFloatPos();
    }
    function endDrag() {
      if (!drag.on) return;
      drag.on = false;
      try { localStorage.setItem('music_float_lyrics_pos', JSON.stringify({ x: floatState.x, y: floatState.y })); } catch (e) {}
    }
    if (handle) {
      handle.addEventListener('mousedown', function (e) {
        drag.on = true;
        var r = floatLyricsEl.getBoundingClientRect();
        drag.dx = e.clientX - r.left; drag.dy = e.clientY - r.top;
        e.preventDefault();
      });
      handle.addEventListener('touchstart', function (e) {
        drag.on = true;
        var t = e.touches[0]; var r = floatLyricsEl.getBoundingClientRect();
        drag.dx = t.clientX - r.left; drag.dy = t.clientY - r.top;
      }, { passive: true });
    }
    window.addEventListener('mousemove', onMove);
    window.addEventListener('touchmove', onMove, { passive: true });
    window.addEventListener('mouseup', endDrag);
    window.addEventListener('touchend', endDrag);
    // 恢复上次位置 + 开关状态
    try {
      var pos = JSON.parse(localStorage.getItem('music_float_lyrics_pos') || 'null');
      if (pos && typeof pos.x === 'number') { floatState.x = pos.x; floatState.y = pos.y; }
    } catch (e) {}
    if (localStorage.getItem('music_float_lyrics') === '1') toggleFloatLyrics(true);
  }

  // ===== F5 智能歌单（零后端：由既有端点客户端拼装）=====
  // 规则：recent7（近 7 天常听）/ artist（某歌手全部）/ fav-unplayed（收藏中从未听过的）。
  var SMART_RULES = ['recent7', 'artist', 'fav-unplayed'];
  var smartState = { rule: 'recent7', artist: '' };
  var smartCache = null;

  function _smartNormRule(r) {
    try { return SMART_RULES.indexOf(r) >= 0 ? r : 'recent7'; } catch (e) { return 'recent7'; }
  }
  function getSmartRule() {
    try { return _smartNormRule(localStorage.getItem('music_smart_rule')); } catch (e) { return 'recent7'; }
  }
  function setSmartRule(r) {
    smartState.rule = _smartNormRule(r);
    try { localStorage.setItem('music_smart_rule', smartState.rule); } catch (e) {}
    return smartState.rule;
  }
  function _smartFetch() {
    var f = (typeof window.apiFetch === 'function') ? window.apiFetch : function (u) { return fetch(u); };
    return Promise.all([
      f('/api/my/music?limit=100').then(function (r) { return r.json(); }).catch(function () { return {}; }),
      f('/api/favorites').then(function (r) { return r.json(); }).catch(function () { return {}; })
    ]).then(function (arr) {
      smartCache = { music: arr[0] || {}, favorites: (arr[1] && arr[1].favorites) || [] };
      return smartCache;
    });
  }
  function _smartFavToSong(f) {
    return { id: f.id || f.song_id, title: f.title || '', artist: f.artist || '', cover_url: f.cover_url || '', platform: f.platform || '' };
  }
  function _smartUpcomingFromList(list, days) {
    // recent 的 last_played 是 ISO 串（"2026-12-31 10:00:00" 或带 T）→ 直接和 7 天前比
    var cutoff = Date.now() - days * 86400000;
    return (list || []).filter(function (s) {
      if (!s || !s.last_played) return false;
      var t = Date.parse(String(s.last_played).replace(' ', 'T'));
      return !isNaN(t) && t >= cutoff;
    }).sort(function (a, b) { return (b.plays || 0) - (a.plays || 0); }).slice(0, 30);
  }
  function buildSmart(rule, artist) {
    var r = _smartNormRule(rule);
    var songs = [];
    if (r === 'recent7') {
      songs = _smartUpcomingFromList((smartCache && smartCache.music && smartCache.music.recent) || [], 7);
    } else if (r === 'artist') {
      var want = artist || smartState.artist || '';
      var m = (smartCache && smartCache.music) || {};
      var pool = (m.top || []).concat(m.recent || []);
      var seen = {};
      songs = pool.filter(function (s) {
        if (!s || !s.artist) return false;
        if (String(s.artist).indexOf(want) < 0) return false;
        if (seen[s.id]) return false;
        seen[s.id] = 1; return true;
      }).slice(0, 30);
    } else if (r === 'fav-unplayed') {
      var m2 = (smartCache && smartCache.music) || {};
      var played = {};
      (m2.top || []).concat(m2.recent || []).forEach(function (s) { if (s && s.id) played[s.id] = 1; });
      songs = ((smartCache && smartCache.favorites) || []).filter(function (f) {
        return f && f.id && !played[f.id];
      }).map(_smartFavToSong).slice(0, 30);
    }
    return songs;
  }
  function renderSmartRow() {
    var row = document.getElementById('smartRow');
    if (!row) return;
    var rule = smartState.rule;
    var html = '';
    var labels = { recent7: '近 7 天常听', artist: '某歌手', 'fav-unplayed': '收藏里没听过的' };
    SMART_RULES.forEach(function (k) {
      html += '<button class="smart-chip' + (k === rule ? ' active' : '') + '" data-smart-rule="' + k + '">' + labels[k] + '</button>';
    });
    if (rule === 'artist') {
      var artists = ((smartCache && smartCache.music && smartCache.music.top_artists) || []).slice(0, 3);
      artists.forEach(function (a) {
        if (!a || !a.artist) return;
        html += '<button class="smart-chip' + (a.artist === smartState.artist ? ' active' : '') + '" data-smart-artist="' + escapeHtml(a.artist) + '">' + escapeHtml(a.artist) + '</button>';
      });
    }
    row.innerHTML = html;
    row.style.display = 'flex';
    row.querySelectorAll('[data-smart-rule]').forEach(function (b) {
      b.addEventListener('click', function () {
        setSmartRule(b.getAttribute('data-smart-rule'));
        smartState.artist = '';
        renderSmartRow();
        renderSongs(buildSmart(smartState.rule));
      });
    });
    row.querySelectorAll('[data-smart-artist]').forEach(function (b) {
      b.addEventListener('click', function () {
        smartState.artist = b.getAttribute('data-smart-artist');
        renderSmartRow();
        renderSongs(buildSmart('artist', smartState.artist));
      });
    });
  }
  function initSmart() {
    smartState.rule = getSmartRule();
    smartState.artist = '';
    if (smartCache) { renderSmartRow(); renderSongs(buildSmart(smartState.rule)); return; }
    _smartFetch().then(function () {
      renderSmartRow();
      renderSongs(buildSmart(smartState.rule));
    }).catch(function () { renderSmartRow(); });
  }

  // ===== 评论区（替换原笔记与标签）：公开、按歌曲聚合、匿名昵称、只能删自己的 =====
  var _commentSong = null;
  function _cmHeaders() {
    var h = { 'Content-Type': 'application/json' };
    try { if (typeof window.getDeviceId === 'function' && window.getDeviceId()) h['X-Device-Id'] = window.getDeviceId(); } catch (e) {}
    return h;
  }
  function _cmApi(url, opts) {
    var f = (typeof window.apiFetch === 'function') ? window.apiFetch : function (u, o) { return fetch(u, o); };
    return f(url, opts || {}).then(function (r) { return r.json(); });
  }
  function _cmNick() {
    try { return (localStorage.getItem('music_nick') || '').trim(); } catch (e) { return ''; }
  }
  function _cmFmtTime(ts) {
    try {
      var d = new Date((ts || 0) * 1000), diff = (Date.now() - d.getTime()) / 1000;
      if (diff < 60) return '刚刚';
      if (diff < 3600) return Math.floor(diff / 60) + ' 分钟前';
      if (diff < 86400) return Math.floor(diff / 3600) + ' 小时前';
      if (diff < 86400 * 30) return Math.floor(diff / 86400) + ' 天前';
      return (d.getMonth() + 1) + '月' + d.getDate() + '日';
    } catch (e) { return ''; }
  }
  function _cmClose() {
    var p = document.getElementById('commentPanel'); if (p) p.hidden = true;
    _commentSong = null;
  }
  function _cmRender(list) {
    var box = document.getElementById('commentList'); if (!box) return;
    box.innerHTML = '';
    if (!list.length) {
      var e = document.createElement('div'); e.className = 'comment-empty'; e.textContent = '还没有评论，来说两句'; box.appendChild(e); return;
    }
    list.forEach(function (c) {
      var row = document.createElement('div'); row.className = 'comment-item';
      var head = document.createElement('div'); head.className = 'comment-head';
      var nick = document.createElement('span'); nick.className = 'comment-nick'; nick.textContent = c.nickname || '匿名听众';
      var t = document.createElement('span'); t.className = 'comment-time'; t.textContent = _cmFmtTime(c.created_at);
      head.appendChild(nick); head.appendChild(t);
      if (c.mine) {
        var del = document.createElement('button'); del.className = 'comment-del'; del.setAttribute('aria-label', '删除评论'); del.textContent = '删除';
        del.addEventListener('click', function () {
          if (typeof window.confirm === 'function' && !window.confirm('删除这条评论？')) return;
          _cmApi('/api/comments/' + c.id, { method: 'DELETE', headers: _cmHeaders() }).then(function () { _cmLoad(); });
        });
        head.appendChild(del);
      }
      var body = document.createElement('div'); body.className = 'comment-body'; body.textContent = c.content || '';
      row.appendChild(head); row.appendChild(body); box.appendChild(row);
    });
  }
  function _cmLoad() {
    var s = _commentSong; if (!s) return;
    var box = document.getElementById('commentList');
    if (box) { box.innerHTML = '<div class="comment-empty">加载中…</div>'; }
    _cmApi('/api/songs/' + encodeURIComponent(s.id) + '/comments', { headers: _cmHeaders() })
      .then(function (d) { if (_commentSong === s) _cmRender((d && d.comments) || []); })
      .catch(function () { if (_commentSong === s && box) box.innerHTML = '<div class="comment-empty">加载失败</div>'; });
  }
  function _cmSend() {
    var s = _commentSong, inp = document.getElementById('commentInput'), nick = document.getElementById('commentNick');
    if (!s || !inp) return;
    var text = inp.value.trim(); if (!text) return;
    var nickVal = nick ? nick.value.trim() : '';
    try { if (nickVal) localStorage.setItem('music_nick', nickVal); } catch (e) {}
    _cmApi('/api/songs/' + encodeURIComponent(s.id) + '/comments', { method: 'POST', headers: _cmHeaders(), body: JSON.stringify({ content: text, nickname: nickVal }) })
      .then(function (d) {
        if (d && d.success) { inp.value = ''; _cmLoad(); }
        else _toast((d && d.error) || '发送失败');
      }).catch(function () { _toast('发送失败'); });
  }
  function openComments(song) {
    var p = document.getElementById('commentPanel'); if (!p) return;
    _commentSong = song;
    var title = document.getElementById('commentTitle');
    if (title) title.textContent = '评论 · ' + (song.title || '');
    var nick = document.getElementById('commentNick'); if (nick) nick.value = _cmNick();
    p.hidden = false;
    _cmLoad();
  }
  (function bindComments() {
    var p = document.getElementById('commentPanel'); if (!p) return;
    var close = document.getElementById('commentClose'); if (close) close.addEventListener('click', _cmClose);
    var send = document.getElementById('commentSend'); if (send) send.addEventListener('click', _cmSend);
    var inp = document.getElementById('commentInput');
    if (inp) inp.addEventListener('keydown', function (e) { if (e.key === 'Enter') { e.preventDefault(); _cmSend(); } });
    document.addEventListener('keydown', function (e) { if (e.key === 'Escape' && !p.hidden) _cmClose(); });
  })();


  // ===== F6 数据同步（导出/导入）=====
  function _dlHeaders() {
    var h = {};
    try { if (typeof window.getDeviceId === 'function' && window.getDeviceId()) h['X-Device-Id'] = window.getDeviceId(); } catch (e) {}
    return h;
  }
  function exportData() {
    return fetch('/api/v1/export?format=json', { headers: _dlHeaders() })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        var blob = new Blob([JSON.stringify(d, null, 2)], { type: 'application/json' });
        _downloadBlob(blob, 'music-export.json');
        var n = (d.favorites || []).length + (d.play_stats || []).length;
        _toast('已导出 ' + (d.favorites || []).length + ' 首收藏、' + (d.playlists || []).length + ' 个歌单、' + (d.play_stats || []).length + ' 条记录');
        return d;
      })
      .catch(function () { _toast('导出失败'); return null; });
  }
  function importData(file) {
    if (!file) return Promise.resolve(null);
    var fd = new FormData();
    fd.append('file', file, file.name);
    return fetch('/api/v1/import', { method: 'POST', body: fd, headers: _dlHeaders() })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        if (d && d.success) {
          var im = d.imported || {};
          _toast('导入完成：收藏 ' + (im.favorites || 0) + '、歌单 ' + (im.playlists || 0) + '、记录 ' + (im.play_stats || 0) + '（跳过 ' + (d.skipped || 0) + '）');
        } else {
          _toast('导入失败：' + ((d && d.error) || '未知错误'));
        }
        return d;
      })
      .catch(function () { _toast('导入失败'); return null; });
  }
  (function bindSync() {
    var ex = document.getElementById('syncExportBtn');
    if (ex) ex.addEventListener('click', function () { exportData(); });
    var im = document.getElementById('syncImportBtn');
    var inp = document.getElementById('importFileInput');
    if (im && inp) {
      im.addEventListener('click', function () { inp.value = ''; inp.click(); });
      inp.addEventListener('change', function () { if (inp.files && inp.files[0]) importData(inp.files[0]); });
    }
  })();

  // ===== B-11 缓存管理（下载记录视图）=====
  function _fmtBytes(n) {
    n = Number(n) || 0;
    if (n < 1024) return n + ' B';
    if (n < 1024 * 1024) return (n / 1024).toFixed(1) + ' KB';
    if (n < 1024 * 1024 * 1024) return (n / 1024 / 1024).toFixed(1) + ' MB';
    return (n / 1024 / 1024 / 1024).toFixed(2) + ' GB';
  }
  function refreshCacheInfo() {
    var label = document.getElementById('cacheSizeLabel');
    var bar = document.getElementById('cacheToolbar');
    if (!label) return Promise.resolve();
    if (bar) bar.style.display = 'flex';
    return fetch('/api/my/cache', { headers: _dlHeaders() }).then(function (r) { return r.json(); }).then(function (d) {
      label.textContent = '缓存 ' + _fmtBytes(d.total_bytes) + (d.count ? ' · ' + d.count + ' 个文件' : '');
      return d;
    }).catch(function () { label.textContent = '缓存 —'; return null; });
  }
  (function bindCache() {
    var btn = document.getElementById('cacheClearBtn');
    if (btn) btn.addEventListener('click', function () {
      if (typeof window.confirm === 'function' && !window.confirm('确定清理下载缓存？进行中的下载任务不受影响。')) return;
      fetch('/api/my/cache/clear', { method: 'POST', headers: _dlHeaders() }).then(function (r) { return r.json(); }).then(function (d) {
        _toast('已清理 ' + ((d && d.deleted) || 0) + ' 个文件' + (d && d.skipped ? '（跳过 ' + d.skipped + ' 个进行中）' : ''));
        refreshCacheInfo();
      }).catch(function () { _toast('清理失败'); });
    });
  })();


  // ===== 一键清空（数据管理）=====
  var _CLEAR_LABEL = { favorites: '收藏', playlists: '歌单', history: '播放历史', notes: '笔记', tags: '标签', all: '全部数据' };
  function clearData(what) {
    var label = _CLEAR_LABEL[what];
    if (!label) return Promise.resolve(null);
    if (typeof window.confirm === 'function' && !window.confirm('确定清空' + label + '？只影响本设备，不可恢复。')) return Promise.resolve(null);
    return fetch('/api/v1/clear', { method: 'POST', headers: Object.assign({ 'Content-Type': 'application/json' }, _dlHeaders()), body: JSON.stringify({ what: what }) })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        if (d && d.success) {
          var total = 0; Object.keys(d.cleared || {}).forEach(function (k) { total += d.cleared[k] || 0; });
          _toast('已清空' + label + '（' + total + ' 条）');
          // 当前视图若是被清空的数据，刷新一下
          try {
            var v = (window.state && state.currentView) || '';
            if ((what === 'favorites' || what === 'all') && v === 'favorites' && typeof window.loadFavorites === 'function') loadFavorites();
            if ((what === 'playlists' || what === 'all') && v === 'playlists' && typeof window.loadPlaylists === 'function') loadPlaylists();
          } catch (e) {}
        } else {
          _toast('清空失败：' + ((d && d.error) || '未知错误'));
        }
        return d;
      })
      .catch(function () { _toast('清空失败'); return null; });
  }
  // 一键重置本机：清空全部数据（收藏/歌单/历史/笔记/标签）+ 恢复默认主题与设置
  var _RESET_KEYS = ['music_theme', 'music_accent', 'music_eq', 'music_viz_mode', 'music_mini',
                     'music_float_lyrics', 'music_float_lyrics_pos', 'music_notif_lyrics', 'music_sleep_mode',
                     'music_smart_rule', 'music_view_mode', 'music_nick', 'search_history', 'music_scheduled'];
  function resetAllData() {
    if (typeof window.confirm !== 'function') return Promise.resolve(null);
    if (!window.confirm('重置本机全部数据？\n\n将清空：收藏、歌单、播放历史、笔记、标签、搜索历史，并恢复默认主题和设置。\n此操作不可恢复。')) return Promise.resolve(null);
    return fetch('/api/v1/clear', { method: 'POST', headers: Object.assign({ 'Content-Type': 'application/json' }, _dlHeaders()), body: JSON.stringify({ what: 'all' }) })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        _RESET_KEYS.forEach(function (k) { try { localStorage.removeItem(k); } catch (e) {} });
        try {
          if (typeof window.setThemeMode === 'function') window.setThemeMode('dark');
          if (typeof window.setAccent === 'function') window.setAccent('purple');
        } catch (e) {}
        _toast('已重置：数据已清空，设置已恢复默认');
        setTimeout(function () { try { location.reload(); } catch (e) {} }, 900);
        return d;
      })
      .catch(function () { _toast('重置失败'); return null; });
  }
  (function bindClear() {
    var row = document.getElementById('dataMgmtSection');
    if (!row) return;
    row.querySelectorAll('[data-clear]').forEach(function (b) {
      b.addEventListener('click', function () { clearData(b.getAttribute('data-clear')); });
    });
    var rst = document.getElementById('resetAllBtn');
    if (rst) rst.addEventListener('click', resetAllData);
  })();


  // ===== F12 通知栏歌词（MediaSession position state + 可选通知；默认关）=====
  var _notifInited = false;
  function notifLyricsOn() {
    try { return localStorage.getItem('music_notif_lyrics') === '1'; } catch (e) { return false; }
  }
  function _notifCurrentLine() {
    var a = document.getElementById('audio');
    var t = a ? a.currentTime : 0;
    var lines = document.querySelectorAll('#lyricsContent .lyric-line');
    var best = '';
    for (var i = 0; i < lines.length; i++) {
      var ts = parseFloat(lines[i].dataset.time);
      if (!isNaN(ts) && t >= ts) best = lines[i].textContent || ''; else break;
    }
    return best.trim();
  }
  var _notifLastLine = null;
  function initNotifLyrics() {
    var toggle = document.getElementById('notifLyricsToggle');
    if (toggle) {
      toggle.checked = notifLyricsOn();
      if (!_notifInited) toggle.addEventListener('change', function () {
        try { localStorage.setItem('music_notif_lyrics', toggle.checked ? '1' : '0'); } catch (e) {}
      });
    }
    if (_notifInited) return;
    _notifInited = true;
    var a = document.getElementById('audio');
    if (!a) return;
    a.addEventListener('timeupdate', function () {
      if (!notifLyricsOn()) return;
      try {
        var ms = navigator.mediaSession;
        if (ms && ms.setPositionState && isFinite(a.duration) && a.duration > 0) {
          ms.setPositionState({ duration: a.duration, playbackRate: a.playbackRate, position: Math.min(a.currentTime, a.duration) });
        }
        var line = _notifCurrentLine();
        if (line && line !== _notifLastLine && ms && 'metadata' in ms) {
          _notifLastLine = line;
          var meta = ms.metadata;
          var title = (document.getElementById('nowTitle') || {}).textContent || '';
          var artist = (document.getElementById('nowArtist') || {}).textContent || '';
          // 用 MediaMetadata 把当前歌词行带进系统面板（artist 字段前缀），不另发通知
          if (window.MediaMetadata) {
            ms.metadata = new MediaMetadata({ title: line, artist: artist ? artist + ' · ' + title : title,
              artwork: meta && meta.artwork ? meta.artwork : [] });
          }
        }
      } catch (e) {}
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', initNotifLyrics); else initNotifLyrics();


  // ===== 关于 / 更新检查（打包版无 git：服务端代理 GitHub Releases）=====
  function _fmtVer(v) { var s = String(v || '').trim(); return s ? (s[0] === 'v' ? s : 'v' + s) : ''; }
  function checkForUpdate(force) {
    var st = document.getElementById('updateStatus');
    var lab = document.getElementById('appVersionLabel');
    var f = (typeof window.apiFetch === 'function') ? window.apiFetch : function (u) { return fetch(u); };
    if (st) st.textContent = '正在检查更新…';
    return f('/api/version/latest' + (force ? '?t=' + Date.now() : '')).then(function (r) { return r.json(); }).then(function (d) {
      if (!d || !d.checked) { if (st) st.textContent = '暂时无法检查更新（网络不通），稍后再试'; return d; }
      if (lab) lab.textContent = '音乐聚合播放器 · ' + _fmtVer(d.current);
      if (d.has_update) {
        if (st) {
          st.innerHTML = '';
          var a = document.createElement('a'); a.href = d.url; a.target = '_blank'; a.rel = 'noopener';
          a.textContent = '发现新版本 ' + _fmtVer(d.latest) + '，点击前往下载';
          st.appendChild(a);
        }
        _toast('发现新版本 ' + _fmtVer(d.latest));
      } else if (st) {
        st.textContent = '已是最新版本（' + _fmtVer(d.latest || d.current) + '）';
      }
      return d;
    }).catch(function () { if (st) st.textContent = '检查更新失败，请稍后再试'; return null; });
  }
  (function bindAbout() {
    var btn = document.getElementById('checkUpdateBtn');
    if (btn) btn.addEventListener('click', function () { checkForUpdate(true); });
    // 打开设置弹层时静默显示当前版本（不打 GitHub，避免每次开设置都等网络）
    var lab = document.getElementById('appVersionLabel');
    var sb = document.getElementById('settingsBtn');
    if (sb && lab) sb.addEventListener('click', function () {
      if (/_v—|v—/.test(lab.textContent)) {
        f0('/api/version/latest').then(function (r) { return r.json(); }).then(function (d) {
          if (d && d.current) lab.textContent = '音乐聚合播放器 · ' + _fmtVer(d.current);
        }).catch(function () {});
      }
    });
    function f0(u) { return (typeof window.apiFetch === 'function') ? window.apiFetch(u) : fetch(u); }
  })();


  // ===== 可选本地歌词转写（faster-whisper）：默认关；后端可用才启用开关 =====
  function asrEnabled() { try { return localStorage.getItem('music_asr_lyrics') === '1'; } catch (e) { return false; } }
  function initAsrLyrics() {
    var tg = document.getElementById('asrLyricsToggle'), st = document.getElementById('asrStatus');
    if (!tg) return;
    var f = (typeof window.apiFetch === 'function') ? window.apiFetch : function (u) { return fetch(u); };
    f('/api/transcribe/status').then(function (r) { return r.json(); }).then(function (d) {
      if (d && d.available) {
        tg.disabled = false; tg.checked = asrEnabled();
        if (st) st.textContent = '组件已就绪' + (d.model_loaded ? '（模型：' + d.model_loaded + '）' : '（首次使用会下载模型）');
      } else {
        tg.disabled = true; tg.checked = false;
        if (st) st.textContent = (d && d.note) || '未安装';
      }
    }).catch(function () { tg.disabled = true; });
    if (!tg.__asrBound) {
      tg.__asrBound = true;
      tg.addEventListener('change', function () { try { localStorage.setItem('music_asr_lyrics', tg.checked ? '1' : '0'); } catch (e) {} });
    }
  }
  // 歌词库全部没拿到时的兜底：用本地模型转写当前流
  function transcribeCurrent() {
    if (!asrEnabled()) return Promise.resolve(null);
    var a = document.getElementById('audio');
    var src = a && a.src ? String(a.src) : '';
    var i = src.indexOf('/api/stream/');
    if (i < 0) return Promise.resolve(null);
    var path = src.slice(i);
    var st = document.getElementById('asrStatus');
    if (st) st.textContent = '正在本地转写…（可能需要数十秒）';
    var f = (typeof window.apiFetch === 'function') ? window.apiFetch : function (u, o) { return fetch(u, o); };
    return f('/api/transcribe', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ url: path }) })
      .then(function (r) { return r.json(); }).then(function (d) {
        if (st) st.textContent = d && d.success ? ('转写完成：' + (d.lyrics || []).length + ' 行') : ((d && d.error) || '转写失败');
        return d && d.success ? d : null;
      }).catch(function () { if (st) st.textContent = '转写失败'; return null; });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', initAsrLyrics); else initAsrLyrics();

  window.UIv2 = {
    toggleSettings: toggleSettings,
    openPop: openPop,
    closePops: closePops,
    openSongMenu: openSongMenu,
    closeSongMenu: closeSongMenu,
    toggleGrid: toggleGrid,
    toggleQueue: toggleQueue,
    openQueue: openQueue,
    closeQueue: closeQueue,
    renderQueue: renderQueue,
    insertNext: insertNext,
    removeQueued: removeQueued,
    moveQueued: moveQueued,
    initContinue: initContinue,
    applyBgBlur: applyBgBlur,
    initShortcuts: initShortcuts,
    toggleMini: toggleMini,
    restoreMini: restoreMini,
    toggleDrawer: toggleDrawer,
    openDrawer: openDrawer,
    closeDrawer: closeDrawer,
    openNpSheet: openNpSheet,
    closeNpSheet: closeNpSheet,
    buildShareText: buildShareText,
    exportText: exportText,
    toggleFloatLyrics: toggleFloatLyrics,
    initSmart: initSmart,
    buildSmart: buildSmart,
    setSmartRule: setSmartRule,
    getSmartRule: getSmartRule,
    openComments: openComments,
    exportData: exportData,
    importData: importData,
    refreshCacheInfo: refreshCacheInfo,
    clearData: clearData,
    initNotifLyrics: initNotifLyrics,
    checkForUpdate: checkForUpdate,
    initAsrLyrics: initAsrLyrics,
    transcribeCurrent: transcribeCurrent
  };
})();
