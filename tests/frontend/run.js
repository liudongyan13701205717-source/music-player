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
function run(label, js) {
  const jsFile = path.join(os.tmpdir(), 'music_fe_' + label + '.js');
  fs.writeFileSync(jsFile, js);
  let out;
  try {
    out = JSON.parse(execFileSync(process.execPath, [path.join(__dirname, 'cdp.js'), BASE, path.join(SHOTS, label + '.png'), jsFile],
      { encoding: 'utf8', maxBuffer: 64 * 1024 * 1024, stdio: ['ignore', 'pipe', 'pipe'] }));
  } catch (e) { return { fatal: String((e.stdout || '') + (e.stderr || '') + e.message).slice(0, 500) }; }
  finally { try { fs.unlinkSync(jsFile); } catch (e) {} }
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
// 主流程
// =====================================================================
const tests = { init: testInit, player: testPlayerControls, views: testViews, schedule: testSchedule };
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
