window.__JS_STARTED = false;
try {
const API = "/api";
    function escapeHtml(str) {
        if (!str) return '';
        var div = document.createElement('div');
        div.appendChild(document.createTextNode(str));
        return div.innerHTML;
    }

window.__APP_VERSION = "20260606-commercial-polish";
    let state = {
      multiSelectMode: false,
      multiSelectSongs: [],
      currentView: 'search',
      queue: [],
      currentIndex: -1,
      isPlaying: false,
      playMode: 0,
      searchResults: [],
      playing: false,
      _currentRenderSongs: null,
      _searched: false
    };
    window.state = state;  // F1: expose queue/currentIndex for ui.v2.js and frontend tests
    const audio = document.getElementById('audio');
    audio.preload = 'auto';
    // 预缓冲优化: 减少缓冲延迟，实现秒播
    audio.buffered = audio.buffered || { length: 0, start: function() {}, end: function() {} };
    const eqBars = document.getElementById('eqBars');
    let _downloadsEnabled = true;  // by /api/capabilities (packaged client build has no download component)
    window.__downloadsEnabled = true;  // window mirror for ui.v2.js (lexical binding is not readable cross-file)

    // ===== 鍚庡彴鎾斁淇濇寔锛圥akePlus/Tauri鎵撳寘搴旂敤鍒囧埌鍚庡彴鏃堕槻姝㈤煶棰戞殏鍋滐級 =====
    (function initBackgroundPlay() {
      var keepAliveInterval = null;
      var wasPlayingBeforeHide = false;

      // 椤甸潰鍙鎬у彉鍖栨椂淇濇寔鎾斁
      document.addEventListener('visibilitychange', function() {
        if (document.hidden) {
          // 椤甸潰闅愯棌锛氳褰曞綋鍓嶆挱鏀剧姸鎬?
          wasPlayingBeforeHide = !audio.paused && audio.src;
          if (wasPlayingBeforeHide) {
            // 关键：后台/锁屏时 Android Chrome 会挂起 AudioContext（音频走 WebAudio 图），
            // 必须恢复；配合 mediaSession.playbackState='playing' 才能后台续播
            try { var _c = window.__audioCtx; if (_c && _c.state === 'suspended') _c.resume().catch(function(){}); } catch(e) {}
            try { if ('mediaSession' in navigator) navigator.mediaSession.playbackState = 'playing'; } catch(e) {}
          // 璁剧疆濯掍綋浼氳瘽锛堣绯荤粺鐭ラ亾杩欐槸涓€涓鍦ㄦ挱鏀剧殑濯掍綋锛?
          try {
              if ('mediaSession' in navigator) {
                navigator.mediaSession.setActionHandler('play', function() { audio.play().catch(function(){}); });
                navigator.mediaSession.setActionHandler('pause', function() { audio.pause(); });
                navigator.mediaSession.setActionHandler('stop', function() { audio.pause(); });
                // 灏濊瘯璁剧疆濯掍綋鍏冩暟鎹紙閮ㄥ垎绯荤粺鎹淇濇寔鎾斁锛?
                navigator.mediaSession.metadata = new MediaMetadata({
                  title: document.getElementById('nowTitle')?.textContent || '音乐',
                  artist: document.getElementById('nowArtist')?.textContent || '',
                  artwork: [{ src: document.getElementById('nowCover')?.src || '', sizes: '96x96', type: 'image/jpeg' }]
                });
              }
            } catch(e) {}
            // 鍚姩蹇冭烦锛氬畾鏈熷敜閱扺ebview鐨勯煶棰戝紩鎿?
            keepAliveInterval = setInterval(function() {
              if (!audio.paused && audio.src) {
                var t = audio.currentTime;
                audio.currentTime = t + 0.001;
                audio.currentTime = t;
              }
            }, 15000);
          }
        } else {
          // 椤甸潰鎭㈠锛氭仮澶嶆挱鏀剧姸鎬?
          if (keepAliveInterval) {
            clearInterval(keepAliveInterval);
            keepAliveInterval = null;
          }
          if (wasPlayingBeforeHide && audio.paused && audio.src) {
            audio.play().catch(function(){});
          }
          wasPlayingBeforeHide = false;
        }
      });

      // 棰濆锛氬獟浣撲細璇滱PI锛堣绯荤粺绾у獟浣撴帶浠跺彲浠ユ帶鍒舵挱鏀撅級
      if ('mediaSession' in navigator) {
        try {
          navigator.mediaSession.setActionHandler('play', function() { audio.play().catch(function(){}); });
          navigator.mediaSession.setActionHandler('pause', function() { audio.pause(); });
          navigator.mediaSession.setActionHandler('stop', function() { audio.pause(); });
        } catch(e) {}
      }
      // playbackState 同步：Chrome Android 后台续播 WebAudio 的判定依据
      try {
        audio.addEventListener('play', function() { if ('mediaSession' in navigator) navigator.mediaSession.playbackState = 'playing'; });
        audio.addEventListener('pause', function() { if ('mediaSession' in navigator) navigator.mediaSession.playbackState = 'paused'; });
      } catch(e) {}
    })();

    // ===== 宸ュ叿鍑芥暟 =====
    function formatTime(s) {
      if (!s || isNaN(s)) return '0:00';
      const m = Math.floor(s / 60);
      const sec = Math.floor(s % 60);
      return m + ':' + (sec < 10 ? '0' : '') + sec;
    }
    function fixCoverUrl(url) {
      if (!url) return "";
      if (url.startsWith && url.startsWith('//')) url = 'https:' + url;
      // B绔欏皝闈㈣蛋鍥剧墖浠ｇ悊鍔犻€熷苟缁曡繃闃茬洍閾?
      if (url.indexOf && url.indexOf('hdslb.com') > -1 || (url.indexOf && url.indexOf('bilibili.com') > -1)) {
        return '/api/image/proxy?url=' + encodeURIComponent(url);
      }
      return url;
    }
    function showToast(msg, dur) {
      const t = document.getElementById('toast');
      t.textContent = msg;
      t.classList.add('show');
      setTimeout(() => t.classList.remove('show'), dur || 2500);
    }

    // ===== B-5 主题与色板 =====
    // v2: 扁平强调色（无渐变）；默认槽位对齐设计 token #22c55e
    var _accentPalette = {
      purple: { start: '#22c55e', end: '#22c55e', press: '#16a34a' },
      cherry: { start: '#f5576c', end: '#f5576c', press: '#d94357' },
      lime:   { start: '#38f9d7', end: '#38f9d7', press: '#21d0b3' },
      sky:    { start: '#4facfe', end: '#4facfe', press: '#2b8de0' },
      amber:  { start: '#fda085', end: '#fda085', press: '#e07f62' }
    };
    var _themeMql = null;

    (function initTheme() {
      // 迁移旧 localStorage key
      var old = localStorage.getItem('theme');
      if (old && !localStorage.getItem('music_theme')) localStorage.setItem('music_theme', old);
      var mode = localStorage.getItem('music_theme') || 'dark';
      var accent = localStorage.getItem('music_accent') || 'purple';
      applyThemeMode(mode);
      applyAccent(accent);
      // 监听系统主题变化（仅 system 模式生效）
      if (window.matchMedia) {
        _themeMql = window.matchMedia('(prefers-color-scheme: dark)');
        var onSysChange = function() {
          if ((localStorage.getItem('music_theme') || 'dark') === 'system') {
            applyThemeColors(_themeMql.matches ? 'dark' : 'light');
            _highlightThemeBtns('system');
          }
        };
        if (_themeMql.addEventListener) _themeMql.addEventListener('change', onSysChange);
        else if (_themeMql.addListener) _themeMql.addListener(onSysChange);
      }
    })();

    function setThemeMode(mode) {
      localStorage.setItem('music_theme', mode);
      applyThemeMode(mode);
    }

    function applyThemeMode(mode) {
      _highlightThemeBtns(mode);
      if (mode === 'system') {
        var isDark = _themeMql ? _themeMql.matches : true;
        applyThemeColors(isDark ? 'dark' : 'light');
      } else {
        applyThemeColors(mode);
      }
    }

    function _highlightThemeBtns(mode) {
      ['Dark', 'Light', 'System'].forEach(function(name) {
        var btn = document.getElementById('themeBtn' + name);
        if (btn) btn.style.borderColor = (name.toLowerCase() === mode) ? 'var(--primary-start)' : 'var(--border)';
      });
    }

    function applyThemeColors(mode) {
      var accent = localStorage.getItem('music_accent') || 'purple';
      var pal = _accentPalette[accent] || _accentPalette.purple;
      if (mode === 'light') {
        document.documentElement.style.setProperty('--bg', '#f7f7f8');
        document.documentElement.style.setProperty('--card', '#ffffff');
        document.documentElement.style.setProperty('--border', '#e4e4e7');
        document.documentElement.style.setProperty('--fg', '#18181b');
        document.documentElement.style.setProperty('--text-dim', '#71717a');
        document.documentElement.style.setProperty('--primary-start', pal.start);
        document.documentElement.style.setProperty('--primary-end', pal.end);
        document.documentElement.style.setProperty('--accent', pal.start);
        document.documentElement.style.setProperty('--accent-press', pal.press || pal.start);
        document.documentElement.style.setProperty('--input-bg', 'rgba(0, 0, 0, 0.04)');
        document.documentElement.style.setProperty('--input-border', '#e4e4e7');
        document.documentElement.style.setProperty('--song-card-bg', '#ffffff');
        document.documentElement.style.setProperty('--song-card-border', '#e4e4e7');
        document.documentElement.setAttribute('data-theme', 'light');
      } else {
        document.documentElement.style.setProperty('--bg', '#0b0b0d');
        document.documentElement.style.setProperty('--card', '#141416');
        document.documentElement.style.setProperty('--border', '#232326');
        document.documentElement.style.setProperty('--fg', '#f4f4f5');
        document.documentElement.style.setProperty('--text-dim', '#a1a1aa');
        document.documentElement.style.setProperty('--primary-start', pal.start);
        document.documentElement.style.setProperty('--primary-end', pal.end);
        document.documentElement.style.setProperty('--accent', pal.start);
        document.documentElement.style.setProperty('--accent-press', pal.press || pal.start);
        document.documentElement.style.setProperty('--input-bg', 'rgba(255, 255, 255, 0.06)');
        document.documentElement.style.setProperty('--input-border', '#232326');
        document.documentElement.style.setProperty('--song-card-bg', '#141416');
        document.documentElement.style.setProperty('--song-card-border', '#232326');
        document.documentElement.setAttribute('data-theme', 'dark');
      }
    }

    function setAccent(accent) {
      localStorage.setItem('music_accent', accent);
      applyAccent(accent);
    }

    function applyAccent(accent) {
      // 高亮当前色板按钮
      document.querySelectorAll('[data-accent]').forEach(function(btn) {
        btn.style.borderColor = (btn.getAttribute('data-accent') === accent) ? 'var(--fg)' : 'transparent';
      });
      // 重新应用当前模式以更新 primary 颜色
      var mode = localStorage.getItem('music_theme') || 'dark';
      applyThemeMode(mode);
    }

    // 兼容旧 toggleTheme 调用
    function toggleTheme() {
      var current = localStorage.getItem('music_theme') || 'dark';
      var next = current === 'dark' ? 'light' : 'dark';
      setThemeMode(next);
    }

    // ===== 鎾斁鍣ㄩ潰鏉垮垏鎹?=====
    var currentPlayerPanel = 0;
    function switchPlayerPanel(idx) {
      currentPlayerPanel = idx;
      document.getElementById('playerPanel').classList.toggle('active', idx === 0);
      document.getElementById('vizPanel').classList.toggle('active', idx === 1);
      document.querySelectorAll('.panel-dot').forEach(function(d,i){d.classList.toggle('active',i===idx);});
      if (idx === 1 && !vizInitialized) initViz();
    }

    // ===== v2: play/pause button icon (SVG sprite via <use>, text fallback) =====
    function setPlayIcon(playing) {
      var b = document.getElementById('btnPlay');
      if (!b) return;
      var use = b.querySelector ? b.querySelector('use') : null;
      if (use) {
        use.setAttribute('href', playing ? '#i-pause' : '#i-play');
      } else {
        b.textContent = playing ? '\u23F8' : '\u25B6';
      }
      b.setAttribute('aria-label', playing ? '\u6682\u505C' : '\u64AD\u653E');
      b.title = '\u64AD\u653E/\u6682\u505C';
    }


    // ===== 设备ID身份（公开版：无登录，数据按设备分桶） =====
    function getDeviceId() {
      let id = localStorage.getItem('music_device_id');
      if (!id) {
        id = (window.crypto && crypto.randomUUID)
          ? crypto.randomUUID().replace(/-/g, '')
          : Date.now().toString(36) + Math.random().toString(36).slice(2, 10);
        localStorage.setItem('music_device_id', id);
      }
      return id;
    }

    function apiFetch(url, options = {}) {
      options.headers = options.headers || {};
      options.headers['X-Device-Id'] = getDeviceId();
      return fetch(url, options);
    }

    // 一次性认领提示：本机存在未登录时期(default桶)数据时询问导入
    function maybeClaimDefault() {
      if (localStorage.getItem('claim_prompted')) return;
      apiFetch(API + '/my/claim-default/check').then(r => r.json()).then(d => {
        if (d && d.total > 0) {
          if (confirm('发现本机未登录时期的数据 ' + d.total + ' 条（收藏/歌单/播放记录），是否导入到本设备？')) {
            apiFetch(API + '/my/claim-default', { method: 'POST' }).then(r => r.json()).then(res => {
              if (res && res.success) {
                showToast('已导入 ' + (res.transferred.favorites + res.transferred.playlists + res.transferred.play_stats) + ' 条数据');
                if (typeof loadFavorites === 'function') loadFavorites();
                if (typeof loadMyMusic === 'function') loadMyMusic();
              }
            }).catch(() => {});
          }
        }
        localStorage.setItem('claim_prompted', '1');
      }).catch(() => {});
    }

// ===== 鎼滅储 =====
    function performSearch() {
      const q = document.getElementById('searchBox').value.trim();
      if (!q) return;
      // 在收藏/歌单等视图里搜索 → 自动切回搜索视图（用户：留在原页面很别扭）
      if (state.currentView !== 'search') { try { switchView('search'); } catch (e) {} }
      saveSearchHistory(q);
      state._searched = true;
      state.searchResults = [];
      document.getElementById('songList').innerHTML = '<div class="empty-state"><svg class="ic empty-ic pulse"><use href="#i-search"/></svg><p>正在搜索并过滤不可播放歌曲...</p><p style="font-size:12px;color:var(--text-dim);margin-top:6px">三源实时搜索，结果按可播放性过滤</p></div>';
      // 无限滚动状态
      state.searchPage = 1; state.searchHasMore = true; state.searchLoading = false; state.searchQuery = q;
      apiFetch(API + '/search?q=' + encodeURIComponent(q) + '&limit=20&page=1').then(r => {
        if (r._blocked) {
          return null;
        }
        return r.json();
      }).then(d => {
        if (!d || state.searchQuery !== q) return;
        if (!d.results || !d.results.length) {
          document.getElementById('songList').innerHTML = '<div class="empty-state"><span class="icon">😩</span><p>未找到结果</p></div>';
          return;
        }
        state.searchResults = d.results;
        state.queue = d.results;
        state.currentIndex = -1;
        state.searchHasMore = d.has_more !== false;
        renderSongs(d.results);
        _ensureSearchSentinel(d.has_more !== false);
      }).catch(() => {
        document.getElementById('songList').innerHTML = '<div class="empty-state"><span class="icon">😩</span><p>搜索失败，请稍后再试</p><p style="font-size:12px;color:var(--text-dim);margin-top:6px">可能是B站接口波动或网络超时</p></div>';
      });
    }
    // ===== 无限滚动：滚到底自动加载下一页 =====
    var _searchObserver = null;
    var _searchScrollBound = false;
    function _ensureSearchSentinel(hasMore) {
      var list = document.getElementById('songList');
      if (!list) return;
      var old = document.getElementById('searchSentinel'); if (old) old.remove();
      var hint = document.getElementById('searchMoreHint'); if (hint) hint.remove();
      if (!hasMore) {
        var end = document.createElement('div');
        end.id = 'searchMoreHint'; end.className = 'search-more-hint';
        end.textContent = state.searchResults && state.searchResults.length ? '已经到底啦' : '';
        if (end.textContent) list.appendChild(end);
        return;
      }
      var sent = document.createElement('div');
      sent.id = 'searchSentinel'; sent.className = 'search-sentinel'; sent.setAttribute('aria-hidden', 'true');
      list.appendChild(sent);
      // root 不绑定具体滚动容器（手机端可能是 body/window 在滚），用视口 + 300px 余量
      if (!_searchObserver && 'IntersectionObserver' in window) {
        _searchObserver = new IntersectionObserver(function (entries) {
          if (entries.some(function (e) { return e.isIntersecting; })) loadMoreSearch();
        }, { root: null, rootMargin: '900px 0px' });
      }
      if (_searchObserver) _searchObserver.observe(sent);
      // 兜底：任何滚动来源（#mainContent / window / 父容器）都检查哨兵是否接近视口底部
      if (!_searchScrollBound) {
        _searchScrollBound = true;
        var onScroll = function () {
          if (state.searchLoading || !state.searchHasMore || state.currentView !== 'search') return;
          var s2 = document.getElementById('searchSentinel');
          if (!s2) return;
          var r = s2.getBoundingClientRect();
          if (r.top < window.innerHeight + 900 && r.bottom > -300) loadMoreSearch();
        };
        document.addEventListener('scroll', onScroll, true);   // capture：捕获所有容器的 scroll
        window.addEventListener('scroll', onScroll, { passive: true });
        // 触屏：手指抬起时也检查（部分 WebView 不派发 scroll）
        document.addEventListener('touchend', function () { setTimeout(onScroll, 50); }, { passive: true });
      }
    }
    window.loadMoreSearch = loadMoreSearch;
    function loadMoreSearch() {
      if (state.searchLoading || !state.searchHasMore || !state.searchQuery) return;
      if (state.currentView !== 'search') return;
      state.searchLoading = true;
      var sent = document.getElementById('searchSentinel');
      if (sent) { sent.innerHTML = '<span class="search-loading"><svg class="ic empty-ic pulse"><use href="#i-search"/></svg> 加载中…</span>'; }
      var q = state.searchQuery, nextPage = (state.searchPage || 1) + 1;
      apiFetch(API + '/search?q=' + encodeURIComponent(q) + '&limit=20&page=' + nextPage).then(function (r) { return r._blocked ? null : r.json(); }).then(function (d) {
        state.searchLoading = false;
        if (!d || state.searchQuery !== q) return;
        if (d.results && d.results.length) {
          // 去重合并（按 id）
          var have = {}; (state.searchResults || []).forEach(function (s) { have[s.id] = 1; });
          var fresh = d.results.filter(function (s) { return !have[s.id]; });
          state.searchPage = nextPage;
          state.searchResults = (state.searchResults || []).concat(fresh);
          state.queue = state.searchResults;
          if (fresh.length) renderSongs(fresh, true);
          state.searchHasMore = d.has_more !== false && fresh.length > 0;
          _ensureSearchSentinel(state.searchHasMore);
          if (!fresh.length && state.searchHasMore) loadMoreSearch();   // 整页重复 → 再翻一页
        } else {
          state.searchHasMore = false;
          _ensureSearchSentinel(false);
        }
      }).catch(function () {
        state.searchLoading = false;
        var s2 = document.getElementById('searchSentinel');
        if (s2) { s2.innerHTML = '<span class="search-retry">加载失败，点击重试</span>'; s2.onclick = loadMoreSearch; }
      });
    }
    document.getElementById('searchBox').addEventListener('keydown', e => {
      if (e.key === 'Enter') { performSearch(); hideSearchSuggest(); }
    });

    // ===== B-4 搜索历史 + 联想下拉 =====
    function loadSearchHistory() {
      try { return JSON.parse(localStorage.getItem('search_history') || '[]'); } catch(e) { return []; }
    }
    function saveSearchHistory(q) {
      var h = loadSearchHistory().filter(function(x) { return x !== q; });
      h.unshift(q);
      if (h.length > 20) h = h.slice(0, 20);
      localStorage.setItem('search_history', JSON.stringify(h));
    }
    function showSearchSuggest() {
      var box = document.getElementById('searchBox');
      var panel = document.getElementById('searchSuggest');
      if (!box || !panel) return;
      var q = box.value.trim();
      var html = '';
      if (!q) {
        var h = loadSearchHistory();
        if (h.length > 0) {
          html += '<div style="padding:6px 12px;font-size:0.72rem;color:var(--text-dim);display:flex;justify-content:space-between;">搜索历史<button onclick="clearSearchHistory()" style="background:transparent;border:none;color:var(--text-dim);cursor:pointer;font-size:0.7rem;">清空</button></div>';
          h.forEach(function(item) {
            html += '<div onclick="pickSuggest(\'' + item.replace(/'/g, "\\'") + '\')" style="padding:8px 12px;cursor:pointer;font-size:0.85rem;border-top:1px solid var(--border);display:flex;align-items:center;gap:6px;"><svg class="ic" style="width:14px;height:14px;flex-shrink:0;color:var(--text-dim);"><use href="#i-history"/></svg><span>' + escapeHtml(item) + '</span></div>';
          });
        } else {
          html = '<div style="padding:10px 12px;font-size:0.78rem;color:var(--text-dim);">暂无搜索历史</div>';
        }
      }
      apiFetch(API + '/search/suggest?q=' + encodeURIComponent(q)).then(r => r.json()).then(function(d) {
        var sg = (d && d.suggestions) || [];
        sg.forEach(function(s) {
          html += '<div onclick="pickSuggest(\'' + String(s).replace(/'/g, "\\'") + '\')" style="padding:8px 12px;cursor:pointer;font-size:0.85rem;border-top:1px solid var(--border);display:flex;align-items:center;gap:6px;"><svg class="ic" style="width:14px;height:14px;flex-shrink:0;color:var(--text-dim);"><use href="#i-search"/></svg><span>' + escapeHtml(s) + '</span></div>';
        });
        panel.innerHTML = html;
        panel.style.display = html ? 'block' : 'none';
      }).catch(function() { panel.style.display = 'none'; });
    }
    function hideSearchSuggest() {
      var panel = document.getElementById('searchSuggest');
      if (panel) setTimeout(function() { panel.style.display = 'none'; }, 150);
    }
    function pickSuggest(q) {
      var box = document.getElementById('searchBox');
      if (box) box.value = q;
      hideSearchSuggest();
      performSearch();
    }
    function clearSearchHistory() {
      localStorage.removeItem('search_history');
      showSearchSuggest();
    }
    var _searchBox = document.getElementById('searchBox');
    _searchBox.addEventListener('focus', showSearchSuggest);
    _searchBox.addEventListener('input', showSearchSuggest);
    _searchBox.addEventListener('blur', hideSearchSuggest);

    function formatDuration(sec) {
      sec = sec || 0;
      var m = Math.floor(sec / 60), s = Math.floor(sec % 60);
      return m + ':' + (s < 10 ? '0' + s : s);
    }


    // ===== 娓叉煋姝屾洸鍒楄〃 =====
    // ===== B-8 歌曲信息面板 + 相似歌曲 =====
    function showSongInfo(song) {
      var panel = document.getElementById('songInfoPanel');
      var content = document.getElementById('songInfoContent');
      var relList = document.getElementById('relatedSongsList');
      if (!panel || !content) return;
      var sid = song._bvid || song.id || '';
      var platform = (sid.indexOf('bilibili_') === 0 || song.platform === 'bilibili') ? '哔哩哔哩' : (song.platform || '未知');
      var bvid = song._bvid || (sid.indexOf('bilibili_') === 0 ? sid.replace('bilibili_', '') : '');
      var rows = [
        ['标题', escapeHtml(song.title || '未知')],
        ['歌手', escapeHtml(song.artist || '未知')],
        ['平台', escapeHtml(platform)],
        ['时长', song.duration ? formatTime(song.duration) : '—'],
      ];
      if (bvid) rows.push(['BV号', bvid]);
      if (song.url) rows.push(['原始链接', '<a href="' + song.url + '" target="_blank" style="color:var(--primary-start);">打开原站</a>']);
      content.innerHTML = rows.map(function(r) { return '<div><span style="opacity:0.7;display:inline-block;min-width:56px;">' + r[0] + '</span>' + r[1] + '</div>'; }).join('');
      relList.innerHTML = '<div style="font-size:0.75rem;opacity:0.6;">加载中…</div>';
      panel.style.display = 'block';
      apiFetch(API + '/related?song_id=' + encodeURIComponent(sid)).then(r => r.json()).then(data => {
        var songs2 = data.songs || [];
        if (!songs2.length) { relList.innerHTML = '<div style="font-size:0.75rem;opacity:0.6;">暂无相似歌曲（多听几首同类型歌曲后会更准）</div>'; return; }
        relList.innerHTML = '';
        songs2.forEach(function(s) {
          var row = document.createElement('div');
          row.style.cssText = 'display:flex;align-items:center;gap:8px;padding:4px 6px;border-radius:6px;cursor:pointer;background:var(--input-bg);';
          row.innerHTML = '<img src="' + fixCoverUrl(s.cover_url) + '" style="width:32px;height:32px;border-radius:6px;object-fit:cover;" onerror="this.style.display=&quot;none&quot;" /><div style="flex:1;min-width:0;"><div style="font-size:0.78rem;color:var(--fg);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">' + escapeHtml(s.title || '') + '</div><div style="font-size:0.7rem;opacity:0.7;">' + escapeHtml(s.artist || '') + '</div></div>';
          row.onclick = function() { playSong(s); closeSongInfo(); };
          relList.appendChild(row);
        });
      }).catch(function() {
        relList.innerHTML = '<div style="font-size:0.75rem;opacity:0.6;">加载失败</div>';
      });
    }
    function closeSongInfo() {
      var panel = document.getElementById('songInfoPanel');
      if (panel) panel.style.display = 'none';
    }

    // ===== 多音源：显示名与标签 =====
    var _SOURCE_NAMES = { bilibili: '哔哩哔哩', netease: '网易云音乐', migu: '咪咕音乐' };
    function sourceDisplayName(platform) {
      return _SOURCE_NAMES[platform] || platform || '未知音源';
    }
    function sourceBadge(song) {
      var p = song && song.platform;
      if (!p || p === 'bilibili') return '';                 // 默认源不加标签，保持原样
      return ' <span class="source-badge" data-source="' + escapeHtml(p) + '" style="margin-left:6px;font-size:0.68rem;padding:1px 6px;border-radius:4px;background:rgba(102,126,234,0.18);color:var(--text-dim);">' + escapeHtml(sourceDisplayName(p)) + '</span>';
    }

    function renderSongs(songs, append) {
      const list = document.getElementById('songList');
      if (!songs || songs.length === 0) {
        if (!append) list.innerHTML = '<div class="empty-state"><span class="icon">😩</span><p>未找到结果</p></div>';
        return;
      }
      if (!append) {
        list.innerHTML = '';
      } else {
        // 追加模式：先摘掉哨兵与提示，渲染完再放回底部
        var sent = document.getElementById('searchSentinel'); if (sent) sent.remove();
        var more = document.getElementById('searchMoreHint'); if (more) more.remove();
        var empty = list.querySelector('.empty-state'); if (empty) empty.remove();
      }
      // 澶氶€夋ā寮忥細椤堕儴鏄剧ず涓嬭浇鎸夐挳+清空鎸夐挳
      if (state.multiSelectMode) {
        var dlBar = document.createElement('div');
        dlBar.style.cssText = 'margin-bottom:10px;padding:8px 12px;background:rgba(102,126,234,0.15);border-radius:8px;display:flex;align-items:center;justify-content:space-between;';
        dlBar.innerHTML = '<span style="font-size:0.85rem;">已选' + state.multiSelectSongs.length + ' 首</span><div style="display:flex;gap:8px;"><button onclick="clearMultiSelect()" style="padding:6px 12px;background:transparent;color:var(--text-dim);border:1px solid var(--border);border-radius:6px;cursor:pointer;font-size:0.8rem;">✓清空</button><button onclick="downloadSelected()" style="padding:6px 16px;background:linear-gradient(135deg,var(--primary-start),var(--primary-end));color:#fff;border:none;border-radius:6px;cursor:pointer;font-size:0.8rem;">下载全部</button></div>';
        list.appendChild(dlBar);
      }
      songs.forEach((song, i) => {
        const card = document.createElement('div');
        card.className = 'song-card';
        card.setAttribute('data-song-idx', String(i));
        // 澶氶€夋ā寮忥細宸︿晶澶嶉€夋
        if (state.multiSelectMode) {
          var sidCheck = song._bvid || song.id || '';
          var isChecked = state.multiSelectSongs.some(function(s) { return (s._bvid || s.id) === sidCheck; });
          var chk = document.createElement('div');
          chk.style.cssText = 'width:22px;height:22px;border:2px solid ' + (isChecked ? 'var(--primary-start)' : 'var(--border)') + ';border-radius:4px;display:flex;align-items:center;justify-content:center;flex-shrink:0;cursor:pointer;margin-right:4px;';
          chk.innerHTML = isChecked ? '<svg class="ic" style="width:14px;height:14px;color:var(--primary-start);"><use href="#i-check"/></svg>' : '';
          chk.onclick = function(e) { e.stopPropagation(); toggleSongSelect(song); };
          card.appendChild(chk);
        }
        const cover = document.createElement('img');
        cover.className = 'song-cover';
        cover.src = fixCoverUrl(song.cover_url);
        if (!cover.src || cover.src === '') {
          cover.src = 'data:image/svg+xml;base64,PHN2ZyB3aWR0aD0iNTYiIGhlaWdodD0iNTYiIHZpZXdCb3g9IjAgMCA1NiA1NiIgZmlsbD0ibm9uZSIgeG1sbnM9Imh0dHA6Ly93d3cudzMub3JnLzIwMDAvc3ZnIj48cmVjdCB3aWR0aD0iNTYiIGhlaWdodD0iNTYiIHJ4PSIxMCIgZmlsbD0iIzJhMmEyYSIvPjx0ZXh0IHg9IjI4IiB5PSIzNCIgdGV4dC1hbmNob3I9Im1pZGRsZSIgZm9udC1zaXplPSIyNCIgZmlsbD0iIzY2N2VlYSI+4pySPC90ZXh0Pjwvc3ZnPg==';
        }
        cover.onerror = function() { 
          this.src = 'data:image/svg+xml;base64,PHN2ZyB3aWR0aD0iNTYiIGhlaWdodD0iNTYiIHZpZXdCb3g9IjAgMCA1NiA1NiIgZmlsbD0ibm9uZSIgeG1sbnM9Imh0dHA6Ly93d3cudzMub3JnLzIwMDAvc3ZnIj48cmVjdCB3aWR0aD0iNTYiIGhlaWdodD0iNTYiIHJ4PSIxMCIgZmlsbD0iIzJhMmEyYSIvPjx0ZXh0IHg9IjI4IiB5PSIzNCIgdGV4dC1hbmNob3I9Im1pZGRsZSIgZm9udC1zaXplPSIyNCIgZmlsbD0iIzY2N2VlYSI+4pySPC90ZXh0Pjwvc3ZnPg=='; 
          this.onerror = null; 
        };
        card.appendChild(cover);
        const info = document.createElement('div');
        info.className = 'song-info';
        info.innerHTML = '<div class="song-title">' + (song.rank ? '<span style="color:#ffa500;font-weight:700;margin-right:4px;">#' + song.rank + '</span>' : '') + escapeHtml(song.title || '未知') + (song._reason ? '<span class="recommend-badge">' + escapeHtml(song._reason) + '</span>' : '') + (song.plays ? '<span class="recommend-badge">🎟' + song.plays + '次</span>' : '') + '</div><div class="song-artist">' + escapeHtml(song.artist || '') + sourceBadge(song) + '</div>';
        card.appendChild(info);
        const actions = document.createElement('div');
        actions.className = 'song-actions';
        const playBtn = document.createElement('button');
        playBtn.className = 'action-btn icon-only';
        playBtn.setAttribute('aria-label', '播放');
        playBtn.setAttribute('title', '播放');
        playBtn.innerHTML = '<svg class="ic"><use href="#i-play"/></svg>';
        playBtn.onclick = (e) => {
          if (state.multiSelectMode) { toggleSongSelect(song); return; }
          // 确保state.queue包含当前歌曲列表（解决切歌不生效问题）
          if (state._currentRenderSongs !== songs) {
            state._currentRenderSongs = songs;
            state.queue = songs.slice();
            state.currentIndex = i;
          }
          playSong(song);
        };
        actions.appendChild(playBtn);
        // 整卡可点（手机上播放圆钮隐藏，点封面/标题即播放）；按钮区自己的点击不冒泡到这里
        card.addEventListener('click', function (e) {
          if (state.multiSelectMode) return;
          if (e.target.closest('button')) return;
          if (state._currentRenderSongs !== songs) {
            state._currentRenderSongs = songs;
            state.queue = songs.slice();
            state.currentIndex = i;
          }
          playSong(song);
        });
        // 下载支持 B 站源（MP3/MP4）与网易云（仅 MP3）；其他平台不显示按钮
        // F2: 下载入口移入行内 ⋯ 菜单（UIv2.openSongMenu）
        const favBtn = document.createElement('button');
        favBtn.className = 'action-btn icon-only';
        const isFav = song.favorited;
        favBtn.setAttribute('aria-label', isFav ? '取消收藏' : '收藏');
        favBtn.setAttribute('title', isFav ? '取消收藏' : '收藏');
        favBtn.innerHTML = '<svg class="ic"><use href="' + (isFav ? '#i-heart-filled' : '#i-heart') + '"/></svg>';
        favBtn.classList.toggle('fav-active', isFav);
        favBtn.onclick = () => toggleFavorite(song, favBtn);
        actions.appendChild(favBtn);
        const menuBtnLocal = document.createElement('button');
        menuBtnLocal.className = 'song-menu-btn';
        menuBtnLocal.setAttribute('aria-label', '更多操作');
        menuBtnLocal.setAttribute('title', '更多操作');
        menuBtnLocal.innerHTML = '<svg class="ic"><use href="#i-more"/></svg>';
        menuBtnLocal.style.display = state.multiSelectMode ? 'none' : '';
        menuBtnLocal.onclick = (e) => {
          e.stopPropagation();
          if (window.UIv2 && typeof UIv2.openSongMenu === 'function') UIv2.openSongMenu(song, menuBtnLocal);
        };
        actions.appendChild(menuBtnLocal);
        card.appendChild(actions);
    // 澶氶€夋ā寮忎笅鐐瑰嚮鍗＄墖鍒囨崲閫夋嫨
        if (state.multiSelectMode) {
          card.style.cursor = 'pointer';
          card.onclick = function() { toggleSongSelect(song); };
        } else {
          card.style.cursor = 'default';
        }
        list.appendChild(card);
      });
    }

    // ===== 鎾斁 =====

    // 楂樹寒褰撳墠鎾斁姝屾洸
    function highlightCurrentSong(song) {
      var cards = document.querySelectorAll('.song-card');
      var sid = song._bvid || song.id || '';
      cards.forEach(function(card) {
        var cardId = card.getAttribute('data-song-id') || '';
        if (cardId === sid) {
          card.classList.add('playing');
        } else {
          card.classList.remove('playing');
        }
      });
    }

    function playAtIndex(i) {
      if (i < 0 || i >= state.queue.length) return;
      state.currentIndex = i;
      playSong(state.queue[i]);
      if (window.UIv2 && typeof UIv2.renderQueue === 'function') { UIv2.renderQueue(); }
    }
    function playSong(song) {
      // 闃叉骞跺彂鎾斁锛氭爣璁版鍦ㄥ姞杞戒腑
      if (state.playing) return;
      state.playing = true;
      // 鏇存柊鎾斁鎸夐挳鐘舵€?
      var playBtn = document.getElementById('btnPlay');
      if (playBtn) setPlayIcon(true);
      // 鏇存柊UI锛氬綋鍓嶆瓕鏇查珮浜?      highlightCurrentSong(song)
      ;

      apiFetch(API + '/player/url', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ song })
      }).then(r => {
        if (r._blocked) {
              return null;
        }
        return r.json();
      }).then(data => {
        // 妫€鏌ユ挱鏀惧け璐ユ垨娌℃湁URL
        if (!data) {
          state.playing = false;
          if (playBtn) setPlayIcon(false);
          showToast('播放链接获取失败，请重试');
          return;
        }
        if (!data.url) {
          state.playing = false;
          if (playBtn) setPlayIcon(false);
          showToast('获取播放链接失败，该歌曲暂不可用');
          return;
        }
        // 纭繚姝屾洸鍦ㄩ槦鍒椾腑锛堥槻姝㈡帹鑽?鎺掕涓偣鎾斁鍏ョ┖闃熷垪瀵艰嚧鍒囨瓕寮傚父锛?
        // 多音源回退：后端在原音源播不了时改用另一音源的同一首歌
        var _fbNote = '';
        if (data.fallback && data.song) {
          song = Object.assign({}, song, data.song);   // 之后的高亮/队列都用实际播放的那条
          // 归一 _bvid：B站→其他平台时清掉旧 _bvid（否则队列条目重播仍指向已不可播的原歌，每次都重新回退）
          if (song.platform === 'bilibili') {
            song._bvid = String(song._bvid || song.id || '').replace(/^bilibili_/, '') || song._bvid;
          } else {
            delete song._bvid;
          }
          _fbNote = '（原音源无法播放，已切换到' + sourceDisplayName(data.song.platform) + '）';
        }
        var songId = song._bvid || song.id || '';
        var qIdx = state.queue.findIndex(function(s) { return (s._bvid || s.id) === songId; });
        if (qIdx === -1) {
          state.queue.push(song);
          qIdx = state.queue.length - 1;
        }
        state.currentIndex = qIdx;
        // 鎾斁鎴愬姛
        showToast('正在播放: ' + escapeHtml(song.title || '未知') + _fbNote);
        // 鍋滄褰撳墠闊抽骞堕噸缃紙浠呭湪鏈夋湁鏁坰rc鏃舵墠閲嶇疆锛岄伩鍏嶅悗鍙版爣绛鹃〉NotAllowedError锛?
        if (audio.src) {
          audio.pause();
          audio.removeAttribute('src');
          audio.load();
        }
        // 璁剧疆鏂癠RL
        audio.src = data.url;
        audio.preload = 'auto';
        // 灏濊瘯鎾斁锛屽甫瓒呮椂鍜岄噸璇?
        var playPromise = audio.play();
        if (playPromise !== undefined) {
          playPromise.catch(function(e) {
            // 鐢ㄦ埛涓诲姩鏆傚仠绛夋甯告儏鍐典笉鎶ラ敊
            if (e.name !== 'NotAllowedError') {
              console.error('Play error:', e);
            }
            // 濡傛灉鏄疦otAllowedError锛屾樉绀烘彁绀鸿鐢ㄦ埛鎵嬪姩鐐瑰嚮鎾斁
            if (e.name === 'NotAllowedError') {
              showToast('请在当前标签页播放，浏览器限制后台播放');
            }
          });
        }
        // 璁剧疆闊抽鍔犺浇瓒呮椂锛?0绉掞級
        var playTimeout = setTimeout(function() {
          if (audio.readyState < 3) {
            audio.pause();
            audio.removeAttribute('src');
            audio.load();
            showToast('加载超时，请点击重试');
            if (playBtn) setPlayIcon(false);
            state.playing = false;
          }
        }, 30000);
        audio.addEventListener('canplay', function handler() {
          clearTimeout(playTimeout);
          // release the loading latch: a stream that actually loaded must not block the next play request
          state.playing = false;
          try { audio.play(); } catch(e) {}
          audio.removeEventListener('canplay', handler);
        }, { once: true });
        audio.addEventListener('error', function errorHandler() {
          clearTimeout(playTimeout);
          state.playing = false;
          if (playBtn) setPlayIcon(false);
          var errCode = audio.error ? audio.error.code : 0;
          var errMsg = '';
          if (errCode === 1) errMsg = '播放被用户中断';
          else if (errCode === 2) errMsg = '网络错误锛岃妫€鏌ョ綉缁?';
          else if (errCode === 3) errMsg = '媒体格式不支持或解码失败';
          else if (errCode === 4) errMsg = '媒体链接无效或已失效';
          else errMsg = '播放失败，该歌曲可能暂不可用';
          showToast('播放失败: ' + errMsg);
          console.error('Audio error code:', errCode, audio.error);
          // 妫€娴嬫槸鍚︽槸鏍煎紡闂锛屾彁绀虹敤鎴?
          if (errCode === 3) {
            console.log('Detected format issue - media may not be supported');
          }
        }, { once: true });

        // 鏇存柊UI
        document.getElementById('nowTitle').textContent = song.title || '未知';
        document.getElementById('nowArtist').textContent = song.artist || '';
        const cover = document.getElementById('nowCover');
        cover.src = fixCoverUrl(song.cover_url) || '';
        cover.style.display = 'block';
        // 鍚屾鍙鍖栭潰鏉?
        const vizTitle = document.getElementById('vizTitle');
        const vizArtist = document.getElementById('vizArtist');
        const vizCover = document.getElementById('vizCover');
        if (vizTitle) vizTitle.textContent = song.title || '未知';
        if (vizArtist) vizArtist.textContent = song.artist || '';
        if (vizCover) { vizCover.src = fixCoverUrl(song.cover_url); vizCover.style.display = 'block'; }

        if (window.UIv2 && typeof UIv2.renderQueue === 'function') { UIv2.renderQueue(); }
        if (window.UIv2 && typeof UIv2.applyBgBlur === 'function') { try { UIv2.applyBgBlur(song); } catch (e) {} }
        localStorage.setItem('music_queue', JSON.stringify(state.queue));
      }).catch(function(e) {
        state.playing = false;
        if (playBtn) setPlayIcon(false);
        // 灏濊瘯浠庨敊璇俊鎭垽鏂槸鍚︾湡鐨勫け璐?        // 濡傛灉鏄綉缁滈棶棰橈紝鎻愮ず鐢ㄦ埛锛涘鏋滄槸鍏朵粬閿欒锛岄潤榛樺鐞?
        var msg = e.message || '';
        if (msg.indexOf('Failed to fetch') !== -1 || msg.indexOf('NetworkError') !== -1 || msg.indexOf('network') !== -1) {
          showToast('网络错误，请检查网络后重试');
        }
      });
    }
    function togglePlay() {
      if (!audio.src) {
        showToast('请先选择一首歌曲');
        return;
      }
      if (audio.paused) {
        const playPromise = audio.play();
        if (playPromise !== undefined) {
          playPromise.catch(function(e) {
            console.error('Play error:', e);
            showToast('播放失败，请重试');
          });
        }
      } else {
        audio.pause();
      }
    }
    function playNext() {
      if (state.queue.length === 0) return;
      let next;
      if (state.playMode === 1) {
        next = Math.floor(Math.random() * state.queue.length);
      } else if (state.playMode === 2) {
        next = state.currentIndex;
      } else {
        next = (state.currentIndex + 1) % state.queue.length;
      }
      playAtIndex(next);
    }
    function playPrev() {
      if (state.queue.length === 0) return;
      let prev = state.currentIndex - 1;
      if (prev < 0) prev = state.queue.length - 1;
      playAtIndex(prev);
    }
    function toggleMode() {
      state.playMode = (state.playMode + 1) % 3;
      const iconIds = ['#i-shuffle', '#i-repeat', '#i-repeat-one'];
      const names = ['随机播放', '顺序播放', '单曲循环'];
      var useEl = document.querySelector('#btnMode use');
      if (useEl) useEl.setAttribute('href', iconIds[state.playMode]);
      var modeBtn = document.getElementById('btnMode');
      if (modeBtn) {
        modeBtn.setAttribute('aria-label', names[state.playMode]);
        modeBtn.setAttribute('title', '播放模式（当前' + names[state.playMode] + '）');
      }
      showToast('播放模式：' + names[state.playMode]);
    }

    // ===== B-6 播放进阶 =====
    var _abLoop = { enabled: false, a: null, b: null };
    var _fadeStart = 0;

    // 淡入淡出：rAF 渐变 300ms 切换音量
    var _fadeToken = 0;   // 每次淡变递增；旧动画发现自己过期就退出，不依赖 cancelAnimationFrame 的时序
    function fadeVolume(to, ms) {
      to = Math.min(1, Math.max(0, to === undefined ? 0.8 : to));
      var from = audio.volume;
      if (isNaN(from)) from = 0;
      var start = performance.now();
      var dur = ms || 300;
      var token = ++_fadeToken;
      function step(t) {
        if (token !== _fadeToken) return;   // 已被更新的淡变取代
        var p = Math.min(1, (t - start) / dur);
        var v = from + (to - from) * p;
        audio.volume = Math.min(1, Math.max(0, v));   // 钳制：越界会抛 IndexSizeError
        if (p < 1) {
          requestAnimationFrame(step);
        } else {
          audio.volume = to;
        }
      }
      requestAnimationFrame(step);
    }

    // A-B 循环：B 点到达时回跳 A
    // A-B 循环：A、B 各自独立设置，互不覆盖；B 点必须在 A 点之后才生效
    function _abLabelText() {
      var hasA = _abLoop.a !== null, hasB = _abLoop.b !== null;
      if (!hasA && !hasB) return '未设置';
      if (hasA && !hasB) return 'A=' + formatTime(_abLoop.a) + '  (待设B)';
      return 'A=' + formatTime(_abLoop.a) + ' B=' + formatTime(_abLoop.b);
    }
    function _renderABLoop() {
      var bar = document.getElementById('abLoopBar');
      // 一旦设过任意一点就展开工具条；清除后收起
      var touched = _abLoop.a !== null || _abLoop.b !== null;
      if (bar) bar.style.display = touched ? 'flex' : 'none';
      var label = document.getElementById('abLabel');
      if (label) label.textContent = _abLabelText();
      var main = document.getElementById('btnABLoop');
      if (main) main.style.borderColor = _abLoop.enabled ? 'var(--primary-start)' : '';
    }
    function setABLoop(on) {
      _abLoop.enabled = !!on;
      if (!_abLoop.enabled) { _abLoop.a = null; _abLoop.b = null; }
      _renderABLoop();
    }
    function setABLoopPoint(kind) {
      var t = audio.currentTime || 0;
      if (kind === 'a') {
        _abLoop.a = t;
        if (_abLoop.b !== null && _abLoop.b <= t) _abLoop.b = null; // B 落到 A 之前 → 作废，等待重设
      } else {
        if (_abLoop.a === null || t <= _abLoop.a) { showToast('请先把 A 点设在 B 点之前'); return; }
        _abLoop.b = t;
      }
      _abLoop.enabled = (_abLoop.a !== null && _abLoop.b !== null && _abLoop.b > _abLoop.a);
      _renderABLoop();
    }
    function clearABLoop() { setABLoop(false); }

    // 音量增强（B-6）：100%~200%，走共享音频图的 GainNode（与可视化共用同一源节点）
    function applyGainPct(pct) {
      pct = Math.min(200, Math.max(100, Number(pct) || 100));
      var lab = document.getElementById('gainLabel');
      var g = (typeof getAudioGraph === 'function') ? getAudioGraph() : null;
      if (!g || !g.gain) {
        // 无 Web Audio 或接入失败：如实提示，不假装生效
        if (lab) { lab.textContent = '不支持'; lab.style.color = '#e53e3e'; }
        return;
      }
      g.gain.gain.value = pct / 100;
      if (g.ctx.state === 'suspended') g.ctx.resume().catch(function(){});
      if (lab) {
        lab.textContent = Math.round(pct) + '%';
        lab.style.color = pct > 150 ? '#e53e3e' : 'var(--text-dim)';
      }
      if (pct > 150) {
        showToast('⚠️ 增益超过150%可能产生削波失真');
      }
    }

    // 媒体键：play/pause/prev/next/seek（现状仅 metadata）
    function setupMediaKeys() {
      if (!('mediaSession' in navigator)) return;
      var ms = navigator.mediaSession;
      var handlers = {
        play: function() { if (audio.paused && audio.src) audio.play().catch(function(){}); },
        pause: function() { audio.pause(); },
        stop: function() { audio.pause(); },
        previoustrack: function() { playPrev(); },
        nexttrack: function() { playNext(); },
        seekbackward: function(details) { var d = (details && details.seekOffset) || 10; audio.currentTime = Math.max(0, audio.currentTime - d); },
        seekforward: function(details) { var d = (details && details.seekOffset) || 10; audio.currentTime = Math.min(audio.duration || Infinity, audio.currentTime + d); }
      };
      // 逐个注册：某个 action 不受支持时不应影响其余的
      Object.keys(handlers).forEach(function(name) {
        try { ms.setActionHandler(name, handlers[name]); } catch(e) {}
      });
      // 同步 metadata
      navigator.mediaSession.metadata = new MediaMetadata({
        title: document.getElementById('nowTitle')?.textContent || '音乐',
        artist: document.getElementById('nowArtist')?.textContent || '',
        artwork: [{ src: document.getElementById('nowCover')?.src || '', sizes: '96x96', type: 'image/jpeg' }]
      });
    }

    // 切歌/暂停/恢复淡入淡出统一入口
    // 用户设定的音量（滑杆值），淡变结束后恢复到这里；不能用 audio.volume，它此刻正被动画改写
    var _userVol = 0.8;
    function fadeOnPlay() {
      fadeVolume(_userVol, 300);
    }
    function fadeOnPause() {
      fadeVolume(0.0, 300);
    }

    // ===== 鏃堕棿鏇存柊 =====
    let isSeeking = false;
    function updateTime() {
      const cur = document.getElementById('currentTime');
      const dur = document.getElementById('duration');
      cur.textContent = formatTime(audio.currentTime);
      dur.textContent = formatTime(audio.duration);
      // 鍚屾闈㈡澘2
      const vizCur = document.getElementById('vizCurrentTime');
      const vizDur = document.getElementById('vizDuration');
      if (vizCur) vizCur.textContent = formatTime(audio.currentTime);
      if (vizDur) vizDur.textContent = formatTime(audio.duration);

      if (audio.duration && !isSeeking) {
        document.getElementById('progressBar').value = (audio.currentTime / audio.duration) * 100;
        // 鍚屾闈㈡澘2杩涘害鏉?
        const vizPb = document.getElementById('vizProgressBar');
        if (vizPb) vizPb.value = (audio.currentTime / audio.duration) * 100;
      }
    }
    function seek(e) {
      const bar = e.target;
      if (audio.duration && isFinite(audio.duration)) {
        const newTime = (bar.value / 100) * audio.duration;
        audio.currentTime = newTime;
        // 鍚屾鍙︿竴涓繘搴︽潯
        const otherId = bar.id === 'progressBar' ? 'vizProgressBar' : 'progressBar';
        const other = document.getElementById(otherId);
        if (other) other.value = bar.value;
      }
    }
    document.getElementById('btnPlay').addEventListener('click', () => {
      if (!audio.src) { showToast('请先选择一首歌曲'); return; }
      // B-6: 淡入淡出
      if (audio.paused) { fadeOnPlay(); } else { fadeOnPause(); }
      togglePlay();
    });
    document.getElementById('btnNext').addEventListener('click', playNext);
    document.getElementById('btnPrev').addEventListener('click', playPrev);
    document.getElementById('btnMode').addEventListener('click', toggleMode);
    // 倍速播放
    var _speeds = [1, 1.25, 1.5, 2, 0.75];
    var _speedIdx = 0;
    document.getElementById('btnSpeed').addEventListener('click', function() {
      _speedIdx = (_speedIdx + 1) % _speeds.length;
      var v = _speeds[_speedIdx];
      audio.playbackRate = v;
      var sv = this.querySelector('.speed-val');
      if (sv) sv.textContent = v + 'x';
      this.title = '倍速播放（当前 ' + v + 'x，点击切换）';
      showToast('倍速：' + v + 'x');
    });
    // 睡眠定时器
    document.getElementById('btnSleep').addEventListener('click', cycleSleepTimer);

    // 可视化：⋯菜单直达可视化层（与点封面等效）
    var _btnViz = document.getElementById('btnViz');
    if (_btnViz) _btnViz.addEventListener('click', function () {
      switchPlayerPanel(1);
      var mp = document.getElementById('playerMorePop'); if (mp) mp.hidden = true;
    });
    // B-9: 下载记录按类型过滤
    var _dlFilter = document.getElementById('dlTypeFilter');
    if (_dlFilter) _dlFilter.addEventListener('change', function() { if (state.currentView === 'downloads') loadDownloadRecords(); });
    // B-6: A-B 循环
    var _btnAB = document.getElementById('btnABLoop');
    if (_btnAB) _btnAB.addEventListener('click', function() {
      if (_abLoop.enabled) { clearABLoop(); return; }
      if (_abLoop.a === null) { setABLoopPoint('a'); return; }
      setABLoopPoint('b');   // 已有 A：用当前位置设 B
    });
    var _btnSetA = document.getElementById('btnSetA');
    if (_btnSetA) _btnSetA.addEventListener('click', function() { setABLoopPoint('a'); });
    var _btnSetB = document.getElementById('btnSetB');
    if (_btnSetB) _btnSetB.addEventListener('click', function() { setABLoopPoint('b'); });
    var _btnClearAB = document.getElementById('btnClearAB');
    if (_btnClearAB) _btnClearAB.addEventListener('click', clearABLoop);
    // B-6: 增益滑杆
    var _gainSlider = document.getElementById('gainSlider');
    if (_gainSlider) _gainSlider.addEventListener('input', function(e) {
      applyGainPct(parseInt(e.target.value, 10) || 100);
    });
    // B-6: 媒体键初始化
    setupMediaKeys();
    document.getElementById('btnLyrics').addEventListener('click', function() {
      var p = document.getElementById('lyricsPanel');
      if (!p) return;
      var show = p.style.display === 'block';
      p.style.display = show ? 'none' : 'block';
      if (!show) stopLyricHighlight();
    });
    const progressBar = document.getElementById('progressBar');
    progressBar.addEventListener('input', e => { isSeeking = true; seek(e); });
    progressBar.addEventListener('change', e => { isSeeking = false; seek(e); });
    // 鍚屾鍙鍖栭潰鏉胯繘搴︽潯seek
    const vizProgressBar = document.getElementById('vizProgressBar');
    if (vizProgressBar) {
      vizProgressBar.addEventListener('input', e => { isSeeking = true; seek(e); });
      vizProgressBar.addEventListener('change', e => { isSeeking = false; seek(e); });
    }

    document.getElementById('volumeSlider').addEventListener('input', e => {
      _userVol = e.target.value / 100;   // 用户设定值 = 淡变恢复目标
      _fadeToken++;                // 用户手动调音量：正在进行的淡变立即作废（否则会把刚设的值拉回去）
      audio.volume = _userVol;
      // 鍚屾鍙鍖栭潰鏉块煶閲?
      const vizVol = document.getElementById('vizVolumeSlider');
      if (vizVol) vizVol.value = e.target.value;
    });
    const vizVolumeSlider = document.getElementById('vizVolumeSlider');
    if (vizVolumeSlider) {
      vizVolumeSlider.addEventListener('input', e => {
        _userVol = e.target.value / 100;   // 用户设定值 = 淡变恢复目标
        _fadeToken++;                // 用户手动调音量：正在进行的淡变立即作废（否则会把刚设的值拉回去）
        audio.volume = _userVol;
        const vol = document.getElementById('volumeSlider');
        if (vol) vol.value = e.target.value;
      });
    }
    audio.addEventListener('play', () => {
      // 淡入：从当前值回到用户设定音量（上一曲淡出/暂停后音量可能是 0）
      fadeOnPlay();
      state.isPlaying = true;
      setPlayIcon(true);
      eqBars.classList.remove('stopped');
      const vizEq = document.getElementById('vizEqBars');
      if (vizEq) vizEq.classList.remove('stopped');
    });
    audio.addEventListener('pause', () => {
      state.isPlaying = false;
      setPlayIcon(false);
      eqBars.classList.add('stopped');
      const vizEq = document.getElementById('vizEqBars');
      if (vizEq) vizEq.classList.add('stopped');
    });
    audio.addEventListener('timeupdate', updateTime);
    // B-6: A-B 循环检测（独立监听，B点回跳）
    audio.addEventListener('timeupdate', function() {
      if (_abLoop.enabled && _abLoop.b > _abLoop.a && audio.currentTime >= _abLoop.b) {
        audio.currentTime = _abLoop.a;
      }
    });
    audio.addEventListener('ended', () => {
      if (state.playMode === 2) {
        audio.currentTime = 0;
        audio.play().catch(function(e) { showToast('播放失败'); });
      } else {
        if (_sleep.mode === 'after-track') {
          setSleepTimer(0);
          audio.pause();
          showToast('睡眠定时：已播完当前曲目，停止播放');
          return;
        }
        playNext();
      }
    });
    audio.volume = 0.8;

    // ===== 鏀惰棌 =====
    function toggleFavorite(song, btn) {
      const isFav = song.favorited;
      apiFetch(API + '/favorites/' + (isFav ? 'remove' : 'add'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ song, song_id: song.id || song._bvid || song.source_id })
      }).then(r => {
        if (r._blocked) return;
        return r.json();
      }).then(d => {
        if (d && d.success) {
          song.favorited = !isFav;
          btn.innerHTML = '<svg class="ic"><use href="' + (song.favorited ? '#i-heart-filled' : '#i-heart') + '"/></svg>';
          btn.setAttribute('aria-label', song.favorited ? '取消收藏' : '收藏');
          btn.setAttribute('title', song.favorited ? '取消收藏' : '收藏');
          btn.classList.toggle('fav-active', song.favorited);
          showToast(song.favorited ? '已收藏' : '已取消收藏');
        }
      }).catch(() => {});
    }
    // ===== 我的收藏 =====
    function exportM3U() {
      fetch('/api/export/m3u', { headers: { 'X-Device-Id': getDeviceId() } })
        .then(function(r) {
          if (!r.ok) throw new Error();
          return r.blob();
        })
        .then(function(blob) {
          var a = document.createElement('a');
          a.href = URL.createObjectURL(blob);
          a.download = 'favorites.m3u';
          document.body.appendChild(a);
          a.click();
          a.remove();
          URL.revokeObjectURL(a.href);
          showToast('已导出 M3U 播放列表');
        })
        .catch(function() { showToast('导出失败，请先登录'); });
    }

    function importM3U() {
      var input = document.createElement('input');
      input.type = 'file';
      input.accept = '.m3u,.m3u8';
      input.onchange = function() {
        var f = input.files[0];
        if (!f) return;
        var fd = new FormData();
        fd.append('file', f);
        apiFetch('/import/m3u', { method: 'POST', body: fd })
          .then(function(r) { return r.json(); })
          .then(function(d) {
            if (d.success) {
              showToast('导入成功 ' + d.imported + ' 首，跳过 ' + d.skipped + ' 首');
              if (d.imported > 0) loadFavorites();
            } else {
              showToast(d.error || '导入失败');
            }
          })
          .catch(function() { showToast('导入失败'); });
      };
      input.click();
    }

    function loadFavorites() {
      document.getElementById('sectionTitle').textContent = '我的收藏';
      document.getElementById('songList').innerHTML = '<div class="empty-state"><span class="icon">🎵</span><p>加载收藏中...</p></div>';
      apiFetch(API + '/favorites').then(r => {
        return r.json();
      }).then(d => {
        if (!d || !d.favorites) return;
        var songs = d.favorites;
        if (songs.length === 0) {
          document.getElementById('songList').innerHTML = '<div class="empty-state"><span class="icon">💃</span><p>还没有收藏歌曲<br>搜索歌曲后可点击收藏</p></div>' +
            '<div style="display:flex;gap:10px;justify-content:center;margin-top:14px">' +
            '<button onclick="importM3U()" style="padding:6px 16px;background:var(--input-bg);border:1px solid var(--border);border-radius:8px;color:var(--fg);cursor:pointer;font-size:0.8rem">📂 导入M3U播放列表</button>' +
            '</div>';
          return;
        }
        var formatted = songs.map(function(s) {
          return {
            id: s.id || '',
            title: s.title || '',
            artist: s.artist || '',
            cover_url: s.cover_url || '',
            platform: s.platform || 'bilibili',
            _bvid: (s._bvid || s.id || '').replace(/^bilibili_/, ''),
            favorited: true
          };
        });
        state.favoritesList = formatted;
        state.searchResults = formatted;
        renderSongs(formatted);
        document.getElementById('songList').insertAdjacentHTML('afterbegin',
          '<div style="display:flex;gap:10px;justify-content:flex-end;margin-bottom:10px">' +
          '<button onclick="exportM3U()" style="padding:6px 16px;background:var(--input-bg);border:1px solid var(--border);border-radius:8px;color:var(--fg);cursor:pointer;font-size:0.8rem">📤 导出M3U</button>' +
          '<button onclick="importM3U()" style="padding:6px 16px;background:var(--input-bg);border:1px solid var(--border);border-radius:8px;color:var(--fg);cursor:pointer;font-size:0.8rem">📂 导入M3U</button>' +
          '</div>'
        );
      }).catch(function() {
        document.getElementById('songList').innerHTML = '<div class="empty-state"><span class="icon">😩</span><p>收藏加载失败</p></div>';
      });
    }
    // ===== 鍏ㄧ珯鎺掕姒?=====
    // ===== 我的音乐（个人最常播放 + 最近播放） =====
    function renderMyStatsCards(d) {
      var total = d.total_plays || 0;
      var dur = d.total_duration_sec || 0;
      var artists = (d.top_artists || []).slice(0, 3);
      var trends = d.trends || { d7: 0, d30: 0 };
      function fmtDur(sec) {
        if (sec < 60) return Math.round(sec) + '秒';
        var m = Math.floor(sec / 60), s = Math.floor(sec % 60);
        if (m < 60) return m + '分' + (s ? s + '秒' : '');
        var h = Math.floor(m / 60); m = m % 60;
        return h + '时' + (m ? m + '分' : '');
      }
      var artistLine = artists.length > 0
        ? artists.map(function(a, i) { return (i + 1) + '. ' + escapeHtml(a.artist) + ' (' + a.plays + '次)'; }).join('<br>')
        : '暂无';
      return '<div style="background:linear-gradient(135deg,rgba(102,126,234,0.12),rgba(118,75,162,0.12));border:1px solid var(--border);border-radius:12px;padding:14px;margin-bottom:14px;">' +
        '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(90px,1fr));gap:10px;text-align:center;">' +
        '<div><div style="font-size:1.5rem;font-weight:700;color:var(--primary-start);">' + total + '</div><div style="font-size:0.72rem;color:var(--text-dim);margin-top:2px;">总播放</div></div>' +
        '<div><div style="font-size:1.5rem;font-weight:700;color:var(--primary-start);">' + fmtDur(dur) + '</div><div style="font-size:0.72rem;color:var(--text-dim);margin-top:2px;">总时长</div></div>' +
        '<div><div style="font-size:0.78rem;font-weight:600;line-height:1.5;">' + artistLine + '</div><div style="font-size:0.72rem;color:var(--text-dim);margin-top:2px;">最爱歌手</div></div>' +
        '</div>' +
        '<div style="display:flex;gap:14px;margin-top:10px;justify-content:center;font-size:0.74rem;color:var(--text-dim);">' +
        '<span>近7天 <b style="color:var(--fg)">' + (trends.d7 || 0) + '</b> 次</span>' +
        '<span>近30天 <b style="color:var(--fg)">' + (trends.d30 || 0) + '</b> 次</span>' +
        '</div></div>';
    }

    function loadMyMusic() {
      document.getElementById('sectionTitle').textContent = '我的音乐';
      var songList = document.getElementById('songList');
      songList.innerHTML = '<div class="empty-state"><span class="icon">🎵</span><p>加载中...</p></div>';
      apiFetch(API + '/my/music?limit=30').then(r => {
        if (r._blocked) return;
        return r.json();
      }).then(d => {
        var top = d.top || [], recent = d.recent || [];
        var statsHtml = renderMyStatsCards(d);
        if (top.length === 0 && recent.length === 0) {
          songList.innerHTML = statsHtml + '<div class="empty-state"><svg class="ic empty-ic"><use href="#i-headphones"/></svg><p>还没有播放记录<br>播放歌曲后，这里会出现你的常听榜单和最近播放</p></div>';
          return;
        }
        state.myMusicList = top.concat(recent);
        state.searchResults = state.myMusicList;
        renderSongs(state.myMusicList);
        // 在渲染结果顶部插入统计卡片
        var list = document.getElementById('songList');
        if (statsHtml) list.insertAdjacentHTML('afterbegin', statsHtml);
        // 在渲染结果中插入分区标题（renderSongs先清空再按序追加卡片，前面可能有多选工具条）
        var offset = list.children.length - state.myMusicList.length;
        if (offset < 0) offset = 0;
        function header(text) {
          var h = document.createElement('div');
          h.style.cssText = 'padding:4px 2px 8px;font-size:0.92rem;font-weight:700;color:var(--fg)';
          h.textContent = text;
          return h;
        }
        list.insertBefore(header('🔥 最常播放'), list.children[offset] || null);
        list.insertBefore(header('🕒 最近播放'), list.children[offset + top.length + 1] || null);
      }).catch(() => {
        songList.innerHTML = '<div class="empty-state"><span class="icon">😩</span><p>加载失败</p></div>';
      });
    }

    // ===== 澶氶€変笅杞斤紙璺ㄨ鍥句繚鐣欙級 =====
    // ===== 睡眠定时器（末10秒淡出后暂停） =====
    var _sleep = { minutes: 0, mode: 'off', deadline: 0, interval: null, baseVolume: 0.8 };
    function cycleSleepTimer() {
      var steps = ['off', '15', '30', '45', '60', 'after-track'];
      var cur = (_sleep.mode === 'after-track') ? 'after-track' : (_sleep.minutes ? String(_sleep.minutes) : 'off');
      var next = steps[(steps.indexOf(cur) + 1) % steps.length];
      if (next === 'after-track') {
        setSleepTimer(0);
        setSleepMode('after-track');
      } else {
        setSleepTimer(parseInt(next, 10) || 0);
        if (next !== 'off') showToast('😴 ' + parseInt(next, 10) + '分钟后停止播放');
      }
    }
    function setSleepMode(mode) {
      _sleep.mode = mode;
      try { localStorage.setItem('music_sleep_mode', mode); } catch (e) {}
      var btn = document.getElementById('btnSleep');
      if (btn) btn.title = '睡眠定时：播完当前曲后停止（点击关闭）';
      showToast('😴 睡眠定时：播完当前曲后停止播放');
    }
    function setSleepTimer(minutes) {
      _sleep.minutes = minutes;
      _sleep.mode = minutes ? String(minutes) : 'off';
      try { localStorage.setItem('music_sleep_mode', _sleep.mode); } catch (e) {}
      var btn = document.getElementById('btnSleep');
      if (_sleep.interval) { clearInterval(_sleep.interval); _sleep.interval = null; }
      if (!minutes) {
        var useEl = btn.querySelector('use');
        if (useEl) useEl.setAttribute('href', '#i-moon');
        btn.title = '睡眠定时器';
        return;
      }
      _sleep.deadline = Date.now() + minutes * 60000;
      _sleep.baseVolume = audio.volume;
      btn.title = '睡眠定时：' + minutes + '分钟后停止（点击关闭）';
      _sleep.interval = setInterval(function() {
        var remain = _sleep.deadline - Date.now();
        if (remain <= 500) {
          audio.pause();
          audio.volume = _sleep.baseVolume;
          setSleepTimer(0);
          showToast('😴 睡眠定时结束，已暂停播放');
          return;
        }
        if (remain <= 10000) {
          audio.volume = Math.max(0, _sleep.baseVolume * remain / 10000);
          btn.textContent = Math.ceil(remain / 1000) + 's';
        } else {
          btn.textContent = Math.ceil(remain / 60000) + 'm';
        }
      }, 500);
    }
    // 加载时恢复上次的睡眠档位标签：分钟档计时器无法跨刷新存活（不重挂），
    // after-track 非分钟计时，仅恢复标题与模式判断（仍默认关，由点击显式武装）。
    try {
      var _storedSleepMode = localStorage.getItem('music_sleep_mode');
      if (_storedSleepMode === 'after-track') {
        _sleep.mode = 'after-track';
        var _sleepBtn = document.getElementById('btnSleep');
        if (_sleepBtn) _sleepBtn.title = '睡眠定时：播完当前曲后停止（点击关闭）';
      }
    } catch (e) {}

    function toggleMultiSelect() {
      if (!_downloadsEnabled) { showToast('当前版本不支持下载功能'); return; }
      state.multiSelectMode = !state.multiSelectMode;
      var btn = document.getElementById('multiSelectToggle');
      var label = document.getElementById('multiSelectLabel');
      var icon = document.getElementById('multiSelectIcon');
      if (state.multiSelectMode) {
        icon.innerHTML = '<svg class="ic"><use href="#i-check-box"/></svg>';
        label.textContent = '多选中 (' + state.multiSelectSongs.length + ')';
      } else {
        // 鍏抽棴澶氶€夋ā寮忔椂鑷姩清空娈嬬暀锛岄伩鍏嶄笅娆℃墦寮€杩樺甫鏃ч€夋嫨
        state.multiSelectSongs = [];
        saveMultiSelectSongs();
        icon.innerHTML = '<svg class="ic"><use href="#i-check-box-outline"/></svg>';
        label.textContent = '多选下载';
      }
      renderSongs(getCurrentSongs());
    }
    
    function clearMultiSelect() {
      state.multiSelectSongs = [];
      saveMultiSelectSongs();
      var label = document.getElementById('multiSelectLabel');
      if (label) label.textContent = '多选中 (0)';
      renderSongs(getCurrentSongs());
      showToast('已清空选择');
    }
    
    function toggleSongSelect(song) {
      var sid = song._bvid || song.id || '';
      var idx = state.multiSelectSongs.findIndex(function(s) { return (s._bvid || s.id) === sid; });
      if (idx >= 0) {
        state.multiSelectSongs.splice(idx, 1);
      } else {
        state.multiSelectSongs.push(song);
      }
      saveMultiSelectSongs();
      var label = document.getElementById('multiSelectLabel');
      if (label) label.textContent = '多选中 (' + state.multiSelectSongs.length + ')';
      renderSongs(getCurrentSongs());
    }
    
    // 淇濆瓨/鍔犺浇澶氶€夌姸鎬佸埌localStorage
    function saveMultiSelectSongs() {
      try {
        var ids = state.multiSelectSongs.map(function(s) {
          return (s._bvid || s.id || '') + '|' + (s.platform || 'bilibili') + '|' + JSON.stringify(s);
        });
        localStorage.setItem('multiSelectSongs', JSON.stringify(ids));
      } catch(e) {}
    }
    function loadMultiSelectSongs() {
      try {
        var saved = localStorage.getItem('multiSelectSongs');
        if (saved) {
          var ids = JSON.parse(saved);
          state.multiSelectSongs = ids.map(function(item) {
            var parts = item.split('|');
            if (parts.length >= 3) {
              try {
                return JSON.parse(parts.slice(2).join('|'));
              } catch(e) {}
            }
            return null;
          }).filter(Boolean);
        }
      } catch(e) {
        state.multiSelectSongs = [];
      }
    }
    // 娓呴櫎杩囨湡鐨勫閫夌姸鎬?
    function clearMultiSelectIfStale() {
      try {
        var saved = localStorage.getItem('multiSelectSongs');
        var btn = document.getElementById('multiSelectToggle');
        if (saved && btn) {
          var ids = JSON.parse(saved);
          if (ids.length === 0) {
            localStorage.removeItem('multiSelectSongs');
            state.multiSelectSongs = [];
          }
        }
      } catch(e) {}
    }
    
    // 鑾峰彇褰撳墠瑙嗗浘鐨勬瓕鏇插垪琛?
    function getCurrentSongs() {
      if (state.currentView === 'favorites') {
        return state.favoritesList || [];
      } else if (state.currentView === 'mymusic') {
        return state.myMusicList || [];
      }
      return state.searchResults || [];
    }
    function downloadSelected() {
      if (state.multiSelectSongs.length === 0) { showToast('请先选择歌曲'); return; }
      
      // 鑾峰彇鎵€鏈夐€変腑姝屾洸鐨勫钩鍙板拰鏍煎紡淇℃伅
      var platforms = {};
      state.multiSelectSongs.forEach(function(song) {
        var platform = song.platform || 'bilibili';
        if (!platforms[platform]) platforms[platform] = [];
        platforms[platform].push(song);
      });
      
      // 鏋勫缓鏍煎紡閫夋嫨寮圭獥
      var modalHtml = '<div class="modal-overlay" id="downloadFormatModal" style="position:fixed;top:0;left:0;width:100%;height:100%;background:rgba(0,0,0,0.8);z-index:3000;display:flex;align-items:center;justify-content:center;">';
      modalHtml += '<div class="modal" style="background:var(--card);padding:20px;border-radius:12px;max-width:400px;width:90%;">';
      modalHtml += '<h3 style="margin:0 0 15px 0;color:var(--fg);font-size:1.1rem;display:flex;align-items:center;gap:6px;"><svg class="ic" style="width:18px;height:18px;"><use href="#i-download"/></svg>下载格式选择</h3>';
      modalHtml += '<p style="color:var(--text-dim);margin:0 0 15px 0;font-size:0.85rem;">共选择 ' + state.multiSelectSongs.length + ' 首歌曲</p>';
      modalHtml += '<div style="display:flex;gap:10px;flex-wrap:wrap;">';
      
      // MP3下载按钮
      modalHtml += '<button onclick="executeDownload(\'mp3\')" style="flex:1;min-width:120px;padding:12px;background:linear-gradient(135deg,#667eea,#764ba2);color:white;border:none;border-radius:8px;cursor:pointer;font-size:0.9rem;">';
      modalHtml += '<svg class="ic" style="width:16px;height:16px;vertical-align:-2px;"><use href="#i-note"/></svg> MP3音乐<br><small style="font-size:0.7rem;">仅音频文件</small></button>';
      
      // MP4下载按钮  
      modalHtml += '<button onclick="executeDownload(\'mp4\')" style="flex:1;min-width:120px;padding:12px;background:linear-gradient(135deg,#48bb78,#38a169);color:white;border:none;border-radius:8px;cursor:pointer;font-size:0.9rem;">';
      modalHtml += '<svg class="ic" style="width:16px;height:16px;vertical-align:-2px;"><use href="#i-disc"/></svg> MP4视频<br><small style="font-size:0.7rem;">音视频混合</small></button>';
      
      // 混合下载按钮
      modalHtml += '<button onclick="executeDownload(\'mixed\')" style="flex:1;min-width:120px;padding:12px;background:linear-gradient(135deg,#ed8936,#dd6b20);color:white;border:none;border-radius:8px;cursor:pointer;font-size:0.9rem;">';
      modalHtml += '<svg class="ic" style="width:16px;height:16px;vertical-align:-2px;"><use href="#i-download"/></svg> 混合下载<br><small style="font-size:0.7rem;">按平台自动选择</small></button>';
      
      modalHtml += '</div>';
      modalHtml += '<button onclick="closeDownloadModal()" style="width:100%;margin-top:15px;padding:10px;background:var(--input-bg);color:var(--text-dim);border:1px solid var(--border);border-radius:6px;cursor:pointer;font-size:0.85rem;">取消</button>';
      modalHtml += '</div></div>';
      
      document.body.insertAdjacentHTML('beforeend', modalHtml);
    }
    
    function closeDownloadModal() {
      var modal = document.getElementById('downloadFormatModal');
      if (modal) modal.remove();
    }
    
    function executeDownload(format) {
      closeDownloadModal();
      if (format === 'mp3') {
        executeMultiDownload('mp3');
      } else if (format === 'mp4') {
        executeMultiDownload('mp4');
      } else if (format === 'mixed') {
        executeMixedDownload();
      }
    }
    
    function executeMultiDownload(type) {
      showToast('开始下载' + state.multiSelectSongs.length + ' 首' + (type === 'mp3' ? 'MP3' : 'MP4') + ' 歌曲');
      state.multiSelectSongs.forEach(function(song, index) {
        setTimeout(function() {
          downloadSong(song, type);
        }, index * 1000); // 闂撮殧1绉掍笅杞斤紝閬垮厤骞跺彂
      });
      // 鍏抽棴澶氶€夋ā寮?      toggleMultiSelect()
      ;
    }
    
    function executeMixedDownload() {
      showToast('开始混合下载' + state.multiSelectSongs.length + ' 首歌曲');
      var songsByPlatform = {};
      state.multiSelectSongs.forEach(function(song) {
        var platform = song.platform || 'bilibili';
        if (!songsByPlatform[platform]) songsByPlatform[platform] = [];
        songsByPlatform[platform].push(song);
      });
      
      var downloadOrder = [];
      Object.keys(songsByPlatform).forEach(function(platform) {
        var songs = songsByPlatform[platform];
        var type = platform === 'bilibili' ? 'mp4' : 'mp3';
        songs.forEach(function(song) {
          downloadOrder.push({song: song, type: type});
        });
      });
      
      downloadOrder.forEach(function(item, index) {
        setTimeout(function() {
          downloadSong(item.song, item.type);
        }, index * 1000);
      });
      toggleMultiSelect();
    }
    document.querySelectorAll('.quick-link').forEach(link => {
      link.addEventListener('click', () => {
        const v = link.dataset.view;
          switchView(v);
      });
    });
    // ===== 涓嬭浇鍏嶈矗澹版槑寮圭獥 =====
    function showDownloadDisclaimer(song, type) {
      var modalHtml = '<div class="modal-overlay" id="downloadDisclaimerModal" style="position:fixed;top:0;left:0;width:100%;height:100%;background:rgba(0,0,0,0.85);z-index:4000;display:flex;align-items:center;justify-content:center;">';
      modalHtml += '<div style="background:var(--card);padding:24px;border-radius:16px;max-width:420px;width:90%;box-shadow:0 20px 60px rgba(0,0,0,0.5);">';
      modalHtml += '<h3 style="margin:0 0 16px 0;color:var(--fg);font-size:1.15rem;text-align:center;">ⓘ 下载须知</h3>';
      modalHtml += '<p style="color:var(--text-dim);font-size:0.88rem;line-height:1.7;margin:0 0 20px 0;text-align:center;">';
      modalHtml += '下载内容仅供<strong style="color:var(--primary-start);">个人学习交流</strong>使用<br>';
      modalHtml += '请于<strong style="color:var(--primary-start);">24小时内删除</strong><br>';
      modalHtml += '版权归原作者所有';
      modalHtml += '</p>';
      // B-8: MP3 可选音质（与后端白名单 64/128/192/320 一致，默认 192）；MP4 无音质档位
      if (type !== 'mp4' && (!song.platform || song.platform === 'bilibili')) {
        modalHtml += '<div style="display:flex;align-items:center;gap:8px;margin:0 0 18px 0;justify-content:center;">';
        modalHtml += '<span style="color:var(--text-dim);font-size:0.85rem;">音质</span>';
        modalHtml += '<select id="dlQualitySelect" class="dl-select">';
        var _qnames = { '128': '标准 128k', '192': '高品 192k', '320': '无损 320k' };
        // 音质下限 128k（64k 档已移除）
        ['128', '192', '320'].forEach(function(q) {
          modalHtml += '<option value="' + q + '"' + (q === '192' ? ' selected' : '') + '>' + _qnames[q] + '</option>';
        });
        modalHtml += '</select></div>';
      }
      modalHtml += '<div style="display:flex;gap:10px;">';
      modalHtml += '<button onclick="confirmDownload()" style="flex:1;padding:12px;background:linear-gradient(135deg,var(--primary-start),var(--primary-end));color:white;border:none;border-radius:8px;cursor:pointer;font-size:0.9rem;font-weight:600;">我已知晓，继续下载</button>';
      modalHtml += '<button onclick="cancelDownload()" style="flex:1;padding:12px;background:var(--input-bg);color:var(--text-dim);border:1px solid var(--border);border-radius:8px;cursor:pointer;font-size:0.9rem;">取消</button>';
      modalHtml += '</div></div></div>';
      document.body.insertAdjacentHTML('beforeend', modalHtml);
      // 鏆傚瓨涓嬭浇鍙傛暟
      window.__pendingDownload = { song: song, type: type };
    }
    window.confirmDownload = function() {
      // 先读音质再移除弹窗——下拉框在弹窗里，移除后就找不到了
      var qsel = document.getElementById('dlQualitySelect');
      var quality = qsel ? qsel.value : undefined;
      var modal = document.getElementById('downloadDisclaimerModal');
      if (modal) modal.remove();
      var pending = window.__pendingDownload;
      if (pending) {
        _doDownload(pending.song, pending.type, quality);
        window.__pendingDownload = null;
      }
    };
    window.cancelDownload = function() {
      var modal = document.getElementById('downloadDisclaimerModal');
      if (modal) modal.remove();
      window.__pendingDownload = null;
    };
    // ===== 涓嬭浇鍔熻兘锛堟寕杞藉埌window锛屼緵onclick鍐呰仈HTML璋冪敤锛?=====
    window.downloadSong = function(song, type) {
      // 鏄剧ず涓嬭浇鍏嶈矗澹版槑寮圭獥
      showDownloadDisclaimer(song, type);
    };
    // 瀹為檯涓嬭浇閫昏緫锛堜粠downloadSong鎷嗗垎鍑烘潵锛?
    function _doDownload(song, type, quality) {
      var _dlPlatform = (!song.platform || song.platform === 'bilibili') ? 'bilibili' : song.platform;
      var sid = song._bvid || song.id || '';
      sid = String(sid);
      if (_dlPlatform === 'bilibili') sid = sid.replace(/^bilibili_/, '');
      // netease/migu：song_id 保留 <platform>_ 前缀，后端 strip_prefix 处理
      if (!sid) { showToast('无法获取歌曲ID'); return; }
      
      
      // MP3锛氬悓姝lob涓嬭浇锛堝皬鏂囦欢锛屽嚑绉掑畬鎴愶級
      // MP4锛氬紓姝repare鈫抪oll鈫抎ownload锛堥伩鍏岰loudflare 100绉掕秴鏃讹級
      if (type === 'mp4') {
        _downloadMP4Async(song, sid);
        return;
      }
      
      // MP3涓嬭浇
      // 网易云是固定 320k 直链，音质参数无意义；B 站走 yt_dlp 音质白名单
      var url = API + '/download?platform=' + encodeURIComponent(_dlPlatform) + '&song_id=' + encodeURIComponent(sid) + '&type=mp3';
      // 音质白名单（与后端一致）；非法值不传，后端回落 192
      if (_dlPlatform === 'bilibili' && quality && ['128', '192', '320'].indexOf(String(quality)) !== -1) url += '&quality=' + encodeURIComponent(quality);
      if (song.title) url += '&title=' + encodeURIComponent(song.title.substring(0, 50));
      if (song.artist) url += '&artist=' + encodeURIComponent(song.artist.substring(0, 50));
      // 封面：后端写进 ID3 标签（拉取失败时后端自动忽略）
      if (song.cover_url) url += '&cover_url=' + encodeURIComponent(song.cover_url.substring(0, 300));
      
      showToast('正在获取音频链接 ' + (song.title || sid));
      var startTime = Date.now();
      
      if (_isMobileUA()) { _mobileDirectDownload(url, song); return; }
      var xhr = new XMLHttpRequest();
      xhr.open('GET', url, true);
      xhr.setRequestHeader('X-Device-Id', getDeviceId());   // 下载记录按设备分桶
      xhr.responseType = 'blob';
      xhr.timeout = 120000;
      
      xhr.onload = function() {
        var contentType = xhr.getResponseHeader('Content-Type') || '';
        if (contentType.indexOf('application/json') !== -1) {
          var reader = new FileReader();
          reader.onload = function() {
            try {
              var errData = JSON.parse(reader.result);
              showToast('' + (errData.error || '下载失败'));
            } catch(e) {
              showToast('下载失败');
            }
          };
          reader.readAsText(xhr.response);
          return;
        }
        if (xhr.status === 200 && xhr.response && xhr.response.size > 1000) {
          var blob = xhr.response;
          var ext = 'm4a';
          if (contentType.indexOf('audio') !== -1) ext = 'm4a';
          var blobUrl = URL.createObjectURL(blob);
          var a = document.createElement('a');
          a.style.display = 'none';
          a.href = blobUrl;
          var title = (song.title || 'music').replace(/[^a-zA-Z0-9\u4e00-\u9fff _-]/g, '').substring(0, 40);
          a.download = title + '.' + ext;
          document.body.appendChild(a);
          a.click();
          setTimeout(function() { URL.revokeObjectURL(blobUrl); try { document.body.removeChild(a); } catch(e) {} }, 5000);
          var elapsed = Math.round((Date.now() - startTime) / 1000);
          var sizeMB = (blob.size / 1048576).toFixed(1);
          showToast('已保存到浏览器下载目录: ' + (song.title || sid) + ' (' + sizeMB + 'MB)');
        } else {
          showToast('⚠️ 这首歌暂时无法下载，可能已下架或B站限制');
        }
      };
      xhr.onerror = function() { showToast('⚠️ 网络连接失败，请稍后重试'); };
      xhr.ontimeout = function() { showToast('⚠️ 获取链接超时，请重试'); };
      xhr.send();
    };
    
    // MP4寮傛涓嬭浇锛堜笁闃舵锛歱repare鈫抪oll鈫抐ile锛?
    function _downloadMP4Async(song, sid) {
      var songTitle = song.title || sid;
      showToast('正在准备MP4下载 ' + songTitle);
      
      // 闃舵1锛氬垱寤轰笅杞戒换鍔?
      var prepareUrl = API + '/download/prepare?platform=bilibili&song_id=' + encodeURIComponent(sid);
      if (song.title) prepareUrl += '&title=' + encodeURIComponent(song.title.substring(0, 50));
      
      fetch(prepareUrl, {
          headers: {'X-Device-Id': getDeviceId()}
      }).then(function(r) {
          if (r.status === 503) { showToast('服务器正忙，请稍后重试'); return null; }
          return r.json();
      }).then(function(data) {
        if (!data) return;
        if (data.error) {
          showToast('' + data.error);
          return;
        }
        var taskId = data.task_id;
        // 闃舵2锛氳疆璇换鍔＄姸鎬侊紙姣?绉掞級
        var pollCount = 0;
        var maxPolls = 80; // 鏈€澶氳疆璇?0娆★紙240绉掞級
        showToast('正在服务器合成MP4，稍候自动下载' + songTitle);
        
        function pollStatus() {
          fetch(API + '/download/status?task_id=' + taskId, {
            headers: {'X-Device-Id': getDeviceId()}
          }).then(function(r) {
            return r.json();
          }).then(function(statusData) {
            if (!statusData) return;
            if (statusData.status === 'ready') {
              // 闃舵3锛氫笅杞芥枃浠?
              _downloadFile(taskId, song, statusData.is_audio, statusData.file_token || '')
            } else if (statusData.status === 'error') {
              showToast('' + (statusData.error || '下载失败'));
            } else if (statusData.status === 'preparing') {
              pollCount++;
              if (pollCount >= maxPolls) {
                showToast('⚠️ MP4准备超时，请换一首或稍后重试');
              } else {
                setTimeout(pollStatus, 3000);
              }
            } else {
              showToast('⚠️ 未知状态');
            }
          }).catch(function() {
            showToast('⚠️ 网络连接失败，请稍后重试');
          });
        }
        setTimeout(pollStatus, 3000);
      }).catch(function() {
        showToast('⚠️ 网络连接失败，请稍后重试');
      });
    }
    
    // 移动端（手机浏览器/WebView）blob <a download> 不可靠（iOS Safari/WebView 常静默失败），
    // 改走原生下载：直链带 Content-Disposition，浏览器自己存到系统下载目录
    function _isMobileUA() { return /Android|iPhone|iPad|iPod|Mobile/i.test(navigator.userAgent); }
    function _mobileDirectDownload(url, song) {
      showToast('已开始下载「' + (song.title || '') + '」，完成后在系统下载目录/通知栏查看');
      window.location.assign(url);
    }

    function _downloadFile(taskId, song, isAudio, fileToken) {
      var songTitle = song.title || 'video';
      showToast('正在下载文件 ' + songTitle);
      var ext = isAudio ? 'm4a' : 'mp4';
      var title = (song.title || 'video').replace(/[^a-zA-Z0-9\u4e00-\u9fff _-]/g, '').substring(0, 40);
      var filename = title + '.' + ext;
      var fileUrl = API + '/download/file?task_id=' + encodeURIComponent(taskId);
      if (_isMobileUA()) { _mobileDirectDownload(fileUrl, song); return; }
      if (fileToken) fileUrl += '&file_token=' + encodeURIComponent(fileToken);
      
      // 鐢?<a> 鏍囩鐩存帴涓嬭浇锛岄伩鍏?XHR blob 鍦?Cloudflare 100绉掕秴鏃朵笅鏂紑杩炴帴
      var a = document.createElement('a');
      a.href = fileUrl;
      a.download = filename;
      a.style.display = 'none';
      document.body.appendChild(a);
      a.click();
      setTimeout(function() { try { document.body.removeChild(a); } catch(e) {} }, 5000);
      showToast('已开始下载: ' + songTitle);
    }
    

    
    function downloadSelected() {
        if (state.multiSelectSongs.length === 0) { showToast('请先选择歌曲'); return; }
        // 下载仅支持 B 站源：过滤掉其他平台的歌，避免注定失败的请求
        var dl = state.multiSelectSongs.filter(function(s) { return !s.platform || s.platform === 'bilibili' || s.platform === 'netease' || s.platform === 'migu'; });
        if (dl.length === 0) { showToast('所选歌曲均不支持下载（仅B站/网易云/咪咕可下载）'); return; }
        if (dl.length < state.multiSelectSongs.length) showToast('已跳过' + (state.multiSelectSongs.length - dl.length) + '首不支持下载的歌');
        showToast('开始下载已选' + dl.length + ' 首');
        dl.forEach(function(song, index) {
            setTimeout(function() { downloadSong(song, (song.platform === 'netease' || song.platform === 'migu') ? 'mp3' : 'mp4'); }, index * 1500);
        });
        toggleMultiSelect();
    }
    

    // ===== 瑙嗗浘鍒囨崲 =====
    // ===== B-7 每日推荐 + 定时开始 =====
    // ===== B-9 下载记录（本设备） =====
    function _fmtSize(n) {
      n = Number(n) || 0;
      if (n >= 1048576) return (n / 1048576).toFixed(1) + ' MB';
      if (n >= 1024) return Math.round(n / 1024) + ' KB';
      return n + ' B';
    }
    var _dlFilterType = 'all';
    function loadDownloadRecords() {
      var songList = document.getElementById('songList');
      var fEl = document.getElementById('dlTypeFilter');
      _dlFilterType = fEl ? fEl.value : 'all';
      songList.innerHTML = '<div class="empty-state"><span class="icon">📥</span><p>加载中…</p></div>';
      apiFetch(API + '/my/downloads?limit=200').then(function(r) { return r.json(); }).then(function(data) {
        if (state.currentView !== 'downloads') return;   // 用户已切走
        var recs = (data && data.records) || [];
        if (_dlFilterType !== 'all') recs = recs.filter(function(x) { return x.type === _dlFilterType; });
        songList.innerHTML = '';
        if (!recs.length) {
          songList.innerHTML = '<div class="empty-state"><span class="icon">📥</span><p>' + (_dlFilterType === 'all' ? '还没有下载记录' : '没有该类型的下载记录') + '</p></div>';
          return;
        }
        recs.forEach(function(x) {
          var row = document.createElement('div');
          row.className = 'song-card';
          row.setAttribute('data-dl-id', x.id);
          row.style.cursor = 'default';
          var type = (x.type || '').toUpperCase();
          var when = String(x.created_at || '').replace('T', ' ').slice(0, 16);
          var info = document.createElement('div');
          info.className = 'song-info';
          info.innerHTML = '<div class="song-title">' + escapeHtml(x.title || x.song_id || '未知') + '</div>' +
            '<div class="song-artist">' + escapeHtml(x.artist || '') + ' · ' + escapeHtml(type) + ' · ' + _fmtSize(x.size) + ' · ' + escapeHtml(when) + '</div>';
          row.appendChild(info);
          var actions = document.createElement('div');
          actions.className = 'song-actions';
          var badge = document.createElement('span');
          badge.textContent = type;
          badge.style.cssText = 'font-size:0.7rem;padding:2px 6px;border-radius:4px;background:rgba(102,126,234,0.18);color:var(--fg);';
          actions.appendChild(badge);
          var del = document.createElement('button');
          del.className = 'action-btn';
          del.textContent = '✕ 删除';
          del.setAttribute('data-dl-del', '1');
          del.onclick = function() { deleteDownloadRecord(x.id); };
          actions.appendChild(del);
          row.appendChild(actions);
          songList.appendChild(row);
        });
      }).catch(function() {
        if (state.currentView !== 'downloads') return;
        songList.innerHTML = '<div class="empty-state"><span class="icon">😩</span><p>加载失败</p></div>';
      });
    }
    function deleteDownloadRecord(id) {
      apiFetch(API + '/my/downloads/' + id, { method: 'DELETE' }).then(function(r) { return r.json(); }).then(function() {
        loadDownloadRecords();
      }).catch(function() { showToast('删除失败'); });
    }
    window.clearDownloadRecords = function() {
      if (!confirm('确定清空本机的全部下载记录？（不会删除已下载的文件）')) return;
      apiFetch(API + '/my/downloads/clear', { method: 'POST' }).then(function(r) { return r.json(); }).then(function(d) {
        showToast('已清空 ' + ((d && d.deleted) || 0) + ' 条记录');
        loadDownloadRecords();
      }).catch(function() { showToast('清空失败'); });
    };

    function loadRecommend() {
      var songList = document.getElementById('songList');
      songList.innerHTML = '<div class="empty-state"><span class="icon">🎁</span><p>加载推荐中…</p></div>';
      apiFetch(API + '/daily-recommend?limit=30').then(r => r.json()).then(data => {
        var songs = data.songs || [];
        state.searchResults = songs;
        if (!songs.length) {
          songList.innerHTML = '<div class="empty-state"><span class="icon">🎁</span><p>暂无推荐——多听几首歌后，这里会根据你的口味推荐相似歌曲</p></div>';
          return;
        }
        renderSongs(songs);
      }).catch(() => {
        songList.innerHTML = '<div class="empty-state"><span class="icon">😩</span><p>加载失败</p></div>';
      });
    }

    // 定时开始：到点自动播放推荐/收藏/我的音乐第一首（本地 setTimeout，页面须保持打开）
    var _schedTimer = null;
    function setScheduledStart() {
      clearScheduledStart();
      var t = document.getElementById('schedTime').value;
      var source = document.getElementById('schedSource').value;
      var label = document.getElementById('schedLabel');
      if (!t) { showToast('请先选择时间'); return; }
      var now = new Date();
      var parts = t.split(':');
      var target = new Date(now.getFullYear(), now.getMonth(), now.getDate(), parseInt(parts[0], 10), parseInt(parts[1], 10), 0, 0);
      if (target <= now) target.setDate(target.getDate() + 1); // 已过点 → 明天
      var delay = target - now;
      if (delay > 24 * 3600 * 1000) { showToast('定时不能超过24小时'); return; }
      _schedTimer = setTimeout(function() {
        label.textContent = '';
        showToast('⏰ 定时播放开始');
        _startScheduledPlayback(source);
      }, delay);
      try { localStorage.setItem('music_scheduled', JSON.stringify({ time: target.getTime(), source: source })); } catch(e) {}
      label.textContent = '将在 ' + target.getHours() + ':' + String(target.getMinutes()).padStart(2, '0') + ' 播放' + ({recommend:'每日推荐',favorites:'我的收藏',mymusic:'我的音乐'}[source] || '');
    }
    function clearScheduledStart() {
      if (_schedTimer) { clearTimeout(_schedTimer); _schedTimer = null; }
      try { localStorage.removeItem('music_scheduled'); } catch(e) {}
      var label = document.getElementById('schedLabel');
      if (label) label.textContent = '';
    }
    function _startScheduledPlayback(source) {
      var path = source === 'favorites' ? '/favorites' : (source === 'mymusic' ? '/my/music' : '/daily-recommend?limit=30');
      apiFetch(API + path).then(r => r.json()).then(data => {
        var songs = data.songs || data.results || [];
        if (!songs.length) { showToast('定时播放：列表为空'); return; }
        switchView(source === 'favorites' ? 'favorites' : (source === 'mymusic' ? 'mymusic' : 'recommend'));
        state.queue = songs;
        playAtIndex(0);
      }).catch(() => { showToast('定时播放：加载失败'); });
    }

    function switchView(view) {
      state.currentView = view;
      document.querySelectorAll('.quick-link').forEach(l => {
        l.classList.toggle('active', l.dataset.view === view);
      });
      // 鍚屾鏇存柊sectionTitle
      var titleMap = {
        search: '搜索结果',
        mymusic: '我的音乐',
        favorites: '我的收藏',
        playlists: '我的歌单',
        recommend: '每日推荐',
        downloads: '下载记录'
      };
      var st = document.getElementById('sectionTitle');
      if (st && titleMap[view]) st.textContent = titleMap[view];
      var multiBtn = document.getElementById('multiSelectToggle');
      if (multiBtn && _downloadsEnabled) {
        multiBtn.style.display = 'flex';
      var dlBar = document.getElementById('dlToolbar');
      if (dlBar) dlBar.style.display = (view === 'downloads') ? 'flex' : 'none';
      }
      var songList = document.getElementById('songList');
      if (view === 'favorites') {
        loadFavorites();
      } else if (view === 'mymusic') {
        loadMyMusic();
      } else if (view === 'playlists') {
        loadPlaylists();
      } else if (view === 'recommend') {
        loadRecommend();
      } else if (view === 'downloads') {
        loadDownloadRecords();
        if (window.UIv2 && typeof UIv2.refreshCacheInfo === 'function') { try { UIv2.refreshCacheInfo(); } catch (e) {} }
      } else if (view === 'smart') {
        if (window.UIv2 && typeof UIv2.initSmart === 'function') { try { UIv2.initSmart(); } catch (e) {} }
      } else if (view === 'search') {
        if (window.UIv2 && typeof UIv2.initContinue === 'function') { try { UIv2.initContinue(); } catch (e) {} }
        songList.innerHTML = '<div class="empty-state"><svg class="ic empty-ic"><use href="#i-search"/></svg><p>输入关键词开始搜索</p></div>';
        // The search page only shows results when actually searched (triggered by search box input)
        // Use state._searched to mark if actively searched through search box
        if (state._searched && state.searchResults.length > 0) {
          renderSongs(state.searchResults);
        } else {
          // 从未搜索过或搜索结果被清空，显示空状态
          songList.innerHTML = '<div class="empty-state"><svg class="ic empty-ic"><use href="#i-search"/></svg><p>输入关键词搜索歌曲</p></div>'
          ;
        }
      }
    }

    // ===== 涓嬭浇 =====
    // ===== B-2 歌词面板 =====
    var lyricsTimer = null;
    function loadLyrics(song) {
      if (!song) { toggleLyricsPanel && toggleLyricsPanel(false); return; }
      var sid = song._bvid || song.id || '';
      apiFetch(API + '/lyrics?song_id=' + encodeURIComponent(sid) +
        '&artist=' + encodeURIComponent(song.artist || '') +
        '&title=' + encodeURIComponent(song.title || '') +
        (song.duration ? '&duration=' + encodeURIComponent(song.duration) : '')).then(r => r.json()).then(d => {
        var panel = document.getElementById('lyricsPanel');
        if (!panel) return;
        // 歌词来源提示：展示实际匹配到的歌（错词时用户可反馈清缓存）
        var src = document.getElementById('lyricsMatched');
        if (src) src.remove();
        if (d.success && d.lyrics && d.lyrics.length > 0) {
          if (d.matched_title) {
            src = document.createElement('div');
            src.id = 'lyricsMatched';
            src.style.cssText = 'font-size:0.7rem;color:var(--text-dim);opacity:0.7;margin:-4px 0 6px 0;';
            var confTxt = (typeof d.confidence === 'number' && d.confidence < 0.7) ? ' · 置信度低' : '';
            src.innerHTML = '歌词来源：' + escapeHtml(d.matched_title) +
              (d.matched_artist ? ' - ' + escapeHtml(d.matched_artist) : '') + confTxt +
              ' <a href="javascript:void(0)" id="lyricsFbLink" style="font-size:0.68rem;margin-left:6px;">不对？反馈</a>';
            var head = panel.querySelector('div');
            if (head && head.nextSibling) panel.insertBefore(src, head.nextSibling);
            else panel.appendChild(src);
            var fb = document.getElementById('lyricsFbLink');
            if (fb) fb.onclick = function() {
              apiFetch(API + '/lyrics/feedback', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ song_id: sid, reason: 'wrong song' })
              }).then(function() { loadLyrics(song); })
                .catch(function() { showToast('反馈失败，请稍后再试'); });
              showToast('已反馈，正在重新匹配歌词');
            };
          }
          var html = d.lyrics.map(function(l) {
            return '<div class="lyric-line" data-time="' + l.time + '">' + escapeHtml(l.text) + '</div>';
          }).join('');
          document.getElementById('lyricsContent').innerHTML = html;
          panel.style.display = 'block';
          startLyricHighlight();
        } else {
          document.getElementById('lyricsContent').innerHTML = '暂无歌词';
          panel.style.display = 'block';
          stopLyricHighlight();
        }
      }).catch(function() {
        document.getElementById('lyricsContent').innerHTML = '歌词加载失败';
        toggleLyricsPanel(false);
      });
    }
    function startLyricHighlight() {
      stopLyricHighlight();
      var panel = document.getElementById('lyricsPanel');
      if (!panel) return;
      var audio = document.getElementById('audio');
      function tick() {
        if (panel.style.display !== 'block') return;
        if (!audio.src) return;
        var lines = panel.querySelectorAll('.lyric-line');
        var cur = audio.currentTime;
        for (var i = 0; i < lines.length; i++) {
          var t = parseFloat(lines[i].dataset.time);
          if (!isNaN(t) && cur >= t && cur < t + 10) {
            lines.forEach(function(x, k) { x.classList.toggle('lyric-active', k === i); });
            lines[i].scrollIntoView({ block: 'center', behavior: 'smooth' });
            break;
          }
        }
        if (lyricsTimer) clearTimeout(lyricsTimer);
        lyricsTimer = setTimeout(tick, 150);
      }
      tick();
    }
    function stopLyricHighlight() {
      if (lyricsTimer) { clearTimeout(lyricsTimer); lyricsTimer = null; }
      var lines = document.querySelectorAll('#lyricsContent .lyric-line');
      lines.forEach(function(l) { l.classList.remove('lyric-active'); });
    }
    function toggleLyricsPanel(force) {
      var panel = document.getElementById('lyricsPanel');
      if (!panel) return;
      var show = (typeof force === 'boolean') ? force : panel.style.display !== 'block';
      if (show) {
        var song = null;
        if (state.queue.length > 0 && state.currentIndex >= 0) { song = state.queue[state.currentIndex]; }
        loadLyrics(song);
      } else {
        stopLyricHighlight();
        panel.style.display = 'none';
      }
    }

    // ===== B-1 我的歌单 =====
    function loadPlaylists() {
      document.getElementById('sectionTitle').textContent = '我的歌单';
      var songList = document.getElementById('songList');
      songList.innerHTML = '<div class="empty-state"><span class="icon">📁</span><p>加载歌单中...</p></div>';
      apiFetch(API + '/playlists').then(r => r.json()).then(d => {
        var pls = (d && d.playlists) || [];
        var html = '<div style="display:flex;gap:10px;justify-content:flex-end;margin-bottom:10px">' +
          '<button onclick="createPlaylistPrompt()" style="padding:6px 16px;background:linear-gradient(135deg,var(--primary-start),var(--primary-end));color:#fff;border:none;border-radius:8px;cursor:pointer;font-size:0.8rem">➕ 新建歌单</button></div>';
        if (pls.length === 0) {
          html += '<div class="empty-state"><span class="icon">💿</span><p>还没有歌单<br>点击上方"新建歌单"创建</p></div>';
          songList.innerHTML = html;
          return;
        }
        html += '<div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:12px">';
        pls.forEach(function(p) {
          html += '<div style="background:var(--card);border:1px solid var(--border);border-radius:12px;padding:14px;cursor:pointer" onclick="openPlaylist(' + p.id + ')">' +
            '<div style="font-size:2rem;text-align:center">📁</div>' +
            '<div style="font-weight:600;margin-top:8px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">' + escapeHtml(p.name) + '</div>' +
            '<div style="font-size:0.78rem;color:var(--text-dim);margin-top:4px">' + (p.song_count || 0) + ' 首</div>' +
            '<div style="display:flex;gap:6px;margin-top:10px">' +
            '<button onclick="event.stopPropagation();renamePlaylistPrompt(' + p.id + ',\'' + escapeHtml(p.name).replace(/'/g, "\\'") + '\')" style="flex:1;padding:4px 0;background:transparent;border:1px solid var(--border);border-radius:6px;color:var(--fg);cursor:pointer;font-size:0.72rem">重命名</button>' +
            '<button onclick="event.stopPropagation();deletePlaylistConfirm(' + p.id + ')" style="flex:1;padding:4px 0;background:transparent;border:1px solid #f44336;border-radius:6px;color:#f44336;cursor:pointer;font-size:0.72rem">删除</button>' +
            '</div></div>';
        });
        html += '</div>';
        songList.innerHTML = html;
      }).catch(function() {
        songList.innerHTML = '<div class="empty-state"><span class="icon">😩</span><p>歌单加载失败</p></div>';
      });
    }

    function createPlaylistPrompt() {
      var name = prompt('新歌单名称：');
      if (!name || !name.trim()) return;
      apiFetch(API + '/playlists', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name: name.trim() }) })
        .then(r => r.json()).then(function() { showToast('歌单已创建'); loadPlaylists(); }).catch(function() { showToast('创建失败'); });
    }
    function renamePlaylistPrompt(pid, current) {
      var name = prompt('重命名歌单：', current);
      if (!name || !name.trim() || name.trim() === current) return;
      apiFetch(API + '/playlists/rename', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id: pid, name: name.trim() }) })
        .then(r => r.json()).then(function() { showToast('已重命名'); loadPlaylists(); }).catch(function() { showToast('重命名失败'); });
    }
    function deletePlaylistConfirm(pid) {
      if (!confirm('确定删除这个歌单？其中的歌曲不会被删除。')) return;
      apiFetch(API + '/playlists/delete', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id: pid }) })
        .then(r => r.json()).then(function() { showToast('歌单已删除'); loadPlaylists(); }).catch(function() { showToast('删除失败'); });
    }

    var _currentPlaylistId = null;
    function openPlaylist(pid) {
      _currentPlaylistId = pid;
      document.getElementById('sectionTitle').textContent = '歌单详情';
      var songList = document.getElementById('songList');
      songList.innerHTML = '<div class="empty-state"><span class="icon">📁</span><p>加载中...</p></div>';
      var backBar = '<div style="display:flex;gap:8px;margin-bottom:10px">' +
        '<button onclick="switchView(\'playlists\')" style="padding:6px 12px;background:transparent;border:1px solid var(--border);border-radius:6px;color:var(--fg);cursor:pointer;font-size:0.78rem">← 返回歌单列表</button></div>';
      apiFetch(API + '/playlists/' + pid).then(r => r.json()).then(function(d) {
        var songs = (d && d.songs) || [];
        if (songs.length === 0) {
          songList.innerHTML = backBar + '<div class="empty-state"><span class="icon">🎵</span><p>歌单为空<br>在搜索或收藏中把歌曲"添加到歌单"</p></div>';
          return;
        }
        var html = backBar;
        songs.forEach(function(s, i) {
          html += '<div class="song-card"><img class="song-cover" src="' + (fixCoverUrl(s.cover_url) || '') + '" onerror="this.style.opacity=0.2" />' +
            '<div class="song-info"><div class="song-title">' + escapeHtml(s.title || s.song_id) + '</div><div class="song-artist">' + escapeHtml(s.artist || '') + '</div></div>' +
            '<div class="song-actions">' +
            (i > 0 ? '<button class="action-btn" onclick="playlistMove(' + pid + ',' + i + ',-1)">↑上移</button>' : '') +
            (i < songs.length - 1 ? '<button class="action-btn" onclick="playlistMove(' + pid + ',' + i + ',1)">↓下移</button>' : '') +
            '<button class="action-btn" onclick="playlistRemoveSong(' + pid + ',\'' + escapeHtml(s.song_id).replace(/'/g, "\\'") + '\')">✕移除</button>' +
            '</div></div>';
        });
        songList.innerHTML = html;
      }).catch(function() {
        songList.innerHTML = backBar + '<div class="empty-state"><span class="icon">😩</span><p>歌单加载失败</p></div>';
      });
    }
    function playlistMove(pid, index, dir) {
      apiFetch(API + '/playlists/' + pid).then(r => r.json()).then(function(d) {
        var ids = (d.songs || []).map(function(s) { return s.song_id; });
        var j = index + dir;
        if (j < 0 || j >= ids.length) return;
        var tmp = ids[index]; ids[index] = ids[j]; ids[j] = tmp;
        apiFetch(API + '/playlists/reorder', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id: pid, positions: ids }) })
          .then(r => r.json()).then(function() { openPlaylist(pid); }).catch(function() { showToast('排序失败'); });
      });
    }
    function playlistRemoveSong(pid, songId) {
      apiFetch(API + '/playlists/remove', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id: pid, song_id: songId }) })
        .then(r => r.json()).then(function() { openPlaylist(pid); }).catch(function() { showToast('移除失败'); });
    }

    // 歌曲卡片"添加到歌单"
    function addSongToPlaylist(song) {
      apiFetch(API + '/playlists').then(r => r.json()).then(function(d) {
        var pls = (d && d.playlists) || [];
        if (pls.length === 0) { showToast('还没有歌单，请先在"我的歌单"新建'); return; }
        var pick = prompt('添加到哪个歌单？输入编号：\n' + pls.map(function(p, i) { return (i + 1) + '. ' + p.name; }).join('\n'));
        var idx = parseInt(pick, 10) - 1;
        if (isNaN(idx) || idx < 0 || idx >= pls.length) return;
        apiFetch(API + '/playlists/add', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id: pls[idx].id, song: song }) })
          .then(r => r.json()).then(function() { showToast('已添加到 ' + pls[idx].name); }).catch(function() { showToast('添加失败'); });
      });
    }

    // ===== 多音源开关 =====
    function loadSourceToggles() {
      var box = document.getElementById('sourceToggles');
      if (!box) return;
      apiFetch(API + '/sources').then(function(r) { return r.json(); }).then(function(d) {
        var list = (d && d.sources) || [];
        if (list.length <= 1) { box.innerHTML = ''; return; }   // 只有一个源时不显示
        box.innerHTML = '';
        list.forEach(function(s) {
          var row = document.createElement('label');
          row.style.cssText = 'display:flex;align-items:center;gap:6px;font-size:0.75rem;color:var(--fg);cursor:pointer;';
          var cb = document.createElement('input');
          cb.type = 'checkbox';
          cb.checked = !!s.enabled;
          cb.setAttribute('data-source-toggle', s.name);
          cb.onchange = function() { toggleSource(s.name, cb); };
          row.appendChild(cb);
          row.appendChild(document.createTextNode(s.display_name || s.name));
          box.appendChild(row);
        });
      }).catch(function() {});
    }
    function toggleSource(name, cb) {
      apiFetch(API + '/sources/' + encodeURIComponent(name) + '/toggle', { method: 'POST' })
        .then(function(r) { return r.json().then(function(d) { return { ok: r.ok, d: d }; }); })
        .then(function(res) {
          if (!res.ok) { cb.checked = !cb.checked; showToast((res.d && res.d.error) || '切换失败'); return; }
          cb.checked = !!res.d.enabled;
          showToast(res.d.enabled ? '已启用 ' + sourceDisplayName(name) : '已关闭 ' + sourceDisplayName(name));
        }).catch(function() { cb.checked = !cb.checked; showToast('切换失败'); });
    }
    try { loadSourceToggles(); } catch(e) {}

    getDeviceId();
    maybeClaimDefault();
    // 能力标志：客户端版隐藏下载入口
    try {
      fetch(API + '/capabilities').then(r => r.json()).then(c => {
        if (c && c.downloads === false) {
          _downloadsEnabled = false;
          window.__downloadsEnabled = false;  // keep window mirror in sync for ui.v2.js
          var mb = document.getElementById('multiSelectToggle');
          if (mb) mb.style.display = 'none';
        }
      }).catch(() => {});
    } catch(e) {}
    // 鍔犺浇鎸佷箙鍖栫殑澶氶€夌姸鎬?
    try { loadMultiSelectSongs(); } catch(e) {}
    try {
      const savedQueue = JSON.parse(localStorage.getItem('music_queue'));
      if (savedQueue) state.queue = savedQueue;
    } catch(e) {}
    audio.volume = 0.8;
    window.__JS_STARTED = true;
  } catch(e) { console.error("初始化失败", e); }

  // ===== 棰戣氨鍙鍖?=====
  // 共享音频图：audio → source → gain（音量增强）→ analyser（可视化）→ 扬声器。
  // 一个 <audio> 元素只能被 createMediaElementSource 接入一次，所以增益与可视化必须共用同一个源节点。
  var audioCtx = null;
  var analyser = null;
  var audioGainNode = null;
  var vizInitialized = false;
  var vizAnimId = null;
  var vizParticles = [];
  var vizParticlePool = [];   // 复用对象池（max 200，永不增长）
  var vizFreqBuf = null;      // 复用频谱缓冲（避免每帧 new Uint8Array）
  var vizTimeBuf = null;
  var vizPeaks = null;        // mirror 峰值保持（每个 bar 一个）
  var vizPeakVel = null;
  var vizRot = 0;             // radial 旋转角
  var vizFrame = 0;           // 帧计数（reduced-motion 半速用）
  var vizBurstCool = 0;       // burst 节拍冷却帧数


  // F10: viz mode state + persistence (bars | wave | ring | particle)
  var VIZ_MODES = ['bars', 'wave', 'ring', 'particle', 'mirror', 'radial', 'burst'];
  function getVizMode() {
    var m = null;
    try { m = localStorage.getItem('music_viz_mode'); } catch (e) {}
    return (m && VIZ_MODES.indexOf(m) >= 0) ? m : 'bars';
  }
  function setVizMode(mode) {
    var next = (mode && VIZ_MODES.indexOf(mode) >= 0) ? mode : 'bars';
    try { localStorage.setItem('music_viz_mode', next); } catch (e) {}
    var c = document.getElementById('vizCanvas');
    if (c) c.setAttribute('data-viz-mode', next);
    return next;
  }
  function cycleVizMode() {
    var idx = VIZ_MODES.indexOf(getVizMode());
    return setVizMode(VIZ_MODES[(idx + 1) % VIZ_MODES.length]);
  }
  window.musicViz = { setVizMode: setVizMode, getVizMode: getVizMode, cycleVizMode: cycleVizMode, stats: function () { return { mode: getVizMode(), particles: vizParticles.length, pool: vizParticlePool.length }; }, halfRate: function () { return _vizHalfRate(); } };
  (function initVizModeAttr() {
    var c = document.getElementById('vizCanvas');
    if (c) c.setAttribute('data-viz-mode', getVizMode());
  })();

  // F4: 3-band equalizer (lowshelf 200Hz / peaking 1000Hz Q=1 / highshelf 4000Hz).
  // Preset table + persistence live here (localStorage music_eq); UI only calls window.musicEq.
  var EQ_LIMIT_DB = 12;
  var EQ_PRESETS = {
    pop: { low: 4, mid: -1, high: 2 },
    classical: { low: 3, mid: 0, high: 3 },
    vocal: { low: -3, mid: 4, high: 1 },
    bass: { low: 8, mid: -2, high: 0 },
    custom: { low: 0, mid: 0, high: 0 }
  };
  var eqLow = null, eqMid = null, eqHigh = null;
  var eqState = { preset: 'custom', low: 0, mid: 0, high: 0 };
  function eqClampDb(v) {
    v = parseFloat(v);
    if (!isFinite(v)) return 0;
    return Math.max(-EQ_LIMIT_DB, Math.min(EQ_LIMIT_DB, v));
  }
  function saveEqState() {
    try {
      localStorage.setItem('music_eq', JSON.stringify({ preset: eqState.preset, low: eqState.low, mid: eqState.mid, high: eqState.high }));
    } catch (e) {}
  }
  function applyEqToGraph() {
    if (!audioCtx || !eqLow || !eqMid || !eqHigh) return;
    try {
      eqLow.gain.value = eqState.low;
      eqMid.gain.value = eqState.mid;
      eqHigh.gain.value = eqState.high;
    } catch (e) {}
  }
  function loadEqState() {
    var flat = { preset: 'custom', low: 0, mid: 0, high: 0 };
    eqState = flat;
    try {
      var o = JSON.parse(localStorage.getItem('music_eq') || 'null');
      if (o && typeof o === 'object' && EQ_PRESETS[o.preset]) {
        eqState = {
          preset: o.preset,
          low: eqClampDb(typeof o.low === 'number' ? o.low : EQ_PRESETS[o.preset].low),
          mid: eqClampDb(typeof o.mid === 'number' ? o.mid : EQ_PRESETS[o.preset].mid),
          high: eqClampDb(typeof o.high === 'number' ? o.high : EQ_PRESETS[o.preset].high)
        };
      }
    } catch (e) { eqState = flat; }
    applyEqToGraph();
  }
  function eqSetPreset(name) {
    var key = (typeof name === 'string') ? name : '';
    if (!EQ_PRESETS[key]) return eqState.preset; // unknown preset: silent no-op
    eqState = { preset: key, low: EQ_PRESETS[key].low, mid: EQ_PRESETS[key].mid, high: EQ_PRESETS[key].high };
    saveEqState();
    applyEqToGraph();
    return eqState.preset;
  }
  function eqSetBand(band, gainDb) {
    if (band !== 'low' && band !== 'mid' && band !== 'high') return null;
    eqState[band] = eqClampDb(gainDb);
    eqState.preset = 'custom';
    saveEqState();
    applyEqToGraph();
    return eqState[band];
  }
  function eqGetBands() { return { low: eqState.low, mid: eqState.mid, high: eqState.high }; }
  function eqReset() { return eqSetPreset('custom'); }
  window.musicEq = { setPreset: eqSetPreset, setBand: eqSetBand, getBands: eqGetBands, reset: eqReset, getPreset: function () { return eqState.preset; } };
  loadEqState();

  function getAudioGraph() {
    if (audioCtx) return { ctx: audioCtx, gain: audioGainNode, analyser: analyser, eq: { low: eqLow, mid: eqMid, high: eqHigh } };
    var AC = window.AudioContext || window.webkitAudioContext; window.__audioCtx = null; // 挂到 window 供后台 resume 用
    if (!AC) return null;
    try {
      audioCtx = new AC(); window.__audioCtx = audioCtx;
      var source = audioCtx.createMediaElementSource(audio);
      eqLow = audioCtx.createBiquadFilter(); eqLow.type = 'lowshelf'; eqLow.frequency.value = 200;
      eqMid = audioCtx.createBiquadFilter(); eqMid.type = 'peaking'; eqMid.frequency.value = 1000; eqMid.Q.value = 1;
      eqHigh = audioCtx.createBiquadFilter(); eqHigh.type = 'highshelf'; eqHigh.frequency.value = 4000;
      audioGainNode = audioCtx.createGain();
      audioGainNode.gain.value = 1.0;
      analyser = audioCtx.createAnalyser();
      analyser.fftSize = 256;
      source.connect(eqLow);
      eqLow.connect(eqMid);
      eqMid.connect(eqHigh);
      eqHigh.connect(audioGainNode);
      audioGainNode.connect(analyser);
      analyser.connect(audioCtx.destination);
      applyEqToGraph();
      return { ctx: audioCtx, gain: audioGainNode, analyser: analyser, eq: { low: eqLow, mid: eqMid, high: eqHigh } };
    } catch(e) {
      console.error('Audio graph init error:', e);
      audioCtx = null; audioGainNode = null; analyser = null;
      eqLow = null; eqMid = null; eqHigh = null;
      return null;
    }
  }

  function initViz() {
    if (vizInitialized) return;
    if (!getAudioGraph()) return;
    vizInitialized = true;
    drawViz();
  }
  audio.addEventListener('play', function() {
    if (audioCtx && audioCtx.state === 'suspended') audioCtx.resume();
    if (!vizInitialized) initViz();
  });
  function _vizHalfRate() {
    // 用户偏好减少动效 → 半速（约 30fps），省电且不晃眼
    try { return !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches); } catch (e) { return false; }
  }
  function _vizTheme() {
    var cs = getComputedStyle(document.documentElement);
    return {
      accent: (cs.getPropertyValue('--accent') || '#22c55e').trim() || '#22c55e',
      surface: (cs.getPropertyValue('--surface') || '#141416').trim() || '#141416',
      text: (cs.getPropertyValue('--text') || '#f4f4f5').trim() || '#f4f4f5'
    };
  }
  function _vizParseColor(hex) {
    // '#22c55e' → [34,197,94]；无法解析时退回 accent 色
    var h = String(hex || '').replace('#', '');
    if (h.length === 3) h = h[0] + h[0] + h[1] + h[1] + h[2] + h[2];
    if (h.length !== 6) return [34, 197, 94];
    var n = parseInt(h, 16);
    if (isNaN(n)) return [34, 197, 94];
    return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
  }
  function drawViz() {
    var c = document.getElementById('vizCanvas');
    if (!c || !analyser || !vizInitialized) { vizAnimId = requestAnimationFrame(drawViz); return; }
    vizFrame++;
    if (_vizHalfRate() && (vizFrame & 1)) { vizAnimId = requestAnimationFrame(drawViz); return; }
    var ctx = c.getContext('2d');
    var dpr = window.devicePixelRatio || 1;
    var rect = c.getBoundingClientRect();
    if (rect.width === 0) { vizAnimId = requestAnimationFrame(drawViz); return; }
    c.width = rect.width * dpr; c.height = rect.height * dpr;
    ctx.scale(dpr, dpr);
    var W = rect.width, H = rect.height;
    var N = analyser.frequencyBinCount;
    if (!vizFreqBuf || vizFreqBuf.length !== N) vizFreqBuf = new Uint8Array(N);
    var d = vizFreqBuf;
    analyser.getByteFrequencyData(d);
    ctx.fillStyle = 'rgba(10,10,26,0.95)';
    ctx.fillRect(0, 0, W, H);
    var mode = getVizMode();
    if (mode === 'wave') {
      if (!vizTimeBuf || vizTimeBuf.length !== analyser.fftSize) vizTimeBuf = new Uint8Array(analyser.fftSize);
      var wt = vizTimeBuf;
      analyser.getByteTimeDomainData(wt);
      ctx.beginPath();
      ctx.strokeStyle = 'hsl(210,90%,60%)';
      ctx.lineWidth = 2;
      var wn = wt.length, wstep = W / (wn - 1);
      for (var wi = 0; wi < wn; wi++) {
        var wy = H / 2 + ((wt[wi] - 128) / 128) * (H / 2 - 2);
        if (wi === 0) ctx.moveTo(0, wy); else ctx.lineTo(wi * wstep, wy);
      }
      ctx.stroke();
    } else if (mode === 'ring') {
      var cx = W / 2, cy = H / 2, base = Math.min(W, H) * 0.18, nR = 48;
      ctx.beginPath();
      ctx.strokeStyle = 'hsla(210,80%,55%,0.35)';
      ctx.lineWidth = 1;
      ctx.arc(cx, cy, base, 0, Math.PI * 2);
      ctx.stroke();
      for (var ri = 0; ri < nR; ri++) {
        var rv = d[Math.floor(ri * N / nR)] / 255;
        var ang = (ri / nR) * Math.PI * 2 - Math.PI / 2;
        var len = rv * (Math.min(W, H) / 2 - base - 2);
        ctx.beginPath();
        ctx.strokeStyle = 'hsl(' + (ri / nR * 240 + 200) + ',90%,60%)';
        ctx.lineWidth = 2;
        ctx.moveTo(cx + Math.cos(ang) * base, cy + Math.sin(ang) * base);
        ctx.lineTo(cx + Math.cos(ang) * (base + len), cy + Math.sin(ang) * (base + len));
        ctx.stroke();
      }
    } else if (mode === 'mirror') {
      _drawMirror(ctx, W, H, d, N);
    } else if (mode === 'radial') {
      _drawRadial(ctx, W, H, d, N);
    } else if (mode === 'burst') {
      _drawBurst(ctx, W, H, d, N);
    } else if (mode === 'particle') {
      var nP = 24;
      for (var pi = 0; pi < nP; pi++) {
        var pv = d[Math.floor(pi * N / nP)] / 255;
        if (pv > 0.55 && vizParticles.length < 120) {
          vizParticles.push({ x: (pi + 0.5) / nP * W, y: H, vx: (Math.random() - 0.5) * 40, vy: -(50 + pv * 170), life: 1, hue: Math.floor(pi / nP * 240 + 200) });
        }
      }
      for (var pj = vizParticles.length - 1; pj >= 0; pj--) {
        var pp = vizParticles[pj];
        pp.x += pp.vx / 60; pp.y += pp.vy / 60; pp.vy += 1.5; pp.life -= 0.02;
        if (pp.life <= 0 || pp.y < -4 || pp.y > H) { vizParticles.splice(pj, 1); continue; }
        ctx.beginPath();
        ctx.arc(pp.x, pp.y, 1.5 + pp.life * 2, 0, Math.PI * 2);
        ctx.fillStyle = 'hsla(' + pp.hue + ',90%,62%,' + pp.life.toFixed(3) + ')';
        ctx.fill();
      }
    } else {
      var n = 48, bw = (W/n)*0.8, g = (W/n)*0.2, x = 0;
      for (var i = 0; i < n; i++) {
        var v = d[Math.floor(i*N/n)]/255, bh = v*H*0.8;
        var gr = ctx.createLinearGradient(0, H, 0, H-bh);
        gr.addColorStop(0, 'hsl('+(i/n*240+200)+',90%,45%)');
        gr.addColorStop(1, 'hsl('+(i/n*240+200)+',100%,70%)');
        ctx.fillStyle = gr;
        ctx.fillRect(x+g/2, H-bh, bw, bh);
        x += bw+g;
      }
    }
    vizAnimId = requestAnimationFrame(drawViz);
  }

  // ===== 高级可视化 3 种（mirror / radial / burst）=====
  // 参考：Windows Media Player 的 Bars（峰值保持 + 对称镜像）、Shpeck 环形频谱、
  // Web Audio demo 的节拍粒子爆发。约束：单 rAF、复用缓冲、无每帧大分配、DPR 感知。
  function _drawMirror(ctx, W, H, d, N) {
    var nBars = 48;
    if (!vizPeaks || vizPeaks.length !== nBars) { vizPeaks = new Float32Array(nBars); vizPeakVel = new Float32Array(nBars); }
    var theme = _vizTheme();
    var rgb = _vizParseColor(theme.accent);
    var base = rgb[0] + ',' + rgb[1] + ',' + rgb[2];
    var bw = (W / nBars) * 0.72, gap = (W / nBars) * 0.28;
    var maxBar = H * 0.46;
    for (var i = 0; i < nBars; i++) {
      var lo = Math.floor(Math.pow(i / nBars, 1.6) * N);
      var hi = Math.max(lo + 1, Math.floor(Math.pow((i + 1) / nBars, 1.6) * N));
      var sum = 0, cnt = 0;
      for (var k = lo; k < hi && k < N; k++) { sum += d[k]; cnt++; }
      var v = cnt ? (sum / cnt) / 255 : 0;
      var bh = Math.max(1.5, v * maxBar);
      var x = i * (bw + gap) + gap / 2;
      ctx.fillStyle = 'rgba(' + base + ',0.95)';
      ctx.fillRect(x, H / 2 - bh, bw, bh);
      ctx.fillStyle = 'rgba(' + base + ',0.35)';
      ctx.fillRect(x, H / 2, bw, bh);
      if (bh > vizPeaks[i]) { vizPeaks[i] = bh; vizPeakVel[i] = 0; }
      else { vizPeakVel[i] += 0.35; vizPeaks[i] = Math.max(bh, vizPeaks[i] - vizPeakVel[i]); }
      ctx.fillStyle = 'rgba(255,255,255,0.85)';
      ctx.fillRect(x, H / 2 - vizPeaks[i] - 1.5, bw, 2);
      ctx.fillStyle = 'rgba(255,255,255,0.35)';
      ctx.fillRect(x, H / 2 + vizPeaks[i] - 1.5, bw, 2);
    }
  }
  function _drawRadial(ctx, W, H, d, N) {
    var cx = W / 2, cy = H / 2;
    var rgb = _vizParseColor(_vizTheme().accent);
    var base = rgb[0] + ',' + rgb[1] + ',' + rgb[2];
    var rInner = Math.min(W, H) * 0.24, rMax = Math.min(W, H) * 0.48, nSeg = 72;
    var bass = 0, nb = Math.min(8, N);
    for (var b = 0; b < nb; b++) bass += d[b];
    bass = nb ? bass / nb / 255 : 0;
    vizRot += 0.004 + bass * 0.05;
    ctx.beginPath(); ctx.arc(cx, cy, rInner, 0, Math.PI * 2);
    ctx.fillStyle = _vizTheme().surface; ctx.fill();
    var cover = document.getElementById('vizCover');
    if (cover && cover.complete && cover.naturalWidth > 0 && cover.style.display !== 'none' && cover.src) {
      try {
        ctx.save(); ctx.beginPath(); ctx.arc(cx, cy, rInner - 2, 0, Math.PI * 2); ctx.clip();
        ctx.drawImage(cover, cx - rInner, cy - rInner, rInner * 2, rInner * 2);
        ctx.restore();
      } catch (e) {}
    }
    for (var i = 0; i < nSeg; i++) {
      var lo = Math.floor(Math.pow(i / nSeg, 1.4) * N);
      var hi = Math.max(lo + 1, Math.floor(Math.pow((i + 1) / nSeg, 1.4) * N));
      var sum = 0, cnt = 0;
      for (var k = lo; k < hi && k < N; k++) { sum += d[k]; cnt++; }
      var v = cnt ? (sum / cnt) / 255 : 0;
      var len = v * (rMax - rInner);
      var ang = vizRot + (i / nSeg) * Math.PI * 2;
      var ca = Math.cos(ang), sa = Math.sin(ang);
      ctx.beginPath();
      ctx.strokeStyle = 'rgba(' + base + ',' + (0.35 + v * 0.65).toFixed(3) + ')';
      ctx.lineWidth = Math.max(2, (Math.PI * 2 * rInner / nSeg) * 0.55);
      ctx.lineCap = 'round';
      ctx.moveTo(cx + ca * (rInner + 3), cy + sa * (rInner + 3));
      ctx.lineTo(cx + ca * (rInner + 3 + len), cy + sa * (rInner + 3 + len));
      ctx.stroke();
    }
  }
  function _drawBurst(ctx, W, H, d, N) {
    var cx = W / 2, cy = H / 2;
    var rgb = _vizParseColor(_vizTheme().accent);
    var base = rgb[0] + ',' + rgb[1] + ',' + rgb[2];
    var bass = 0, nb = Math.min(8, N);
    for (var b = 0; b < nb; b++) bass += d[b];
    bass = nb ? bass / nb / 255 : 0;
    ctx.beginPath(); ctx.arc(cx, cy, 10 + bass * 26, 0, Math.PI * 2);
    ctx.strokeStyle = 'rgba(' + base + ',' + (0.25 + bass * 0.5).toFixed(3) + ')';
    ctx.lineWidth = 2; ctx.stroke();
    if (vizBurstCool > 0) vizBurstCool--;
    if (bass > 0.55 && vizBurstCool === 0 && vizParticlePool.length < 200) {
      vizBurstCool = 7;
      var spawn = 18 + Math.floor(bass * 22);
      for (var s2 = 0; s2 < spawn && vizParticlePool.length < 200; s2++) {
        var ang = Math.random() * Math.PI * 2;
        var sp = 40 + Math.random() * 160 + bass * 120;
        vizParticlePool.push({ x: cx, y: cy, vx: Math.cos(ang) * sp, vy: Math.sin(ang) * sp, life: 1 });
      }
    }
    for (var i = vizParticlePool.length - 1; i >= 0; i--) {
      var p = vizParticlePool[i];
      p.x += p.vx / 60; p.y += p.vy / 60;
      p.vy += 0.05 * 1.6;
      p.vx *= 0.985; p.vy *= 0.985;
      p.life -= 1 / 60;
      if (p.life <= 0 || p.x < -10 || p.x > W + 10 || p.y < -10 || p.y > H + 10) { vizParticlePool.splice(i, 1); continue; }
      var a = p.life * p.life;
      ctx.fillStyle = 'rgba(' + base + ',' + a.toFixed(3) + ')';
      var r = 1 + p.life * 2.2;
      ctx.fillRect(p.x - r, p.y - r, r * 2, r * 2);
    }
    vizParticles = vizParticlePool;
  }

  // 椤甸潰涓嶅彲瑙佹椂鏆傚仠鍔ㄧ敾锛岃妭鐪丆PU
  document.addEventListener('visibilitychange', function() {
    if (document.hidden && vizAnimId) {
      cancelAnimationFrame(vizAnimId);
      vizAnimId = null;
    } else if (!document.hidden && !audio.paused && vizAnimId === null) {
      // 页面回到可见且正在播放：恢复 rAF 循环。
      // 旧条件是 `!vizInitialized`，但 initViz 后该标志恒为 true → 隐藏过一次就
      // 永不再重绘（审查者标为 pre-existing：viz rAF never resumes）。
      if (!vizInitialized) initViz();
      else { vizFrame = 0; drawViz(); }
    }
  });

    // B-7: 刷新后恢复定时开始（localStorage 持久化）
    (function restoreScheduledStart() {
      try {
        var raw = localStorage.getItem('music_scheduled');
        if (!raw) return;
        var s = JSON.parse(raw);
        if (!s || !s.time || s.time <= Date.now()) { localStorage.removeItem('music_scheduled'); return; }
        var timeInput = document.getElementById('schedTime');
        var srcSelect = document.getElementById('schedSource');
        if (timeInput) {
          var d = new Date(s.time);
          timeInput.value = String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0');
        }
        if (srcSelect) srcSelect.value = s.source || 'recommend';
        setScheduledStart();
      } catch(e) {}
    })();
