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
const ONLY = process.argv[2] || ''; // 可选：只跑名字含该子串的分组，如 `node tests/frontend/run.js player`

fs.mkdirSync(SHOTS, { recursive: true });

// ---------- 断言 ----------
let failed = 0, passed = 0; const failures = [];
function check(name, cond, detail) {
  if (cond) { passed++; console.log('  PASS  ' + name); }
  else { failed++; failures.push(name); console.log('  FAIL  ' + name + (detail !== undefined ? '  →  ' + JSON.stringify(detail) : '')); }
}
function group(title) { console.log('\n[' + title + ']'); }

// ---------- 在真实页面里执行脚本 ----------
function run(label, js, initJs) {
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
function testInit() {
  group('init 页面初始化');
  const r = run('load', `(() => {
    const a = document.getElementById('audio');
    const ids = ['btnPlay','btnPrev','btnNext','btnMode','btnSpeed','btnSleep','btnLyrics','btnABLoop','volumeSlider','gainSlider',
                 'progressBar','currentTime','duration','searchBox','songList','sectionTitle'];
    const missing = ids.filter(id => !document.getElementById(id));
    return { jsStarted: window.__JS_STARTED, btnPlay: document.getElementById('btnPlay').textContent,
             volume: a.volume, missing, modeBtn: document.getElementById('btnMode').textContent };
  })()`);
  if (!healthy(r) || !r.result) return;
  const s = r.result;
  want(s.jsStarted === true, '初始化完整走完 (__JS_STARTED === true)', s.jsStarted);
  want(s.btnPlay === '▶', '未播放时播放按钮为 ▶', s.btnPlay);
  want(Math.abs(s.volume - 0.8) < 1e-6, '默认音量 0.8 已应用（初始化末尾）', s.volume);
  want(s.missing.length === 0, '播放器/搜索关键控件齐全', s.missing);
  want(s.modeBtn && s.modeBtn.length > 0, '播放模式按钮有图标', s.modeBtn);
}

// =====================================================================
// 2. 播放控制
// =====================================================================
function testPlayerControls() {
  group('player 播放控制');
  const r = run('mode', `(() => {
    const b = document.getElementById('btnMode');
    const seq = [];
    for (let i = 0; i < 4; i++) { b.click(); seq.push(b.textContent); }
    const sp = document.getElementById('btnSpeed'); const speeds = [];
    for (let i = 0; i < 5; i++) { sp.click(); speeds.push(document.getElementById('audio').playbackRate); }
    return { seq, speeds };
  })()`);
  if (!healthy(r) || !r.result) return;
  const seq = r.result.seq;
  want(seq.length === 4 && seq[0] !== seq[1] && seq[1] !== seq[2] && seq[0] !== seq[2] && seq[3] === seq[0], '播放模式：三种模式依次切换并循环', seq);
  const sp = r.result.speeds;
  want(sp.every(v => v > 0) && new Set(sp).size === 5 && sp[4] === 1, '倍速：五档循环并回到 1x', sp);
}

// =====================================================================
// 3. 侧栏视图切换
// =====================================================================
function testViews() {
  group('views 侧栏视图');
  const r = run('views', `(async () => {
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
function testSchedule() {
  group('schedule 定时播放');
  const r = run('sched', `(async () => {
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
  const mk = () => ({ setActionHandler(a, f) { window.__msHandlers[a] = f; }, metadata: null });
  Object.defineProperty(navigator, 'mediaSession', { configurable: true, get() { return window.__ms || (window.__ms = mk()); } });
})();
`;

function testMediaKeys() {
  group('b6-mediakeys 媒体键');
  const r = run('b6media', `(() => {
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

function testABLoop() {
  group('b6-abloop A-B 循环');
  const r = run('b6ab', `(() => {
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

function testGainAndViz() {
  group('b6-gain 增益（与可视化共存）');
  const r = run('b6gain', `(async () => {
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

function testFade() {
  group('b6-fade 淡入淡出');
  const r = run('b6fade', `(async () => {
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

// =====================================================================
// 主流程
// =====================================================================
const tests = { init: testInit, player: testPlayerControls, views: testViews, schedule: testSchedule,
                'b6-media': testMediaKeys, 'b6-ab': testABLoop, 'b6-gain': testGainAndViz, 'b6-fade': testFade };
const selected = Object.keys(tests).filter(k => !ONLY || k.includes(ONLY));
if (!selected.length) { console.error('没有匹配的测试分组: ' + ONLY); process.exit(2); }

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
  for (const k of selected) tests[k]();
  console.log('\n' + passed + ' passed, ' + failed + ' failed' + (failed ? '\n失败: ' + failures.join(' | ') : '') + '\n截图: ' + SHOTS);
  process.exit(failed ? 1 : 0);
})();
