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

  // 点击弹层 / 开关按钮之外的区域关闭所有弹层（含歌曲 ⋯ 菜单）
  document.addEventListener('click', function (e) {
    if (e.target && e.target.closest &&
        e.target.closest('#settingsPop, #playerMorePop, #settingsBtn, #moreBtn, #songMenu, .song-menu-btn')) return;
    closePops();
    closeSongMenu();
  });

  // Escape 关闭
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape') { closePops(); closeSongMenu(); }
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
    else if (action === 'insert-next') UIv2.insertNext();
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
      if (use) use.setAttribute('href', on ? '#i-list' : '#i-grid');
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

  window.UIv2 = {
    toggleSettings: toggleSettings,
    openPop: openPop,
    closePops: closePops,
    openSongMenu: openSongMenu,
    closeSongMenu: closeSongMenu,
    toggleGrid: toggleGrid,
    // Task 3 接管真实实现；本任务先留空壳，菜单点击安全 no-op
    insertNext: function () {}
  };
})();
