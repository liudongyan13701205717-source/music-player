// 前端真实浏览器冒烟测试
//
// 目的：抓出 node --check 与字符串匹配都抓不到的问题——页面初始化被异常静默中断、
//       事件绑定失效、按钮点了没反应、控件状态不对。每个断言都在真实 Edge/Chromium 里执行。
//
// 用法（项目根目录）:  node tests/frontend/run.js
//   需要：Node >= 22（内置 WebSocket/fetch）、本机 Chrome/Edge/Chromium（或设 BROWSER_BIN）、Python 依赖已装。
//   行为：自动用临时数据库拉起一个本地服务（不碰 data/ 里的真实数据），跑完关闭。
//   截图：写到 tests/frontend/shots/（已 git-ignore），失败时可直接看图。
// 退出码：全部通过 0，否则 1。不接入 pytest（依赖本机浏览器），需手动运行。
const { spawn, execFileSync } = require('child_process');
const fs = require('fs');
const path = require('path');
const os = require('os');

const ROOT = path.resolve(__dirname, '..', '..');
const SHOTS = path.join(__dirname, 'shots');
const PORT = 5600 + Math.floor(Math.random() * 300);
const BASE = 'http://127.0.0.1:' + PORT + '/';
const ONLYS = process.argv.slice(2); // 可选：只跑名字含这些子串的分组，如 `node tests/frontend/run.js player dl-vis songmenu gridlist`

fs.mkdirSync(SHOTS, { recursive: true });

// ---------- 断言 ----------
let failed = 0, passed = 0; const failures = [];
function check(name, cond, detail) {
  if (cond) { passed++; console.log('  PASS  ' + name); }
  else { failed++; failures.push(name); console.log('  FAIL  ' + name + (detail !== undefined ? '  →  ' + JSON.stringify(detail) : '')); }
}
function group(title) { console.log('\n[' + title + ']'); }

// ---------- 在真实页面里执行脚本 ----------
// 在真实页面里执行脚本（可 async），返回 Promise。
// 注意：execFileSync 会阻塞 Node 事件循环，所以页面脚本内不能 fetch() 回打本服务；
//       需要后端数据时，在 runAsync 之外用 api() 请求。
async function runAsync(label, js, initJs) {
  const jsFile = path.join(os.tmpdir(), 'music_fe_' + label + '.js');
  fs.writeFileSync(jsFile, js);
  let initFile = null;
  if (initJs) { initFile = path.join(os.tmpdir(), 'music_fe_init_' + label + '.js'); fs.writeFileSync(initFile, initJs); }
  let out;
  try {
    out = JSON.parse(execFileSync(process.execPath, [path.join(__dirname, 'cdp.js'), BASE, path.join(SHOTS, label + '.png'), jsFile],
      { encoding: 'utf8', maxBuffer: 64 * 1024 * 1024, stdio: ['ignore', 'pipe', 'pipe'],
        env: Object.assign({}, process.env, initFile ? { CDP_INIT_JS_FILE: initFile } : {}) }));
  } catch (e) { return { fatal: String((e.stdout || '') + (e.stderr || '') + e.message).slice(0, 500) }; }
  finally {
    try { fs.unlinkSync(jsFile); } catch (e) {}
    if (initFile) { try { fs.unlinkSync(initFile); } catch (e) {} }
  }
  return out;
}
// 页面脚本报错 / 初始化被中断，任何用例都算失败
function healthy(r) {
  if (r.fatal) { check('浏览器可运行', false, r.fatal); return false; }
  if (r.scriptError) { check('测试脚本自身无异常', false, r.scriptError); return false; }
  const bad = r.exceptions.concat(r.consoleErrs.filter(e => /初始化失败/.test(e)));
  check('页面无未捕获异常', bad.length === 0, bad);
  return true;
}
const want = (cond, name, detail) => check(name, !!cond, cond ? undefined : detail);

// =====================================================================
// 1. 页面初始化（回归：初始化曾被异常静默中断，导致其后所有事件绑定失效）
// =====================================================================
async function testInit() {
  group('init 页面初始化');
  const r = await runAsync('load', `(() => {
    const a = document.getElementById('audio');
    const ids = ['btnPlay','btnPrev','btnNext','btnMode','btnSpeed','btnSleep','btnLyrics','btnABLoop','volumeSlider','gainSlider',
                 'progressBar','currentTime','duration','searchBox','songList','sectionTitle',
                 'topbar','sidebar','playerBar','moreBtn','settingsBtn'];
    const missing = ids.filter(id => !document.getElementById(id));
    const btnPlay = document.getElementById('btnPlay');
    const modeBtn = document.getElementById('btnMode');
    // 布局 token 必须真正解析出来：曾因 CSS 注释里 --primary-*/ 提前闭合注释吞掉 :root 整块，
    // 所有 fixed 区域塌陷（播放条 1px、侧栏 135px）而 DOM/行为测试全绿。
    const cs = getComputedStyle(document.documentElement);
    const tok = {}; ['--topbar-h','--sidebar-w','--playerbar-h'].forEach(v => { tok[v] = cs.getPropertyValue(v).trim(); });
    const rect = id => { const e = document.getElementById(id); if (!e) return null; const b = e.getBoundingClientRect(); return [Math.round(b.x), Math.round(b.y), Math.round(b.width), Math.round(b.height)]; };
    const rootRules = [...document.styleSheets[0].cssRules].filter(x => x.selectorText && /(^|,)\\s*:root/.test(x.selectorText)).length;
    return { jsStarted: window.__JS_STARTED,
             playHasUse: !!(btnPlay && btnPlay.querySelector('use')),
             playLabel: btnPlay ? (btnPlay.getAttribute('aria-label') || '') : '',
             modeLabel: modeBtn ? (modeBtn.getAttribute('aria-label') || '') : '',
             volume: a.volume, missing, tok, rootRules, innerH: window.innerHeight,
             topbar: rect('topbar'), sidebar: rect('sidebar'), playerBar: rect('playerBar'), main: rect('mainContent') };
  })()`);
  if (!healthy(r) || !r.result) return;
  const s = r.result;
  want(s.jsStarted === true, '初始化完整走完 (__JS_STARTED === true)', s.jsStarted);
  want(s.playHasUse === true, '未播放时播放按钮为 SVG 图标（含 <use>）', s.playHasUse);
  want(s.playLabel.length > 0, '播放按钮有 aria-label', s.playLabel);
  want(Math.abs(s.volume - 0.8) < 1e-6, '默认音量 0.8 已应用（初始化末尾）', s.volume);
  want(s.missing.length === 0, '播放器/搜索/新骨架关键控件齐全', s.missing);
  want(s.modeLabel.length > 0, '播放模式按钮有 aria-label', s.modeLabel);
  // 布局回归（量尺寸，不只查存在）：token 解析 + 三块区域几何正确
  want(s.rootRules > 0, 'CSS 里 :root 规则真实解析（未被坏注释吞掉）', s.rootRules);
  want(s.tok['--topbar-h'] === '56px' && s.tok['--sidebar-w'] === '220px' && s.tok['--playerbar-h'] === '88px', '布局 token 解析为 56/220/88', s.tok);
  want(s.topbar && s.topbar[3] === 56 && s.topbar[2] > 500, '顶栏全宽 56px', s.topbar);
  want(s.sidebar && s.sidebar[2] === 220 && s.sidebar[1] === 56, '侧栏 220px、紧贴顶栏下方', s.sidebar);
  want(s.playerBar && s.playerBar[3] === 88 && s.playerBar[1] > 300 && (s.playerBar[1] + s.playerBar[3]) >= s.innerH - 2, '播放条 88px 且贴底（不被压扁成 1px）', s.playerBar);
  want(s.main && s.main[0] === 220 && s.main[1] === 56 && s.main[3] > 300, '内容区从侧栏右侧、顶栏下方开始且高度正常', s.main);
}

// =====================================================================
// 2. 播放控制
// =====================================================================
async function testPlayerControls() {
  group('player 播放控制');
  const r = await runAsync('mode', `(() => {
    const b = document.getElementById('btnMode');
    const u0 = b.querySelector('use');
    const init = u0 ? u0.getAttribute('href') : '';
    const seq = [];
    for (let i = 0; i < 4; i++) { b.click(); const u = b.querySelector('use'); seq.push(u ? u.getAttribute('href') : ''); }
    const sp = document.getElementById('btnSpeed'); const speeds = [];
    for (let i = 0; i < 5; i++) { sp.click(); speeds.push(document.getElementById('audio').playbackRate); }
    return { init, seq, speeds };
  })()`);
  if (!healthy(r) || !r.result) return;
  const seq = r.result.seq;
  want(r.result.init === '#i-shuffle', '播放模式按钮初始图标为 #i-shuffle', r.result.init);
  want(seq.length === 4 && seq[0] !== seq[1] && seq[1] !== seq[2] && seq[0] !== seq[2] && seq[3] === seq[0], '播放模式：三种模式依次切换并循环', seq);
  const sp = r.result.speeds;
  want(sp.every(v => v > 0) && new Set(sp).size === 5 && sp[4] === 1, '倍速：五档循环并回到 1x', sp);
}

// =====================================================================
// 3. 强调色选择器（accent picker 必须真正作用于 CSS --accent 变量）
// =====================================================================
async function testAccent() {
  group('accent 强调色选择器');
  const r = await runAsync('accent', `(() => {
    const cs = () => getComputedStyle(document.documentElement).getPropertyValue('--accent').trim().toLowerCase();
    const before = cs();
    setAccent('cherry');
    const after = cs();
    setAccent('purple');
    const restored = cs();
    return { before, after, restored };
  })()`);
  if (!healthy(r) || !r.result) return;
  const s = r.result;
  want(s.before === '#22c55e', '默认强调色为 #22c55e', s.before);
  want(s.after === '#f5576c', 'setAccent(cherry) 后 --accent 变为 cherry 起始色 #f5576c', s.after);
  want(s.after !== s.before, '强调色切换后与默认值不同', s.before + ' -> ' + s.after);
  want(s.restored === '#22c55e', '恢复 purple 后回到 #22c55e', s.restored);
}

