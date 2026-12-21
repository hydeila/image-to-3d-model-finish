// Headless Chrome screenshot via raw CDP (Node 22 built-in WebSocket / fetch, no npm deps)
// usage: node shot.js <output.png> <url> [w] [h] [timeoutMs]
// Env:   CHROME=<path to chrome/edge executable>   (auto-detected on Windows/macOS/Linux)
// Notes: - --no-proxy-server is REQUIRED on machines running Clash/mihomo TUN or any system proxy,
//          otherwise requests to 127.0.0.1:<port> are proxied and CDP never answers.
//        - The page under test must set window.__ready = true (render_dbg.html does) and window.__error on failure.
//        - Each run gets a fresh temporary Chrome profile, so nothing is cached between shots.
//        - Wait for the page to fetch the GLB over HTTP (python -m http.server), never file://.
const { spawn } = require('child_process');
const fs = require('fs');
const path = require('path');
const os = require('os');

const out = process.argv[2];
const url = process.argv[3];
const W = parseInt(process.argv[4] || '1600', 10);
const H = parseInt(process.argv[5] || '1000', 10);
const TIMEOUT = parseInt(process.argv[6] || '120000', 10);

function findChrome() {
  if (process.env.CHROME && fs.existsSync(process.env.CHROME)) return process.env.CHROME;
  const cands = [
    'C:/Program Files/Google/Chrome/Application/chrome.exe',
    'C:/Program Files (x86)/Google/Chrome/Application/chrome.exe',
    'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
    'C:/Program Files/Microsoft/Edge/Application/msedge.exe',
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
    '/usr/bin/google-chrome', '/usr/bin/chromium', '/usr/bin/chromium-browser',
  ];
  return cands.find(p => fs.existsSync(p)) || 'chrome';
}

if (!out || !url) {
  console.error('usage: node shot.js <output.png> <url> [w] [h] [timeoutMs]');
  process.exit(2);
}
const CHROME = findChrome();
const PORT = 9300 + Math.floor(Math.random() * 400);
const profile = path.join(os.tmpdir(), 'cdp-shot-' + PORT + '-' + Date.now());

const chrome = spawn(CHROME, [
  '--headless=new', '--no-proxy-server', '--disable-extensions', '--no-first-run',
  '--no-default-browser-check', '--hide-scrollbars', '--mute-audio',
  '--ignore-gpu-blocklist', '--enable-webgl',
  `--window-size=${W},${H}`, `--user-data-dir=${profile}`,
  `--remote-debugging-port=${PORT}`, 'about:blank'
], { stdio: 'ignore' });

const sleep = ms => new Promise(r => setTimeout(r, ms));

async function getWs() {
  for (let i = 0; i < 80; i++) {
    try {
      const r = await fetch(`http://127.0.0.1:${PORT}/json/version`);
      const j = await r.json();
      if (j.webSocketDebuggerUrl) return j.webSocketDebuggerUrl;
    } catch (e) { /* retry */ }
    await sleep(250);
  }
  throw new Error('chrome devtools not reachable');
}

(async () => {
  let ws, id = 0;
  const pending = new Map();
  const send = (method, params = {}, sessionId) => new Promise((res, rej) => {
    const i = ++id;
    pending.set(i, { res, rej });
    ws.send(JSON.stringify({ id: i, method, params, sessionId }));
  });
  try {
    const wsUrl = await getWs();
    ws = new WebSocket(wsUrl);
    await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej; });
    ws.onmessage = (ev) => {
      const m = JSON.parse(ev.data);
      if (m.id && pending.has(m.id)) {
        const { res, rej } = pending.get(m.id);
        pending.delete(m.id);
        m.error ? rej(new Error(JSON.stringify(m.error))) : res(m.result);
      }
    };
    const { targetId } = await send('Target.createTarget', { url: 'about:blank' });
    const { sessionId } = await send('Target.attachToTarget', { targetId, flatten: true });
    await send('Page.enable', {}, sessionId);
    await send('Runtime.enable', {}, sessionId);
    await send('Emulation.setDeviceMetricsOverride', { width: W, height: H, deviceScaleFactor: 1, mobile: false }, sessionId);
    await send('Page.navigate', { url }, sessionId);

    const t0 = Date.now();
    let ready = false, title = '', info = null;
    while (Date.now() - t0 < TIMEOUT) {
      await sleep(800);
      try {
        const r = await send('Runtime.evaluate', {
          expression: `JSON.stringify({ready: !!window.__ready, title: document.title, err: window.__error||null, info: window.__info||null})`,
          returnByValue: true
        }, sessionId);
        const st = JSON.parse(r.result.value);
        title = st.title;
        if (st.ready) { ready = true; info = st.info; console.log('state', st.title); break; }
        if (st.title === 'ERROR' || st.err) { console.error('ERR', st.err); break; }
        if (Date.now() - t0 > 4000 && Date.now() % 12000 < 900) console.log('waiting…', st.title);
      } catch (e) { /* page navigating */ }
    }
    if (!ready) throw new Error('not ready in time (' + TIMEOUT + 'ms), title=' + title);
    await sleep(500);   // let the second rAF render + texture upload settle
    const shot = await send('Page.captureScreenshot', { format: 'png' }, sessionId);
    fs.writeFileSync(out, Buffer.from(shot.data, 'base64'));
    if (info) fs.writeFileSync(out + '.json', JSON.stringify(info));
    console.log('saved', out, '(' + (Date.now() - t0) + 'ms)');
    await send('Browser.close');
  } catch (e) {
    console.error('FAIL', e.message);
    process.exitCode = 1;
  } finally {
    try { chrome.kill(); } catch (e) {}
    try { fs.rmSync(profile, { recursive: true, force: true }); } catch (e) {}
  }
})();
