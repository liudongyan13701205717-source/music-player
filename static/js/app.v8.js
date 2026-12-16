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
      user: null,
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
    const audio = document.getElementById('audio');
    audio.preload = 'auto';
    // 预缓冲优化: 减少缓冲延迟，实现秒播
    audio.buffered = audio.buffered || { length: 0, start: function() {}, end: function() {} };
    const eqBars = document.getElementById('eqBars');
    let captchaText = '';
    let _downloadsEnabled = true;  // 由 /api/capabilities 决定（客户端打包版无下载组件）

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

    // ===== 涓婚鍒囨崲 =====
    (function initTheme() {
      const saved = localStorage.getItem('theme');
      if (saved === 'light') applyTheme('light');
      else applyTheme('dark');
    })();
    function toggleTheme() {
      const current = localStorage.getItem('theme') || 'dark';
      const next = current === 'dark' ? 'light' : 'dark';
      applyTheme(next);
    }
    function applyTheme(mode) {
      const el = document.getElementById('themeToggle').querySelector('span:last-child');
      const icon = document.getElementById('themeToggle').querySelector('span:first-child');
      localStorage.setItem('theme', mode);
      applyThemeColors(mode);
      if (mode === 'light') { el.textContent = '浅色模式'; icon.textContent = '🌙'; }
      else { el.textContent = '深色模式'; icon.textContent = '☀️'; }
    }
    function applyThemeColors(mode) {
      if (mode === 'light') {
        document.documentElement.style.setProperty('--bg', '#f0f2f5');
        document.documentElement.style.setProperty('--card', '#ffffff');
        document.documentElement.style.setProperty('--border', '#d4d5d8');
        document.documentElement.style.setProperty('--fg', '#1a1a1a');
        document.documentElement.style.setProperty('--text-dim', '#666666');
        document.documentElement.style.setProperty('--primary-start', '#4a6de5');
        document.documentElement.style.setProperty('--primary-end', '#5b3ac4');
        document.documentElement.style.setProperty('--input-bg', '#f5f5f5');
        document.documentElement.style.setProperty('--input-border', '#d4d5d8');
        document.documentElement.style.setProperty('--song-card-bg', '#f8f9fa');
        document.documentElement.style.setProperty('--song-card-border', '#e8eaed');
        document.documentElement.setAttribute('data-theme', 'light');
      } else {
        document.documentElement.style.setProperty('--bg', '#0a0a0a');
        document.documentElement.style.setProperty('--card', '#1a1a1a');
        document.documentElement.style.setProperty('--border', '#2a2a2a');
        document.documentElement.style.setProperty('--fg', '#e0e0e0');
        document.documentElement.style.setProperty('--text-dim', '#888888');
        document.documentElement.style.setProperty('--primary-start', '#667eea');
        document.documentElement.style.setProperty('--primary-end', '#764ba2');
        document.documentElement.style.setProperty('--input-bg', 'rgba(42, 42, 42, 0.5)');
        document.documentElement.style.setProperty('--input-border', '#2a2a2a');
        document.documentElement.style.setProperty('--song-card-bg', 'rgba(26, 26, 26, 0.6)');
        document.documentElement.style.setProperty('--song-card-border', 'rgba(42, 42, 42, 0.5)');
        document.documentElement.setAttribute('data-theme', 'dark');
      }
      document.documentElement.setAttribute('data-theme', mode);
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

    // ===== 楠岃瘉鐮?=====
    function drawCaptcha() {
      const canvas = document.getElementById('captchaCanvas');
      const ctx = canvas.getContext('2d');
      const chars = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghjkmnpqrstuvwxyz23456789';
      const pool = chars.split('');
      captchaText = '';
      for (let i = 0; i < 4; i++) captchaText += pool[Math.floor(Math.random() * pool.length)];
      ctx.fillStyle = '#1a1a1a';
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.font = 'bold 22px Arial';
      ctx.fillStyle = '#667eea';
      ctx.textBaseline = 'middle';
      for (let i = 0; i < 4; i++) {
        ctx.save();
        ctx.translate(20 + i * 25, 20);
        ctx.rotate((Math.random() - 0.5) * 0.4);
        ctx.fillText(captchaText[i], 0, 0);
        ctx.restore();
      }
      for (let i = 0; i < 3; i++) {
        ctx.strokeStyle = 'rgba(102,126,234,0.3)';
        ctx.beginPath();
        ctx.moveTo(Math.random() * canvas.width, Math.random() * canvas.height);
        ctx.lineTo(Math.random() * canvas.width, Math.random() * canvas.height);
        ctx.stroke();
      }
    }
    document.getElementById('captchaCanvas').addEventListener('click', drawCaptcha);
    drawCaptcha();

    // ===== 璁よ瘉 =====
    function apiFetch(url, options = {}) {
      const token = localStorage.getItem('session_token');
      if (token) {
        options.headers = options.headers || {};
        options.headers['Authorization'] = 'Bearer ' + token;
      }
      return new Promise((resolve, reject) => {
        fetch(url, options).then(r => {
          if (r.status === 401) {
            try {
              r.clone().json().then(b => {
                if (b.require_login) {
                  state.user = null;
                  localStorage.removeItem('music_user');
                  updateUIForLogin();
                  document.getElementById('userInfo').style.display = 'none';
                  document.getElementById('songList').innerHTML = '<div class="empty-state"><span class="icon">💇</span><p>' + (b.error || '账号已失效') + '</p></div>';
                  return resolve({ _blocked: true, _status: 401 });
                }
                resolve(r);
              });
            } catch(e) { resolve(r); }
          } else { resolve(r); }
        }).catch(reject);
      });
    }

    function checkAuth() {
      const saved = localStorage.getItem('music_user');
      if (saved) {
        try {
          const u = JSON.parse(saved);
          state.user = u;
          updateUIForLogin();
        } catch(e) {}
      }
    }
    function updateUIForLogin() {
      if (state.user) {
        document.getElementById('userInfo').style.display = 'flex';
        document.getElementById('userName').textContent = state.user.email;
        document.getElementById('userAvatar').childNodes.forEach(c => { if (c.nodeType === 3) c.remove(); });
        document.getElementById('userAvatar').appendChild(document.createTextNode(state.user.email[0].toUpperCase()));
        document.getElementById('btnLogin').style.display = 'none';
        document.getElementById('btnLogout').style.display = 'inline';
      } else {
        document.getElementById('userInfo').style.display = 'none';
        document.getElementById('btnLogin').style.display = 'block';
        document.getElementById('btnLogout').style.display = 'none';
      }
    }

    function showAuthModal(mode) {
      const modal = document.getElementById('authModal');
      document.getElementById('authTitle').textContent = mode === 'register' ? '注册' : '登录';
      document.getElementById('authEmail').value = '';
      document.getElementById('authPassword').value = '';
      document.getElementById('authConfirm').value = '';
      document.getElementById('confirmGroup').style.display = mode === 'register' ? 'block' : 'none';
      document.getElementById('btnAuthSubmit').textContent = mode === 'register' ? '注册' : '登录';
      document.getElementById('switchAuth').textContent = mode === 'register' ? '已有账号？去登录' : '没有账号？去注册';
      document.getElementById('authError').textContent = '';
      drawCaptcha();
      modal.classList.add('open');
    }
    document.getElementById('btnLogin').addEventListener('click', () => showAuthModal('login'));
    document.getElementById('switchAuth').addEventListener('click', () => {
      const isLogin = document.getElementById('authTitle').textContent === '登录';
      showAuthModal(isLogin ? 'register' : 'login');
    });
    document.getElementById('btnAuthCancel').addEventListener('click', () => {
      document.getElementById('authModal').classList.remove('open');
    });
    document.getElementById('btnAuthSubmit').addEventListener('click', () => {
      const email = document.getElementById('authEmail').value.trim();
      const password = document.getElementById('authPassword').value;
      const confirm = document.getElementById('authConfirm').value;
      const captcha = document.getElementById('authCaptcha').value;
      if (!email || !password) {
        document.getElementById('authError').textContent = '请填写邮箱和密码';
        return;
      }
      if (captcha !== captchaText) {
        document.getElementById('authError').textContent = '验证码错误';
        drawCaptcha();
        return;
      }
      const isRegister = document.getElementById('authTitle').textContent === '注册';
      if (isRegister && password !== confirm) {
        document.getElementById('authError').textContent = '两次密码不一致';
        return;
      }
      const endpoint = isRegister ? API + '/auth/register' : API + '/auth/login';
      const method = isRegister ? 'POST' : 'POST';
      apiFetch(endpoint, {
        method,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email, password })
      }).then(r => {
        if (r._blocked) return;
        return r.json();
      }).then(d => {
        if (!d) return;
        if (d.success) {
          if (isRegister) {
            state.user = {user_id: d.user_id, email: d.email};
            localStorage.setItem('music_user', JSON.stringify({user_id: d.user_id, email: d.email}));
            if (d.token) localStorage.setItem('session_token', d.token);
            updateUIForLogin();
            document.getElementById('authModal').classList.remove('open');
            showToast('🎉 注册成功，尽情体验吧');
          } else {
            state.user = {user_id: d.user_id, email: d.email};
            localStorage.setItem('music_user', JSON.stringify({user_id: d.user_id, email: d.email}));
            if (d.token) localStorage.setItem('session_token', d.token);
            updateUIForLogin();
            document.getElementById('authModal').classList.remove('open');
            showToast('登录成功');
          }
        } else {
          document.getElementById('authError').textContent = d.error || '操作失败';
          drawCaptcha();
        }
      }).catch(() => {
        document.getElementById('authError').textContent = '网络错误';
      });
    });
    document.getElementById('btnLogout').addEventListener('click', () => {
      apiFetch(API + '/auth/logout', { method: 'POST' }).then(() => {
        state.user = null;
        localStorage.removeItem('music_user');
        localStorage.removeItem('session_token');
        updateUIForLogin();
        document.getElementById('userInfo').style.display = 'none';
        showToast('已退出');
      });
    });

    // ===== 鎼滅储 =====
    function performSearch() {
      const q = document.getElementById('searchBox').value.trim();
      if (!q) return;
      state._searched = true;
      state.searchResults = [];
      document.getElementById('songList').innerHTML = '<div class="empty-state"><span class="icon">🔍</span><p>正在搜索并过滤不可播放歌曲...</p><p style="font-size:12px;color:var(--text-dim);margin-top:6px">首次搜索会慢一点，后续同类结果会走缓存</p></div>';
      apiFetch(API + '/search?q=' + encodeURIComponent(q) + '&limit=20').then(r => {
        if (r._blocked) {
          return null;
        }
        return r.json();
      }).then(d => {
        if (!d) return;
        if (!d.results) {
          document.getElementById('songList').innerHTML = '<div class="empty-state"><span class="icon">😩</span><p>未找到结果</p></div>';
          return;
        }
        state.searchResults = d.results;
        state.queue = d.results;
        state.currentIndex = -1;
        renderSongs(d.results);
        if (d.cached) showToast('已使用缓存结果，加载更快');
      }).catch(() => {
        document.getElementById('songList').innerHTML = '<div class="empty-state"><span class="icon">😩</span><p>搜索失败，请稍后再试</p><p style="font-size:12px;color:var(--text-dim);margin-top:6px">可能是B站接口波动或网络超时</p></div>';
      });
    }
    document.getElementById('searchBox').addEventListener('keydown', e => {
      if (e.key === 'Enter') performSearch();
    });

    // ===== 娓叉煋姝屾洸鍒楄〃 =====
    function renderSongs(songs) {
      const list = document.getElementById('songList');
      if (!songs || songs.length === 0) {
        list.innerHTML = '<div class="empty-state"><span class="icon">😩</span><p>未找到结果</p></div>';
        return;
      }
      list.innerHTML = '';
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
        // 澶氶€夋ā寮忥細宸︿晶澶嶉€夋
        if (state.multiSelectMode) {
          var sidCheck = song._bvid || song.id || '';
          var isChecked = state.multiSelectSongs.some(function(s) { return (s._bvid || s.id) === sidCheck; });
          var chk = document.createElement('div');
          chk.style.cssText = 'width:22px;height:22px;border:2px solid ' + (isChecked ? 'var(--primary-start)' : 'var(--border)') + ';border-radius:4px;display:flex;align-items:center;justify-content:center;flex-shrink:0;font-size:0.7rem;cursor:pointer;margin-right:4px;';
          chk.textContent = isChecked ? '✓' : '';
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
        info.innerHTML = '<div class="song-title">' + (song.rank ? '<span style="color:#ffa500;font-weight:700;margin-right:4px;">#' + song.rank + '</span>' : '') + escapeHtml(song.title || '未知') + (song._reason ? '<span class="recommend-badge">' + escapeHtml(song._reason) + '</span>' : '') + (song.plays ? '<span class="recommend-badge">🎟' + song.plays + '次</span>' : '') + '</div><div class="song-artist">' + escapeHtml(song.artist || '') + '</div>';
        card.appendChild(info);
        const actions = document.createElement('div');
        actions.className = 'song-actions';
        const playBtn = document.createElement('button');
        playBtn.className = 'action-btn';
        playBtn.textContent = '▶播放';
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
        if (_downloadsEnabled) {
          const dlMP3Btn = document.createElement('button');
          dlMP3Btn.className = 'action-btn';
          dlMP3Btn.textContent = 'MP3';
          dlMP3Btn.onclick = () => downloadSong(song, 'mp3');
          dlMP3Btn.style.display = state.multiSelectMode ? 'none' : '';
          actions.appendChild(dlMP3Btn);
          const dlMP4Btn = document.createElement('button');
          dlMP4Btn.className = 'action-btn';
          dlMP4Btn.textContent = 'MP4';
          dlMP4Btn.style.display = state.multiSelectMode ? 'none' : '';
          dlMP4Btn.onclick = () => downloadSong(song, 'mp4');
          actions.appendChild(dlMP4Btn);
        }
        const favBtn = document.createElement('button');
        favBtn.className = 'action-btn';
        const isFav = song.favorited;
        favBtn.textContent = isFav ? '⭐ 已收藏' : '☆ 收藏';
        favBtn.classList.toggle('fav-active', isFav);
        favBtn.onclick = () => toggleFavorite(song, favBtn);
        actions.appendChild(favBtn);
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
    }
    function playSong(song) {
      // 闃叉骞跺彂鎾斁锛氭爣璁版鍦ㄥ姞杞戒腑
      if (state.playing) return;
      state.playing = true;
      // 鏇存柊鎾斁鎸夐挳鐘舵€?
      var playBtn = document.getElementById('btnPlay');
      if (playBtn) playBtn.textContent = '⏸';
      // 鏇存柊UI锛氬綋鍓嶆瓕鏇查珮浜?      highlightCurrentSong(song)
      ;

      apiFetch(API + '/player/url', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ song })
      }).then(r => {
        if (r._blocked) {
          if (r._status === 401) { showToast('请先登录'); showAuthModal('login'); return null; }
          return null;
        }
        return r.json();
      }).then(data => {
        // 妫€鏌ユ挱鏀惧け璐ユ垨娌℃湁URL
        if (!data) {
          state.playing = false;
          if (playBtn) playBtn.textContent = '▶';
          showToast('播放链接获取失败，请重试');
          return;
        }
        if (!data.url) {
          state.playing = false;
          if (playBtn) playBtn.textContent = '▶';
          showToast('获取播放链接失败，该歌曲暂不可用');
          return;
        }
        // 纭繚姝屾洸鍦ㄩ槦鍒椾腑锛堥槻姝㈡帹鑽?鎺掕涓偣鎾斁鍏ョ┖闃熷垪瀵艰嚧鍒囨瓕寮傚父锛?
        var songId = song._bvid || song.id || '';
        var qIdx = state.queue.findIndex(function(s) { return (s._bvid || s.id) === songId; });
        if (qIdx === -1) {
          state.queue.push(song);
          qIdx = state.queue.length - 1;
        }
        state.currentIndex = qIdx;
        // 鎾斁鎴愬姛
        showToast('正在播放: ' + escapeHtml(song.title || '未知'));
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
            if (playBtn) playBtn.textContent = '▶';
            state.playing = false;
          }
        }, 30000);
        audio.addEventListener('canplay', function handler() {
          clearTimeout(playTimeout);
          try { audio.play(); } catch(e) {}
          audio.removeEventListener('canplay', handler);
        }, { once: true });
        audio.addEventListener('error', function errorHandler() {
          clearTimeout(playTimeout);
          state.playing = false;
          if (playBtn) playBtn.textContent = '▶';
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

        updateQueuePanel();
        localStorage.setItem('music_queue', JSON.stringify(state.queue));
      }).catch(function(e) {
        state.playing = false;
        if (playBtn) playBtn.textContent = '▶';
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
      const icons = ['🔘', '🔣', '🔯'];
      const names = ['随机', '顺序', '单曲'];
      document.getElementById('btnMode').textContent = icons[state.playMode];
      showToast('播放模式：' + names[state.playMode]);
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
      this.textContent = v + 'x';
      this.title = '倍速播放（当前 ' + v + 'x，点击切换）';
      showToast('倍速：' + v + 'x');
    });
    // 睡眠定时器
    document.getElementById('btnSleep').addEventListener('click', cycleSleepTimer);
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
      audio.volume = e.target.value / 100;
      // 鍚屾鍙鍖栭潰鏉块煶閲?
      const vizVol = document.getElementById('vizVolumeSlider');
      if (vizVol) vizVol.value = e.target.value;
    });
    const vizVolumeSlider = document.getElementById('vizVolumeSlider');
    if (vizVolumeSlider) {
      vizVolumeSlider.addEventListener('input', e => {
        audio.volume = e.target.value / 100;
        const vol = document.getElementById('volumeSlider');
        if (vol) vol.value = e.target.value;
      });
    }
    audio.addEventListener('play', () => {
      state.isPlaying = true;
      document.getElementById('btnPlay').textContent = '⏸';
      eqBars.classList.remove('stopped');
      const vizEq = document.getElementById('vizEqBars');
      if (vizEq) vizEq.classList.remove('stopped');
    });
    audio.addEventListener('pause', () => {
      state.isPlaying = false;
      document.getElementById('btnPlay').textContent = '▶';
      eqBars.classList.add('stopped');
      const vizEq = document.getElementById('vizEqBars');
      if (vizEq) vizEq.classList.add('stopped');
    });
    audio.addEventListener('timeupdate', updateTime);
    audio.addEventListener('ended', () => {
      if (state.playMode === 2) {
        audio.currentTime = 0;
        audio.play().catch(function(e) { showToast('播放失败'); });
      } else {
        playNext();
      }
    });
    audio.volume = 0.8;

    // ===== 鏀惰棌 =====
    function toggleFavorite(song, btn) {
      if (!state.user) {
        showToast('请先登录');
        showAuthModal('login');
        return;
      }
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
          btn.textContent = song.favorited ? '⭐ 已收藏' : '☆ 收藏';
          btn.classList.toggle('fav-active', song.favorited);
          showToast(song.favorited ? '已收藏' : '已取消收藏');
        }
      }).catch(() => {});
    }
    // ===== 我的收藏 =====
    function exportM3U() {
      var token = localStorage.getItem('session_token');
      fetch('/api/export/m3u', { headers: { 'Authorization': 'Bearer ' + token } })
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
      if (!state.user) { showToast('请先登录'); showAuthModal('login'); return; }
      document.getElementById('sectionTitle').textContent = '我的收藏';
      document.getElementById('songList').innerHTML = '<div class="empty-state"><span class="icon">🎵</span><p>加载收藏中...</p></div>';
      apiFetch(API + '/favorites').then(r => {
        if (r._blocked) { showToast('请先登录'); showAuthModal('login'); return null; }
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
    function loadMyMusic() {
      document.getElementById('sectionTitle').textContent = '我的音乐';
      var songList = document.getElementById('songList');
      songList.innerHTML = '<div class="empty-state"><span class="icon">🎵</span><p>加载中...</p></div>';
      apiFetch(API + '/my/music?limit=30').then(r => {
        if (r._blocked) return;
        return r.json();
      }).then(d => {
        var top = d.top || [], recent = d.recent || [];
        if (top.length === 0 && recent.length === 0) {
          songList.innerHTML = '<div class="empty-state"><span class="icon">🎧</span><p>还没有播放记录<br>播放歌曲后，这里会出现你的常听榜单和最近播放</p></div>';
          return;
        }
        state.myMusicList = top.concat(recent);
        state.searchResults = state.myMusicList;
        renderSongs(state.myMusicList);
        // 在渲染结果中插入分区标题（renderSongs先清空再按序追加卡片，前面可能有多选工具条）
        var list = document.getElementById('songList');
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
    var _sleep = { minutes: 0, deadline: 0, interval: null, baseVolume: 0.8 };
    function cycleSleepTimer() {
      var steps = [0, 15, 30, 60];
      var next = steps[(steps.indexOf(_sleep.minutes) + 1) % steps.length];
      setSleepTimer(next);
      if (next) showToast('😴 ' + next + '分钟后停止播放');
    }
    function setSleepTimer(minutes) {
      _sleep.minutes = minutes;
      var btn = document.getElementById('btnSleep');
      if (_sleep.interval) { clearInterval(_sleep.interval); _sleep.interval = null; }
      if (!minutes) {
        btn.textContent = '😴';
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

    function toggleMultiSelect() {
      if (!_downloadsEnabled) { showToast('当前版本不支持下载功能'); return; }
      state.multiSelectMode = !state.multiSelectMode;
      var btn = document.getElementById('multiSelectToggle');
      var label = document.getElementById('multiSelectLabel');
      var icon = document.getElementById('multiSelectIcon');
      if (state.multiSelectMode) {
        icon.textContent = '★';
        label.textContent = '多选中 (' + state.multiSelectSongs.length + ')';
      } else {
        // 鍏抽棴澶氶€夋ā寮忔椂鑷姩清空娈嬬暀锛岄伩鍏嶄笅娆℃墦寮€杩樺甫鏃ч€夋嫨
        state.multiSelectSongs = [];
        saveMultiSelectSongs();
        icon.textContent = '★';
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
      if (!state.user) { showToast('请先登录'); showAuthModal('login'); return; }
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
      modalHtml += '<h3 style="margin:0 0 15px 0;color:var(--fg);font-size:1.1rem;">📜 下载格式选择</h3>';
      modalHtml += '<p style="color:var(--text-dim);margin:0 0 15px 0;font-size:0.85rem;">共选择 ' + state.multiSelectSongs.length + ' 首歌曲</p>';
      modalHtml += '<div style="display:flex;gap:10px;flex-wrap:wrap;">';
      
      // MP3下载按钮
      modalHtml += '<button onclick="executeDownload(\'mp3\')" style="flex:1;min-width:120px;padding:12px;background:linear-gradient(135deg,#667eea,#764ba2);color:white;border:none;border-radius:8px;cursor:pointer;font-size:0.9rem;">';
      modalHtml += '📍 MP3音乐<br><small style="font-size:0.7rem;">仅音频文件</small></button>';
      
      // MP4下载按钮  
      modalHtml += '<button onclick="executeDownload(\'mp4\')" style="flex:1;min-width:120px;padding:12px;background:linear-gradient(135deg,#48bb78,#38a169);color:white;border:none;border-radius:8px;cursor:pointer;font-size:0.9rem;">';
      modalHtml += '📀 MP4视频<br><small style="font-size:0.7rem;">音视频混合</small></button>';
      
      // 混合下载按钮
      modalHtml += '<button onclick="executeDownload(\'mixed\')" style="flex:1;min-width:120px;padding:12px;background:linear-gradient(135deg,#ed8936,#dd6b20);color:white;border:none;border-radius:8px;cursor:pointer;font-size:0.9rem;">';
      modalHtml += '📝 混合下载<br><small style="font-size:0.7rem;">按平台自动选择</small></button>';
      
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
        if (v === 'favorites' && !state.user) { showToast('请先登录'); return; }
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
      modalHtml += '<div style="display:flex;gap:10px;">';
      modalHtml += '<button onclick="confirmDownload()" style="flex:1;padding:12px;background:linear-gradient(135deg,var(--primary-start),var(--primary-end));color:white;border:none;border-radius:8px;cursor:pointer;font-size:0.9rem;font-weight:600;">我已知晓，继续下载</button>';
      modalHtml += '<button onclick="cancelDownload()" style="flex:1;padding:12px;background:var(--input-bg);color:var(--text-dim);border:1px solid var(--border);border-radius:8px;cursor:pointer;font-size:0.9rem;">取消</button>';
      modalHtml += '</div></div></div>';
      document.body.insertAdjacentHTML('beforeend', modalHtml);
      // 鏆傚瓨涓嬭浇鍙傛暟
      window.__pendingDownload = { song: song, type: type };
    }
    window.confirmDownload = function() {
      var modal = document.getElementById('downloadDisclaimerModal');
      if (modal) modal.remove();
      var pending = window.__pendingDownload;
      if (pending) {
        _doDownload(pending.song, pending.type);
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
      if (!state.user) {
        showToast('请先登录');
        showAuthModal('login');
        return;
      }
      // 鏄剧ず涓嬭浇鍏嶈矗澹版槑寮圭獥
      showDownloadDisclaimer(song, type);
    };
    // 瀹為檯涓嬭浇閫昏緫锛堜粠downloadSong鎷嗗垎鍑烘潵锛?
    function _doDownload(song, type) {
      var sid = song._bvid || song.id || '';
      sid = String(sid).replace(/^bilibili_/, '');
      if (!sid) { showToast('无法获取歌曲ID'); return; }
      
      const token = localStorage.getItem('session_token');
      
      // MP3锛氬悓姝lob涓嬭浇锛堝皬鏂囦欢锛屽嚑绉掑畬鎴愶級
      // MP4锛氬紓姝repare鈫抪oll鈫抎ownload锛堥伩鍏岰loudflare 100绉掕秴鏃讹級
      if (type === 'mp4') {
        _downloadMP4Async(song, sid, token);
        return;
      }
      
      // MP3涓嬭浇
      var url = API + '/download?platform=bilibili&song_id=' + encodeURIComponent(sid) + '&type=mp3';
      if (song.title) url += '&title=' + encodeURIComponent(song.title.substring(0, 50));
      if (song.artist) url += '&artist=' + encodeURIComponent(song.artist.substring(0, 50));
      
      showToast('正在获取音频链接 ' + (song.title || sid));
      var startTime = Date.now();
      
      var xhr = new XMLHttpRequest();
      xhr.open('GET', url, true);
      xhr.setRequestHeader('Authorization', 'Bearer ' + token);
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
          showToast('下载完成: ' + (song.title || sid) + ' (' + sizeMB + 'MB, ' + elapsed + '秒)');
        } else if (xhr.status === 401) {
          showToast('请先登录'); showAuthModal('login');
        } else {
          showToast('⚠️ 这首歌暂时无法下载，可能已下架或B站限制');
        }
      };
      xhr.onerror = function() { showToast('⚠️ 网络连接失败，请稍后重试'); };
      xhr.ontimeout = function() { showToast('⚠️ 获取链接超时，请重试'); };
      xhr.send();
    };
    
    // MP4寮傛涓嬭浇锛堜笁闃舵锛歱repare鈫抪oll鈫抐ile锛?
    function _downloadMP4Async(song, sid, token) {
      var songTitle = song.title || sid;
      showToast('正在准备MP4下载 ' + songTitle);
      
      // 闃舵1锛氬垱寤轰笅杞戒换鍔?
      var prepareUrl = API + '/download/prepare?platform=bilibili&song_id=' + encodeURIComponent(sid);
      if (song.title) prepareUrl += '&title=' + encodeURIComponent(song.title.substring(0, 50));
      
      fetch(prepareUrl, {
          headers: {'Authorization': 'Bearer ' + token}
      }).then(function(r) {
          if (r.status === 401) { showToast('请先登录'); showAuthModal('login'); return null; }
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
            headers: {'Authorization': 'Bearer ' + token}
          }).then(function(r) {
            if (r.status === 401) { showToast('请先登录'); showAuthModal('login'); return null; }
            return r.json();
          }).then(function(statusData) {
            if (!statusData) return;
            if (statusData.status === 'ready') {
              // 闃舵3锛氫笅杞芥枃浠?              _downloadFile(taskId, song, token, statusData.is_audio, statusData.file_token || '')
              ;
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
    
    function _downloadFile(taskId, song, token, isAudio, fileToken) {
      var songTitle = song.title || 'video';
      showToast('正在下载文件 ' + songTitle);
      var ext = isAudio ? 'm4a' : 'mp4';
      var title = (song.title || 'video').replace(/[^a-zA-Z0-9\u4e00-\u9fff _-]/g, '').substring(0, 40);
      var filename = title + '.' + ext;
      var fileUrl = API + '/download/file?task_id=' + encodeURIComponent(taskId);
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
        if (!state.user) { showToast('请先登录'); showAuthModal('login'); return; }
        if (state.multiSelectSongs.length === 0) { showToast('请先选择歌曲'); return; }
        showToast('开始下载已选' + state.multiSelectSongs.length + ' 首');
        state.multiSelectSongs.forEach(function(song, index) {
            setTimeout(function() {
                var platform = song.platform || 'bilibili';
                var type = platform === 'bilibili' ? 'mp4' : 'mp3';
                downloadSong(song, type);
            }, index * 1500);
        });
        toggleMultiSelect();
    }
    

    // ===== 瑙嗗浘鍒囨崲 =====
    function switchView(view) {
      state.currentView = view;
      document.querySelectorAll('.quick-link').forEach(l => {
        l.classList.toggle('active', l.dataset.view === view);
      });
      // 鍚屾鏇存柊sectionTitle
      var titleMap = {
        search: '搜索结果',
        mymusic: '我的音乐',
        favorites: '我的收藏'
      };
      var st = document.getElementById('sectionTitle');
      if (st && titleMap[view]) st.textContent = titleMap[view];
      var multiBtn = document.getElementById('multiSelectToggle');
      if (multiBtn && _downloadsEnabled) {
        multiBtn.style.display = 'flex';
      }
      var songList = document.getElementById('songList');
      if (view === 'favorites') {
        loadFavorites();
      } else if (view === 'mymusic') {
        loadMyMusic();
      } else if (view === 'search') {
        songList.innerHTML = '<div class="empty-state"><span class="icon">🎵</span><p>输入关键词开始搜索</p></div>';
        // The search page only shows results when actually searched (triggered by search box input)
        // Use state._searched to mark if actively searched through search box
        if (state._searched && state.searchResults.length > 0) {
          renderSongs(state.searchResults);
        } else {
          // 从未搜索过或搜索结果被清空，显示空状态
          songList.innerHTML = '<div class="empty-state"><span class="icon">🔍</span><p>输入关键词搜索歌曲</p></div>'
          ;
        }
      }
    }

    // ===== 涓嬭浇 =====
    checkAuth();
    // 能力标志：客户端版隐藏下载入口
    try {
      fetch(API + '/capabilities').then(r => r.json()).then(c => {
        if (c && c.downloads === false) {
          _downloadsEnabled = false;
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
  var audioCtx = null;
  var analyser = null;
  var vizInitialized = false;
  var vizAnimId = null;

  function initViz() {
    if (vizInitialized) return;
    try {
      audioCtx = new (window.AudioContext || window.webkitAudioContext)();
      var source = audioCtx.createMediaElementSource(audio);
      analyser = audioCtx.createAnalyser();
      analyser.fftSize = 256;
      source.connect(analyser);
      analyser.connect(audioCtx.destination);
      vizInitialized = true;
      drawViz();
    } catch(e) { console.error('Viz init error:', e); }
  }
  audio.addEventListener('play', function() {
    if (audioCtx && audioCtx.state === 'suspended') audioCtx.resume();
    if (!vizInitialized) initViz();
  });
  function drawViz() {
    var c = document.getElementById('vizCanvas');
    if (!c || !analyser || !vizInitialized) { vizAnimId = requestAnimationFrame(drawViz); return; }
    var ctx = c.getContext('2d');
    var dpr = window.devicePixelRatio || 1;
    var rect = c.getBoundingClientRect();
    if (rect.width === 0) { vizAnimId = requestAnimationFrame(drawViz); return; }
    c.width = rect.width * dpr; c.height = rect.height * dpr;
    ctx.scale(dpr, dpr);
    var W = rect.width, H = rect.height;
    var N = analyser.frequencyBinCount;
    var d = new Uint8Array(N);
    analyser.getByteFrequencyData(d);
    ctx.fillStyle = 'rgba(10,10,26,0.95)';
    ctx.fillRect(0, 0, W, H);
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
    vizAnimId = requestAnimationFrame(drawViz);
  }
  // 椤甸潰涓嶅彲瑙佹椂鏆傚仠鍔ㄧ敾锛岃妭鐪丆PU
  document.addEventListener('visibilitychange', function() {
    if (document.hidden && vizAnimId) {
      cancelAnimationFrame(vizAnimId);
      vizAnimId = null;
    } else if (!document.hidden && audio.paused === false && !vizInitialized) {
      initViz();
    }
  });
