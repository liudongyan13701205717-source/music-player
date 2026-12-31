// 真实浏览器探针（CDP）：启动无头 Edge/Chromium，打开页面，在真实 DOM 里执行脚本并截图。
//
// 用法: node cdp.js <url> [outPng] [jsFile]
//   jsFile : 可选，页面加载后在该页面内执行的脚本（可 async），返回值以 JSON 打印。
// 环境变量: BROWSER_BIN 覆盖浏览器可执行文件路径。
// 输出: 单个 JSON —— { exceptions, consoleErrs, result?, pngBytes? } 或 { fatal }
const { spawn } = require('child_process');
const fs = require('fs');
const path = require('path');
const os = require('os');

const url = process.argv[2];
const outPng = process.argv[3];
const jsFile = process.argv[4];
const VIEWPORT = { width: 1280, height: 900 };

function findBrowser() {
  if (process.env.BROWSER_BIN) return process.env.BROWSER_BIN;
  const candidates = [
    process.env.PROGRAMFILES && path.join(process.env.PROGRAMFILES, 'Google/Chrome/Application/chrome.exe'),
    process.env['PROGRAMFILES(X86)'] && path.join(process.env['PROGRAMFILES(X86)'], 'Microsoft/Edge/Application/msedge.exe'),
    process.env.PROGRAMFILES && path.join(process.env.PROGRAMFILES, 'Microsoft/Edge/Application/msedge.exe'),
    '/usr/bin/chromium', '/usr/bin/chromium-browser', '/usr/bin/google-chrome',
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  ].filter(Boolean);
  return candidates.find(p => { try { return fs.existsSync(p); } catch (e) { return false; } }) || null;
}

const browserBin = findBrowser();
if (!browserBin) {
  console.log(JSON.stringify({ fatal: '找不到浏览器：请设置环境变量 BROWSER_BIN 指向 Chrome/Edge/Chromium 可执行文件' }));
  process.exit(2);
}
if (!url) {
  console.log(JSON.stringify({ fatal: '缺少 url 参数' }));
  process.exit(2);
}

const PORT = 9333 + Math.floor(Math.random() * 500);
const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'music_fe_edge_'));
const browser = spawn(browserBin, [
  '--headless=new', '--disable-gpu', '--hide-scrollbars', '--mute-audio', '--no-first-run', '--no-default-browser-check',
  '--autoplay-policy=no-user-gesture-required', `--remote-debugging-port=${PORT}`, `--user-data-dir=${profile}`,
  `--window-size=${VIEWPORT.width},${VIEWPORT.height}`, 'about:blank',
], { stdio: 'ignore' });

const sleep = ms => new Promise(r => setTimeout(r, ms));
async function getWs() {
  for (let i = 0; i < 40; i++) {
    try {
      const list = await (await fetch(`http://127.0.0.1:${PORT}/json/list`)).json();
      const page = list.find(t => t.type === 'page');
      if (page) return page.webSocketDebuggerUrl;
    } catch (e) { /* browser not up yet */ }
    await sleep(250);
  }
  throw new Error('浏览器调试端口未就绪');
}
function cleanup() {
  try { browser.kill(); } catch (e) {}
  try { fs.rmSync(profile, { recursive: true, force: true }); } catch (e) {}
}

(async () => {
  let ws;
  try { ws = new WebSocket(await getWs()); } catch (e) { console.log(JSON.stringify({ fatal: String(e) })); cleanup(); process.exit(1); }
  await new Promise(r => { ws.onopen = r; });
  let seq = 0; const pending = new Map(); const consoleErrs = []; const exceptions = [];
  ws.onmessage = ev => {
    const m = JSON.parse(ev.data);
    if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); return; }
    if (m.method === 'Runtime.exceptionThrown') {
      const d = m.params.exceptionDetails;
      exceptions.push((d.exception && (d.exception.description || d.exception.value)) || d.text);
    }
    if (m.method === 'Runtime.consoleAPICalled' && m.params.type === 'error') {
      consoleErrs.push(m.params.args.map(a => a.description || a.value).join(' '));
    }
    // 自动应答原生对话框：无头环境里 confirm/alert 没人点击会让页面脚本一直挂起。
    // 默认"确认"；CDP_CONFIRM_ACCEPT=0 时改为"取消"（用于测试取消分支）。
    if (m.method === 'Page.javascriptDialogOpening') {
      send('Page.handleJavaScriptDialog', { accept: process.env.CDP_CONFIRM_ACCEPT !== '0' });
    }
  };
  const send = (method, params = {}) => new Promise(res => { const id = ++seq; pending.set(id, res); ws.send(JSON.stringify({ id, method, params })); });

  await send('Runtime.enable');
  await send('Page.enable');
  // 移动端视口：设 CDP_VW（可选 CDP_VH，默认 667）→ 覆写为移动设备指标（供 375px 组）
  if (process.env.CDP_VW) {
    await send('Emulation.setDeviceMetricsOverride', {
      width: +process.env.CDP_VW,
      height: (process.env.CDP_VH ? +process.env.CDP_VH : 667),
      deviceScaleFactor: 2, mobile: true,
    });
  } else {
    await send('Emulation.setDeviceMetricsOverride', { width: VIEWPORT.width, height: VIEWPORT.height, deviceScaleFactor: 1, mobile: false });
  }
  // 可选：在页面任何脚本之前执行的注入脚本（文件），用于架设拦截/桩
  if (process.env.CDP_INIT_JS_FILE) {
    await send('Page.addScriptToEvaluateOnNewDocument', { source: fs.readFileSync(process.env.CDP_INIT_JS_FILE, 'utf8') });
  }
  await send('Page.navigate', { url });
  await sleep(2500); // 等页面脚本及首屏异步请求完成

  const out = { url, exceptions, consoleErrs };
  if (jsFile) {
    const r = await send('Runtime.evaluate', { expression: fs.readFileSync(jsFile, 'utf8'), awaitPromise: true, returnByValue: true });
    if (r.result && r.result.exceptionDetails) {
      const d = r.result.exceptionDetails;
      out.scriptError = (d.exception && d.exception.description) || d.text;
    } else {
      out.result = r.result.result.value;
    }
  }
  if (outPng) {
    const s = await send('Page.captureScreenshot', { format: 'png' });
    fs.mkdirSync(path.dirname(path.resolve(outPng)), { recursive: true });
    fs.writeFileSync(outPng, Buffer.from(s.result.data, 'base64'));
    out.pngBytes = fs.statSync(outPng).size;
  }
  console.log(JSON.stringify(out, null, 1));
  ws.close();
  cleanup();
  process.exit(0);
})().catch(e => { console.log(JSON.stringify({ fatal: String(e) })); cleanup(); process.exit(1); });