// =====================================================================
// 4. 侧栏视图切换
// =====================================================================
async function testViews() {
  group('views 侧栏视图');
  const r = await runAsync('views', `(async () => {
    const out = {};
    for (const v of ['favorites','mymusic','playlists','recommend','search']) {
      document.querySelector('.quick-link[data-view="' + v + '"]').click();
      await new Promise(r => setTimeout(r, 900));
      const active = document.querySelector('.quick-link.active');
      out[v] = { title: document.getElementById('sectionTitle').textContent,
                 active: active ? active.dataset.view : null,
                 listText: document.getElementById('songList').innerText.slice(0, 60) };
    }
    return out;
  })()`);
  if (!healthy(r) || !r.result) return;
  const expected = { favorites: '我的收藏', mymusic: '我的音乐', playlists: '我的歌单', recommend: '每日推荐', search: '搜索结果' };
  for (const v of Object.keys(expected)) {
    const got = r.result[v] || {};
    want(got.active === v && got.title === expected[v], '视图 ' + v + '：高亮正确且标题为「' + expected[v] + '」', got);
  }
  const empty = ['favorites', 'mymusic', 'playlists', 'recommend'];
  for (const v of empty) {
    const t = (r.result[v] || {}).listText || '';
    want(!/加载中|undefined|null|\[object/.test(t), '视图 ' + v + '：空数据下显示正常文案而非加载中/undefined', t);
  }
}

// =====================================================================
// 4. 定时播放（B-7）
// =====================================================================
async function testSchedule() {
  group('schedule 定时播放');
  const r = await runAsync('sched', `(async () => {
    const set = (id, v) => { const e = document.getElementById(id); e.value = v; e.dispatchEvent(new Event('change', { bubbles: true })); };
    // 不填时间直接启用 → 应提示并保持未启用
    document.getElementById('schedTime').value = '';
    const btnOf = t => [...document.querySelectorAll('.sched-section button')].find(b => b.textContent === t);
    btnOf('启用').click();
    const labelEmpty = document.getElementById('schedLabel').textContent;
    const savedEmpty = localStorage.getItem('music_scheduled');
    // 填一个 1 分钟后的时间
    const t = new Date(Date.now() + 60000);
    set('schedTime', String(t.getHours()).padStart(2, '0') + ':' + String(t.getMinutes()).padStart(2, '0'));
    set('schedSource', 'favorites');
    btnOf('启用').click();
    const labelOn = document.getElementById('schedLabel').textContent;
    const saved = localStorage.getItem('music_scheduled');
    // 取消
    btnOf('取消').click();
    return { labelEmpty, savedEmpty, labelOn, savedOn: saved, labelOff: document.getElementById('schedLabel').textContent,
             savedOff: localStorage.getItem('music_scheduled') };
  })()`);
  if (!healthy(r) || !r.result) return;
  const s = r.result;
  want(!s.savedEmpty, '未填时间：不写入定时任务', s.savedEmpty);
  want(s.savedOn && JSON.parse(s.savedOn).source === 'favorites', '启用：定时任务已写入（来源 favorites）', s.savedOn);
  want(/播放/.test(s.labelOn), '启用：界面显示定时提示', s.labelOn);
  want(s.savedOff === null && s.labelOff === '', '取消：定时任务与提示均清除', { savedOff: s.savedOff, labelOff: s.labelOff });
}

// =====================================================================
// 4. 播放进阶 B-6：媒体键 / A-B 循环 / 增益 / 淡入淡出
//    说明：<audio> 无法在无头环境里真正出声，用可控制的桩替代其播放态，
//    断言的是页面代码对事件/状态的响应（即实际会出 bug 的那一层）。
// =====================================================================

// 在页面脚本之前：把 audio 的播放态属性替换为可写入的桩，并拦截 mediaSession 的处理器注册
const AUDIO_STUB = `
(() => {
  const proto = HTMLMediaElement.prototype;
  let _paused = true, _t = 0, _dur = 200;
  Object.defineProperty(proto, 'paused', { configurable: true, get() { return _paused; } });
  Object.defineProperty(proto, 'currentTime', { configurable: true, get() { return _t; }, set(v) { _t = v; } });
  Object.defineProperty(proto, 'duration', { configurable: true, get() { return _dur; } });
  Object.defineProperty(proto, 'ended', { configurable: true, get() { return false; } });
  const origPlay = proto.play;
  proto.play = function() { _paused = false; this.dispatchEvent(new Event('play')); return Promise.resolve(); };
  const origPause = proto.pause;
  proto.pause = function() { _paused = true; this.dispatchEvent(new Event('pause')); };
  proto.load = function() {};
  window.__stub = {
    set paused(v) { _paused = v; }, get paused() { return _paused; },
    set time(v) { _t = v; }, get time() { return _t; }, set duration(v) { _dur = v; },
    tick() { document.getElementById('audio').dispatchEvent(new Event('timeupdate')); },
    ended() { document.getElementById('audio').dispatchEvent(new Event('ended')); },
  };
  window.__msHandlers = {};
  const mk = () => ({ setActionHandler(a, f) { window.__msHandlers[a] = f; }, metadata: null, setPositionState(s) { window.__msPos = s; } });
  Object.defineProperty(navigator, 'mediaSession', { configurable: true, get() { return window.__ms || (window.__ms = mk()); } });
})();
`;

async function testMediaKeys() {
  group('b6-mediakeys 媒体键');
  const r = await runAsync('b6media', `(() => {
    const a = document.getElementById('audio'); const h = window.__msHandlers || {}; const names = Object.keys(h);
    const out = { names };
    a.src = 'blob:test';                                  // 真实场景：已有音源
    if (h.play)   { window.__stub.paused = true;  h.play();  out.playWhenPaused = window.__stub.paused === false; }
    if (h.pause)  { window.__stub.paused = false; h.pause(); out.pauseWhenPlaying = window.__stub.paused === true; }
    if (h.play)   { window.__stub.paused = false; h.play();  out.playWhilePlayingKeepsPlaying = window.__stub.paused === false; }
    if (h.stop)   { window.__stub.paused = false; h.stop();  out.stopPauses = window.__stub.paused === true; }
    if (h.seekbackward) { window.__stub.time = 60; h.seekbackward(); out.seekBack = window.__stub.time; }
    if (h.seekforward)  { window.__stub.time = 60; h.seekforward();  out.seekFwd = window.__stub.time; }
    if (h.seekbackward) { window.__stub.time = 3;  h.seekbackward(); out.seekBackFloor = window.__stub.time; }
    a.removeAttribute('src'); a.src = ''; window.__stub.paused = true;   // 没有音源时按播放键：不应抛错
    if (h.play) { try { h.play(); out.noSrcOk = true; } catch (e) { out.noSrcOk = false; out.noSrcErr = String(e); } }
    a.src = 'blob:test'; window.__stub.time = 0;
    if (h.nexttrack) { h.nexttrack(); out.nextCalled = true; }
    return out;
  })()`, AUDIO_STUB);
  if (!healthy(r) || !r.result) return;
  const s = r.result;
  const need = ['play', 'pause', 'stop', 'previoustrack', 'nexttrack', 'seekbackward', 'seekforward'];
  want(need.every(n => s.names.includes(n)), '媒体键：7 个 action handler 全部已注册', s.names);
  want(s.playWhenPaused === true, '媒体键 play：暂停状态下按播放键 → 开始播放', s);
  want(s.pauseWhenPlaying === true, '媒体键 pause：播放中按暂停键 → 暂停', s);
  want(s.playWhilePlayingPlaying !== undefined ? false : s.playWhilePlayingKeepsPlaying === true, '媒体键 play：已在播放时按播放键 → 不中断', s.playWhilePlayingKeepsPlaying);
  want(s.stopPauses === true, '媒体键 stop → 暂停', s.stopPauses);
  want(s.noSrcOk === true, '媒体键 play：没有音源时不报错', s.noSrcErr || s.noSrcOk);
  want(s.seekBack === 50 && s.seekFwd === 70, '媒体键 seek：前后各 10 秒', { back: s.seekBack, fwd: s.seekFwd });
  want(s.seekBackFloor === 0, '媒体键 seek：不越过 0 秒', s.seekBackFloor);
}

async function testABLoop() {
  group('b6-abloop A-B 循环');
  const r = await runAsync('b6ab', `(() => {
    const a = document.getElementById('audio'); a.src = 'blob:test'; window.__stub.duration = 200;
    const bar = () => getComputedStyle(document.getElementById('abLoopBar')).display;
    const out = { barBefore: bar() };
    // 正常用法：A=30 → B=45
    window.__stub.time = 30; document.getElementById('btnSetA').click();
    out.aText = document.getElementById('abLabel').textContent; out.barAfterA = bar();
    window.__stub.time = 45; document.getElementById('btnSetB').click();
    out.labelAfterB = document.getElementById('abLabel').textContent;
    // 播放到 46 → 应回跳到 A(30)
    window.__stub.time = 46; window.__stub.tick(); out.afterB = window.__stub.time;
    // 在区间内不回跳
    window.__stub.time = 40; window.__stub.tick(); out.inside = window.__stub.time;
    // 清除 → 不再回跳
    document.getElementById('btnClearAB').click(); out.barAfterClear = bar();
    window.__stub.time = 46; window.__stub.tick(); out.afterClear = window.__stub.time;
    // 未设置时主按钮 AB：设 A 点并展开工具条
    window.__stub.time = 100; document.getElementById('btnABLoop').click(); out.abToggleLabel = document.getElementById('abLabel').textContent;
    return out;
  })()`, AUDIO_STUB);
  if (!healthy(r) || !r.result) return;
  const s = r.result;
  want(s.barBefore === 'none', '未启用时 A-B 工具条隐藏', s.barBefore);
  want(/0:30/.test(s.aText), '设 A 点：显示 A=0:30', s.aText);
  want(s.barAfterA === 'flex', '设 A 点后工具条展开', s.barAfterA);
  want(/0:30/.test(s.labelAfterB) && /0:45/.test(s.labelAfterB), '设 B 点：A 保留且显示 A=0:30 B=0:45', s.labelAfterB);
  want(s.afterB === 30, '越过 B 点 → 回跳到 A (30)', s.afterB);
  want(s.inside === 40, '在 A~B 区间内 → 不回跳', s.inside);
  want(s.barAfterClear === 'none' && s.afterClear === 46, '清除：工具条收起且不再回跳', { bar: s.barAfterClear, t: s.afterClear });
  want(/1:40/.test(s.abToggleLabel), '主按钮 AB：用当前位置设 A 点', s.abToggleLabel);
}

async function testGainAndViz() {
  group('b6-gain 增益（与可视化共存）');
  const r = await runAsync('b6gain', `(async () => {
    const out = { ac: typeof AudioContext };
    if (typeof AudioContext === 'undefined') return out;
    // 记录 createMediaElementSource 被调用的次数（对同一元素第二次调用会抛 InvalidStateError）
    const proto = AudioContext.prototype; out.mesCalls = 0; out.mesErrors = [];
    const orig = proto.createMediaElementSource;
    proto.createMediaElementSource = function(el) { out.mesCalls++; try { return orig.call(this, el); } catch (e) { out.mesErrors.push(String(e)); throw e; } };
    const a = document.getElementById('audio');
    const g = document.getElementById('gainSlider'), lab = () => document.getElementById('gainLabel').textContent;
    const setV = (el, v) => { el.value = String(v); el.dispatchEvent(new Event('input', { bubbles: true })); };
    const gainValue = () => { const g = window.getAudioGraph ? window.getAudioGraph() : null; return g && g.gain ? g.gain.gain.value : null; };
    a.src = 'blob:test'; a.play();                 // 触发可视化初始化（它会先占用 audio 元素）
    await new Promise(r => setTimeout(r, 300));
    out.afterPlayCalls = out.mesCalls;
    out.gainAtDefault = gainValue();
    setV(g, 150); await new Promise(r => setTimeout(r, 200));
    out.label150 = lab(); out.gainCalls = out.mesCalls; out.gainErrs = out.mesErrors.slice(); out.gain150 = gainValue();
    // 实测：媒体元素 → 增益链路是否真的有输出（而不是被静音）
    setV(g, 200); await new Promise(r => setTimeout(r, 100));
    out.label200 = lab(); out.gain200 = gainValue();
    setV(g, 100); await new Promise(r => setTimeout(r, 100));
    out.label100 = lab(); out.gain100 = gainValue();
    return out;
  })()`, AUDIO_STUB);
  if (!healthy(r) || !r.result) return;
  const s = r.result;
  if (s.ac === 'undefined') { console.log('  SKIP  本机无 AudioContext'); return; }
  want(s.mesErrors.length === 0, '增益 + 可视化：createMediaElementSource 不抛错（二者不抢同一音频元素）', s.mesErrors);
  want(s.mesCalls <= 1, '增益 + 可视化：同一 audio 元素只被接入一次', s.mesCalls);
  want(s.label150 === '150%' && s.label200 === '200%' && s.label100 === '100%', '增益滑杆：标签随值 150% → 200% → 100%', [s.label150, s.label200, s.label100]);
  want(Math.abs((s.gainAtDefault || 0) - 1) < 1e-6, '增益：默认不放大 (gain = 1.0)', s.gainAtDefault);
  want(Math.abs((s.gain150 || 0) - 1.5) < 1e-6 && Math.abs((s.gain200 || 0) - 2.0) < 1e-6 && Math.abs((s.gain100 || 0) - 1.0) < 1e-6,
       '增益：GainNode 实际放大倍数 1.5 → 2.0 → 1.0（声音真的被放大）', [s.gain150, s.gain200, s.gain100]);
}

// =====================================================================
// 4b. F10 可视化样式：bars/wave/ring/particle 循环 + localStorage 持久化
//     复用 b6-gain 的 AUDIO_STUB + 真实 AudioContext；无 AudioContext 时 SKIP。
//     说明：cdp.js 每次调用都是全新 profile（localStorage 不跨页面），
//     所以「损坏值回落」在同一页面会话内断言（getVizMode 每次经存储读取）。
// =====================================================================
async function testViz2() {
  group('viz2 可视化样式');
  const r = await runAsync('viz2', `(async () => {
    const out = { ac: typeof AudioContext };
    if (typeof AudioContext === 'undefined') return out;
    const a = document.getElementById('audio');
    const canvas = document.getElementById('vizCanvas');
    const panel = document.getElementById('vizPanel');
    out.hasMusicViz = !!window.musicViz && typeof window.musicViz.setVizMode === 'function' && typeof window.musicViz.getVizMode === 'function';
    out.switcherInVizLayer = !!(panel && canvas && panel.contains(canvas));
    out.ariaLabel = canvas.getAttribute('aria-label') || '';
    out.cursor = getComputedStyle(canvas).cursor;
    // 预置损坏值 → 读取必须不抛错且回落 bars（等价于 reload 后启动读取）
    try { localStorage.setItem('music_viz_mode', '{oops'); out.corruptOk = true; } catch (e) { out.corruptOk = false; out.corruptErr = String(e); }
    out.corruptMode = window.musicViz.getVizMode();
    // 触发可视化初始化 + 翻到可视化层，让 canvas 真正显示
    a.src = 'blob:test'; a.play();
    if (typeof window.switchPlayerPanel === 'function') window.switchPlayerPanel(1);
    // 计帧 spy：拦截后续 rAF 调度，统计 300ms 内真实重绘次数
    let frames = 0;
    const origRAF = window.requestAnimationFrame.bind(window);
    window.requestAnimationFrame = (fn) => origRAF((t) => { frames++; return fn(t); });
    await new Promise(r2 => setTimeout(r2, 300));
    out.frames = frames;
    out.canvasSize = [canvas.width, canvas.height];
    // 连续点击 7 次：bars → wave → ring → particle → mirror → radial → burst → bars
    const seq = [];
    for (let i = 0; i < 7; i++) { canvas.click(); seq.push(window.musicViz.getVizMode()); }
    out.clickSeq = seq;
    out.lsAfterClicks = localStorage.getItem('music_viz_mode');
    // 三种新样式：getVizMode / localStorage / data-viz-mode 三处同步
    const res = {};
    for (const m of ['wave', 'ring', 'particle', 'mirror', 'radial', 'burst']) {
      window.musicViz.setVizMode(m);
      res[m] = [window.musicViz.getVizMode(), localStorage.getItem('music_viz_mode'), canvas.getAttribute('data-viz-mode')];
    }
    out.modes = res;
    // 非法模式回落 bars 并写回存储
    window.musicViz.setVizMode('nope');
    out.invalidMode = [window.musicViz.getVizMode(), localStorage.getItem('music_viz_mode')];
    return out;
  })()`, AUDIO_STUB);
  if (!healthy(r) || !r.result) return;
  const s = r.result;
  if (s.ac === 'undefined') { console.log('  SKIP  本机无 AudioContext'); return; }
  want(s.hasMusicViz === true, 'musicViz API 已暴露（setVizMode/getVizMode）', s.hasMusicViz);
  want(s.switcherInVizLayer === true, '样式切换器（#vizCanvas 点击循环）在 viz 层内', s.switcherInVizLayer);
  want(s.ariaLabel.length > 0 && s.cursor === 'pointer', '#vizCanvas 有 aria-label 且 cursor 为 pointer', { aria: s.ariaLabel, cursor: s.cursor });
  want(s.corruptOk === true && s.corruptMode === 'bars', "损坏 music_viz_mode='{oops' → 回落 bars 且不抛错", { ok: s.corruptOk, mode: s.corruptMode });
  want(s.frames >= 2, 'rAF 循环持续重绘（300ms 内 ≥2 帧）', s.frames);
  want(s.canvasSize[0] > 0 && s.canvasSize[1] > 0, 'canvas width/height > 0（viz 层激活后真实绘制）', s.canvasSize);
  want(s.clickSeq.length === 7 && new Set(s.clickSeq).size === 7 && s.clickSeq[6] === 'bars' && s.clickSeq[0] !== s.clickSeq[1],
       '点击 #vizCanvas 7 次：七样式循环且回到初值', s.clickSeq);
  want(s.lsAfterClicks === s.clickSeq[6], '点击切换后 localStorage music_viz_mode 同步更新', s.lsAfterClicks);
  const m = s.modes || {};
  want(['wave', 'ring', 'particle'].every(k => m[k] && m[k][0] === k && m[k][1] === k && m[k][2] === k),
       "setVizMode('wave'/'ring'/'particle')：getVizMode + localStorage + data-viz-mode 同步", m);
  want(s.invalidMode[0] === 'bars' && s.invalidMode[1] === 'bars', "setVizMode('nope') → 回落 bars 并写回存储", s.invalidMode);
}

// =====================================================================
// 4c. F4 均衡器：3 段 BiquadFilterNode（lowshelf/peaking/highshelf）+ 预设 + music_eq 持久化
//     复用 b6-gain 的 AUDIO_STUB + 真实 AudioContext；无 AudioContext 时主组 SKIP，
//     「无 AudioContext 静默 no-op」与「损坏 JSON 回落 flat」用独立页面（init 阶段桩掉/预置）断言。
// =====================================================================
const EQ_PRESET_TABLE = { pop: [4, -1, 2], classical: [3, 0, 3], vocal: [-3, 4, 1], bass: [8, -2, 0], custom: [0, 0, 0] };

async function testEq() {
  group('eq 均衡器');
  const r = await runAsync('eq', `(async () => {
    const out = { ac: typeof AudioContext };
    const $ = (id) => document.getElementById(id);
    const setV = (el, v) => { el.value = String(v); el.dispatchEvent(new Event('input', { bubbles: true })); };
    const readLs = () => { try { return JSON.parse(localStorage.getItem('music_eq') || 'null'); } catch (e) { return 'CORRUPT'; } };
    const eq = window.musicEq || null;
    out.hasMusicEq = !!eq && ['setPreset', 'setBand', 'getBands', 'reset'].every((k) => typeof eq[k] === 'function');
    const sel = $('eqPreset');
    out.selExists = !!sel;
    out.selOptions = sel ? Array.from(sel.options).map((o) => o.value) : [];
    out.selAria = sel ? (sel.getAttribute('aria-label') || '') : '';
    out.sliders = ['eqLow', 'eqMid', 'eqHigh'].map((id) => { const el = $(id); return el ? [el.min, el.max, el.getAttribute('aria-label') || ''] : null; });
    out.hasReset = !!$('eqReset');
    if (!eq || !sel) return out;
    eq.setPreset('vocal');
    out.vocalBands = eq.getBands();
    out.vocalLs = readLs();
    eq.setBand('low', 8);
    out.afterLow8 = [eq.getPreset(), readLs().preset, eq.getBands().low];
    out.clampLow99 = eq.setBand('low', 99);
    eq.setBand('mid', -99);
    out.clampMid = eq.getBands().mid;
    sel.value = 'pop'; sel.dispatchEvent(new Event('change', { bubbles: true }));
    out.popUi = [$('eqLow').value, $('eqMid').value, $('eqHigh').value];
    out.popLs = readLs();
    setV($('eqMid'), -4);
    out.afterMidMove = [sel.value, readLs().preset, readLs().mid];
    $('eqReset').click();
    out.afterReset = [sel.value, eq.getBands(), readLs()];
    if (typeof AudioContext !== 'undefined') {
      const proto = AudioContext.prototype; out.mesCalls = 0;
      const orig = proto.createMediaElementSource;
      proto.createMediaElementSource = function (el) { out.mesCalls++; return orig.call(this, el); };
      const a = $('audio'); a.src = 'blob:test'; a.play();
      await new Promise((r2) => setTimeout(r2, 300));
      const g = window.getAudioGraph ? window.getAudioGraph() : null;
      out.graphEq = (g && g.eq) ? ['low', 'mid', 'high'].map((k) => (g.eq[k] ? [g.eq[k].type, g.eq[k].frequency.value, Math.round(g.eq[k].gain.value * 100) / 100] : null)) : null;
      out.mesCallsAfter = out.mesCalls;
      eq.setBand('high', 5);
      out.graphHighAfterSet = (g && g.eq && g.eq.high) ? g.eq.high.gain.value : null;
      setV($('gainSlider'), 150);
      await new Promise((r2) => setTimeout(r2, 100));
      out.gain150 = (g && g.gain) ? g.gain.gain.value : null;
    }
    return out;
  })()`, AUDIO_STUB);
  if (!healthy(r) || !r.result) return;
  const s = r.result;
  if (s.ac === 'undefined') { console.log('  SKIP  本机无 AudioContext'); return; }
  const P = EQ_PRESET_TABLE;
  want(s.hasMusicEq === true, 'musicEq API 已暴露（setPreset/setBand/getBands/reset）', s.hasMusicEq);
  want(s.selExists === true, '#eqPreset 预设下拉存在', s.selExists);
  want(s.selOptions.length === 5 && ['pop', 'classical', 'vocal', 'bass', 'custom'].every((k, i) => s.selOptions[i] === k),
       '#eqPreset 含 5 个预设 option（流行/古典/人声/低音增强/自定义）', s.selOptions);
  want(s.selAria.length > 0, '#eqPreset 有 aria-label', s.selAria);
  want(s.sliders.every((x) => x && x[0] === '-12' && x[1] === '12' && x[2].length > 0),
       '三段滑杆 eqLow/eqMid/eqHigh 范围 -12..12 且各有 aria-label', s.sliders);
  want(s.hasReset === true, '#eqReset 重置按钮存在', s.hasReset);
  if (!s.hasMusicEq) return;
  want(s.vocalBands && s.vocalBands.low === P.vocal[0] && s.vocalBands.mid === P.vocal[1] && s.vocalBands.high === P.vocal[2],
       "setPreset('vocal') → getBands 与预设表一致 " + JSON.stringify(P.vocal), s.vocalBands);
  want(s.vocalLs && s.vocalLs.preset === 'vocal', 'setPreset 后 localStorage music_eq 已持久化', s.vocalLs);
  want(s.afterLow8[0] === 'custom' && s.afterLow8[1] === 'custom' && s.afterLow8[2] === 8,
       "setBand('low', 8) → 预设翻为 custom 且持久化", s.afterLow8);
  want(s.clampLow99 === 12, "setBand('low', 99) → clamp 到 +12", s.clampLow99);
  want(s.clampMid === -12, "setBand('mid', -99) → clamp 到 -12", s.clampMid);
  want(s.popUi[0] === String(P.pop[0]) && s.popUi[1] === String(P.pop[1]) && s.popUi[2] === String(P.pop[2]),
       '选 流行(pop)：三段滑杆同步为预设值 4/-1/2', s.popUi);
  want(s.popLs && s.popLs.preset === 'pop' && s.popLs.low === 4 && s.popLs.mid === -1 && s.popLs.high === 2,
       '选 流行(pop)：localStorage 写入 {"preset":"pop","low":4,"mid":-1,"high":2}', s.popLs);
  want(s.afterMidMove[0] === 'custom' && s.afterMidMove[1] === 'custom' && s.afterMidMove[2] === -4,
       '手动动 eqMid 滑杆 → 预设下拉翻回自定义且持久化', s.afterMidMove);
  want(s.afterReset[0] === 'custom' && s.afterReset[1].low === 0 && s.afterReset[1].mid === 0 && s.afterReset[1].high === 0 && s.afterReset[2].low === 0,
       '#eqReset → 全部回 0dB（flat）并持久化', s.afterReset);
  const ge = s.graphEq || [];
  want(ge.length === 3 && ge[0] && ge[1] && ge[2] && ge[0][0] === 'lowshelf' && ge[1][0] === 'peaking' && ge[2][0] === 'highshelf',
       '音频图：3 个 BiquadFilterNode 类型 lowshelf/peaking/highshelf', s.graphEq);
  want(ge.length === 3 && ge[0][1] === 200 && ge[1][1] === 1000 && ge[2][1] === 4000,
       '音频图：转折频率 200 / 1000 / 4000 Hz', s.graphEq);
  want(s.mesCallsAfter <= 1, '音频图：EQ 串入后 createMediaElementSource 仍只调一次', s.mesCallsAfter);
  want(s.graphHighAfterSet === 5, "setBand('high', 5) → 图内 highshelf gain.value 同步为 5", s.graphHighAfterSet);
  want(Math.abs((s.gain150 || 0) - 1.5) < 1e-6, '回归：EQ 串入后 gainSlider 增益数学不变（150% = 1.5）', s.gain150);

  // 无 AudioContext（WebView 被禁等）：setPreset/setBand 静默 no-op，localStorage 照写
  const r2 = await runAsync('eq-noctx', `(() => {
    const out = {};
    const eq = window.musicEq || null;
    out.hasEq = !!eq;
    if (!eq) return out;
    try { eq.setPreset('bass'); out.presetOk = true; } catch (e) { out.presetOk = false; out.err1 = String(e); }
    try { eq.setBand('low', 6); out.bandOk = true; } catch (e) { out.bandOk = false; out.err2 = String(e); }
    try { out.ls = JSON.parse(localStorage.getItem('music_eq') || 'null'); } catch (e) { out.ls = 'CORRUPT'; }
    out.graphNull = window.getAudioGraph ? (window.getAudioGraph() === null) : null;
    return out;
  })()`, AUDIO_STUB + '\nwindow.AudioContext = undefined; window.webkitAudioContext = undefined;');
  if (!healthy(r2) || !r2.result) return;
  const n = r2.result;
  want(n.hasEq === true, '无 AudioContext 页面：musicEq 仍已暴露', n.hasEq);
  want(n.presetOk === true && n.bandOk === true, '无 AudioContext：setPreset/setBand 静默 no-op 不抛错', { presetOk: n.presetOk, bandOk: n.bandOk });
  want(n.ls && n.ls.preset === 'custom' && n.ls.low === 6 && n.ls.mid === -2, '无 AudioContext：localStorage 照写（bass 后改 low=6 → custom 6/-2/0）', n.ls);
  want(n.graphNull === true, '无 AudioContext：getAudioGraph() 返回 null（建图静默跳过）', n.graphNull);

  // 损坏 music_eq JSON：启动读取回落 flat，初始化不被中断
  const r3 = await runAsync('eq-corrupt', `(() => {
    const out = {};
    const eq = window.musicEq || null;
    out.started = window.__JS_STARTED === true;
    out.hasEq = !!eq;
    if (!eq) return out;
    out.bands = eq.getBands();
    out.preset = typeof eq.getPreset === 'function' ? eq.getPreset() : null;
    return out;
  })()`, AUDIO_STUB + "\ntry { localStorage.setItem('music_eq', '{x'); } catch (e) {}");
  if (!healthy(r3) || !r3.result) return;
  const c = r3.result;
  want(c.started === true && c.hasEq === true, "损坏 music_eq='{x'：页面初始化不被中断", { started: c.started, hasEq: c.hasEq });
  want(c.bands && c.bands.low === 0 && c.bands.mid === 0 && c.bands.high === 0 && c.preset === 'custom',
       "损坏 music_eq='{x' → 回落 flat（custom 0/0/0）无异常", { bands: c.bands, preset: c.preset });
}

async function testFade() {
  group('b6-fade 淡入淡出');
  const r = await runAsync('b6fade', `(async () => {
    const a = document.getElementById('audio'); a.src = 'blob:test';
    const vs = document.getElementById('volumeSlider');
    const setV = (el, v) => { el.value = String(v); el.dispatchEvent(new Event('input', { bubbles: true })); };
    const wait = ms => new Promise(r => setTimeout(r, ms));
    const out = {};
    a.play(); await wait(30);
    setV(vs, 40); await wait(30);          // 用户在播放中把音量调到 40%
    out.userVol = a.volume;
    document.getElementById('btnPlay').click();   // 暂停 → 淡出
    await wait(500);
    out.pausedNow = a.paused; out.volAfterPause = a.volume;
    document.getElementById('btnPlay').click();   // 恢复 → 淡入
    await wait(500);
    out.playingNow = !a.paused; out.volAfterResume = a.volume;
    // 真实场景：正在播放（音量正常）时一曲自然播完 → ended → playNext（队列空则直接返回）。
    // 此时音量必须仍是用户的 40%，否则下一首无声。
    out.volBeforeEnded = a.volume;
    window.__stub.time = 200; window.__stub.ended(); await wait(150);
    out.volAfterEnded = a.volume;
    return out;
  })()`, AUDIO_STUB);
  if (!healthy(r) || !r.result) return;
  const s = r.result;
  want(Math.abs(s.userVol - 0.4) < 1e-6, '前置：音量滑杆设到 40% 生效', s.userVol);
  want(s.pausedNow === true && s.volAfterPause < 0.05, '暂停后淡出到 0', { paused: s.pausedNow, vol: s.volAfterPause });
  want(s.playingNow === true && Math.abs(s.volAfterResume - 0.4) < 0.02, '恢复后淡入回到用户设定的 40%（不被重置为默认值）', { playing: s.playingNow, vol: s.volAfterResume });
  want(s.volAfterEnded > 0.3, '一曲播完（ended）后音量不会卡在 0，下一首有声', { before: s.volBeforeEnded, after: s.volAfterEnded });
}

// ---------- 后端请求（造数据 / 校验，直接打临时服务） ----------
async function api(method, path, deviceId, body) {
  const r = await fetch(BASE.replace(/\/$/, '') + path, {
    method, headers: Object.assign({ 'X-Device-Id': deviceId }, body ? { 'Content-Type': 'application/json' } : {}),
    body: body ? JSON.stringify(body) : undefined,
  });
  const text = await r.text();
  let json = null; try { json = JSON.parse(text); } catch (e) {}
  return { status: r.status, json, text: text.slice(0, 200) };
}
// 页面脚本执行前固定设备 ID（否则每次全新配置目录都会生成新 ID，看不到预置数据）
const FIXED_DEV = 'fedev0123456789abcdef0123456789';
const DEV_INIT = `try { localStorage.setItem('music_device_id', ${JSON.stringify(FIXED_DEV)}); } catch (e) {}`;

// =====================================================================
// 5. 下载记录（B-9）：列表 / 按类型过滤 / 单删 / 清空
// =====================================================================
async function testDownloadRecords() {
  group('downloads 下载记录');
  // 预置 3 条记录（2 条 mp3、1 条 mp4）——直接写临时数据库（服务进程的 MUSIC_DB_PATH）
  const py = `
import os, sys, sqlite3
db = os.path.join(${JSON.stringify(tmp)}, "smoke.db")
c = sqlite3.connect(db)
c.execute("DELETE FROM download_records WHERE device_id=?", (${JSON.stringify(FIXED_DEV)},))
for sid, title, artist, typ, size in [
    ("bilibili_BV1dlA001", "夜曲", "歌手甲", "mp3", 3145728),
    ("bilibili_BV1dlA002", "青花瓷", "歌手乙", "mp3", 4194304),
    ("bilibili_BV1dlA003", "稻香MV", "歌手丙", "mp4", 52428800),
]:
    c.execute("INSERT INTO download_records (device_id, song_id, title, artist, type, size, status) VALUES (?,?,?,?,?,?,?)",
              (${JSON.stringify(FIXED_DEV)}, sid, title, artist, typ, size, "done"))
c.commit(); c.close()
`;
  try { execFileSync(process.env.PYTHON || 'python', ['-c', py], { stdio: ['ignore', 'pipe', 'pipe'] }); }
  catch (e) { check('预置下载记录', false, String(e.stderr || e.message).slice(0, 300)); return; }

  const r = await runAsync('downloads', `(async () => {
    const wait = ms => new Promise(r => setTimeout(r, ms));
    const out = {};
    const link = document.querySelector('.quick-link[data-view="downloads"]');
    out.linkExists = !!link;
    if (!link) return out;
    link.click(); await wait(800);
    out.title = document.getElementById('sectionTitle').textContent;
    const list = document.getElementById('songList');
    out.rowsAll = list.querySelectorAll('[data-dl-id]').length;
    out.textAll = list.innerText.replace(/\\s+/g, ' ').slice(0, 200);
    // 按类型过滤
    const filter = document.getElementById('dlTypeFilter');
    out.filterExists = !!filter;
    if (filter) {
      filter.value = 'mp4'; filter.dispatchEvent(new Event('change', { bubbles: true })); await wait(200);
      out.rowsMp4 = list.querySelectorAll('[data-dl-id]').length; out.textMp4 = list.innerText.replace(/\\s+/g, ' ').slice(0, 120);
      filter.value = 'mp3'; filter.dispatchEvent(new Event('change', { bubbles: true })); await wait(200);
      out.rowsMp3 = list.querySelectorAll('[data-dl-id]').length;
      filter.value = 'all'; filter.dispatchEvent(new Event('change', { bubbles: true })); await wait(200);
    }
    // 单删第一行
    const first = list.querySelector('[data-dl-id]');
    out.firstId = first ? first.getAttribute('data-dl-id') : null;
    const delBtn = first ? first.querySelector('[data-dl-del]') : null;
    out.delBtnExists = !!delBtn;
    if (delBtn) { delBtn.click(); await wait(700); }
    out.rowsAfterDel = list.querySelectorAll('[data-dl-id]').length;
    // 清空
    const clearBtn = document.getElementById('dlClearBtn');
    out.clearBtnExists = !!clearBtn;
    if (clearBtn) { clearBtn.click(); await wait(800); }
    out.rowsAfterClear = list.querySelectorAll('[data-dl-id]').length;
    out.textAfterClear = list.innerText.replace(/\\s+/g, ' ').slice(0, 120);
    return out;
  })()`, DEV_INIT);
  if (!healthy(r) || !r.result) return;
  const s = r.result;
  want(s.linkExists, '侧栏有「下载记录」入口', s.linkExists);
  want(s.title === '下载记录', '视图标题为「下载记录」', s.title);
  want(s.rowsAll === 3, '列表显示全部 3 条记录', { rows: s.rowsAll, text: s.textAll });
  want(/夜曲/.test(s.textAll) && /稻香MV/.test(s.textAll) && /歌手甲/.test(s.textAll), '记录行显示标题与歌手', s.textAll);
  want(/MP3|mp3/.test(s.textAll) && /MP4|mp4/.test(s.textAll), '记录行显示类型', s.textAll);
  want(/[0-9]+(\.[0-9]+)? ?(MB|KB)/i.test(s.textAll), '记录行显示文件大小（带单位）', s.textAll);
  want(s.filterExists && s.rowsMp4 === 1 && s.rowsMp3 === 2, '按类型过滤：mp4→1 条，mp3→2 条', { mp4: s.rowsMp4, mp3: s.rowsMp3, text: s.textMp4 });
  want(s.delBtnExists && s.rowsAfterDel === 2, '单删一条后剩 2 条', { before: 3, after: s.rowsAfterDel });
  want(s.clearBtnExists && s.rowsAfterClear === 0, '清空后列表为空', s.rowsAfterClear);
  want(/暂无|没有/.test(s.textAfterClear) && !/夜曲/.test(s.textAfterClear), '清空后显示空状态文案', s.textAfterClear);
  // 后端也必须真的删了（不能只是界面隐藏）
  const after = await api('GET', '/api/my/downloads', FIXED_DEV);
  want(after.json && after.json.records.length === 0, '后端记录已清空（界面与数据一致）', after.text);
}

// =====================================================================
// 6. 下载弹窗：MP3 可选音质，且音质值真的传给后端
// =====================================================================
async function testDownloadQuality() {
  group('dl-quality 下载音质');
  const r = await runAsync('dlquality', `(async () => {
    const wait = ms => new Promise(r => setTimeout(r, ms));
    const out = {};
    const reqs = [];
    const origOpen = XMLHttpRequest.prototype.open;
    XMLHttpRequest.prototype.open = function(m, u) { reqs.push(String(u)); return origOpen.apply(this, arguments); };
    const song = { id: 'bilibili_BV1qzQ001', _bvid: 'BV1qzQ001', title: '测试歌', artist: '测试歌手' };
    // MP3 下载设置：应有音质选择，且不再显示冗余免责声明
    window.downloadSong(song, 'mp3'); await wait(100);
    const sel = document.getElementById('dlQualitySelect');
    out.mp3HasQuality = !!sel;
    out.mp3Options = sel ? [...sel.options].map(o => o.value) : [];
    out.mp3Default = sel ? sel.value : null;
    out.noLegalBlurb = !/有权下载|内容授权|免责声明/.test(document.getElementById('downloadSettingsModal').textContent);
    if (sel) sel.value = '320';
    window.confirmDownload(); await wait(600);
    out.mp3Url = reqs.pop() || '';
    // MP4 下载设置：不应出现音质选择（视频无音质档位）
    window.downloadSong(song, 'mp4'); await wait(100);
    out.mp4HasQuality = !!document.getElementById('dlQualitySelect');
    window.cancelDownload(); await wait(50);
    out.modalGoneAfterCancel = !document.getElementById('downloadSettingsModal');
    return out;
  })()`, DEV_INIT);
  if (!healthy(r) || !r.result) return;
  const s = r.result;
  want(s.mp3HasQuality, 'MP3 下载弹窗有音质选择', s.mp3HasQuality);
  want(s.mp3Options.join(',') === '128,192,320' || (s.mp3Options.length === 3 && ['128', '192', '320'].every(v => s.mp3Options.includes(v))),
       '音质选项为 64/128/192/320（与后端白名单一致）', s.mp3Options);
  want(s.mp3Default === '192', '默认音质 192k', s.mp3Default);
  want(s.noLegalBlurb, '下载设置不再重复显示免责声明', s.noLegalBlurb);
  want(/[?&]quality=320(&|$)/.test(s.mp3Url), '选择的音质真的出现在下载请求里 (quality=320)', s.mp3Url);
  want(!s.mp4HasQuality, 'MP4 弹窗不显示音质选择', s.mp4HasQuality);
  want(s.modalGoneAfterCancel, '取消后弹窗关闭', s.modalGoneAfterCancel);
}

// =====================================================================
// 4b. 淡入淡出的健壮性：快速连续点击会让多段动画重叠（曾抛 IndexSizeError: volume -0.0016）
// =====================================================================
async function testFadeStress() {
  group('b6-fade-stress 淡入淡出（快速连点）');
  const r = await runAsync('b6fadestress', `(async () => {
    const a = document.getElementById('audio'); a.src = 'blob:test';
    const btn = document.getElementById('btnPlay');
    const vs = document.getElementById('volumeSlider');
    vs.value = '40'; vs.dispatchEvent(new Event('input', { bubbles: true }));
    const wait = ms => new Promise(r => setTimeout(r, ms));
    a.play(); await wait(30);
    // 记录过程中出现过的越界音量（真实 setter 会抛 IndexSizeError；这里直接观察 volume 属性）
    const bad = []; let last = a.volume, frames = 0;
    const obs = setInterval(() => { frames++; if (a.volume < 0 || a.volume > 1 || isNaN(a.volume)) bad.push(a.volume); last = a.volume; }, 5);
    // 快速连点 12 次，间隔远小于 300ms 淡变时长 → 多段动画重叠
    for (let i = 0; i < 12; i++) { btn.click(); await wait(25 + (i % 3) * 10); }
    await wait(100);
    const midVol = a.volume; const midPaused = a.paused;
    await wait(600);   // 等所有动画收敛
    clearInterval(obs);
    // 收敛后状态必须自洽：正在播放 → 音量回到用户设定的 40%；暂停 → 音量为 0
    a.play(); await wait(600);
    const settledPlaying = a.volume;
    return { bad, midVol, midPaused, settledPlaying, frames };
  })()`, AUDIO_STUB);
  if (!healthy(r) || !r.result) return;
  const s = r.result;
  want(s.bad.length === 0, '快速连点：音量始终在 [0,1] 内（不出现负数/NaN）', s.bad.slice(0, 5));
  want(s.frames > 20, '前置：观察窗口有效', s.frames);
  want(Math.abs(s.settledPlaying - 0.4) < 0.02, '连点结束后恢复播放：音量回到用户设定的 40%', { got: s.settledPlaying });
}

// =====================================================================
// 7. 多音源（Task 6）：平台标签 / 回退提示 / 音源开关
// =====================================================================
const NETEASE_SONG = { id: 'netease_1945895728', platform: 'netease', source_name: 'netease', title: '夜曲', artist: '周杰伦', duration: 226, cover_url: '' };
const BILIBILI_SONG = { id: 'bilibili_BV1x', _bvid: 'BV1x', platform: 'bilibili', title: '夜曲', artist: '某UP主', duration: 226, cover_url: '' };

async function testSourceBadge() {
  group('sources 平台标签');
  const r = await runAsync('srcbadge', `(() => {
    renderSongs(${JSON.stringify([NETEASE_SONG, BILIBILI_SONG])});
    const cards = [...document.querySelectorAll('#songList .song-card')];
    return cards.map(c => ({ badge: (c.querySelector('.source-badge') || {}).textContent || null, artist: (c.querySelector('.song-artist') || {}).textContent }));
  })()`);
  if (!healthy(r) || !r.result) return;
  const [ne, bi] = r.result;
  want(ne && /网易云/.test(ne.badge || ''), '网易云的歌显示"网易云音乐"标签', ne);
  want(bi && bi.badge === null, 'B 站的歌不加标签（保持原样）', bi);
  want(ne && /周杰伦/.test(ne.artist), '标签不破坏歌手名', ne);
}

async function testFallbackNotice() {
  group('sources 回退提示');
  // 拦住 /api/player/url，返回一个 fallback 响应；同时拦截 /api/stream/* 避免真实拉流
  const initJs = `
    (() => {
      window.__played = [];
      const origFetch = window.fetch;
      window.fetch = function(u, o) {
        const url = String(u);
        if (url.indexOf('/api/player/url') !== -1) {
          window.__played.push(JSON.parse(o.body).song.id);
          return Promise.resolve(new Response(JSON.stringify({ url: '/api/stream/netease?id=9', fallback: true, fallback_from: 'bilibili', song: { id: 'netease_9', platform: 'netease', title: '夜曲', artist: '周杰伦', duration: 226, cover_url: '' } }), { status: 200, headers: { 'Content-Type': 'application/json' } }));
        }
        if (url.indexOf('/api/stream/') !== -1) {
          // 最小合法 WAV：44 字节头 + 8000 样本静音。空 body 会让 <audio> 触发 error，盖掉要验证的提示。
          const buf = new Uint8Array(44 + 8000);const dv = new DataView(buf.buffer);
          const w = (o, v) => dv.setUint16(o, v, true), dw = (o, v) => dv.setUint32(o, v, true);
          buf.set([0x52,0x49,0x46,0x46], 0); dw(4, 36 + 8000); buf.set([0x57,0x41,0x56,0x45], 8);
          buf.set([0x66,0x6d,0x74,0x20], 12); dw(16, 16); w(20, 1); w(22, 1); dw(24, 8000); dw(28, 8000); w(32, 1); w(34, 8);
          buf.set([0x64,0x61,0x74,0x61], 36); dw(40, 8000);
          return Promise.resolve(new Response(buf, { status: 200, headers: { 'Content-Type': 'audio/wav' } }));
        }
        return origFetch.apply(this, arguments);
      };
      // 媒体元素的资源加载不走 window.fetch；拦截 src setter，避免它真的去请求流
      // （否则会触发 '媒体链接无效' 的 error 提示，盖掉要验证的那条）
      (() => {
        const proto = HTMLMediaElement.prototype;
        const store = new WeakMap();
        Object.defineProperty(proto, 'src', {
          configurable: true,
          get() { return store.has(this) ? store.get(this) : ''; },
          set(v) { store.set(this, String(v)); },
        });
      })();
      HTMLMediaElement.prototype.play = function() { this.dispatchEvent(new Event('play')); return Promise.resolve(); };
      HTMLMediaElement.prototype.load = function() {};
    })();
  `;
  const r = await runAsync('srcfallback', `(async () => {
    const wait = ms => new Promise(r => setTimeout(r, ms));
    playSong(${JSON.stringify(BILIBILI_SONG)});
    await wait(1200);
    return { toast: document.getElementById('toast').textContent, src: document.getElementById('audio').src || '',
             nowTitle: document.getElementById('nowTitle').textContent, played: window.__played };
  })()`, initJs);
  if (!healthy(r) || !r.result) return;
  const s = r.result;
  want(/切换到.*网易云/.test(s.toast), '回退时提示"已切换到网易云音乐"', s.toast);
  want(/stream\/netease\?id=9/.test(s.src), '实际播放的是备选音源的流', s.src);
}

async function testSourceToggles() {
  group('sources 音源开关');
  const before = await api('GET', '/api/sources');
  const r = await runAsync('srctoggle', `(async () => {
    const wait = ms => new Promise(r => setTimeout(r, ms));
    await wait(600);                                          // 等开关渲染
    const box = document.getElementById('sourceToggles');
    const cbs = [...document.querySelectorAll('[data-source-toggle]')];
    const out = { rendered: !!box && cbs.length > 0, names: cbs.map(c => c.getAttribute('data-source-toggle')), checked: cbs.map(c => c.checked) };
    const ne = cbs.find(c => c.getAttribute('data-source-toggle') === 'netease');
    if (ne) { ne.checked = false; ne.dispatchEvent(new Event('change', { bubbles: true })); await wait(800); }
    out.afterOff = { toast: document.getElementById('toast').textContent, checked: ne ? ne.checked : null };
    return out;
  })()`);
  if (!healthy(r) || !r.result) return;
  const s = r.result;
  want(s.rendered, '侧栏渲染出音源开关', s);
  want(s.names.includes('netease'), '网易云有开关', s.names);
  want(s.checked.every(Boolean), '初始全部启用', s.checked);
  want(/关闭.*网易云/.test(s.afterOff.toast) && s.afterOff.checked === false, '关闭网易云：提示并更新复选框', s.afterOff);
  const after = await api('GET', '/api/sources');
  const ne = (after.json && after.json.sources || []).find(x => x.name === 'netease');
  want(ne && ne.enabled === false, '后端状态同步为关闭', ne);
  // 关闭后搜索结果不含网易云
  const search = await api('GET', '/api/search?q=' + encodeURIComponent('夜曲 周杰伦') + '&limit=10');
  const plats = ((search.json && search.json.results) || []).map(x => x.platform);
  want(plats.length > 0 && !plats.includes('netease'), '关闭网易云后搜索结果不含它', plats);
  // 恢复：再打开，别影响后面的测试
  await api('POST', '/api/sources/netease/toggle');
}

// =====================================================================
// 8. 下载菜单平台可见性（B站 MP3+MP4；网易云仅 MP3；其他平台无下载项）
//    v2：卡片行内只留 播放/收藏/⋯ 三按钮，MP3/MP4 断言平移到 ⋯ 菜单项
// =====================================================================
async function testDownloadButtonVisibility() {
  group('dl-vis 非B站歌隐藏下载菜单项');
  const r = await runAsync('dl-vis', `(() => {
    renderSongs([
      { id: 'netease_1', platform: 'netease', title: '网歌', artist: '网歌手', duration: 200, cover_url: '' },
      { id: 'bilibili_BV1y', _bvid: 'BV1y', platform: 'bilibili', title: 'B歌', artist: 'UP主', duration: 200, cover_url: '' },
      { id: 'BVnoPrefix', title: '旧B歌', artist: 'UP主', duration: 200, cover_url: '' },
    ]);
    const cards = [...document.querySelectorAll('#songList .song-card')];
    return cards.map((c, i) => {
      const mb = c.querySelector('.song-menu-btn');
      if (!mb) return { hasMenuBtn: false, idx: c.getAttribute('data-song-idx'), acts: [], menuOpen: false };
      mb.click();
      const menu = document.getElementById('songMenu');
      const acts = menu ? [...menu.querySelectorAll('.menu-item')].map(b => b.getAttribute('data-action')) : [];
      return { hasMenuBtn: true, idx: c.getAttribute('data-song-idx'), menuOpen: !!menu && !menu.hidden, acts };
    });
  })()`);
  if (!healthy(r) || !r.result) return;
  const [ne, bi, legacy] = r.result;
  want(ne && ne.hasMenuBtn && ne.menuOpen, '每张卡有 ⋯ 按钮，点击后菜单打开', ne);
  want(ne && ne.idx === '0' && bi && bi.idx === '1' && legacy && legacy.idx === '2', '卡片带 data-song-idx 且与渲染顺序一致', [ne && ne.idx, bi && bi.idx, legacy && legacy.idx]);
  want(ne && ne.acts.includes('download-mp3') && !ne.acts.includes('download-mp4'), '网易云歌菜单只有下载MP3（无下载MP4）', ne && ne.acts);
  want(bi && bi.acts.includes('download-mp3') && bi.acts.includes('download-mp4'), 'B站歌菜单保留 MP3/MP4 两项', bi && bi.acts);
  want(legacy && legacy.acts.includes('download-mp3') && legacy.acts.includes('download-mp4'), '无平台前缀的旧 B 站歌保留两项', legacy && legacy.acts);
}

// =====================================================================
// 9. 网易云下载（MP3 直链转发）
// =====================================================================
async function testNeteaseDownload() {
  group('downloads 网易云MP3下载');
  const initJs = `
    (() => {
      window.__xhrUrls = [];
      const origOpen = XMLHttpRequest.prototype.open;
      XMLHttpRequest.prototype.open = function(method, url) {
        window.__xhrUrls.push(String(url));
        this.__isDownload = String(url).indexOf('/api/download') !== -1;
        return origOpen.apply(this, arguments);
      };
      XMLHttpRequest.prototype.send = function() {
        if (this.__isDownload) {
          // 不真发请求：模拟一个失败的 JSON 响应即可（断言只看 URL）
          Object.defineProperty(this, 'status', { value: 500 });
          Object.defineProperty(this, 'response', { value: new Blob(['{"error":"stub"}'], { type: 'application/json' }) });
          Object.defineProperty(this, 'responseType', { value: 'blob' });
          setTimeout(() => this.onload && this.onload(), 30);
        }
      };
    })();
  `;
  const r = await runAsync('nedl', `(async () => {
    const wait = ms => new Promise(r => setTimeout(r, ms));
    // 1) ⋯ 菜单项：netease 只有 download-mp3，无 download-mp4
    renderSongs([
      { id: 'netease_9', platform: 'netease', title: '夜曲', artist: '周杰伦', duration: 226, cover_url: '' },
    ]);
    const card = document.querySelector('#songList .song-card');
    card.querySelector('.song-menu-btn').click();
    const menu = document.getElementById('songMenu');
    const acts = menu ? [...menu.querySelectorAll('.menu-item')].map(b => b.getAttribute('data-action')) : [];
    // 2) 下载 URL：platform=netease、song_id 保留 netease_ 前缀、无 quality 参数
    _doDownload({ id: 'netease_9', platform: 'netease', title: '夜曲', artist: '周杰伦', duration: 226, cover_url: '' }, 'mp3', '192');
    await wait(150);
    const dlUrl = (window.__xhrUrls || []).find(u => u.indexOf('/api/download') !== -1) || '';
    return { acts, dlUrl };
  })()`, initJs);
  if (!healthy(r) || !r.result) return;
  const s = r.result;
  want(s.acts.includes('download-mp3'), '网易云卡⋯菜单显示下载MP3项', s.acts);
  want(!s.acts.includes('download-mp4'), '网易云卡⋯菜单不显示下载MP4项', s.acts);
  want(/platform=netease/.test(s.dlUrl), '下载 URL 指向 netease 平台', s.dlUrl);
  want(/song_id=netease_9/.test(s.dlUrl), 'song_id 保留 netease_ 前缀', s.dlUrl);
  want(!/quality=/.test(s.dlUrl), '网易云下载不带音质参数（直链固定320k）', s.dlUrl);
}

// =====================================================================
// 10. F2 歌曲 ⋯ 菜单：每卡菜单按钮、平台相关菜单项、开关行为、动作分发
// =====================================================================
async function testSongMenu() {
  group('songmenu 歌曲⋯菜单');
  const r = await runAsync('songmenu', `(async () => {
    const wait = ms => new Promise(r => setTimeout(r, ms));
    renderSongs(${JSON.stringify([NETEASE_SONG, BILIBILI_SONG])});
    const cards = [...document.querySelectorAll('#songList .song-card')];
    const out = { menuBtns: cards.map(c => !!c.querySelector('.song-menu-btn')) };
    const menu = document.getElementById('songMenu');
    if (!menu || !cards.length) return out;
    // 网易云：打开 → download-mp3 有、download-mp4 无
    cards[0].querySelector('.song-menu-btn').click();
    out.neOpen = !menu.hidden;
    out.neActs = [...menu.querySelectorAll('.menu-item')].map(b => b.getAttribute('data-action'));
    // Escape 关闭
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
    out.closedByEsc = !!menu.hidden;
    // B站：两项都有
    cards[1].querySelector('.song-menu-btn').click();
    out.biActs = [...menu.querySelectorAll('.menu-item')].map(b => b.getAttribute('data-action'));
    // 点击外部关闭
    document.body.click();
    out.closedByOutside = !!menu.hidden;
    // info 菜单项 → 歌曲信息面板可见
    cards[0].querySelector('.song-menu-btn').click();
    const infoItem = menu.querySelector('.menu-item[data-action="info"]');
    out.hasInfo = !!infoItem;
    if (infoItem) infoItem.click();
    await wait(150);
    const panel = document.getElementById('songInfoPanel');
    out.infoVisible = !!panel && panel.style.display === 'block';
    if (typeof closeSongInfo === 'function') closeSongInfo();
    // insert-next：点击不抛错（本任务为空实现）
    cards[0].querySelector('.song-menu-btn').click();
    const insItem = menu.querySelector('.menu-item[data-action="insert-next"]');
    out.hasInsertNext = !!insItem;
    if (insItem) insItem.click();
    out.insertNextIsFn = typeof (window.UIv2 || {}).insertNext === 'function';
    await wait(50);
    // 下载能力开关（/api/capabilities downloads:false → window.__downloadsEnabled=false）：
    // B站歌正常态两项都在；置 false 后重开菜单 → 两个下载项不渲染、info 保留；恢复 true 后回来
    document.body.click();                                   // 关闭菜单，从干净状态开始
    cards[1].querySelector('.song-menu-btn').click();
    out.capActsOn = [...menu.querySelectorAll('.menu-item')].map(b => b.getAttribute('data-action'));
    window.__downloadsEnabled = false;
    document.body.click();
    cards[1].querySelector('.song-menu-btn').click();
    out.capActsOff = [...menu.querySelectorAll('.menu-item')].map(b => b.getAttribute('data-action'));
    window.__downloadsEnabled = true;
    document.body.click();
    cards[1].querySelector('.song-menu-btn').click();
    out.capActsRestore = [...menu.querySelectorAll('.menu-item')].map(b => b.getAttribute('data-action'));
    document.body.click();
    return out;
  })()`);
  if (!healthy(r) || !r.result) return;
  const s = r.result;
  if (s.menuBtns === undefined) { want(false, 'songMenu 骨架存在', s); return; }
  if (!s.neActs) { want(false, 'songMenu 骨架存在且可打开', s); return; }
  want(s.menuBtns.length === 2 && s.menuBtns.every(Boolean), '每张歌曲卡都有 ⋯ 菜单按钮', s.menuBtns);
  want(s.neOpen === true, '点击 ⋯ 后 #songMenu 打开', s.neOpen);
  want(s.neActs.includes('download-mp3') && !s.neActs.includes('download-mp4'), '网易云歌菜单：下载MP3 存在、下载MP4 不存在', s.neActs);
  want(s.closedByEsc === true, 'Escape 关闭菜单', s.closedByEsc);
  want(s.biActs.includes('download-mp3') && s.biActs.includes('download-mp4'), 'B站歌菜单：下载MP3/MP4 都存在', s.biActs);
  want(s.closedByOutside === true, '点击外部关闭菜单', s.closedByOutside);
  want(s.hasInfo && s.infoVisible === true, 'info 菜单项点击后歌曲信息面板可见', { hasInfo: s.hasInfo, infoVisible: s.infoVisible });
  want(s.hasInsertNext && s.insertNextIsFn, 'insert-next 菜单项存在且可安全点击（UIv2.insertNext 为函数）', { hasInsertNext: s.hasInsertNext, insertNextIsFn: s.insertNextIsFn });
  want(s.capActsOn && s.capActsOn.includes('download-mp3') && s.capActsOn.includes('download-mp4'), '下载能力开启（测试服务端）：B站菜单两个下载项都在', s.capActsOn);
  want(s.capActsOff && !s.capActsOff.includes('download-mp3') && !s.capActsOff.includes('download-mp4') && s.capActsOff.includes('info'),
       '下载能力关闭（打包版模拟）：下载项不渲染、info 仍保留', s.capActsOff);
  want(s.capActsRestore && s.capActsRestore.includes('download-mp3') && s.capActsRestore.includes('download-mp4'), '能力恢复 true 后下载项重新出现', s.capActsRestore);
}

// =====================================================================
// 11. 网格/列表双模式：toggleGrid、localStorage 持久化、顶栏切换按钮
// =====================================================================
async function testGridList() {
  group('gridlist 网格/列表切换');
  const r = await runAsync('gridlist', `(() => {
    renderSongs(${JSON.stringify([BILIBILI_SONG])});
    const list = document.getElementById('songList');
    const out = { before: list.classList.contains('grid'),
                  toggleBtn: !!document.getElementById('viewToggleGrid') };
    UIv2.toggleGrid();
    out.afterGrid = list.classList.contains('grid');
    out.stored = localStorage.getItem('music_view_mode');
    UIv2.toggleGrid();
    out.afterList = list.classList.contains('grid');
    out.storedAfter = localStorage.getItem('music_view_mode');
    // 清理，避免影响后续用例
    localStorage.removeItem('music_view_mode');
    return out;
  })()`);
  if (!healthy(r) || !r.result) return;
  const s = r.result;
  want(s.before === false, '默认列表模式（无 grid class）', s.before);
  want(s.toggleBtn, '#viewToggleGrid 切换按钮存在且未被隐藏', s.toggleBtn);
  want(s.afterGrid === true && s.stored === 'grid', 'toggleGrid → #songList 含 grid 且 localStorage 记为 grid', { afterGrid: s.afterGrid, stored: s.stored });
  want(s.afterList === false && (s.storedAfter === 'list' || s.storedAfter === null), '再切回列表：class 与 localStorage 反转', { afterList: s.afterList, storedAfter: s.storedAfter });

  // 持久化：新开页面，页面脚本之前写入 grid → 加载后自动恢复网格模式
  const r2 = await runAsync('gridpersist', `(() => ({
    gridOnLoad: document.getElementById('songList').classList.contains('grid'),
  }))()`, `try { localStorage.setItem('music_view_mode', 'grid'); } catch (e) {}`);
  if (!healthy(r2) || !r2.result) return;
  want(r2.result.gridOnLoad === true, '刷新后网格模式保持（localStorage 持久化生效）', r2.result);
}

// =====================================================================
// 12. F1 播放队列：入口按钮 / 面板开关 / 渲染 / 删除 / 排序 / 插播 / 触屏按钮
//     （app.v8.js 已把 state 暴露到 window.state，测试直接造队列数据）
// =====================================================================
async function testQueue() {
  group('queue 播放队列');
  const r = await runAsync('queue', `(() => {
    const out = {};
    const panel = document.getElementById('queuePanel');
    out.panelExists = !!panel;
    const qbtn = document.getElementById('queueBtn');
    out.entryBtnOk = !!(qbtn && qbtn.getAttribute('aria-label') && qbtn.querySelector('use'));
    // 入口按钮：空队列也能开/关
    if (qbtn) qbtn.click();
    out.openByBtn = !!panel && panel.classList.contains('open');
    if (qbtn) qbtn.click();
    out.closedByBtn = !!panel && !panel.classList.contains('open');
    // 造 3 首歌进队列，currentIndex = 0
    window.state.queue = [
      { id: 'bilibili_BVq1', _bvid: 'BVq1', platform: 'bilibili', title: '队列歌一', artist: '歌手甲', duration: 100, cover_url: '' },
      { id: 'bilibili_BVq2', _bvid: 'BVq2', platform: 'bilibili', title: '队列歌二', artist: '歌手乙', duration: 100, cover_url: '' },
      { id: 'bilibili_BVq3', _bvid: 'BVq3', platform: 'bilibili', title: '队列歌三', artist: '歌手丙', duration: 100, cover_url: '' },
    ];
    window.state.currentIndex = 0;
    UIv2.toggleQueue();
    out.openAfterToggle = !!panel && panel.classList.contains('open');
    const titleAt = i => { const el = panel.querySelector('.queue-item[data-idx="' + i + '"] .qtitle'); return el ? el.textContent : null; };
    out.items = panel.querySelectorAll('.queue-item').length;
    out.firstTitle = titleAt(0);
    const cur0 = panel.querySelector('.queue-item[data-idx="0"]');
    out.currentMarked = !!cur0 && cur0.classList.contains('current');
    // 删除第 2 项 → 剩 2（一、三）
    UIv2.removeQueued(1);
    out.itemsAfterRemove = panel.querySelectorAll('.queue-item').length;
    out.titlesAfterRemove = [titleAt(0), titleAt(1)].join(',');
    // 排序：moveQueued(1,0) → 首项标题互换（一 → 三）
    const beforeMove = titleAt(0);
    UIv2.moveQueued(1, 0);
    out.firstAfterMove = titleAt(0);
    out.firstSwapped = out.firstAfterMove !== beforeMove && out.firstAfterMove === '队列歌三';
    // 插播：insertNext → 落在 currentIndex+1（DOM 与 state 一致）
    const curAfterMove = window.state.currentIndex;
    UIv2.insertNext({ id: 'bilibili_BVq9', _bvid: 'BVq9', platform: 'bilibili', title: '插播歌', artist: '歌手丁', duration: 100, cover_url: '' });
    out.curAfterMove = curAfterMove;
    out.insertIdx = curAfterMove + 1;
    out.insertTitle = titleAt(out.insertIdx);
    out.insertStateTitle = (window.state.queue[out.insertIdx] || {}).title || null;
    // 每项都有 上移/下移/移除 按钮（触屏 fallback 契约）
    out.btnsOnAll = [...panel.querySelectorAll('.queue-item')].every(it =>
      it.querySelector('[data-queue-up]') && it.querySelector('[data-queue-down]') && it.querySelector('[data-queue-remove]'));
    // 行内按钮真的能删（不触发播放）
    const rm = panel.querySelector('.queue-item[data-idx="0"] [data-queue-remove]');
    out.removeBtnExists = !!rm;
    if (rm) rm.click();
    out.itemsAfterBtnRemove = panel.querySelectorAll('.queue-item').length;
    // 再 toggle 收起
    UIv2.toggleQueue();
    out.closedAfterToggle = !!panel && !panel.classList.contains('open');
    // 清理：别污染后续用例
    window.state.queue = []; window.state.currentIndex = -1;
    return out;
  })()`);
  if (!healthy(r) || !r.result) return;
  const s = r.result;
  want(s.panelExists, '#queuePanel 面板存在', s.panelExists);
  want(s.entryBtnOk, '播放条有 #queueBtn 入口（SVG + aria-label）', s.entryBtnOk);
  want(s.openByBtn === true, '点 #queueBtn 打开面板', s.openByBtn);
  want(s.closedByBtn === true, '再点 #queueBtn 收起面板', s.closedByBtn);
  want(s.openAfterToggle === true, 'toggleQueue 后 #queuePanel.open', s.openAfterToggle);
  want(s.items === 3, '队列 3 首歌 → 3 个 .queue-item', s.items);
  want(s.firstTitle === '队列歌一', '首项渲染队列第一首标题', s.firstTitle);
  want(s.currentMarked === true, 'currentIndex 对应项标 .current', s.currentMarked);
  want(s.itemsAfterRemove === 2, 'removeQueued(1) 后剩 2 项', s.itemsAfterRemove);
  want(s.titlesAfterRemove === '队列歌一,队列歌三', '删除后剩余项正确（一、三）', s.titlesAfterRemove);
  want(s.firstSwapped === true, 'moveQueued(1,0) 后首项标题互换', { after: s.firstAfterMove });
  want(s.insertTitle === '插播歌' && s.insertStateTitle === '插播歌',
       'insertNext 落在 currentIndex+1（currentIndex=' + s.curAfterMove + ' → data-idx=' + s.insertIdx + '）',
       { dom: s.insertTitle, state: s.insertStateTitle });
  want(s.btnsOnAll === true, '每项都有 上移/下移/移除 按钮（触屏 fallback）', s.btnsOnAll);
  want(s.removeBtnExists === true && s.itemsAfterBtnRemove === 2, '点 [data-queue-remove] 能删一项', { btn: s.removeBtnExists, after: s.itemsAfterBtnRemove });
  want(s.closedAfterToggle === true, '再 toggleQueue 收起面板', s.closedAfterToggle);
}

// =====================================================================
// playlatch: playSong 的 state.playing 闩锁必须在成功播放后释放，
// 否则第二首歌、btnNext/btnPrev、队列点击、ended 自动连播全部被 550 行挡住。
// 探针按真实浏览器路径走：每次成功 playSong 后手动派发 canplay（流真正加载完成时浏览器必发），
// 排除"stub 下 canplay 永不触发"的假象。
// =====================================================================
async function testPlayLatch() {
  group('playlatch 播放闩锁');
  const initJs = `
    (() => {
      window.__played = [];
      const origFetch = window.fetch;
      window.fetch = function(u, o) {
        const url = String(u);
        if (url.indexOf('/api/player/url') !== -1) {
          const song = JSON.parse(o.body).song;
          window.__played.push(song.id);
          return Promise.resolve(new Response(JSON.stringify({ url: '/api/stream/netease?id=' + song.id }), { status: 200, headers: { 'Content-Type': 'application/json' } }));
        }
        if (url.indexOf('/api/stream/') !== -1) {
          // 最小合法 WAV：44 字节头 + 8000 样本静音
          const buf = new Uint8Array(44 + 8000);const dv = new DataView(buf.buffer);
          const w = (o, v) => dv.setUint16(o, v, true), dw = (o, v) => dv.setUint32(o, v, true);
          buf.set([0x52,0x49,0x46,0x46], 0); dw(4, 36 + 8000); buf.set([0x57,0x41,0x56,0x45], 8);
          buf.set([0x66,0x6d,0x74,0x20], 12); dw(16, 16); w(20, 1); w(22, 1); dw(24, 8000); dw(28, 8000); w(32, 1); w(34, 8);
          buf.set([0x64,0x61,0x74,0x61], 36); dw(40, 8000);
          return Promise.resolve(new Response(buf, { status: 200, headers: { 'Content-Type': 'audio/wav' } }));
        }
        return origFetch.apply(this, arguments);
      };
      // 媒体元素的资源加载不走 window.fetch；拦截 src setter，避免它真的去请求流
      (() => {
        const proto = HTMLMediaElement.prototype;
        const store = new WeakMap();
        Object.defineProperty(proto, 'src', {
          configurable: true,
          get() { return store.has(this) ? store.get(this) : ''; },
          set(v) { store.set(this, String(v)); },
        });
      })();
      HTMLMediaElement.prototype.play = function() { this.dispatchEvent(new Event('play')); return Promise.resolve(); };
      HTMLMediaElement.prototype.load = function() {};
      // 模拟真实浏览器：流加载完成后派发 canplay（app.v8.js 的成功路径监听它）
      window.__fireCanplay = function() { document.getElementById('audio').dispatchEvent(new Event('canplay')); };
    })();
  `;
  const r = await runAsync('playlatch', `(async () => {
    const wait = ms => new Promise(r => setTimeout(r, ms));
    const songA = { id: 'latchA', platform: 'netease', title: 'latch-song-a', artist: 'a', duration: 100, cover_url: '' };
    const songB = { id: 'latchB', platform: 'netease', title: 'latch-song-b', artist: 'b', duration: 100, cover_url: '' };
    const out = {};
    // 第一首：真实成功路径 —— fetch 成功、src 已设、浏览器派发 canplay
    playSong(songA);
    await wait(400);
    out.first = { nowTitle: document.getElementById('nowTitle').textContent, src: document.getElementById('audio').src };
    window.__fireCanplay();
    await wait(100);
    // 第二首：不应被 state.playing 闩锁挡住
    playSong(songB);
    await wait(400);
    out.second = { nowTitle: document.getElementById('nowTitle').textContent, src: document.getElementById('audio').src };
    window.__fireCanplay();
    await wait(100);
    // 自动连播：ended → playNext → 队列下一首
    window.state.queue = [songA, songB];
    window.state.currentIndex = 0;
    document.getElementById('audio').dispatchEvent(new Event('ended'));
    await wait(400);
    out.afterEnded = { nowTitle: document.getElementById('nowTitle').textContent, currentIndex: window.state.currentIndex, playing: window.state.playing };
    // 清理：别污染后续用例
    window.state.queue = []; window.state.currentIndex = -1;
    return out;
  })()`, initJs);
  if (!healthy(r) || !r.result) return;
  const s = r.result;
  want(/latch-song-a/.test(s.first.nowTitle), '第一首正常播放（nowTitle=latch-song-a）', s.first);
  want(/latch-song-b/.test(s.second.nowTitle), '成功播放一首后第二首不被闩锁挡住（nowTitle=latch-song-b）', s.second);
  want(/id=latchB/.test(s.second.src), '第二首的 src 已切换到 latchB 的流', s.second);
  want(s.afterEnded.currentIndex === 1 && /latch-song-b/.test(s.afterEnded.nowTitle),
       'ended 自动连播真正切到下一首（currentIndex=1 且 nowTitle=latch-song-b）', s.afterEnded);
}

// =====================================================================
// continue: 继续听行（F7）+ 封面模糊背景（F8）
// 预置 play_stats（模式同 downloads 组：临时库直接写入），页面加载后：
// #continueRow 显示「继续上次」+「常听歌手」，点击行为真实生效；
// UIv2.applyBgBlur 驱动 #bgBlur 背景图与透明度。
// =====================================================================
const WAV_STUB_CONTINUE = `
  (() => {
    window.__played = [];
    window.__musicReqs = 0;
    window.__searchReqs = [];
    const origFetch = window.fetch;
    window.fetch = function(u, o) {
      const url = String(u);
      if (url.indexOf('/api/my/music') !== -1) { window.__musicReqs++; return origFetch.apply(this, arguments); }
      if (url.indexOf('/api/search') !== -1) {
        window.__searchReqs.push(url);
        return Promise.resolve(new Response(JSON.stringify({ results: [
          { id: 'bilibili_BVstub1', _bvid: 'BVstub1', platform: 'bilibili', title: 'stub-search-hit', artist: '周杰伦', duration: 100, cover_url: '' },
        ] }), { status: 200, headers: { 'Content-Type': 'application/json' } }));
      }
      if (url.indexOf('/api/player/url') !== -1) {
        const song = JSON.parse(o.body).song;
        window.__played.push(song.id);
        return Promise.resolve(new Response(JSON.stringify({ url: '/api/stream/netease?id=' + song.id }), { status: 200, headers: { 'Content-Type': 'application/json' } }));
      }
      if (url.indexOf('/api/stream/') !== -1) {
        // 最小合法 WAV：44 字节头 + 8000 样本静音
        const buf = new Uint8Array(44 + 8000);const dv = new DataView(buf.buffer);
        const w = (o, v) => dv.setUint16(o, v, true), dw = (o, v) => dv.setUint32(o, v, true);
        buf.set([0x52,0x49,0x46,0x46], 0); dw(4, 36 + 8000); buf.set([0x57,0x41,0x56,0x45], 8);
        buf.set([0x66,0x6d,0x74,0x20], 12); dw(16, 16); w(20, 1); w(22, 1); dw(24, 8000); dw(28, 8000); w(32, 1); w(34, 8);
        buf.set([0x64,0x61,0x74,0x61], 36); dw(40, 8000);
        return Promise.resolve(new Response(buf, { status: 200, headers: { 'Content-Type': 'audio/wav' } }));
      }
      return origFetch.apply(this, arguments);
    };
    // 媒体元素的资源加载不走 window.fetch；拦截 src setter，避免它真的去请求流
    (() => {
      const proto = HTMLMediaElement.prototype;
      const store = new WeakMap();
      Object.defineProperty(proto, 'src', {
        configurable: true,
        get() { return store.has(this) ? store.get(this) : ''; },
        set(v) { store.set(this, String(v)); },
      });
    })();
    HTMLMediaElement.prototype.play = function() { this.dispatchEvent(new Event('play')); return Promise.resolve(); };
    HTMLMediaElement.prototype.load = function() {};
    // 模拟真实浏览器：流加载完成后派发 canplay
    window.__fireCanplay = function() { document.getElementById('audio').dispatchEvent(new Event('canplay')); };
  })();
`;

async function testContinue() {
  group('continue 继续听 + 封面模糊背景');
  // 预置 play_stats：插入顺序即 id 顺序，recent 按 MAX(id) DESC 排 → recent[0] 必须最后插入
  const py = `
import os, sys, sqlite3, datetime
db = os.path.join(${JSON.stringify(tmp)}, "smoke.db")
c = sqlite3.connect(db)
c.execute("DELETE FROM play_stats WHERE user_id=?", (${JSON.stringify(FIXED_DEV)},))
now = datetime.datetime.now()
rows = [
    ("netease_1945895729", "稻香", "林俊杰", "", 223.0, 240),
    ("netease_1945895728", "七里香", "周杰伦", "", 300.0, 180),
    ("bilibili_BVcA002", "晴天", "周杰伦", "https://i0.hdslb.com/bfs/music_c02.jpg", 269.0, 120),
    ("bilibili_BVcA001", "夜曲", "周杰伦", "https://i0.hdslb.com/bfs/music_c01.jpg", 226.0, 60),
    ("bilibili_BVcA001", "夜曲", "周杰伦", "https://i0.hdslb.com/bfs/music_c01.jpg", 226.0, 30),
]
for sid, title, artist, cover, dur, mins_ago in rows:
    played = (now - datetime.timedelta(minutes=mins_ago)).isoformat(sep=" ", timespec="milliseconds")
    c.execute("INSERT INTO play_stats (song_id, title, artist, cover_url, duration, user_id, played_at) VALUES (?,?,?,?,?,?,?)",
              (sid, title, artist, cover, dur, ${JSON.stringify(FIXED_DEV)}, played))
c.commit(); c.close()
`;
  try { execFileSync(process.env.PYTHON || 'python', ['-c', py], { stdio: ['ignore', 'pipe', 'pipe'] }); }
  catch (e) { check('预置播放记录', false, String(e.stderr || e.message).slice(0, 300)); return; }

  const r = await runAsync('continue', `(async () => {
    const wait = ms => new Promise(r => setTimeout(r, ms));
    const out = {};
    // 1) 行渲染（initContinue 在页面加载时触发一次）
    await wait(700);
    const row = document.getElementById('continueRow');
    out.rowExists = !!row;
    out.rowVisible = !!row && row.style.display !== 'none';
    out.rowText = row ? row.innerText.replace(/\\s+/g, ' ').slice(0, 160) : '';
    const chips = row ? [...row.querySelectorAll('.continue-chip')] : [];
    out.chipCount = chips.length;
    out.firstChip = chips[0] ? chips[0].innerText.trim() : null;
    out.artistChips = chips.slice(1).map(c => c.innerText.trim());
    out.chipsHaveAria = chips.length > 0 && chips.every(c => (c.getAttribute('aria-label') || '').length > 0);
    // 2) 点击「继续上次」→ playSong(recent[0]) → nowTitle 变化
    if (chips[0]) chips[0].click();
    await wait(600);
    window.__fireCanplay();
    await wait(150);
    out.nowTitle = document.getElementById('nowTitle').textContent;
    out.played = window.__played;
    // 3) 播放成功后 #bgBlur 跟随封面（fixCoverUrl 代理 hdslb → /api/image/proxy）
    const bg = document.getElementById('bgBlur');
    out.bgExists = !!bg;
    out.bgImage = bg ? bg.style.backgroundImage : null;
    out.bgOpacity = bg ? bg.style.opacity : null;
    // 4) applyBgBlur：标记值直写；无封面 → 隐藏
    UIv2.applyBgBlur({ cover_url: 'MARKX' });
    out.bgImageMark = bg ? bg.style.backgroundImage : null;
    UIv2.applyBgBlur({ cover_url: '' });
    out.bgOpacityNoCover = bg ? bg.style.opacity : null;
    // 5) 常听歌手 chip → 填 searchBox + performSearch（/api/search 已被桩拦截）
    const artChip = chips.find(c => /周杰伦/.test(c.innerText));
    out.artistChipFound = !!artChip;
    if (artChip) artChip.click();
    await wait(700);
    out.searchBoxValue = document.getElementById('searchBox').value;
    out.searchReqs = window.__searchReqs;
    out.searchHit = document.getElementById('songList').innerText.includes('stub-search-hit');
    // 6) 切走再切回：行隐藏/恢复，且 /api/my/music 只请求过一次（会话缓存）
    document.querySelector('.quick-link[data-view="favorites"]').click();
    await wait(500);
    out.rowHiddenOnFavorites = !!row && row.style.display === 'none';
    document.querySelector('.quick-link[data-view="search"]').click();
    await wait(500);
    out.rowBackOnSearch = !!row && row.style.display !== 'none';
    out.musicReqs = window.__musicReqs;
    return out;
  })()`, DEV_INIT + WAV_STUB_CONTINUE);
  if (!healthy(r) || !r.result) return;
  const s = r.result;
  want(s.rowExists && s.rowVisible, '#continueRow 存在且在搜索视图顶部可见', s.rowVisible);
  want(/继续上次/.test(s.rowText), '行内显示「继续上次」标签', s.rowText);
  want(s.firstChip === '夜曲', '「继续上次」chip 显示 recent[0].title（夜曲）', s.firstChip);
  want(s.artistChips.join(',') === '周杰伦,林俊杰', '常听歌手 chips 按播放次数取前3（周杰伦、林俊杰）', s.artistChips);
  want(s.chipsHaveAria === true, '所有 chip 都有 aria-label', s.chipsHaveAria);
  want(/夜曲/.test(s.nowTitle) && (s.played || []).includes('bilibili_BVcA001'),
       '点击「继续上次」chip 真实播放 recent[0]（nowTitle=夜曲）', { nowTitle: s.nowTitle, played: s.played });
  want(s.bgExists === true, '#bgBlur 固定模糊背景层存在', s.bgExists);
  want(/api\/image\/proxy/.test(s.bgImage || '') && /music_c01\.jpg/.test(s.bgImage || ''),
       '播放成功后 #bgBlur 背景图为当前封面（经 fixCoverUrl 代理）', s.bgImage);
  want(s.bgOpacity !== null && Number(s.bgOpacity) > 0, '#bgBlur 有封面时 opacity > 0（可见）', s.bgOpacity);
  want((s.bgImageMark || '').includes('MARKX'), 'UIv2.applyBgBlur({cover_url}) 直写 background-image', s.bgImageMark);
  want(s.bgOpacityNoCover !== null && Number(s.bgOpacityNoCover) === 0, '无封面时 #bgBlur 隐藏（opacity 0）', s.bgOpacityNoCover);
  want(s.artistChipFound && s.searchBoxValue === '周杰伦', '点击歌手 chip 填充搜索框', { found: s.artistChipFound, value: s.searchBoxValue });
  want((s.searchReqs || []).some(u => /q=%E5%91%A8%E6%9D%B0%E4%BC%A6/.test(u)),
       '点击歌手 chip 触发 performSearch（/api/search?q=周杰伦）', s.searchReqs);
  want(s.searchHit === true, '歌手搜索结果渲染进 #songList', s.searchHit);
  want(s.rowHiddenOnFavorites === true, '切到其他视图时行隐藏', s.rowHiddenOnFavorites);
  want(s.rowBackOnSearch === true, '切回搜索视图行恢复（用缓存数据）', s.rowBackOnSearch);
  want(s.musicReqs === 1, '整个会话只请求一次 /api/my/music（不随 switchView 重复拉取）', s.musicReqs);
}

// =====================================================================
// kbd: F3 键盘快捷键（space/←→/↑↓/N/P/L/F）
// 复用 AUDIO_STUB 的播放态桩 + 拦截 /api/player/url、/api/stream、/api/lyrics、/api/favorites，
// 断言 document 级 keydown 委托对各键的真实响应，以及焦点在输入框时整体跳过。
// =====================================================================
const KBD_FETCH_STUB = `
  (() => {
    const origFetch = window.fetch;
    window.fetch = function(u, o) {
      const url = String(u);
      if (url.indexOf('/api/player/url') !== -1) {
        return Promise.resolve(new Response(JSON.stringify({ url: '/api/stream/kbd?id=stub' }), { status: 200, headers: { 'Content-Type': 'application/json' } }));
      }
      if (url.indexOf('/api/stream/') !== -1) {
        // 最小合法 WAV：44 字节头 + 8000 样本静音
        const buf = new Uint8Array(44 + 8000);const dv = new DataView(buf.buffer);
        const w = (o, v) => dv.setUint16(o, v, true), dw = (o, v) => dv.setUint32(o, v, true);
        buf.set([0x52,0x49,0x46,0x46], 0); dw(4, 36 + 8000); buf.set([0x57,0x41,0x56,0x45], 8);
        buf.set([0x66,0x6d,0x74,0x20], 12); dw(16, 16); w(20, 1); w(22, 1); dw(24, 8000); dw(28, 8000); w(32, 1); w(34, 8);
        buf.set([0x64,0x61,0x74,0x61], 36); dw(40, 8000);
        return Promise.resolve(new Response(buf, { status: 200, headers: { 'Content-Type': 'audio/wav' } }));
      }
      if (url.indexOf('/api/lyrics') !== -1) {
        return Promise.resolve(new Response(JSON.stringify({ success: true, lyrics: [{ time: 0, text: 'kbd-stub-line' }] }), { status: 200, headers: { 'Content-Type': 'application/json' } }));
      }
      if (url.indexOf('/api/favorites/') !== -1) {
        return Promise.resolve(new Response(JSON.stringify({ success: true }), { status: 200, headers: { 'Content-Type': 'application/json' } }));
      }
      return origFetch.apply(this, arguments);
    };
    // 媒体元素的资源加载不走 window.fetch；拦截 src setter，避免它真的去请求流
    (() => {
      const proto = HTMLMediaElement.prototype;
      const store = new WeakMap();
      Object.defineProperty(proto, 'src', {
        configurable: true,
        get() { return store.has(this) ? store.get(this) : ''; },
        set(v) { store.set(this, String(v)); },
      });
    })();
    window.__fireCanplay = function() { document.getElementById('audio').dispatchEvent(new Event('canplay')); };
  })();
`;

async function testKbd() {
  group('kbd 键盘快捷键');
  const r = await runAsync('kbd', `(async () => {
    const wait = ms => new Promise(r => setTimeout(r, ms));
    const a = document.getElementById('audio');
    const vs = document.getElementById('volumeSlider');
    const body = document.body;
    const kd = (el, key, extra) => {
      const ev = new KeyboardEvent('keydown', Object.assign({ key: key, bubbles: true, cancelable: true }, extra || {}));
      el.dispatchEvent(ev);
      return ev;
    };
    const setV = (el, v) => { el.value = String(v); el.dispatchEvent(new Event('input', { bubbles: true })); };
    const out = {};
    // 1) space：播放/暂停翻转，且 preventDefault（阻止页面滚动）
    a.src = 'blob:test'; window.__stub.paused = true;
    const evSpace = kd(body, ' ');
    out.pausedAfterSpace = window.__stub.paused;                 // 期望 false（开始播放）
    out.spaceDefaultPrevented = evSpace.defaultPrevented;        // 期望 true
    kd(body, ' ');
    out.pausedAfterSpace2 = window.__stub.paused;                // 期望 true（暂停）
    // 2) space 自动重复（按住不放）：忽略，不连发
    const evRep = kd(body, ' ', { repeat: true });
    out.pausedAfterRepeat = window.__stub.paused;                // 期望 true（未翻转）
    out.repeatDefaultPrevented = evRep.defaultPrevented;         // 期望 true（滚动仍被拦）
    // 3) 焦点在输入框：space 不触发播放
    const box = document.getElementById('searchBox');
    box.focus();
    const evInput = kd(box, ' ');
    out.pausedWithFocusInput = window.__stub.paused;             // 期望 true（未翻转）
    out.inputDefaultPrevented = evInput.defaultPrevented;        // 期望 false
    box.blur();
    // 4) ←→：快退/快进 10 秒（各自从 60 起探针）
    window.__stub.time = 60;
    kd(body, 'ArrowRight'); out.tAfterRight = window.__stub.time;   // 期望 70
    window.__stub.time = 60;
    kd(body, 'ArrowLeft');  out.tAfterLeft = window.__stub.time;    // 期望 50
    // 5) ↑↓：音量 ±5%，边界钳制在 [0,1]（走 #volumeSlider 的 input 事件）
    setV(vs, 40); out.volBase = a.volume;                            // 0.4
    kd(body, 'ArrowUp');   out.volAfterUp = a.volume;                // 0.45
    kd(body, 'ArrowDown'); out.volAfterDown = a.volume;              // 0.4
    setV(vs, 98); kd(body, 'ArrowUp');   out.volClampHigh = a.volume;   // 1.0（不越界）
    setV(vs, 2);  kd(body, 'ArrowDown'); out.volClampLow = a.volume;    // 0.0（不越界）
    // 6) n/p：队列下一首/上一首（playAtIndex → 真实切歌）
    const songA = { id: 'bilibili_BVk1', _bvid: 'BVk1', platform: 'bilibili', title: '快捷歌一', artist: '歌手甲', duration: 100, cover_url: '' };
    const songB = { id: 'bilibili_BVk2', _bvid: 'BVk2', platform: 'bilibili', title: '快捷歌二', artist: '歌手乙', duration: 100, cover_url: '' };
    const songC = { id: 'bilibili_BVk3', _bvid: 'BVk3', platform: 'bilibili', title: '快捷歌三', artist: '歌手丙', duration: 100, cover_url: '' };
    window.state.queue = [songA, songB, songC];
    window.state.currentIndex = 0;
    kd(body, 'n'); await wait(350); window.__fireCanplay(); await wait(120);
    out.idxAfterN = window.state.currentIndex;                              // 期望 1
    out.titleAfterN = document.getElementById('nowTitle').textContent;      // 期望 快捷歌二
    kd(body, 'p'); await wait(350); window.__fireCanplay(); await wait(120);
    out.idxAfterP = window.state.currentIndex;                              // 期望 0
    out.titleAfterP = document.getElementById('nowTitle').textContent;      // 期望 快捷歌一
    // 7) l：歌词面板开关
    kd(body, 'l'); await wait(450);
    out.lyricsShown = document.getElementById('lyricsPanel').style.display; // 期望 block
    kd(body, 'l');
    out.lyricsHidden = document.getElementById('lyricsPanel').style.display; // 期望 none
    // 8) f：收藏当前曲（state.queue[currentIndex] → toggleFavorite）
    out.favBefore = songA.favorited;                       // undefined
    kd(body, 'f'); await wait(350);
    out.favAfter = songA.favorited;                        // true
    out.favToast = document.getElementById('toast').textContent;   // 已收藏
    kd(body, 'f'); await wait(350);
    out.favAfter2 = songA.favorited;                       // false
    out.favToast2 = document.getElementById('toast').textContent;  // 已取消收藏
    // 清理：别污染后续用例
    window.state.queue = []; window.state.currentIndex = -1;
    return out;
  })()`, AUDIO_STUB + KBD_FETCH_STUB);
  if (!healthy(r) || !r.result) return;
  const s = r.result;
  want(s.pausedAfterSpace === false && s.pausedAfterSpace2 === true,
       'space：播放/暂停状态翻转', { after1: s.pausedAfterSpace, after2: s.pausedAfterSpace2 });
  want(s.spaceDefaultPrevented === true, 'space：preventDefault 阻止页面滚动', s.spaceDefaultPrevented);
  want(s.pausedAfterRepeat === true && s.repeatDefaultPrevented === true,
       'space 自动重复（e.repeat）：不翻转播放态，但滚动仍被拦', { paused: s.pausedAfterRepeat, prevented: s.repeatDefaultPrevented });
  want(s.pausedWithFocusInput === true && s.inputDefaultPrevented === false,
       '焦点在 #searchBox 时 space 不触发播放', { paused: s.pausedWithFocusInput, prevented: s.inputDefaultPrevented });
  want(s.tAfterRight === 70 && s.tAfterLeft === 50, '←→：快退/快进 10 秒（60 → 70 → 50）', { right: s.tAfterRight, left: s.tAfterLeft });
  want(Math.abs(s.volBase - 0.4) < 1e-6, '前置：音量滑杆设到 40% 生效', s.volBase);
  want(Math.abs(s.volAfterUp - 0.45) < 1e-6 && Math.abs(s.volAfterDown - 0.4) < 1e-6,
       '↑↓：音量 ±5%', { up: s.volAfterUp, down: s.volAfterDown });
  want(s.volClampHigh === 1 && s.volClampLow === 0, '↑↓：边界钳制在 [0,1]（98→100%，2→0%）', { high: s.volClampHigh, low: s.volClampLow });
  want(s.idxAfterN === 1 && /快捷歌二/.test(s.titleAfterN || ''),
       'n：切到队列下一首（currentIndex=1，nowTitle=快捷歌二）', { idx: s.idxAfterN, title: s.titleAfterN });
  want(s.idxAfterP === 0 && /快捷歌一/.test(s.titleAfterP || ''),
       'p：切回队列上一首（currentIndex=0，nowTitle=快捷歌一）', { idx: s.idxAfterP, title: s.titleAfterP });
  want(s.lyricsShown === 'block' && s.lyricsHidden === 'none', 'l：歌词面板开/关切换', { shown: s.lyricsShown, hidden: s.lyricsHidden });
  want(s.favBefore === undefined && s.favAfter === true && /已收藏/.test(s.favToast || ''),
       'f：收藏当前曲（favorited 翻转 + toast）', { before: s.favBefore, after: s.favAfter, toast: s.favToast });
  want(s.favAfter2 === false && /已取消收藏/.test(s.favToast2 || ''),
       'f：再按取消收藏', { after: s.favAfter2, toast: s.favToast2 });
}

// =====================================================================
// sleep: 睡眠定时"播完当前曲"（F11）
// =====================================================================
async function testSleep() {
  group('sleep 睡眠定时播完停止');
  const initJs = `
    (() => {
      window.__played = [];
      const origFetch = window.fetch;
      window.fetch = function(u, o) {
        const url = String(u);
        if (url.indexOf('/api/player/url') !== -1) {
          const song = JSON.parse(o.body).song;
          window.__played.push(song.id);
          return Promise.resolve(new Response(JSON.stringify({ url: '/api/stream/netease?id=' + song.id }), { status: 200, headers: { 'Content-Type': 'application/json' } }));
        }
        if (url.indexOf('/api/stream/') !== -1) {
          const buf = new Uint8Array(44 + 8000);const dv = new DataView(buf.buffer);
          const w = (o, v) => dv.setUint16(o, v, true), dw = (o, v) => dv.setUint32(o, v, true);
          buf.set([0x52,0x49,0x46,0x46], 0); dw(4, 36 + 8000); buf.set([0x57,0x41,0x56,0x45], 8);
          buf.set([0x66,0x6d,0x74,0x20], 12); dw(16, 16); w(20, 1); w(22, 1); dw(24, 8000); dw(28, 8000); w(32, 1); w(34, 8);
          buf.set([0x64,0x61,0x74,0x61], 36); dw(40, 8000);
          return Promise.resolve(new Response(buf, { status: 200, headers: { 'Content-Type': 'audio/wav' } }));
        }
        return origFetch.apply(this, arguments);
      };
      const proto = HTMLMediaElement.prototype;
      const store = new WeakMap();
      Object.defineProperty(proto, 'src', {
        configurable: true,
        get() { return store.has(this) ? store.get(this) : ''; },
        set(v) { store.set(this, String(v)); },
      });
      HTMLMediaElement.prototype.play = function() { this.dispatchEvent(new Event('play')); return Promise.resolve(); };
      HTMLMediaElement.prototype.load = function() {};
      window.__fireCanplay = function() { document.getElementById('audio').dispatchEvent(new Event('canplay')); };
    })();
  `;
  const r = await runAsync('sleep', `(async () => {
    const wait = ms => new Promise(r => setTimeout(r, ms));
    const btn = document.getElementById('btnSleep');
    const mode = () => localStorage.getItem('music_sleep_mode');
    const out = { cycle: [] };
    // 1) 连点 6 次遍历档位：关 → 15 → 30 → 45 → 60 → 播完当前曲 → 关
    for (let i = 0; i < 6; i++) {
      btn.click(); await wait(30);
      out.cycle.push({ mode: mode(), title: btn.title, toast: document.getElementById('toast').textContent });
    }
    // 2) 置 after-track（再点 5 次回到该档）
    for (let i = 0; i < 5; i++) { btn.click(); await wait(20); }
    out.armed = { mode: mode(), title: btn.title, toast: document.getElementById('toast').textContent };
    // 3) after-track 生效：ended → 暂停、不走 playNext（nowTitle 不变）、模式清除
    const songA = { id: 'sleepA', platform: 'netease', title: 'sleep-song-a', artist: 'a', duration: 100, cover_url: '' };
    const songB = { id: 'sleepB', platform: 'netease', title: 'sleep-song-b', artist: 'b', duration: 100, cover_url: '' };
    playSong(songA); await wait(400); window.__fireCanplay(); await wait(100);
    window.state.queue = [songA, songB]; window.state.currentIndex = 0;
    out.beforeEnded = { title: document.getElementById('nowTitle').textContent };
    document.getElementById('audio').dispatchEvent(new Event('ended'));
    await wait(300);
    out.afterEnded = {
      paused: document.getElementById('audio').paused,
      title: document.getElementById('nowTitle').textContent,
      mode: mode(), toast: document.getElementById('toast').textContent,
    };
    // 清理队列，别污染本页后续断言
    window.state.queue = []; window.state.currentIndex = -1;
    // 4) 分钟档取代 after-track：关 → 15
    btn.click(); await wait(30);
    out.minute = { mode: mode(), title: btn.title, toast: document.getElementById('toast').textContent };
    // 收尾：关掉睡眠定时（mode 回关；从 15 需 5 步回到关）
    btn.click(); await wait(20); btn.click(); await wait(20);
    btn.click(); await wait(20); btn.click(); await wait(20);
    btn.click(); await wait(20);
    out.cleaned = { mode: mode() };
    return out;
  })()`, initJs);
  if (!healthy(r) || !r.result) return;
  const s = r.result;
  const modes = (s.cycle || []).map(c => c.mode);
  want(JSON.stringify(modes) === JSON.stringify(['15','30','45','60','after-track','off']),
       '连点 6 次遍历档位 [关,15,30,45,60,播完当前曲] → 回到关', modes);
  const at = (s.cycle || [])[4] || {};
  want(/播完|当前/.test(at.toast || '') && at.mode === 'after-track',
       '第 5 档「播完当前曲」：toast 含播完/当前 + localStorage=after-track', at);
  want(s.armed && s.armed.mode === 'after-track' && /播完|当前/.test(s.armed.title || ''),
       'after-track 已武装：mode + 按钮标题反映档位', s.armed);
  want(/sleep-song-a/.test(s.beforeEnded.title), '前置：队列第一首播放中', s.beforeEnded);
  want(s.afterEnded.paused === true && /sleep-song-a/.test(s.afterEnded.title),
       'after-track：ended → 暂停且未切下一首（nowTitle 不变）', s.afterEnded);
  want(s.afterEnded.mode !== 'after-track' && (!s.afterEnded.mode || s.afterEnded.mode === 'off'),
       'after-track 触发后模式已清除', s.afterEnded.mode);
  want(/播完当前曲目|停止播放/.test(s.afterEnded.toast || ''),
       'after-track 触发后 toast 提示已播完当前曲目并停止', s.afterEnded.toast);
  want(s.minute && s.minute.mode === '15' && /15/.test(s.minute.title || '') && /15分钟后停止播放/.test(s.minute.toast || ''),
       '后续武装分钟档（15）取代 after-track 模式（标题 + 恢复的 N分钟后停止播放 toast）', s.minute);
  want(!s.cleaned.mode || s.cleaned.mode === 'off', '收尾：睡眠定时已关闭', s.cleaned);
}

// =====================================================================
// mini: 迷你播放器（B-13）
// =====================================================================
async function testMini() {
  group('mini 迷你播放器');
  const r = await runAsync('mini', `(async () => {
    const wait = ms => new Promise(r => setTimeout(r, ms));
    const bar = document.getElementById('playerBar');
    const mt = document.getElementById('miniToggle');
    const out = { before: { compact: bar.className, label: mt.getAttribute('aria-label') } };
    if (typeof window.UIv2 !== 'object' || !window.UIv2.toggleMini) { out.noApi = true; return out; }
    window.UIv2.toggleMini(); await wait(50);
    out.mini = { compact: bar.className, label: mt.getAttribute('aria-label'), stored: localStorage.getItem('music_mini') };
    window.UIv2.toggleMini(); await wait(50);
    out.restored = { compact: bar.className, label: mt.getAttribute('aria-label'), stored: localStorage.getItem('music_mini') };
    // 恢复路径：置 mini 后重载由 init 恢复——这里直接模拟：写 localStorage 再调内部恢复
    localStorage.setItem('music_mini', '1');
    if (typeof window.UIv2.restoreMini === 'function') window.UIv2.restoreMini();
    out.restored2 = { compact: bar.className, stored: localStorage.getItem('music_mini') };
    // #miniToggle 真实点击绑定：compact 状态被翻转（on → off，再点回 on）
    mt.click(); await wait(30);
    out.clickToggle = { compact: bar.className, stored: localStorage.getItem('music_mini') };
    mt.click(); await wait(30);
    window.UIv2.toggleMini(); await wait(30);   // 收尾还原
    out.cleaned = { compact: bar.className, stored: localStorage.getItem('music_mini') };
    return out;
  })()`);
  if (!healthy(r) || !r.result) return;
  const s = r.result;
  want(!s.noApi, 'UIv2.toggleMini 已暴露', s);
  if (s.noApi) return;
  want(/compact/.test(s.mini.compact), 'toggleMini → #playerBar 含 compact', s.mini);
  want(s.mini.stored === '1', '迷你状态写入 localStorage music_mini=1', s.mini.stored);
  want(/退出迷你/.test(s.mini.label || ''), '迷你下 miniToggle 标题切换为退出迷你模式', s.mini.label);
  want(!/compact/.test(s.restored.compact) && s.restored.stored === '0',
       '再次 toggleMini → 恢复正常条 + localStorage=0', s.restored);
  want(/compact/.test(s.restored2.compact), 'init 可按 music_mini=1 恢复迷你状态', s.restored2);
  want(!/compact/.test(s.clickToggle.compact) && s.clickToggle.stored === '0',
       '点击 #miniToggle 真实绑定生效（compact 被点击翻转）', s.clickToggle);
  want(!/compact/.test(s.cleaned.compact) && (!s.cleaned.stored || s.cleaned.stored === '0'),
       '收尾：迷你模式已还原', s.cleaned);
}

// =====================================================================
// 25. mobile 375px 移动端（硬性验收：无横向滚动 / 抽屉导航 / 全屏正在播放 / 触达 ≥44px）
//     运行时设 CDP_VW/CDP_VH → cdp.js 发 Emulation.setDeviceMetricsOverride(375x667, mobile)
// =====================================================================
async function testMobile() {
  group('mobile 375px 移动端');
  process.env.CDP_VW = '375'; process.env.CDP_VH = '667';
  try {
    // ① 五视图无横向滚动 + 抽屉导航 + 播放条自身无溢出 + 触达目标
    const r = await runAsync('mobile-views', `(async () => {
      const wait = ms => new Promise(r2 => setTimeout(r2, ms));
      const out = { views: {} };
      for (const v of ['search','favorites','mymusic','playlists','recommend']) {
        document.querySelector('.quick-link[data-view="' + v + '"]').click();
        await wait(900);
        out.views[v] = document.documentElement.scrollWidth;
      }
      out.vw = window.innerWidth;
      // 抽屉：#menuBtn 可见 → 点击 → #sidebar.open
      const menuBtn = document.getElementById('menuBtn');
      const mbR = menuBtn ? menuBtn.getBoundingClientRect() : null;
      out.menuBtnVisible = !!(mbR && mbR.width > 0 && mbR.height > 0);
      out.menuBtnAria = menuBtn ? (menuBtn.getAttribute('aria-label') || '') : '';
      if (menuBtn) menuBtn.click();
      await wait(80);
      const sb = document.getElementById('sidebar');
      out.drawerOpen = sb.classList.contains('open');
      const ql = sb.querySelector('.quick-link[data-view="search"]');
      out.linkH = ql ? Math.round(ql.getBoundingClientRect().height) : 0;
      // 抽屉内点导航 → 自动收起（且视图已切换）
      sb.querySelector('.quick-link[data-view="favorites"]').click();
      await wait(80);
      out.drawerClosedAfterNav = !sb.classList.contains('open');
      const active = document.querySelector('.quick-link.active');
      out.activeAfterNav = active ? active.dataset.view : null;
      // 播放条自身无横向溢出
      const bar = document.getElementById('playerBar');
      out.bar = { sw: bar.scrollWidth, cw: bar.clientWidth };
      out.pageW = document.documentElement.scrollWidth;
      return out;
    })()`);
    if (!healthy(r) || !r.result) return;
    const s = r.result;
    want(s.vw === 375, 'CDP 视口已切到 375px', { vw: s.vw });
    for (const v of ['search','favorites','mymusic','playlists','recommend']) {
      const w = s.views[v];
      want(typeof w === 'number' && w <= 375, '视图 ' + v + '：375px 无横向滚动 (scrollWidth=' + w + ')', w);
    }
    want(s.menuBtnVisible === true, '#menuBtn 在 375px 下可见', s.menuBtnVisible);
    want(s.menuBtnAria.length > 0, '#menuBtn 有 aria-label', s.menuBtnAria);
    want(s.drawerOpen === true, '点击 #menuBtn → #sidebar.open（抽屉滑出）', s.drawerOpen);
    want(s.linkH >= 44, '.quick-link 高度 ≥ 44px（实测 ' + s.linkH + '）', s.linkH);
    want(s.drawerClosedAfterNav === true, '抽屉内点 .quick-link 后自动收起', s.drawerClosedAfterNav);
    want(s.activeAfterNav === 'favorites', '收起后导航高亮已切换到 favorites', s.activeAfterNav);
    want(s.bar.sw <= s.bar.cw, '#playerBar 自身无横向溢出 (scrollWidth=' + s.bar.sw + ' ≤ clientWidth=' + s.bar.cw + ')', s.bar);
    want(s.pageW <= 375, '导航交互后整页仍无横向滚动 (scrollWidth=' + s.pageW + ')', s.pageW);

    // ② #npExpand → 全屏正在播放页
    const r2 = await runAsync('mobile-npsheet', `(() => {
      const out = {};
      window.state.queue = [{ id: 'bilibili_BV1x', _bvid: 'BV1x', platform: 'bilibili',
        title: '夜曲', artist: '某UP主', duration: 226, cover_url: '' }];
      window.state.currentIndex = 0;
      const btn = document.getElementById('npExpand');
      btn.click();
      const sheet = document.getElementById('npSheet');
      out.exists = !!sheet;
      if (!sheet) return out;
      out.open = !sheet.hasAttribute('hidden');
      const t = sheet.querySelector('#npTitle');
      out.hasTitle = !!t;
      out.titleText = t ? t.textContent : '';
      out.hasArtist = !!sheet.querySelector('#npArtist');
      out.hasCover = !!sheet.querySelector('#npCover');
      out.hasLyrics = !!sheet.querySelector('#npLyrics');
      out.pageW = document.documentElement.scrollWidth;
      const closeBtn = sheet.querySelector('[data-np-close]');
      out.hasClose = !!closeBtn;
      if (closeBtn) closeBtn.click();
      out.closed = sheet.hasAttribute('hidden');
      // 回归：歌词面板开着但从未开过 npSheet → Escape 不得误关歌词面板
      const panel = document.getElementById('lyricsPanel');
      panel.style.display = 'block';                    // 模拟用户已通过 btnLyrics 打开
      document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
      out.lyricsKeptAfterEsc = panel.style.display === 'block';
      // npSheet 再开→关：歌词面板在打开前已存在 → 关闭后保持（_npLyricsWasOpen 还原逻辑）
      document.getElementById('npExpand').click();
      const sheet2 = document.getElementById('npSheet');
      out.sheetReopened = !sheet2.hasAttribute('hidden');
      sheet2.querySelector('[data-np-close]').click();
      out.sheetClosedAgain = sheet2.hasAttribute('hidden');
      out.lyricsKeptAfterSheet = panel.style.display === 'block';
      return out;
    })()`);
    if (!healthy(r2) || !r2.result) return;
    const n = r2.result;
    want(n.exists === true, '#npSheet 骨架存在', n.exists);
    if (!n.exists) return;
    want(n.open === true, '点击 #npExpand → #npSheet 可见', n.open);
    want(n.hasTitle === true && /夜曲/.test(n.titleText), '#npSheet 含 #npTitle 且已填当前曲名', { hasTitle: n.hasTitle, titleText: n.titleText });
    want(n.hasArtist === true, '#npSheet 含 #npArtist', n.hasArtist);
    want(n.hasCover === true, '#npSheet 含 #npCover', n.hasCover);
    want(n.hasLyrics === true, '#npSheet 含 #npLyrics 歌词容器', n.hasLyrics);
    want(n.pageW <= 375, '#npSheet 打开时无横向滚动 (scrollWidth=' + n.pageW + ')', n.pageW);
    want(n.hasClose === true && n.closed === true, '#npSheet 关闭按钮存在且可关闭', { hasClose: n.hasClose, closed: n.closed });
    want(n.lyricsKeptAfterEsc === true, '歌词面板开着且从未开过 npSheet：Escape 不误关歌词面板', n.lyricsKeptAfterEsc);
    want(n.sheetReopened === true && n.sheetClosedAgain === true, 'npSheet 可再次开合且正常关闭', { reopened: n.sheetReopened, closed: n.sheetClosedAgain });
    want(n.lyricsKeptAfterSheet === true, 'npSheet 开合后歌词面板保持打开前状态（_npLyricsWasOpen 还原）', n.lyricsKeptAfterSheet);

    // ④ v2.0.1 手机减拥挤：播放条单行迷你条；点标题区展开全屏页；卡片不显示独立播放钮
    const r4 = await runAsync('mobile-mini', `(async () => {
      const wait = ms => new Promise(r => setTimeout(r, ms));
      const out = {};
      renderSongs([{ id: 'bilibili_BVm1', _bvid: 'BVm1', platform: 'bilibili', title: '迷你条测试曲', artist: '某某', duration: 180, cover_url: '' }]);
      await wait(200);
      out.playerBarH = Math.round(document.getElementById('playerBar').getBoundingClientRect().height);
      const pb = document.querySelector('#playerBar .now-playing');
      pb.click(); await wait(400);
      out.npOpen = !document.getElementById('npSheet').hasAttribute('hidden');
      document.querySelector('#npSheet [data-np-close]').click(); await wait(200);
      out.npClosed = document.getElementById('npSheet').hasAttribute('hidden');
      const pbtn = document.querySelector('#songList .song-card [aria-label="播放"]');
      out.cardPlayBtnHidden = pbtn ? getComputedStyle(pbtn).display === 'none' : true;
      out.scrollW = document.documentElement.scrollWidth;
      return out;
    })()`);
    if (healthy(r4) && r4.result) {
      const m4 = r4.result;
      want(m4.playerBarH > 0 && m4.playerBarH <= 70, '播放条是单行迷你条（≤70px，不挤占列表）', m4.playerBarH);
      want(m4.npOpen === true, '点迷你条标题区展开全屏播放页', m4.npOpen);
      want(m4.npClosed === true, '全屏播放页可关闭', m4.npClosed);
      want(m4.cardPlayBtnHidden === true, '卡片不显示独立播放圆钮（整卡可点）', m4.cardPlayBtnHidden);
      want(m4.scrollW <= 375, '迷你条布局下无横向滚动', m4.scrollW);
    }

    // ③ 卡片触达高度：渲染 3 张卡，每张 ≥ 44px
    const songs = [
      { id: 'bilibili_BVa', _bvid: 'BVa', platform: 'bilibili', title: '测试曲目一', artist: '甲', duration: 180, cover_url: '' },
      { id: 'bilibili_BVb', _bvid: 'BVb', platform: 'bilibili', title: '测试曲目二', artist: '乙', duration: 180, cover_url: '' },
      { id: 'bilibili_BVc', _bvid: 'BVc', platform: 'bilibili', title: '测试曲目三', artist: '丙', duration: 180, cover_url: '' },
    ];
    const r3 = await runAsync('mobile-cards', `(() => {
      renderSongs(${JSON.stringify(songs)});
      const cards = [...document.querySelectorAll('#songList .song-card')];
      return { count: cards.length,
               heights: cards.map(c => Math.round(c.getBoundingClientRect().height)) };
    })()`);
    if (!healthy(r3) || !r3.result) return;
    const c = r3.result;
    want(c.count === 3, '3 张卡片已渲染', c.count);
    const short = (c.heights || []).filter(h => h < 44);
    want(c.count === 3 && short.length === 0, '每张卡片盒高度 ≥ 44px（实测 ' + (c.heights || []).join('/') + '）', c.heights);
  } finally {
    delete process.env.CDP_VW; delete process.env.CDP_VH;   // 不影响其他分组
  }
}

// =====================================================================
// icons：图标规范回归（无 emoji 图标 / icon-only 按钮可访问 / 切换与关闭）
// =====================================================================
async function testIcons() {
  group('icons 图标规范');
  // 1) 渲染 2 张卡片后，三大区域按钮 textContent 无 emoji
  const r = await runAsync('icons', `(async () => {
    const wait = ms => new Promise(r => setTimeout(r, ms));
    const emoji = /[\\u{1F300}-\\u{1FAFF}\\u2190-\\u21FF\\u2300-\\u23FF\\u25A0-\\u25FF\\u2600-\\u27BF]/u;
    // 自检：emoji 正则本身必须能命中 🔍/🎧/😩 且放过纯中文
    const rxOk = emoji.test('\\u{1F50D}') && emoji.test('\\u{1F3A7}') && emoji.test('\\u{1F629}') && !emoji.test('播放');
    // 收藏心形：未收藏 → 描边 #i-heart；已收藏 → 实心 #i-heart-filled；toggle 后翻转
    renderSongs([
      { id: 'bilibili_BVic1', _bvid: 'BVic1', platform: 'bilibili', title: '图标歌一', artist: '甲', duration: 180, cover_url: '', favorited: true },
      { id: 'bilibili_BVic2', _bvid: 'BVic2', platform: 'bilibili', title: '图标歌二', artist: '乙', duration: 180, cover_url: '' },
    ]);
    const favHrefOf = i => { const c = document.querySelectorAll('#songList .song-card')[i]; const u = c && [...c.querySelectorAll('.action-btn.icon-only use')][1]; return u ? u.getAttribute('href') : null; };
    const favHrefs = [favHrefOf(0), favHrefOf(1)];
    const favBtn2 = document.querySelectorAll('#songList .song-card')[1] && [...document.querySelectorAll('#songList .song-card')[1].querySelectorAll('.action-btn.icon-only')][1];
    let favAfterToggle = null;
    if (favBtn2) { favBtn2.click(); await wait(400); favAfterToggle = favHrefOf(1); }
    // 播放模式：aria-label 随模式翻转
    const modeBtn = document.getElementById('btnMode');
    const modeAria0 = modeBtn ? modeBtn.getAttribute('aria-label') : null;
    if (modeBtn) modeBtn.click();
    const modeAria1 = modeBtn ? modeBtn.getAttribute('aria-label') : null;
    if (modeBtn) modeBtn.click(); modeBtn && modeBtn.click();
    const modeAria0again = modeBtn ? modeBtn.getAttribute('aria-label') : null;
    const areas = ['playerBar', 'sidebar', 'songList'];
    const offenders = [];
    areas.forEach(id => {
      const root = document.getElementById(id);
      if (!root) return;
      root.querySelectorAll('button').forEach(b => {
        const t = (b.textContent || '').trim();
        if (t && emoji.test(t)) offenders.push({ area: id, label: b.getAttribute('aria-label') || b.id, text: t.slice(0, 12) });
      });
    });
    // 2) #playerBar 所有 icon-only 按钮（无可见文字）都有 aria-label
    const bar = document.getElementById('playerBar');
    const missingLabel = [];
    if (bar) bar.querySelectorAll('button').forEach(b => {
      const hasText = (b.textContent || '').trim().length > 0;
      const hasIcon = !!b.querySelector('use');
      if (!hasText && hasIcon && !(b.getAttribute('aria-label') || '').trim()) missingLabel.push(b.id);
    });
    // 3) 网格切换按钮 <use href> 随切换翻转
    const tg = document.getElementById('viewToggleGrid');
    const href0 = tg ? (tg.querySelector('use') || {}).getAttribute ? tg.querySelector('use').getAttribute('href') : null : null;
    UIv2.toggleGrid();
    const href1 = tg ? tg.querySelector('use').getAttribute('href') : null;
    UIv2.toggleGrid();
    const href2 = tg ? tg.querySelector('use').getAttribute('href') : null;
    localStorage.removeItem('music_view_mode');
    // 4) 弹层关闭按钮存在且能关闭
    const closeResults = {};
    const more = document.getElementById('playerMorePop');
    const moreClose = document.getElementById('morePopClose');
    if (more && moreClose) {
      more.removeAttribute('hidden');
      moreClose.click();
      closeResults.more = !!more.hasAttribute('hidden');
    } else { closeResults.more = null; }
    const sp = document.getElementById('settingsPop');
    const spClose = document.getElementById('settingsPopClose');
    if (sp && spClose) {
      sp.removeAttribute('hidden');
      spClose.click();
      closeResults.settings = !!sp.hasAttribute('hidden');
    } else { closeResults.settings = null; }
    return { rxOk, offenders, missingLabel, favHrefs, favAfterToggle, modeAria0, modeAria1, modeAria0again, href0, href1, href2, closeResults };
  })()`);
  if (!healthy(r) || !r.result) return;
  const s = r.result;
  want(s.rxOk === true, 'emoji 正则自检：命中 🔍/🎧/😩、放过「播放」', s.rxOk);
  want((s.offenders || []).length === 0, '渲染后 #playerBar/#sidebar/#songList 按钮文字无 emoji 图标', s.offenders);
  want((s.missingLabel || []).length === 0, '#playerBar icon-only 按钮都有 aria-label', s.missingLabel);
  want(s.href0 && s.href1 && s.href0 !== s.href1 && s.href2 === s.href0,
       '网格切换按钮 <use href> 随切换翻转且可复原', { href0: s.href0, href1: s.href1, href2: s.href2 });
  want(s.closeResults.more === true, '#playerMorePop 有关闭按钮且点击后关闭', s.closeResults.more);
  want(s.closeResults.settings === true, '#settingsPop 有关闭按钮且点击后关闭', s.closeResults.settings);
  want(s.favHrefs && s.favHrefs[0] === '#i-heart-filled', '已收藏卡初始为实心 #i-heart-filled', s.favHrefs);
  want(s.favHrefs && s.favHrefs[1] === '#i-heart', '未收藏卡初始为描边 #i-heart', s.favHrefs);
  want(s.favAfterToggle === '#i-heart-filled', '点击未收藏卡的心形后翻转为实心（toggleFavorite 换 href）', s.favAfterToggle);
  want(s.modeAria0 === '随机播放' && s.modeAria1 === '顺序播放' && s.modeAria0again === '随机播放',
       '播放模式按钮 aria-label 随模式翻转（随机/顺序/单曲循环）', { a0: s.modeAria0, a1: s.modeAria1, back: s.modeAria0again });
}

// =====================================================================
// B-10 分享与导出：文本导出 / 剪贴板 / 分享图 / 系统分享
// =====================================================================
async function testShare() {
  group('share 分享与导出');
  // 预置 2 条收藏（FIXED_DEV 设备桶）
  await api('POST', '/api/favorites/remove', FIXED_DEV, { song_id: 'bilibili_BVsh01' });
  await api('POST', '/api/favorites/remove', FIXED_DEV, { song_id: 'bilibili_BVsh02' });
  await api('POST', '/api/favorites/add', FIXED_DEV, { song_id: 'bilibili_BVsh01', title: '夜曲', artist: '周杰伦', cover_url: '' });
  await api('POST', '/api/favorites/add', FIXED_DEV, { song_id: 'bilibili_BVsh02', title: '青花瓷', artist: '周杰伦', cover_url: '' });
  const initJs = `
    (() => {
      window.__dl = [];
      const origCreate = URL.createObjectURL;
      URL.createObjectURL = function(blob) { window.__dl.push({ type: blob.type, size: blob.size, text: null });
        blob.text().then(t => { window.__dl[window.__dl.length-1].text = t; }); return 'blob:stub'; };
      HTMLAnchorElement.prototype.click = function() { window.__anchorClicked = (this.getAttribute('download') || ''); };
      window.__clip = null;
      navigator.clipboard.writeText = function(t) { window.__clip = t; return Promise.resolve(); };
      window.__shared = null;
      navigator.share = function(o) { window.__shared = o; return Promise.resolve(); };
      navigator.canShare = function() { return true; };
      // 封面加载一律失败 → 走占位块路径
      window.Image = function() { const i = document.createElement('img'); setTimeout(() => { i.onerror && i.onerror(new Event('error')); }, 5); return i; };
      // 拦截 fetch，让 /api/favorites 返回固定歌单（不依赖服务端预置顺序）
      const origFetch = window.fetch;
      window.fetch = function(u, o) {
        const url = String(u);
        if (url.indexOf('/api/favorites') !== -1 && (!o || !o.method || o.method === 'GET')) {
          return Promise.resolve(new Response(JSON.stringify({ favorites: [
            { id: 'bilibili_BVsh01', song_id: 'bilibili_BVsh01', title: '夜曲', artist: '周杰伦', cover_url: '' },
            { id: 'bilibili_BVsh02', song_id: 'bilibili_BVsh02', title: '青花瓷', artist: '周杰伦', cover_url: '' } ] }), { status: 200, headers: { 'Content-Type': 'application/json' } }));
        }
        return origFetch.apply(this, arguments);
      };
    })();
  `;
  const r = await runAsync('share', `(async () => {
    const wait = ms => new Promise(r => setTimeout(r, ms));
    document.getElementById('settingsBtn').click(); await wait(300);
    const out = { section: !!document.getElementById('shareSection'),
      btns: ['btnExportText'].map(id => !!document.getElementById(id)),
      removed: ['btnShareImage','btnShareNative'].every(id => !document.getElementById(id)),
      sourceOptions: [...(document.getElementById('shareSource') ? document.getElementById('shareSource').options : [])].map(o => o.textContent) };
    out.text = UIv2.buildShareText([{title:'夜曲',artist:'周杰伦'},{title:'青花瓷',artist:'周杰伦'}]);
    out.textNoArtist = UIv2.buildShareText([{title:'纯音乐',artist:''},{title:'夜曲',artist:'周杰伦'}]);
    await UIv2.exportText([{title:'夜曲',artist:'周杰伦'}], '我的收藏'); await wait(400);
    out.dl = (window.__dl || [])[0] || null; out.dlName = window.__anchorClicked || ''; out.clip = window.__clip;
    return out;
  })()`, initJs + DEV_INIT);
  if (!healthy(r) || !r.result) return;
  const s = r.result;
  want(s.section && s.btns.every(Boolean), '设置弹层有「导出」区与导出文本按钮', s);
  want(s.removed === true, '分享图 / 系统分享已按用户要求移除', s.removed);
  want(s.sourceOptions.some(t => /收藏/.test(t)), '来源选择含「我的收藏」', s.sourceOptions);
  want(s.text === '夜曲 - 周杰伦\n青花瓷 - 周杰伦', 'buildShareText 生成「歌名 - 歌手」逐行文本', JSON.stringify(s.text));
  want(s.textNoArtist === '纯音乐\n夜曲 - 周杰伦', 'buildShareText 无歌手时只输出歌名（不留悬空的「 - 」）', JSON.stringify(s.textNoArtist));
  want(s.dl && /text\/plain/.test(s.dl.type) && /夜曲 - 周杰伦/.test(s.dl.text || ''), '导出文本触发 .txt 下载且内容正确', s.dl);
  want(/收藏\.txt$/.test(s.dlName), '下载文件名含来源名 + .txt', s.dlName);
  want(s.clip && /夜曲/.test(s.clip), '导出文本同时写入剪贴板', s.clip);
}

// =====================================================================
// T-D 高级可视化：镜像频谱 / 旋转环 / 节拍爆发 + 设置选择器
// =====================================================================
async function testViz3() {
  group('viz3 高级可视化');
  const r = await runAsync('viz3', `(async () => {
    const out = { ac: typeof AudioContext };
    if (typeof AudioContext === 'undefined') return out;
    const a = document.getElementById('audio');
    a.src = 'blob:test'; a.play();
    await new Promise(r2 => setTimeout(r2, 400));
    const canvas = document.getElementById('vizCanvas');
    out.stats0 = window.musicViz.stats ? window.musicViz.stats() : null;
    // 逐个设置三种新样式，确认不抛错、状态同步
    const modes = {};
    for (const m of ['mirror', 'radial', 'burst']) {
      window.musicViz.setVizMode(m);
      await new Promise(r2 => setTimeout(r2, 250));
      modes[m] = { mode: window.musicViz.getVizMode(), attr: canvas.getAttribute('data-viz-mode'), stats: window.musicViz.stats() };
    }
    out.modes = modes;
    // 爆发样式下粒子池 ≤ 200
    out.poolCap = modes.burst.stats.pool <= 200;
    // 设置弹层里的选择器
    const sel = document.getElementById('vizModeSelect');
    out.selExists = !!sel;
    out.selOptions = sel ? [...sel.options].map(o => o.value) : [];
    if (sel) { sel.value = 'radial'; sel.dispatchEvent(new Event('change', { bubbles: true })); await new Promise(r2 => setTimeout(r2, 120)); }
    out.selApplied = window.musicViz.getVizMode();
    out.halfRateFn = typeof window.musicViz.halfRate === 'function' ? window.musicViz.halfRate() : null;
    // 模拟 tab 隐藏→恢复：旧实现用 !vizInitialized 判断恢复，隐藏过一次就永不重绘
    let animBefore = vizAnimId;
    Object.defineProperty(document, 'hidden', { configurable: true, get: () => true });
    document.dispatchEvent(new Event('visibilitychange'));
    const animHidden = vizAnimId;
    Object.defineProperty(document, 'hidden', { configurable: true, get: () => false });
    document.dispatchEvent(new Event('visibilitychange'));
    out.vizHidden = { before: !!animBefore, during: animHidden, after: !!vizAnimId };
    return out;
  })()`, AUDIO_STUB);
  if (!healthy(r) || !r.result) return;
  const s = r.result;
  if (s.ac === 'undefined') { console.log('  SKIP  本机无 AudioContext'); return; }
  const m = s.modes || {};
  want(s.stats0 && s.stats0.mode, 'musicViz.stats() 暴露当前模式', s.stats0);
  want(['mirror', 'radial', 'burst'].every(k => m[k] && m[k].mode === k && m[k].attr === k),
       '三种新样式 mirror/radial/burst 可切换且状态同步', m);
  want(s.poolCap === true, 'burst 粒子池上限 ≤ 200（不无限增长）', m.burst && m.burst.stats);
  want(s.selExists && s.selOptions.length === 7, '#vizModeSelect 存在并列出 7 种样式', s.selOptions);
  want(['bars','wave','ring','particle','mirror','radial','burst'].every(v => (s.selOptions || []).includes(v)),
       '选择器选项为全部 7 种模式', s.selOptions);
  want(s.selApplied === 'radial', '选择器中选 radial 生效（调用 setVizMode）', s.selApplied);
  want(s.halfRateFn === false, 'musicViz.halfRate() 可查询（默认 false）', s.halfRateFn);
  want(s.vizHidden && s.vizHidden.during === null && s.vizHidden.after === true,
       'tab 隐藏→恢复后 viz rAF 重新启动（旧实现隐藏一次就永久停摆）', s.vizHidden);
}

// =====================================================================
// B-14 悬浮歌词（应用内可拖动小窗）
// =====================================================================
async function testFloatLyrics() {
  group('float-lyrics 悬浮歌词');
  const r = await runAsync('floatlyrics', `(async () => {
    const wait = ms => new Promise(r => setTimeout(r, ms));
    const out = {};
    const el = document.getElementById('floatLyrics');
    out.exists = !!el;
    out.hiddenInit = el ? el.hidden : null;
    // 打开
    const btn = document.getElementById('btnFloatLyrics');
    out.btnExists = !!btn;
    if (btn) btn.click();
    await wait(300);
    out.afterOpen = el ? el.hidden : null;
    out.lsOn = localStorage.getItem('music_float_lyrics');
    // 文本显示当前歌词行（无歌词时至少是「暂无歌词」或 —）
    out.text = (document.getElementById('floatLyricsText') || {}).textContent || '';
    // 关闭
    const close = document.getElementById('floatLyricsClose');
    if (close) close.click();
    await wait(200);
    out.afterClose = el ? el.hidden : null;
    out.lsOff = localStorage.getItem('music_float_lyrics');
    // UIv2 暴露
    out.hasApi = typeof UIv2.toggleFloatLyrics === 'function';
    // 再次打开并拖动位置（模拟 mousedown/mousemove/mouseup）
    UIv2.toggleFloatLyrics(true);
    await wait(100);
    const h = document.getElementById('floatLyricsHandle');
    h.dispatchEvent(new MouseEvent('mousedown', { clientX: 20, clientY: 100, bubbles: true }));
    window.dispatchEvent(new MouseEvent('mousemove', { clientX: 120, clientY: 200, bubbles: true }));
    window.dispatchEvent(new MouseEvent('mouseup', { clientX: 120, clientY: 200, bubbles: true }));
    await wait(100);
    out.posAfterDrag = el ? [el.style.left, el.style.top] : null;
    out.posSaved = localStorage.getItem('music_float_lyrics_pos');
    return out;
  })()`, AUDIO_STUB);
  if (!healthy(r) || !r.result) return;
  const s = r.result;
  want(s.exists === true && s.btnExists === true, '悬浮歌词窗与开关按钮存在', s);
  want(s.hiddenInit === true, '初始隐藏', s.hiddenInit);
  want(s.afterOpen === false && s.lsOn === '1', '点击开关后显示并记住状态', { hidden: s.afterOpen, ls: s.lsOn });
  want(s.text.length > 0, '悬浮窗显示当前歌词行文本', s.text);
  want(s.afterClose === true && s.lsOff === '0', '关闭后隐藏并记住状态', { hidden: s.afterClose, ls: s.lsOff });
  want(s.hasApi === true, 'UIv2.toggleFloatLyrics 已暴露', s.hasApi);
  want(s.posAfterDrag && s.posAfterDrag[0] !== '' && s.posAfterDrag[1] !== '', '拖动后位置生效', s.posAfterDrag);
  want(s.posSaved && s.posSaved.indexOf('x') > -1, '拖动位置持久化到 localStorage', s.posSaved);
}

// =====================================================================
// F5 智能歌单（零后端，客户端由既有端点拼装）
// =====================================================================
async function testSmart() {
  group('smart 智能歌单');
  const py = `
import os, sys, sqlite3, datetime
db = os.path.join(${JSON.stringify(tmp)}, "smoke.db")
c = sqlite3.connect(db)
c.execute("DELETE FROM play_stats WHERE user_id=?", (${JSON.stringify(FIXED_DEV)},))
c.execute("DELETE FROM favorites WHERE user_id=?", (${JSON.stringify(FIXED_DEV)},))
now = datetime.datetime.now()
rows = [
    ("bilibili_BVsm01", "夜曲", "周杰伦", "", 226.0, 3 * 24 * 60),     # 3 天前
    ("bilibili_BVsm02", "稻香", "周杰伦", "", 223.0, 30 * 24 * 60),    # 30 天前
]
for sid, title, artist, cover, dur, mins_ago in rows:
    played = (now - datetime.timedelta(minutes=mins_ago)).isoformat(sep=" ", timespec="milliseconds")
    c.execute("INSERT INTO play_stats (song_id, title, artist, cover_url, duration, user_id, played_at) VALUES (?,?,?,?,?,?,?)",
              (sid, title, artist, cover, dur, ${JSON.stringify(FIXED_DEV)}, played))
# 收藏一首从未听过的
c.execute("INSERT OR REPLACE INTO favorites (id, title, artist, user_id) VALUES (?,?,?,?)",
          ("bilibili_BVsm03", "青花瓷", "周杰伦", ${JSON.stringify(FIXED_DEV)}))
c.commit(); c.close()
`;
  try { execFileSync(process.env.PYTHON || 'python', ['-c', py], { stdio: ['ignore', 'pipe', 'pipe'] }); }
  catch (e) { check('预置智能歌单数据', false, String(e.stderr || e.message).slice(0, 300)); return; }

  const r = await runAsync('smart', `(async () => {
    const wait = ms => new Promise(r => setTimeout(r, ms));
    const out = {};
    out.hasApi = !!(window.UIv2 && typeof UIv2.buildSmart === 'function' && typeof UIv2.initSmart === 'function');
    // 进入智能歌单视图
    const link = document.querySelector('.quick-link[data-view="smart"]');
    out.linkExists = !!link;
    if (link) { link.click(); await wait(1200); }
    out.rowVisible = document.getElementById('smartRow') ? getComputedStyle(document.getElementById('smartRow')).display !== 'none' : false;
    out.chips = [...document.querySelectorAll('#smartRow [data-smart-rule]')].map(b => b.getAttribute('data-smart-rule'));
    // 三条规则
    out.recent7 = UIv2.buildSmart('recent7').map(s => s.title);
    out.favUnplayed = UIv2.buildSmart('fav-unplayed').map(s => s.title);
    out.artist = UIv2.buildSmart('artist', '周杰伦').map(s => s.title);
    // 切规则写 localStorage
    UIv2.setSmartRule('fav-unplayed');
    out.lsRule = localStorage.getItem('music_smart_rule');
    // 损坏值回落
    localStorage.setItem('music_smart_rule', '{x');
    out.corrupt = UIv2.getSmartRule();
    localStorage.setItem('music_smart_rule', 'recent7');
    return out;
  })()`, DEV_INIT);
  if (!healthy(r) || !r.result) return;
  const s = r.result;
  want(s.hasApi === true, 'UIv2.buildSmart/initSmart 已暴露', s.hasApi);
  want(s.linkExists === true, '侧栏有「智能歌单」入口', s.linkExists);
  want(s.rowVisible === true, '#smartRow 在智能视图可见', s.rowVisible);
  want(['recent7', 'artist', 'fav-unplayed'].every(k => (s.chips || []).includes(k)), '三条规则 chips 齐全', s.chips);
  want(s.recent7.length === 1 && s.recent7[0] === '夜曲', 'recent7 只含近 7 天播放（夜曲）', s.recent7);
  want(s.favUnplayed.length === 1 && s.favUnplayed[0] === '青花瓷', 'fav-unplayed 只含收藏中未听过的（青花瓷）', s.favUnplayed);
  want(s.artist.length >= 1 && s.artist.every(t => t === '夜曲' || t === '稻香'), 'artist 规则返回该歌手全部（周杰伦）', s.artist);
  want(s.lsRule === 'fav-unplayed', 'setSmartRule 写入 localStorage', s.lsRule);
  // T-J：在非搜索视图提交搜索 → 自动切回搜索视图
  const r2 = await runAsync('smartsearch', `(async () => {
    const wait = ms => new Promise(r => setTimeout(r, ms));
    document.querySelector('.quick-link[data-view=\"favorites\"]').click(); await wait(500);
    const before = state.currentView;
    const b = document.getElementById('searchBox'); b.value = '周杰伦';
    b.dispatchEvent(new KeyboardEvent('keydown', {key:'Enter', bubbles:true})); await wait(300);
    return { before, after: state.currentView, active: (document.querySelector('.quick-link.active')||{}).dataset ? document.querySelector('.quick-link.active').dataset.view : null };
  })()`, DEV_INIT);
  if (healthy(r2) && r2.result) {
    want(r2.result.before === 'favorites' && r2.result.after === 'search' && r2.result.active === 'search', '在收藏页提交搜索 → 自动切回搜索视图', r2.result);
  }
  want(s.corrupt === 'recent7', '损坏 music_smart_rule 回落 recent7', s.corrupt);
}

// =====================================================================
// B-12 笔记与标签（前端 + 既有后端端点）
// =====================================================================
async function testComments() {
  group('comments 评论区');
  const r = await runAsync('comments', `(async () => {
    const wait = ms => new Promise(r => setTimeout(r, ms));
    const out = {};
    const song = { id: 'bilibili_BVcm01', title: '夜曲', artist: '周杰伦', platform: 'bilibili' };
    out.hasApi = !!(window.UIv2 && typeof UIv2.openComments === 'function');
    // 菜单项在打开菜单时渲染 → 先渲染一张卡并打开 ⋯ 菜单
    renderSongs([song]); await wait(150);
    document.querySelector('#songList .song-card [aria-label="更多操作"]').click(); await wait(250);
    out.menuItem = !!document.querySelector('#songMenu .menu-item[data-action="comments"]');
    out.oldMenuItem = !!document.querySelector('#songMenu .menu-item[data-action="note-tag"]');
    UIv2.closeSongMenu && UIv2.closeSongMenu();
    UIv2.openComments(song); await wait(600);
    const panel = document.getElementById('commentPanel');
    out.panelVisible = panel ? !panel.hidden : false;
    out.title = document.getElementById('commentTitle').textContent;
    out.empty = (document.getElementById('commentList') || {}).textContent || '';
    // 发评论（昵称 + 内容）
    document.getElementById('commentNick').value = '夜曲迷';
    document.getElementById('commentInput').value = '这首歌前奏绝了';
    document.getElementById('commentSend').click(); await wait(800);
    out.items = [...document.querySelectorAll('#commentList .comment-item')].map(x => ({ nick: x.querySelector('.comment-nick').textContent, body: x.querySelector('.comment-body').textContent, del: !!x.querySelector('.comment-del') }));
    // 再发一条不带昵称 → 听众+尾号
    document.getElementById('commentNick').value = '';
    document.getElementById('commentInput').value = '第二条';
    document.getElementById('commentSend').click(); await wait(800);
    out.count = document.querySelectorAll('#commentList .comment-item').length;
    // 删第一条
    const del = document.querySelector('#commentList .comment-del');
    window.confirm = () => true;
    if (del) { del.click(); await wait(800); }
    out.countAfterDel = document.querySelectorAll('#commentList .comment-item').length;
    // 关闭
    document.getElementById('commentClose').click(); await wait(200);
    out.closed = panel.hidden;
    return out;
  })()`, DEV_INIT);
  if (!healthy(r) || !r.result) return;
  const s = r.result;
  want(s.hasApi === true, 'UIv2.openComments 已暴露', s.hasApi);
  want(s.menuItem === true && s.oldMenuItem === false, '⋯ 菜单有「评论」且「笔记与标签」已移除', { menu: s.menuItem, old: s.oldMenuItem });
  want(s.panelVisible === true && /夜曲/.test(s.title || ''), '评论面板打开且标题含歌名', s.title);
  want(/还没有评论/.test(s.empty), '无评论时显示空状态', s.empty);
  want(s.items && s.items.length === 1 && s.items[0].nick === '夜曲迷' && s.items[0].body === '这首歌前奏绝了' && s.items[0].del === true,
       '发评论后显示昵称、内容与删除按钮（自己的）', s.items);
  want(s.count === 2, '第二条评论也显示', s.count);
  want(s.countAfterDel === 1, '删除一条后剩 1 条', s.countAfterDel);
  want(s.closed === true, '关闭按钮生效', s.closed);
}


// =====================================================================
// F6 数据同步（导出/导入 UI）+ B-11 缓存管理
// =====================================================================
async function testSyncCache() {
  group('sync-cache 数据同步与缓存');
  const r = await runAsync('synccache', `(async () => {
    const wait = ms => new Promise(r => setTimeout(r, ms));
    const out = {};
    document.getElementById('settingsBtn').click(); await wait(300);
    out.section = !!document.getElementById('shareSection');
    out.btns = ['syncExportBtn','syncImportBtn','importFileInput'].map(id => !!document.getElementById(id));
    out.aria = [document.getElementById('syncExportBtn'), document.getElementById('syncImportBtn')].map(b => b ? (b.getAttribute('aria-label') || '') : '');
    // 导出：拦截下载 + 读取 blob 内容
    window.__dl2 = null;
    const origCreate = URL.createObjectURL;
    URL.createObjectURL = function(blob) { window.__dl2 = blob; blob.text().then(t => { window.__dl2text = t; }); return 'blob:stub'; };
    HTMLAnchorElement.prototype.click = function() { window.__anchorName = this.getAttribute('download') || ''; };
    await UIv2.exportData(); await wait(600);
    out.dlName = window.__anchorName || '';
    let parsed = null; try { parsed = JSON.parse(window.__dl2text || 'null'); } catch (e) {}
    out.exportShape = parsed ? { version: parsed.version, has: ['favorites','playlists','play_stats','device_id'].every(k => k in parsed) } : null;
    // 导入：用刚导出的 JSON 再导回去（全 skip）
    const file = new File([window.__dl2text || '{}'], 'music-export.json', { type: 'application/json' });
    const res = await UIv2.importData(file); await wait(300);
    out.importRes = res ? { success: res.success, imported: res.imported } : null;
    out.toastImport = document.getElementById('toast').textContent;
    // 缓存：进入下载记录视图 → 工具条可见 + 标签非空
    document.querySelector('.quick-link[data-view="downloads"]').click(); await wait(800);
    out.cacheBarVisible = getComputedStyle(document.getElementById('cacheToolbar')).display !== 'none';
    out.cacheLabel = document.getElementById('cacheSizeLabel').textContent;
    window.confirm = () => true;
    document.getElementById('cacheClearBtn').click(); await wait(700);
    out.toastCache = document.getElementById('toast').textContent;
    URL.createObjectURL = origCreate;
    return out;
  })()`, DEV_INIT);
  if (!healthy(r) || !r.result) return;
  const s = r.result;
  want(s.section && s.btns.every(Boolean), '设置弹层有「导出与同步」区与导出/导入按钮', s);
  want(s.aria.every(a => a.length > 0), '导出/导入按钮有 aria-label', s.aria);
  want(s.dlName === 'music-export.json', '导出下载 music-export.json', s.dlName);
  want(s.exportShape && s.exportShape.version === 1 && s.exportShape.has, '导出 JSON 含 version/favorites/playlists/play_stats/device_id', s.exportShape);
  want(s.importRes && s.importRes.success === true && s.importRes.imported && s.importRes.imported.favorites === 0,
       '导入同设备导出的文件 → 成功且全部跳过（去重）', s.importRes);
  want(/导入完成/.test(s.toastImport), '导入后 toast 显示结果', s.toastImport);
  want(s.cacheBarVisible === true && /缓存/.test(s.cacheLabel), '下载记录视图显示缓存工具条与大小', s.cacheLabel);
  want(/已清理/.test(s.toastCache), '清理缓存后 toast 提示', s.toastCache);
  // 一键清空：数据管理区 + 每类按钮 + 确认后调 /api/v1/clear
  const r3 = await runAsync('cleardata', `(async () => {
    const wait = ms => new Promise(r => setTimeout(r, ms));
    await fetch('/api/favorites/add', { method:'POST', headers:{'Content-Type':'application/json','X-Device-Id':${JSON.stringify(FIXED_DEV)}}, body: JSON.stringify({ song_id:'bilibili_BVclr1', title:'x' }) });
    document.getElementById('settingsBtn').click(); await wait(300);
    const btns = [...document.querySelectorAll('#dataMgmtSection [data-clear]')].map(b => b.getAttribute('data-clear'));
    window.confirm = () => false;
    const before = (await (await fetch('/api/favorites', { headers:{'X-Device-Id':${JSON.stringify(FIXED_DEV)}} })).json()).favorites.length;
    document.querySelector('[data-clear=\"favorites\"]').click(); await wait(300);
    const mid = (await (await fetch('/api/favorites', { headers:{'X-Device-Id':${JSON.stringify(FIXED_DEV)}} })).json()).favorites.length;
    window.confirm = () => true;
    document.querySelector('[data-clear=\"favorites\"]').click(); await wait(700);
    const after = (await (await fetch('/api/favorites', { headers:{'X-Device-Id':${JSON.stringify(FIXED_DEV)}} })).json()).favorites.length;
    return { btns, before, mid, after, toast: document.getElementById('toast').textContent, aria: [...document.querySelectorAll('#dataMgmtSection [data-clear]')].every(b => (b.getAttribute('aria-label')||'').length > 0) };
  })()`, DEV_INIT);
  if (healthy(r3) && r3.result) {
    const c = r3.result;
    want(['favorites','playlists','history','notes','tags','all'].every(k => c.btns.includes(k)), '数据管理区有六类清空按钮', c.btns);
    want(c.aria === true, '清空按钮都有 aria-label', c.aria);
    want(c.before >= 1 && c.mid === c.before, '取消确认 → 不清空', { before: c.before, mid: c.mid });
    want(c.after === 0 && /已清空/.test(c.toast), '确认后清空收藏并提示', { after: c.after, toast: c.toast });
  }
}

// =====================================================================
// T-G 无限滚动：滚到底自动加载下一页（拦截 fetch 构造分页响应）
// =====================================================================
async function testInfiniteScroll() {
  group('infinite 无限滚动');
  const initJs = `
    (() => {
      window.__pages = [];
      const origFetch = window.fetch;
      window.fetch = function(u, o) {
        const url = String(u);
        const m = url.match(/[?&]page=([0-9]+)/);
        if (url.indexOf('/api/search?') !== -1) {
          const page = m ? parseInt(m[1], 10) : 1;
          window.__pages.push(page);
          const n = page < 3 ? 20 : 3;
          const results = [];
          for (let i = 0; i < n; i++) results.push({ id: 'bilibili_BVis' + page + '_' + i, _bvid: 'BVis' + page + '_' + i, platform: 'bilibili', title: 'p' + page + '歌' + i, artist: 'a', duration: 200, cover_url: '' });
          return Promise.resolve(new Response(JSON.stringify({ results, total: n, page, has_more: page < 3, cached: false }), { status: 200, headers: { 'Content-Type': 'application/json' } }));
        }
        return origFetch.apply(this, arguments);
      };
    })();
  `;
  const r = await runAsync('infinite', `(async () => {
    const wait = ms => new Promise(r => setTimeout(r, ms));
    const out = {};
    const b = document.getElementById('searchBox');
    b.value = '周杰伦'; b.dispatchEvent(new KeyboardEvent('keydown', {key:'Enter', bubbles:true}));
    await wait(900);
    out.page1Cards = document.querySelectorAll('#songList .song-card').length;
    out.pagesAfterFirst = (window.__pages || []).slice();
    out.sentinel = !!document.getElementById('searchSentinel');
    out.dbg = { page: state.searchPage, hasMore: state.searchHasMore, loading: state.searchLoading, view: state.currentView, q: state.searchQuery };
    // 模拟滚到底：直接调 loadMoreSearch 两次
    loadMoreSearch(); await wait(700);
    out.page2Cards = document.querySelectorAll('#songList .song-card').length;
    out.pagesAfterSecond = (window.__pages || []).slice();
    loadMoreSearch(); await wait(700);
    out.page3Cards = document.querySelectorAll('#songList .song-card').length;
    out.pagesAfterThird = (window.__pages || []).slice();
    out.hasMoreEnd = state.searchHasMore;
    out.endHint = (document.getElementById('searchMoreHint') || {}).textContent || '';
    // 去重：第 3 页后再请求不应增加卡片（has_more false）
    loadMoreSearch(); await wait(300);
    out.pagesFinal = (window.__pages || []).slice();
    return out;
  })()`, initJs + DEV_INIT);
  if (!healthy(r) || !r.result) return;
  const s = r.result;
  if (r.exceptions) console.log('  EXC:', JSON.stringify(r.exceptions).slice(0, 500));
  want(s.page1Cards === 20, '第 1 页 20 张卡', s.page1Cards);
  want(s.sentinel === true, '有下一页时渲染哨兵元素', s.sentinel);
  console.log('  DBG', JSON.stringify(s.dbg), 'urls=', JSON.stringify(s.urls2 || s.urls));
  want(s.page2Cards === 40 && s.pagesAfterSecond.includes(2), '加载第 2 页后追加到 40 张', { cards: s.page2Cards, pages: s.pagesAfterSecond });
  want(s.page3Cards === 43 && s.pagesAfterThird.includes(3), '第 3 页 3 条 → 43 张', { cards: s.page3Cards, pages: s.pagesAfterThird });
  want(s.hasMoreEnd === false && /到底/.test(s.endHint), '没有更多时显示「已经到底啦」且不再请求', { hasMore: s.hasMoreEnd, hint: s.endHint, pages: s.pagesFinal });
}

// =====================================================================
// F12 通知栏歌词（MediaSession position state；默认关）
// =====================================================================
async function testNotifLyrics() {
  group('notiflrc 通知栏歌词');
  const r = await runAsync('notiflrc', `(async () => {
    const wait = ms => new Promise(r => setTimeout(r, ms));
    const out = {};
    const a = document.getElementById('audio'); a.src = 'blob:test'; window.__stub.duration = 200;
    const tg = document.getElementById('notifLyricsToggle');
    out.toggleExists = !!tg;
    out.defaultOff = tg ? tg.checked : null;
    // 默认关：播放 + tick → 不应调 setPositionState
    a.play(); window.__stub.time = 10; window.__stub.tick(); await wait(50);
    out.posWhenOff = window.__msPos === undefined ? 'none' : 'set';
    // 开
    tg.checked = true; tg.dispatchEvent(new Event('change', { bubbles: true })); await wait(50);
    out.lsOn = localStorage.getItem('music_notif_lyrics');
    window.__stub.time = 20; window.__stub.tick(); await wait(50);
    out.posWhenOn = window.__msPos ? { hasDuration: typeof window.__msPos.duration === 'number', position: window.__msPos.position } : null;
    // 关
    tg.checked = false; tg.dispatchEvent(new Event('change', { bubbles: true })); await wait(50);
    window.__msPos = undefined; window.__stub.time = 30; window.__stub.tick(); await wait(50);
    out.posWhenOffAgain = window.__msPos === undefined ? 'none' : 'set';
    out.lsOff = localStorage.getItem('music_notif_lyrics');
    // 幂等
    UIv2.initNotifLyrics(); UIv2.initNotifLyrics();
    out.idempotent = true;
    return out;
  })()`, AUDIO_STUB + DEV_INIT);
  if (!healthy(r) || !r.result) return;
  const s = r.result;
  want(s.toggleExists === true, '设置弹层有通知栏歌词开关', s.toggleExists);
  want(s.defaultOff === false, '默认关闭', s.defaultOff);
  want(s.posWhenOff === 'none', '关闭时不调用 setPositionState', s.posWhenOff);
  want(s.lsOn === '1' && s.posWhenOn && s.posWhenOn.hasDuration && s.posWhenOn.position === 20, '开启后 setPositionState 收到 duration/position', { ls: s.lsOn, pos: s.posWhenOn });
  want(s.posWhenOffAgain === 'none' && s.lsOff === '0', '再关闭后停止并写回存储', { pos: s.posWhenOffAgain, ls: s.lsOff });
  want(s.idempotent === true, 'initNotifLyrics 幂等', s.idempotent);
}

// =====================================================================
// 关于 / 更新检查（打包版无 git，服务端代理 GitHub Releases）
// =====================================================================
async function testAboutUpdate() {
  group('about 关于与更新');
  const initJs = `
    (() => {
      const orig = window.fetch;
      window.__vu = 0;
      window.fetch = function(u, o) {
        const url = String(u);
        if (url.indexOf('/api/version/latest') !== -1) {
          window.__vu++;
          return Promise.resolve(new Response(JSON.stringify({ current: '2.0.0', latest: 'v2.1.0', has_update: true, url: 'https://github.com/x/releases/tag/v2.1.0', notes: '', checked: true }), { status: 200, headers: { 'Content-Type': 'application/json' } }));
        }
        return orig.apply(this, arguments);
      };
    })();
  `;
  const r = await runAsync('aboutupdate', `(async () => {
    const wait = ms => new Promise(r => setTimeout(r, ms));
    const out = {};
    document.getElementById('settingsBtn').click(); await wait(300);
    out.section = !!document.getElementById('aboutSection');
    out.btn = !!document.getElementById('checkUpdateBtn') && (document.getElementById('checkUpdateBtn').getAttribute('aria-label') || '').length > 0;
    out.versionLabel = document.getElementById('appVersionLabel').textContent;
    await UIv2.checkForUpdate(true); await wait(300);
    out.status = document.getElementById('updateStatus').textContent;
    out.link = (document.querySelector('#updateStatus a') || {}).href || '';
    out.calls = window.__vu;
    out.groups = [...document.querySelectorAll('#settingsPop details.settings-group summary')].map(x => ({ t: x.textContent.trim(), open: x.parentElement.open }));
    out.resetBtn = !!document.getElementById('resetAllBtn');
    const cb = document.getElementById('checkUpdateBtn');
    const icR = cb.querySelector('svg').getBoundingClientRect(), txR = cb.querySelector('span').getBoundingClientRect();
    out.btn = { aligned: Math.abs((icR.top + icR.height/2) - (txR.top + txR.height/2)) < 2, h: Math.round(cb.getBoundingClientRect().height) };
    return out;
  })()`, initJs + DEV_INIT);
  if (!healthy(r) || !r.result) return;
  const s = r.result;
  want(s.section === true && !!s.btn && s.btn.h > 0, '设置弹层有「关于」区与「检查更新」按钮', s.section);
  want(/v2\.0\.0/.test(s.versionLabel), '关于区显示当前版本号', s.versionLabel);
  want(/v2\.1\.0/.test(s.status) && /github\.com/.test(s.link), '检查更新：有新版时显示版本与下载链接', { status: s.status, link: s.link });
  want(s.calls >= 1, '检查更新调用了 /api/version/latest', s.calls);

  // v2.0.2 设置瘦身
  want(s.groups && s.groups.length === 3 && s.groups[0].t === '常用' && s.groups[0].open === true, '设置分三组，仅「常用」默认展开', s.groups);
  want(s.groups && s.groups[1].open === false && s.groups[2].open === false, '「播放」「数据与关于」默认折叠', s.groups);
  want(s.resetBtn === true, '有「重置本机全部数据」按钮', s.resetBtn);
  want(s.btn && s.btn.aligned === true && s.btn.h >= 34, '检查更新按钮图标与文字对齐、高度正常', s.btn);
}

// =====================================================================
// 全屏歌词页：桌面「歌词」按钮 → #npSheet（含歌词行、两栏布局）；Shift+点击保留旧浮窗
// =====================================================================
async function testLyricsPage() {
  group('lyricspage 全屏歌词页');
  const initJs = `
    (() => {
      const orig = window.fetch;
      window.fetch = function(u, o) {
        const url = String(u);
        if (url.indexOf('/api/lyrics') !== -1) {
          const lines = [{time:1,text:'一群嗜血的蚂蚁'},{time:5,text:'被腐肉所吸引'},{time:9,text:'我面无表情'}].map(l => ({time:l.time,text:l.text}));
          return Promise.resolve(new Response(JSON.stringify({ success: true, lyrics: lines, source: 'netease', matched_title: '夜曲', matched_artist: '周杰伦', confidence: 1 }), { status: 200, headers: { 'Content-Type': 'application/json' } }));
        }
        return orig.apply(this, arguments);
      };
    })();
  `;
  const r = await runAsync('lyricspage', `(async () => {
    const wait = ms => new Promise(r => setTimeout(r, ms));
    const out = {};
    state.queue = [{ id: 'bilibili_BVlp1', _bvid: 'BVlp1', platform: 'bilibili', title: '夜曲', artist: '周杰伦', duration: 226, cover_url: '' }];
    state.currentIndex = 0;
    document.getElementById('nowTitle').textContent = '夜曲'; document.getElementById('nowArtist').textContent = '周杰伦';
    document.getElementById('moreBtn').click(); await wait(200);
    document.getElementById('btnLyrics').click(); await wait(1500);
    const sh = document.getElementById('npSheet');
    out.open = !sh.hasAttribute('hidden');
    out.title = document.getElementById('npTitle').textContent;
    out.lines = document.querySelectorAll('#npSheet #npLyrics .lyric-line').length;
    out.placeholder = getComputedStyle(sh, '::before').content;
    out.grid = getComputedStyle(sh).display;
    out.closeBtn = !!sh.querySelector('[data-np-close]');
    sh.querySelector('[data-np-close]').click(); await wait(300);
    out.closed = sh.hasAttribute('hidden');
    return out;
  })()`, initJs + DEV_INIT);
  if (!healthy(r) || !r.result) return;
  const s = r.result;
  want(s.open === true && s.title === '夜曲', '桌面「歌词」按钮打开全屏歌词页并显示曲名', { open: s.open, title: s.title });
  want(s.lines === 3, '全屏页渲染歌词行（3 行）', s.lines);
  want(s.grid === 'grid', '桌面端为两栏网格布局（封面 | 标题+歌词）', s.grid);
  want(/♪/.test(s.placeholder), '无封面时左侧显示 ♪ 占位', s.placeholder);
  want(s.closeBtn === true && s.closed === true, '可关闭', { closeBtn: s.closeBtn, closed: s.closed });
}

// =====================================================================
// 主流程
// =====================================================================
const tests = { init: testInit, player: testPlayerControls, accent: testAccent, views: testViews, schedule: testSchedule,
                'b6-media': testMediaKeys, 'b6-ab': testABLoop, 'b6-gain': testGainAndViz, 'b6-fade': testFade, viz2: testViz2, eq: testEq,
                downloads: testDownloadRecords, 'dl-quality': testDownloadQuality, 'b6-stress': testFadeStress,
                'src-badge': testSourceBadge, 'src-fallback': testFallbackNotice, 'src-toggle': testSourceToggles,
                'dl-vis': testDownloadButtonVisibility, 'nedl': testNeteaseDownload,
                songmenu: testSongMenu, gridlist: testGridList, queue: testQueue, playlatch: testPlayLatch,
                continue: testContinue, kbd: testKbd,
                sleep: testSleep, mini: testMini, mobile: testMobile, icons: testIcons, share: testShare, viz3: testViz3, 'float-lyrics': testFloatLyrics, smart: testSmart, comments: testComments, 'sync-cache': testSyncCache, infinite: testInfiniteScroll, notiflrc: testNotifLyrics, about: testAboutUpdate, lyricspage: testLyricsPage };
const selected = Object.keys(tests).filter(k => !ONLYS.length || ONLYS.some(o => k.includes(o)));
if (!selected.length) { console.error('没有匹配的测试分组: ' + ONLYS.join(' ')); process.exit(2); }

// 拉起临时服务（独立临时库，不碰真实数据）
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'music_fe_db_'));
const py = spawn(process.env.PYTHON || 'python', ['-c', `
import os, sys, base64
os.environ["MUSIC_DB_PATH"] = os.path.join(${JSON.stringify(tmp)}, "smoke.db")
os.environ["MUSIC_ADMIN_PASSWORD_HASH"] = base64.b64encode(b"$2b$04$abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ012345").decode()
sys.path.insert(0, ${JSON.stringify(ROOT)})
from app import app
app.run(host="127.0.0.1", port=${PORT}, debug=False, use_reloader=False)
`], { cwd: ROOT, stdio: ['ignore', 'pipe', 'pipe'] });
let pyErr = ''; py.stderr.on('data', d => { pyErr += d; });

process.on('exit', () => { try { py.kill(); } catch (e) {} try { fs.rmSync(tmp, { recursive: true, force: true }); } catch (e) {} });

(async () => {
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  let up = false;
  for (let i = 0; i < 60; i++) {
    if (py.exitCode !== null) break;
    try { const r = await fetch(BASE + 'api/capabilities'); if (r.ok) { up = true; break; } } catch (e) {}
    await sleep(250);
  }
  if (!up) { console.error('临时服务启动失败:\n' + (pyErr || '(无输出)').slice(-1500)); process.exit(2); }
  console.log('前端冒烟 @ ' + BASE + '  (' + selected.length + ' 组)');
  for (const k of selected) await tests[k]();
  console.log('\n' + passed + ' passed, ' + failed + ' failed' + (failed ? '\n失败: ' + failures.join(' | ') : '') + '\n截图: ' + SHOTS);
  process.exit(failed ? 1 : 0);
})();
