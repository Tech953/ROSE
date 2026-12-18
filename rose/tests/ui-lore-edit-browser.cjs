'use strict';
/*
 Repeatable Chromium checks for the lore edit, JPEG removal and delete flow,
 plus the main creation, travel, field and save/resume flows at desktop and
 mobile widths. The save/resume flow runs at 1440 and 390 pixels: it reloads
 with the tab seat kept so the page resumes automatically, then clears the tab
 seat, reloads, resumes the recorded seat, restarts the host on the same
 database and resumes again. After each resume the flow checks that the
 launcher, the game panel and the world map have no horizontal scroll and no
 edge overflow. It also checks the dated startup copies in the backups folder,
 the launcher save protection panel, the host save copy download, a restore
 through the launcher file picker, and recovery mode after startup damage with
 restore from a dated backup list and from an uploaded save copy.
 Run from rose/: "$FREEBUFF_BUN" tests/ui-lore-edit-browser.cjs
 Chromium: set ROSE_CHROME, or the test uses a known Chrome path. A missing
 browser fails; set ROSE_ALLOW_NO_CHROME=1 to skip it.
 Python: set ROSE_PYTHON, or the test uses py -3 on Windows and python3 elsewhere.
*/
const { spawn, spawnSync } = require('node:child_process');
const fs = require('node:fs');
const net = require('node:net');
const os = require('node:os');
const path = require('node:path');
const zlib = require('node:zlib');

const ROOT = path.resolve(__dirname, '..');
const PAGE = '/lore-pack.html';
const JPEG = fs.readFileSync(path.join(ROOT, 'reference/art/continuous-scenery/settlement-reference.jpg'));
const checks = [];
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));

function check(name, ok, detail) {
  checks.push({ name, ok: Boolean(ok), detail });
  if (!ok) console.error('FAIL ' + name + ' :: ' + JSON.stringify(detail));
}
async function fetchWithTimeout(url, options = {}, timeout = 5000) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeout);
  try { return await fetch(url, { ...options, signal: controller.signal }); }
  finally { clearTimeout(timer); }
}
function findChrome() {
  const local = process.env.LOCALAPPDATA ? path.join(process.env.LOCALAPPDATA, 'Google/Chrome/Application/chrome.exe') : '';
  const candidates = [
    process.env.ROSE_CHROME,
    'C:/Program Files/Google/Chrome/Application/chrome.exe',
    'C:/Program Files (x86)/Google/Chrome/Application/chrome.exe',
    local,
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
    '/usr/bin/google-chrome',
    '/usr/bin/chromium',
    '/usr/bin/chromium-browser',
  ].filter(Boolean);
  return candidates.find(candidate => fs.existsSync(candidate));
}
function pythonCommand() {
  if (process.env.ROSE_PYTHON) return { command: process.env.ROSE_PYTHON, args: [] };
  if (process.platform === 'win32') return { command: 'py', args: ['-3'] };
  return { command: 'python3', args: [] };
}
function freePort() {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.unref();
    server.on('error', reject);
    server.listen(0, '127.0.0.1', () => {
      const port = server.address().port;
      server.close(() => resolve(port));
    });
  });
}
function zipDatabaseBytes(filePath) {
  const buffer = fs.readFileSync(filePath);
  if (buffer.subarray(0, 2).toString('ascii') !== 'PK') throw new Error('Not a ZIP save copy: ' + filePath);
  const nameLength = buffer.readUInt16LE(26);
  const extraLength = buffer.readUInt16LE(28);
  const name = buffer.subarray(30, 30 + nameLength).toString('utf8');
  if (name !== 'worlds.sqlite3') throw new Error('Unexpected first archive entry: ' + name);
  const method = buffer.readUInt16LE(8);
  const compressedSize = buffer.readUInt32LE(18);
  const dataStart = 30 + nameLength + extraLength;
  const compressed = buffer.subarray(dataStart, dataStart + compressedSize);
  if (method === 0) return Buffer.from(compressed);
  if (method === 8) return zlib.inflateRawSync(compressed);
  throw new Error('Unsupported archive compression method: ' + method);
}
function waitForExit(child, timeout) {
  if (!child || child.exitCode !== null || child.signalCode !== null) return Promise.resolve(true);
  return new Promise(resolve => {
    let settled = false;
    const finish = () => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      child.removeListener('exit', finish);
      resolve(true);
    };
    const timer = setTimeout(() => {
      if (settled) return;
      settled = true;
      child.removeListener('exit', finish);
      resolve(false);
    }, timeout);
    child.once('exit', finish);
    if (child.exitCode !== null || child.signalCode !== null) finish();
  });
}
async function stopProcess(child, name) {
  if (!child || !child.pid || child.exitCode !== null || child.signalCode !== null) return;
  if (process.platform === 'win32') {
    spawnSync('taskkill', ['/PID', String(child.pid), '/T', '/F'], { stdio: 'ignore' });
  } else {
    try { process.kill(-child.pid, 'SIGTERM'); } catch {
      try { child.kill('SIGTERM'); } catch {}
    }
  }
  if (await waitForExit(child, 5000)) return;
  if (process.platform === 'win32') {
    spawnSync('taskkill', ['/PID', String(child.pid), '/T', '/F'], { stdio: 'ignore' });
  } else {
    try { process.kill(-child.pid, 'SIGKILL'); } catch {
      try { child.kill('SIGKILL'); } catch {}
    }
  }
  if (!await waitForExit(child, 3000)) throw new Error(name + ' did not stop.');
}

class Cdp {
  constructor(url) {
    this.ws = new WebSocket(url);
    this.next = 1;
    this.pending = new Map();
    this.listeners = new Map();
    this.sessionId = null;
  }
  async open() {
    await new Promise((resolve, reject) => {
      const timer = setTimeout(() => reject(new Error('WebSocket open timed out.')), 10000);
      this.ws.onopen = () => { clearTimeout(timer); resolve(); };
      this.ws.onerror = event => { clearTimeout(timer); reject(new Error('WebSocket error: ' + (event && event.message))); };
    });
    this.ws.onmessage = event => {
      const message = JSON.parse(event.data);
      if (message.id) {
        const pending = this.pending.get(message.id);
        if (!pending) return;
        this.pending.delete(message.id);
        if (message.error) pending.reject(new Error(message.error.message));
        else pending.resolve(message.result);
        return;
      }
      for (const listener of (this.listeners.get(message.method) || []).slice()) listener(message.params, message.sessionId);
    };
  }
  send(method, params = {}, sessionId = this.sessionId) {
    const id = this.next++;
    const message = { id, method, params };
    if (sessionId) message.sessionId = sessionId;
    this.ws.send(JSON.stringify(message));
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        this.pending.delete(id);
        reject(new Error('CDP timeout: ' + method));
      }, 15000);
      this.pending.set(id, {
        resolve: value => { clearTimeout(timer); resolve(value); },
        reject: error => { clearTimeout(timer); reject(error); },
      });
    });
  }
  on(method, listener) {
    if (!this.listeners.has(method)) this.listeners.set(method, []);
    this.listeners.get(method).push(listener);
  }
  waitFor(method, timeout = 15000) {
    return new Promise((resolve, reject) => {
      const listener = params => { clearTimeout(timer); remove(); resolve(params); };
      const remove = () => {
        const list = this.listeners.get(method) || [];
        const index = list.indexOf(listener);
        if (index >= 0) list.splice(index, 1);
      };
      const timer = setTimeout(() => { remove(); reject(new Error('Timeout waiting for ' + method)); }, timeout);
      this.on(method, listener);
    });
  }
  close() { try { this.ws.close(); } catch {} }
}

async function main() {
  const chromePath = findChrome();
  if (!chromePath) {
    const message = 'Chromium not found. Set ROSE_CHROME to the browser path.';
    if (process.env.ROSE_ALLOW_NO_CHROME === '1') {
      console.log('SKIP: ' + message);
      return;
    }
    throw new Error(message);
  }
  if (typeof WebSocket === 'undefined') throw new Error('This check needs a runtime with WebSocket, such as Bun 1.4 or newer.');

  const temp = fs.mkdtempSync(path.join(os.tmpdir(), 'rose-lore-browser-'));
  const profile = path.join(temp, 'profile');
  const database = path.join(temp, 'worlds.sqlite3');
  const python = pythonCommand();
  let serverPort, debugPort, base;
  let host = null, chrome = null, cdp = null;
  let hostOutput = '', chromeOutput = '';
  const writes = [];
  const statuses = new Map();
  const consoleMessages = [], exceptions = [], logs = [];

  const cleanup = async () => {
    const stopErrors = [];
    if (cdp) cdp.close();
    for (const [child, name] of [[chrome, 'Chromium'], [host, 'Rose host']]) {
      try { await stopProcess(child, name); } catch (error) { stopErrors.push(error.message); }
    }
    for (let attempt = 0; attempt < 40; attempt++) {
      try { fs.rmSync(temp, { recursive: true, force: true }); } catch {}
      if (!fs.existsSync(temp)) break;
      await sleep(250);
    }
    if (fs.existsSync(temp)) throw new Error('Temporary folder was not removed: ' + temp);
    if (stopErrors.length) throw new Error(stopErrors.join(' '));
  };

  let summary = null;
  try {
    serverPort = await freePort();
    debugPort = await freePort();
    while (debugPort === serverPort) debugPort = await freePort();
    base = `http://127.0.0.1:${serverPort}`;

    const startHost = async () => {
      const child = spawn(python.command, [...python.args, path.join(ROOT, 'server.py'),
        '--host', '127.0.0.1', '--port', String(serverPort), '--db', database,
        '--no-browser', '--pulse-seconds', '3600',
      ], { cwd: ROOT, env: { ...process.env, PYTHONDONTWRITEBYTECODE: '1' }, detached: process.platform !== 'win32', stdio: ['ignore', 'pipe', 'pipe'] });
      host = child;
      child.on('error', error => { hostOutput += error.message + '\n'; });
      child.stdout.on('data', chunk => { hostOutput += chunk; });
      child.stderr.on('data', chunk => { hostOutput += chunk; });

      let alive = false;
      for (let attempt = 0; attempt < 150; attempt++) {
        if (child.exitCode !== null) throw new Error('The Rose host stopped before it was ready.\n' + hostOutput);
        try {
          const response = await fetchWithTimeout(base + '/health', {}, 1500);
          if (response.ok) { alive = true; break; }
        } catch {}
        await sleep(100);
      }
      if (!alive) throw new Error('The Rose host did not answer /health.\n' + hostOutput);
    };
    const startHostWithRetry = async () => {
      let lastError = null;
      for (let attempt = 0; attempt < 5; attempt++) {
        try { await startHost(); return; } catch (error) {
          lastError = error;
          if (host && host.exitCode === null) { try { await stopProcess(host, 'Rose host'); } catch {} }
          host = null;
          await sleep(500);
        }
      }
      throw lastError || new Error('The Rose host did not restart.');
    };
    await startHost();

    chrome = spawn(chromePath, [
      '--headless=new', '--remote-debugging-port=' + debugPort, '--remote-allow-origins=*',
      '--user-data-dir=' + profile, '--no-first-run', '--no-default-browser-check',
      '--disable-background-networking', '--disable-component-update', '--disable-sync',
      '--disable-extensions', '--disable-gpu', '--disable-dev-shm-usage',
      '--window-size=1440,1000', 'about:blank',
    ], { detached: process.platform !== 'win32', stdio: ['ignore', 'ignore', 'pipe'] });
    chrome.on('error', error => { chromeOutput += error.message + '\n'; });
    chrome.stderr.on('data', chunk => { chromeOutput += chunk; });

    let version = null;
    for (let attempt = 0; attempt < 200 && !version; attempt++) {
      if (chrome.exitCode !== null) throw new Error('Chromium stopped before it was ready.\n' + chromeOutput);
      try {
        const response = await fetchWithTimeout(`http://127.0.0.1:${debugPort}/json/version`, {}, 1500);
        if (response.ok) version = await response.json();
      } catch {}
      if (!version) await sleep(100);
    }
    if (!version) throw new Error('Chromium did not open its debug port.\n' + chromeOutput);

    cdp = new Cdp(version.webSocketDebuggerUrl);
    await cdp.open();
    const { targetId } = await cdp.send('Target.createTarget', { url: 'about:blank' });
    const { sessionId } = await cdp.send('Target.attachToTarget', { targetId, flatten: true });
    cdp.sessionId = sessionId;
    try { await cdp.send('Emulation.setFocusEmulationEnabled', { enabled: true }); } catch {}
    cdp.on('Runtime.consoleAPICalled', params => consoleMessages.push({ type: params.type, text: params.args.map(arg => arg.value ?? arg.description).join(' ') }));
    cdp.on('Runtime.exceptionThrown', params => exceptions.push(params.exceptionDetails.text + ' ' + (params.exceptionDetails.exception?.description || '')));
    cdp.on('Log.entryAdded', params => logs.push({ level: params.entry.level, text: params.entry.text, url: params.entry.url }));
    cdp.on('Network.requestWillBeSent', params => {
      if ((params.request.method === 'PATCH' || params.request.method === 'DELETE') && params.request.url.startsWith(base + '/lore-pack/')) {
        writes.push({ method: params.request.method, url: params.request.url, body: params.request.postData, id: params.requestId });
      }
    });
    cdp.on('Network.responseReceived', params => statuses.set(params.requestId, params.response.status));
    for (const domain of ['Page', 'Runtime', 'Network', 'Log', 'DOM']) await cdp.send(domain + '.enable');

    const evaluate = async expression => {
      const result = await cdp.send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
      if (result.exceptionDetails) throw new Error(result.exceptionDetails.text + ' ' + (result.exceptionDetails.exception?.description || ''));
      return result.result.value;
    };
    const waitUntil = async (expression, label, timeout = 20000) => {
      const start = Date.now();
      while (Date.now() - start < timeout) {
        if (await evaluate(expression)) return;
        await sleep(100);
      }
      throw new Error('Timeout: ' + label);
    };
    const mouseClick = async spot => {
      if (!spot || !spot.own) throw new Error('Element not hittable: ' + JSON.stringify(spot));
      await cdp.send('Input.dispatchMouseEvent', { type: 'mouseMoved', x: spot.x, y: spot.y });
      await cdp.send('Input.dispatchMouseEvent', { type: 'mousePressed', x: spot.x, y: spot.y, button: 'left', clickCount: 1 });
      await cdp.send('Input.dispatchMouseEvent', { type: 'mouseReleased', x: spot.x, y: spot.y, button: 'left', clickCount: 1 });
    };
    const clickSelector = async selector => {
      const spot = await evaluate(`(() => {
        const el = document.querySelector(${JSON.stringify(selector)});
        if (!el) return { error: 'missing' };
        el.scrollIntoView({ block: 'center', inline: 'center' });
        const rect = el.getBoundingClientRect();
        const x = Math.round(rect.left + rect.width / 2), y = Math.round(rect.top + rect.height / 2);
        const hit = document.elementFromPoint(x, y);
        return { x, y, own: hit === el || (hit && el.contains(hit)) };
      })()`);
      await mouseClick(spot);
    };
    const clickEntryButton = async (entryTitle, label) => {
      const spot = await evaluate(`(() => {
        const items = [...document.querySelectorAll('#lore-entries li')];
        const item = items.find(li => li.querySelector('h2')?.textContent === ${JSON.stringify(entryTitle)});
        if (!item) return { error: 'entry', titles: items.map(li => li.querySelector('h2')?.textContent) };
        const buttons = [...item.querySelectorAll('.lore-entry-actions button')];
        const el = buttons.find(button => button.textContent === ${JSON.stringify(label)});
        if (!el) return { error: 'button', labels: buttons.map(button => button.textContent) };
        el.scrollIntoView({ block: 'center', inline: 'center' });
        const rect = el.getBoundingClientRect();
        const x = Math.round(rect.left + rect.width / 2), y = Math.round(rect.top + rect.height / 2);
        const hit = document.elementFromPoint(x, y);
        return { x, y, own: hit === el || (hit && el.contains(hit)) };
      })()`);
      await mouseClick(spot);
    };
    const setFields = async (title, text) => evaluate(`(() => {
      const titleField = document.getElementById('lore-title');
      titleField.value = ${JSON.stringify(title)};
      titleField.dispatchEvent(new Event('input', { bubbles: true }));
      const textField = document.getElementById('lore-text');
      textField.value = ${JSON.stringify(text)};
      textField.dispatchEvent(new Event('input', { bubbles: true }));
      return [titleField.value.length, textField.value.length];
    })()`);
    const measure = async () => evaluate(`(() => {
      const detail = selector => {
        const el = document.querySelector(selector);
        if (!el) return null;
        const rect = el.getBoundingClientRect();
        return { left: Math.round(rect.left), right: Math.round(rect.right), width: Math.round(rect.width), height: Math.round(rect.height), scrollWidth: el.scrollWidth, clientWidth: el.clientWidth };
      };
      const bad = [];
      for (const el of document.querySelectorAll('body *')) {
        const rect = el.getBoundingClientRect();
        if (rect.width > 0 && (rect.right > innerWidth + 1 || rect.left < -1)) {
          bad.push({ tag: el.tagName, id: el.id, text: (el.textContent || '').slice(0, 30), left: Math.round(rect.left), right: Math.round(rect.right) });
        }
      }
      const entries = [...document.querySelectorAll('#lore-entries li')].map(li => {
        const actions = li.querySelector('.lore-entry-actions');
        const actionRect = actions ? actions.getBoundingClientRect() : null;
        return {
          title: li.querySelector('h2')?.textContent || '',
          hasImage: Boolean(li.querySelector('img')),
          actions: actionRect ? { left: Math.round(actionRect.left), right: Math.round(actionRect.right), width: Math.round(actionRect.width) } : null,
          buttons: actions ? [...actions.querySelectorAll('button')].map(button => {
            const rect = button.getBoundingClientRect();
            return { text: button.textContent, label: button.getAttribute('aria-label'), top: Math.round(rect.top), left: Math.round(rect.left), right: Math.round(rect.right), width: Math.round(rect.width) };
          }) : [],
        };
      });
      return {
        innerWidth, scrollWidth: document.documentElement.scrollWidth, bodyScrollWidth: document.body.scrollWidth,
        badCount: bad.length, bad: bad.slice(0, 10), entries,
        form: detail('#lore-form'), removeLabel: detail('#lore-remove-image-label'),
      };
    })()`);
    const noOverflow = (width, label, data) => {
      check(`${width} ${label}: no horizontal scroll`, data.scrollWidth <= data.innerWidth && data.bodyScrollWidth <= data.innerWidth, { document: data.scrollWidth, body: data.bodyScrollWidth, innerWidth: data.innerWidth });
      check(`${width} ${label}: no edge overflow`, data.badCount === 0, data.bad);
      if (data.form) check(`${width} ${label}: form stays inside`, data.form.scrollWidth <= data.form.clientWidth + 1, data.form);
    };
    const actionLayout = (width, data) => {
      const label = 'actions stay compact on one row';
      const entries = data.entries.filter(entry => entry.buttons.length === 2);
      check(`${width} ${label}`, entries.length === data.entries.length && entries.every(entry => {
        const buttons = entry.buttons;
        return entry.actions && Math.abs(buttons[0].top - buttons[1].top) <= 1 && buttons[0].left < buttons[1].left &&
          buttons.every(button => button.width < entry.actions.width - 10 && button.left >= 0 && button.right <= data.innerWidth);
      }), data.entries);
      check(`${width} entries have unique accessible action names`, entries.every(entry => {
        const labels = entry.buttons.map(button => button.label);
        return labels.every(Boolean) && new Set(labels).size === labels.length;
      }), entries.map(entry => entry.buttons.map(button => button.label)));
    };
    const pressKey = async (key, code, keyCode, text = '') => {
      await cdp.send('Input.dispatchKeyEvent', { type: 'keyDown', key, code, windowsVirtualKeyCode: keyCode, nativeVirtualKeyCode: keyCode, ...(text ? { text, unmodifiedText: text } : {}) });
      await cdp.send('Input.dispatchKeyEvent', { type: 'keyUp', key, code, windowsVirtualKeyCode: keyCode, nativeVirtualKeyCode: keyCode });
    };
    const pressTab = () => pressKey('Tab', 'Tab', 9);
    const pressEnter = () => pressKey('Enter', 'Enter', 13, '\r');
    const activeElement = () => evaluate(`(() => {
      const el = document.activeElement;
      if (!el) return null;
      const rect = el.getBoundingClientRect();
      const style = getComputedStyle(el);
      return {
        id: el.id || '', tag: el.tagName,
        text: (el.textContent || '').replace(/\\s+/g, ' ').trim().slice(0, 80),
        label: el.getAttribute('aria-label') || '',
        width: Math.round(rect.width), height: Math.round(rect.height),
        outlineStyle: style.outlineStyle, outlineWidth: parseFloat(style.outlineWidth) || 0,
      };
    })()`);
    const focusElement = id => evaluate(`(() => {
      const el = document.getElementById(${JSON.stringify(id)});
      if (!el) return { error: 'missing' };
      el.focus({ preventScroll: true });
      return { active: document.activeElement === el, id: el.id };
    })()`);
    const tabTo = async (id, limit = 30) => {
      const seen = [];
      for (let step = 0; step < limit; step++) {
        await pressTab();
        const info = await activeElement();
        if (info) {
          seen.push(info.id || info.tag);
          if (info.id === id) return { found: true, info, seen };
        }
        await sleep(10);
      }
      return { found: false, seen };
    };
    const mainMeasure = () => evaluate(`(() => {
      const detail = selector => {
        const el = document.querySelector(selector);
        if (!el || el.hidden || el.closest('[hidden]')) return null;
        const rect = el.getBoundingClientRect();
        return { left: Math.round(rect.left), right: Math.round(rect.right), top: Math.round(rect.top), bottom: Math.round(rect.bottom), width: Math.round(rect.width), height: Math.round(rect.height), scrollWidth: el.scrollWidth, clientWidth: el.clientWidth };
      };
      const bad = [];
      for (const el of document.querySelectorAll('body *')) {
        if (el.closest('[hidden]')) continue;
        const rect = el.getBoundingClientRect();
        if (rect.width > 0 && (rect.right > innerWidth + 1 || rect.left < -1)) {
          bad.push({ tag: el.tagName, id: el.id, text: (el.textContent || '').replace(/\\s+/g, ' ').trim().slice(0, 30), left: Math.round(rect.left), right: Math.round(rect.right) });
        }
      }
      return {
        innerWidth, scrollWidth: document.documentElement.scrollWidth, bodyScrollWidth: document.body.scrollWidth,
        badCount: bad.length, bad: bad.slice(0, 12),
        entry: detail('#entry-form-panel'), worldCanvas: detail('#world-canvas'), fieldCanvas: detail('#field-canvas'),
        worldControls: [...document.querySelectorAll('.world-controls > div')].filter(el => !el.closest('[hidden]')).map(el => {
          const rect = el.getBoundingClientRect();
          return { left: Math.round(rect.left), right: Math.round(rect.right), top: Math.round(rect.top), bottom: Math.round(rect.bottom), width: Math.round(rect.width) };
        }),
        fieldSelection: detail('.field-selection-grid'),
      };
    })()`);
    const checkNoOverflow = (width, label, data) => {
      check(`${width} ${label}: no horizontal scroll`, data.scrollWidth <= data.innerWidth && data.bodyScrollWidth <= data.innerWidth, { document: data.scrollWidth, body: data.bodyScrollWidth, innerWidth: data.innerWidth });
      check(`${width} ${label}: no edge overflow`, data.badCount === 0, data.bad);
      if (data.worldCanvas) check(`${width} ${label}: the world canvas stays in view`, data.worldCanvas.left >= 0 && data.worldCanvas.right <= data.innerWidth && data.worldCanvas.width > 200, data.worldCanvas);
      if (data.fieldCanvas) check(`${width} ${label}: the field canvas stays in view`, data.fieldCanvas.left >= 0 && data.fieldCanvas.right <= data.innerWidth && data.fieldCanvas.width > 200, data.fieldCanvas);
    };
    const canvasPixels = selector => evaluate(`(() => {
      const canvas = document.querySelector(${JSON.stringify(selector)});
      if (!canvas) return { error: 'missing' };
      const data = canvas.getContext('2d').getImageData(0, 0, canvas.width, canvas.height).data;
      let opaque = 0;
      for (let index = 3; index < data.length; index += 4000) if (data[index]) opaque++;
      return { width: canvas.width, height: canvas.height, opaque };
    })()`);
    const accessibleNames = () => evaluate(`(() => {
      const label = id => {
        const el = document.getElementById(id);
        return el ? { labels: [...el.labels || []].map(node => node.textContent.trim()), aria: el.getAttribute('aria-label') || '' } : null;
      };
      return {
        name: label('name'), build: label('build'), seed: label('seed'),
        fieldObject: label('field-object'), fieldDestination: label('field-destination'),
        worldCanvas: label('world-canvas'), fieldCanvas: label('field-canvas'),
        unnamedButtons: [...document.querySelectorAll('button')].filter(button => !button.hidden && button.offsetParent !== null && !button.textContent.trim() && !button.getAttribute('aria-label') && !button.getAttribute('title')).map(button => button.id || button.textContent),
      };
    })()`);
    const runMain = async (width, label) => {
      const height = width > 760 ? 900 : 844;
      await cdp.send('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: 1, mobile: false });
      await cdp.send('Page.bringToFront');
      const exceptionStart = exceptions.length;
      const consoleErrorStart = consoleMessages.filter(entry => entry.type === 'error').length;
      const logErrorStart = logs.filter(entry => entry.level === 'error' && !/favicon\.ico/.test(entry.url || '')).length;
      await cdp.send('Storage.clearDataForOrigin', { origin: base, storageTypes: 'all' });
      const catalogResponse = await fetchWithTimeout(base + '/catalog', { cache: 'no-store' });
      check(`${width} ${label}: the host answers /catalog before the page loads`, catalogResponse.ok, { status: catalogResponse.status });
      if (!catalogResponse.ok) throw new Error('GET /catalog failed: ' + catalogResponse.status);
      const catalog = await catalogResponse.json();
      check(`${width} ${label}: the catalog lists five starter projects`, Array.isArray(catalog.engine && catalog.engine.projects) && catalog.engine.projects.length >= 5, catalog.engine && catalog.engine.projects && catalog.engine.projects.length);
      const current = await evaluate('({ path: location.pathname, search: location.search })');
      const loaded = cdp.waitFor('Page.loadEventFired');
      if (current.path === '/' && !current.search) await cdp.send('Page.reload', { ignoreCache: true });
      else await cdp.send('Page.navigate', { url: base + '/' });
      await loaded;
      await waitUntil(`document.readyState === 'complete' && document.getElementById('launcher') && !document.getElementById('launcher').hidden`, `${width} ${label} launcher ready`);
      check(`${width} ${label}: the launcher starts from a clean browser state`, await evaluate(`document.getElementById('game').hidden && !document.getElementById('entry').hidden`), null);
      const catalogReady = `window.RoseCreator && window.RoseCreator.ready && document.querySelectorAll('#project-template option').length >= 5`;
      await waitUntil(catalogReady, `${width} ${label} catalog ready`);
      await sleep(250);

      const launcherStops = [];
      let onNewProject = false;
      for (let step = 0; step < 10; step++) {
        await pressTab();
        const info = await activeElement();
        if (info) {
          launcherStops.push(info);
          if (info.id === 'new-project') { onNewProject = true; break; }
        }
      }
      check(`${width} ${label}: NEW PROJECT is reachable with Tab`, onNewProject, launcherStops.map(entry => entry.id || entry.tag));
      const newProject = launcherStops.find(entry => entry.id === 'new-project');
      check(`${width} ${label}: NEW PROJECT shows a focus ring`, Boolean(newProject && newProject.outlineStyle !== 'none' && newProject.outlineWidth >= 1), newProject);
      await pressEnter();
      await waitUntil(`!document.getElementById('entry-form-panel').hidden`, `${width} ${label} creation form`);
      await sleep(250);

      let layout = await mainMeasure();
      checkNoOverflow(width, `${label} creation`, layout);
      check(`${width} ${label}: the creation form stays inside its panel`, Boolean(layout.entry && layout.entry.scrollWidth <= layout.entry.clientWidth + 1), layout.entry);

      await focusElement('crt');
      const formStops = [];
      for (let step = 0; step < 16; step++) {
        await pressTab();
        const info = await activeElement();
        if (info) {
          formStops.push(info);
          if (info.id === 'seed') break;
        }
      }
      const formIds = formStops.map(entry => entry.id || entry.tag);
      check(`${width} ${label}: name, build and seed are in the Tab order`, ['name', 'build', 'seed'].every(id => formIds.includes(id)), formIds);
      const nameFocus = formStops.find(entry => entry.id === 'name');
      check(`${width} ${label}: the name field shows a focus ring`, Boolean(nameFocus && nameFocus.outlineStyle !== 'none' && nameFocus.outlineWidth >= 1), nameFocus);
      const creationButtons = await evaluate(`['project-apply','project-save','project-load','project-export','entry-submit','entry-back'].map(id => { const el = document.getElementById(id); return el ? { id, text: el.textContent.trim(), aria: el.getAttribute('aria-label') || '' } : { id, missing: true }; })`);
      check(`${width} ${label}: creation buttons have accessible names`, creationButtons.every(entry => !entry.missing && Boolean(entry.text || entry.aria)), creationButtons);

      const templateTab = await tabTo('project-apply', 8);
      check(`${width} ${label}: APPLY TEMPLATE is reachable with Tab`, templateTab.found, templateTab.seen);
      check(`${width} ${label}: APPLY TEMPLATE shows a focus ring`, Boolean(templateTab.info && templateTab.info.outlineStyle !== 'none' && templateTab.info.outlineWidth >= 1), templateTab.info);
      await pressEnter();
      await waitUntil(`document.getElementById('seed').value.length > 0`, `${width} ${label} starter template applied`, 10000);
      const starterSeed = await evaluate(`document.getElementById('seed').value`);
      check(`${width} ${label}: a starter template fills the seed`, starterSeed === 'rose-balanced-survey', starterSeed);

      await evaluate(`document.getElementById('name').value = ''; true`);
      await focusElement('name');
      await cdp.send('Input.insertText', { text: `Browser ${width}` });
      const typedName = await evaluate(`document.getElementById('name').value`);
      check(`${width} ${label}: typing fills the name`, typedName === `Browser ${width}`, typedName);
      await evaluate(`(() => {
        const build = document.getElementById('build');
        build.value = 'NanoClad Scout';
        build.dispatchEvent(new Event('change', { bubbles: true }));
        const seed = document.getElementById('seed');
        seed.value = ${JSON.stringify(`browser-check-${width}`)};
        seed.dispatchEvent(new Event('input', { bubbles: true }));
        return true;
      })()`);

      await focusElement('crt');
      const submitTab = await tabTo('entry-submit', 80);
      check(`${width} ${label}: CREATE PROJECT is reachable with Tab`, submitTab.found, submitTab.seen.slice(-20));
      check(`${width} ${label}: CREATE PROJECT shows a focus ring`, Boolean(submitTab.info && submitTab.info.outlineStyle !== 'none' && submitTab.info.outlineWidth >= 1), submitTab.info);
      await pressEnter();
      await waitUntil(`!document.getElementById('game').hidden && document.getElementById('connection').textContent === 'HOST CONNECTED'`, `${width} ${label} world created`, 30000);
      await sleep(350);
      layout = await mainMeasure();
      checkNoOverflow(width, `${label} after creation`, layout);

      await waitUntil(`!document.getElementById('start').hidden`, `${width} ${label} start control`);
      await focusElement('crt');
      const startTab = await tabTo('start', 10);
      check(`${width} ${label}: BEGIN WORLD is reachable with Tab`, startTab.found, startTab.seen);
      await pressEnter();
      await waitUntil(`document.getElementById('start').hidden`, `${width} ${label} world started`, 30000);

      await waitUntil(`!document.getElementById('open-world').hidden`, `${width} ${label} world map control`);
      await focusElement('crt');
      const worldTab = await tabTo('open-world', 12);
      check(`${width} ${label}: WORLD MAP is reachable with Tab`, worldTab.found, worldTab.seen);
      await pressEnter();
      await waitUntil(`!document.getElementById('atlas-panel').hidden`, `${width} ${label} world map open`);
      await sleep(500);
      layout = await mainMeasure();
      checkNoOverflow(width, `${label} world map`, layout);
      check(`${width} ${label}: the world canvas has a real size`, Boolean(layout.worldCanvas && layout.worldCanvas.width > 240 && layout.worldCanvas.height > 140), layout.worldCanvas);
      check(`${width} ${label}: world controls ${width <= 760 ? 'stack' : 'sit side by side'}`, layout.worldControls.length === 2 && (width <= 760 ? layout.worldControls[1].top >= layout.worldControls[0].bottom - 1 : layout.worldControls[1].left >= layout.worldControls[0].right - 1), layout.worldControls);
      await waitUntil(`(() => { const c = document.getElementById('world-canvas'); const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; for (let i = 3; i < d.length; i += 4000) if (d[i]) return true; return false; })()`, `${width} ${label} world canvas painted`, 10000);
      const worldPixels = await canvasPixels('#world-canvas');
      check(`${width} ${label}: the world canvas paints`, worldPixels.opaque > 0, worldPixels);

      await focusElement('world-canvas');
      const worldFocus = await activeElement();
      check(`${width} ${label}: the world canvas is focusable and named`, Boolean(worldFocus && worldFocus.id === 'world-canvas' && /^World map/.test(worldFocus.label)), worldFocus);
      check(`${width} ${label}: the world canvas shows a focus ring`, Boolean(worldFocus && worldFocus.outlineStyle !== 'none' && worldFocus.outlineWidth >= 1), worldFocus);
      await pressTab();
      const afterWorldCanvas = await activeElement();
      check(`${width} ${label}: Tab leaves the world canvas for a visible control`, Boolean(afterWorldCanvas && afterWorldCanvas.id !== 'world-canvas' && afterWorldCanvas.width > 0 && afterWorldCanvas.height > 0), afterWorldCanvas);

      const point = await evaluate(`(() => {
        const x = document.getElementById('world-x'), y = document.getElementById('world-y');
        x.value = '-9.8'; x.dispatchEvent(new Event('input', { bubbles: true }));
        y.value = '3.2'; y.dispatchEvent(new Event('input', { bubbles: true }));
        return [x.value, y.value];
      })()`);
      check(`${width} ${label}: the coordinate inputs accept the test point`, point[0] === '-9.8' && point[1] === '3.2', point);
      const goTab = await tabTo('world-point-go', 14);
      check(`${width} ${label}: GO is reachable with Tab`, goTab.found, goTab.seen);
      await pressEnter();
      await waitUntil(`/TRAVEL|ARRIV/i.test(document.getElementById('world-travel-status').textContent)`, `${width} ${label} travel started`, 15000);
      await waitUntil(`/ARRIV/i.test(document.getElementById('world-travel-status').textContent)`, `${width} ${label} travel arrived`, 45000);
      const route = await evaluate(`({ status: document.getElementById('world-travel-status').textContent, detail: document.getElementById('route-status').textContent })`);
      check(`${width} ${label}: the host reports the arrival point`, /ARRIV/i.test(route.status) && /WORLD \[-9\.80,3\.20\]/.test(route.detail), route);

      await focusElement('open-world');
      const enterTab = await tabTo('world-enter', 3);
      check(`${width} ${label}: LOCAL FIELD is reachable with Tab`, enterTab.found, enterTab.seen);
      await pressEnter();
      await waitUntil(`!document.getElementById('rose-field').hidden && document.getElementById('atlas-panel').hidden`, `${width} ${label} local field`, 30000);
      await sleep(500);
      layout = await mainMeasure();
      checkNoOverflow(width, `${label} local field`, layout);
      check(`${width} ${label}: the field canvas has a real size`, Boolean(layout.fieldCanvas && layout.fieldCanvas.width > 240 && layout.fieldCanvas.height > 140), layout.fieldCanvas);
      check(`${width} ${label}: the field selection grid stays inside the page`, Boolean(layout.fieldSelection && layout.fieldSelection.scrollWidth <= layout.fieldSelection.clientWidth + 1), layout.fieldSelection);
      await waitUntil(`(() => { const c = document.getElementById('field-canvas'); const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; for (let i = 3; i < d.length; i += 4000) if (d[i]) return true; return false; })()`, `${width} ${label} field canvas painted`, 15000);
      const fieldPixels = await canvasPixels('#field-canvas');
      check(`${width} ${label}: the field canvas paints`, fieldPixels.opaque > 0, fieldPixels);

      await focusElement('field-canvas');
      const fieldFocus = await activeElement();
      check(`${width} ${label}: the field canvas is focusable and named`, Boolean(fieldFocus && fieldFocus.id === 'field-canvas' && /^Isometric hex field/.test(fieldFocus.label)), fieldFocus);
      check(`${width} ${label}: the field canvas shows a focus ring`, Boolean(fieldFocus && fieldFocus.outlineStyle !== 'none' && fieldFocus.outlineWidth >= 1), fieldFocus);
      await pressKey('2', 'Digit2', 50);
      await waitUntil(`document.getElementById('cursor-interact').getAttribute('aria-pressed') === 'true'`, `${width} ${label} key 2`, 5000);
      await pressKey('1', 'Digit1', 49);
      await waitUntil(`document.getElementById('cursor-move').getAttribute('aria-pressed') === 'true'`, `${width} ${label} key 1`, 5000);
      const hint = await evaluate(`document.getElementById('field-cursor-hint').textContent`);
      check(`${width} ${label}: key 1 restores the MOVE hint`, /MOVE/.test(hint), hint);
      await pressTab();
      const afterFieldCanvas = await activeElement();
      check(`${width} ${label}: Tab leaves the field canvas for a visible control`, Boolean(afterFieldCanvas && afterFieldCanvas.id !== 'field-canvas' && afterFieldCanvas.width > 0 && afterFieldCanvas.height > 0), afterFieldCanvas);

      const named = await accessibleNames();
      check(`${width} ${label}: the name, build and seed fields have labels`, Boolean(named.name && named.name.labels.some(text => /Your name/.test(text)) && named.build && named.build.labels.some(text => /Background/.test(text)) && named.seed && named.seed.labels.some(text => /World seed/.test(text))), named);
      check(`${width} ${label}: both canvases have accessible names`, Boolean(named.worldCanvas && /World map/.test(named.worldCanvas.aria) && named.fieldCanvas && /Isometric hex field/.test(named.fieldCanvas.aria)), named);
      check(`${width} ${label}: no visible button lacks an accessible name`, named.unnamedButtons.length === 0, named.unnamedButtons);
      check(`${width} ${label}: the scene and destination selectors have labels`, Boolean(named.fieldObject && /Scene objects/.test(named.fieldObject.labels.join(' ')) && named.fieldDestination && /Walkable destination/.test(named.fieldDestination.labels.join(' '))), named);

      const exceptionNow = exceptions.length;
      const consoleErrorNow = consoleMessages.filter(entry => entry.type === 'error').length;
      const logErrorNow = logs.filter(entry => entry.level === 'error' && !/favicon\.ico/.test(entry.url || '')).length;
      check(`${width} ${label}: no page console error or exception`, exceptionNow === exceptionStart && consoleErrorNow === consoleErrorStart && logErrorNow === logErrorStart, { exceptions: exceptions.slice(exceptionStart), consoleMessages: consoleMessages.filter(entry => entry.type === 'error'), logs: logs.filter(entry => entry.level === 'error') });
    };

    const launcherFacts = async () => evaluate(`({
      resumeHidden: document.getElementById('resume').hidden,
      resumeText: document.getElementById('resume').textContent,
      seat: document.getElementById('launcher-session').textContent,
      session: sessionStorage.getItem('rose-session'),
      error: document.getElementById('error').textContent,
    })`);
    const pageFacts = async () => evaluate(`(() => {
      const raw = sessionStorage.getItem('rose-session');
      const stored = raw ? JSON.parse(raw) : null;
      return {
        stored: stored ? { id: stored.id, code: stored.code } : null,
        entryHidden: document.getElementById('entry').hidden,
        gameHidden: document.getElementById('game').hidden,
        connection: document.getElementById('connection').textContent,
        worldCode: document.getElementById('world-code').textContent,
        me: document.getElementById('me').textContent,
        inventory: document.getElementById('inventory').textContent,
        sheet: document.getElementById('character-sheet').textContent,
        error: document.getElementById('error').textContent,
      };
    })()`);
    const openWorldMap = async label => {
      await focusElement('open-world');
      await pressEnter();
      await waitUntil(`!document.getElementById('atlas-panel').hidden`, label + ' world map open', 10000);
      await sleep(250);
      return evaluate(`document.getElementById('route-status').textContent`);
    };
    const readState = async seat => {
      const answer = await evaluate(`fetch('/api', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(${JSON.stringify({ code: seat.code, id: seat.id, token: seat.token, op: 'state' })}) }).then(async response => ({ status: response.status, body: await response.json() }))`);
      if (answer.status !== 200) throw new Error('The host state read failed: ' + answer.status + ' ' + JSON.stringify(answer.body));
      return answer.body;
    };
    // The revision advances with actions; every other field must survive the resume.
    const worldDiff = (before, after) => {
      const changed = [];
      for (const key of Object.keys(before)) {
        if (key === 'revision' || JSON.stringify(before[key]) === JSON.stringify(after[key])) continue;
        const left = before[key], right = after[key];
        if (left && right && typeof left === 'object' && !Array.isArray(left)) {
          // Action availability is computed from the settled encounter and is not saved state.
          const children = Object.keys(left).filter(name => !(key === 'scene' && name === 'action_availability') && JSON.stringify(left[name]) !== JSON.stringify(right[name]));
          changed.push(...children.map(name => key + '.' + name));
        } else changed.push(key);
      }
      return changed;
    };
    const resumeSeat = async label => {
      await focusElement('resume');
      const focus = await activeElement();
      check(`${label}: RESUME shows a focus ring`, Boolean(focus && focus.id === 'resume' && focus.outlineStyle !== 'none' && focus.outlineWidth >= 1), focus);
      // Activate the page control directly so a lost key event cannot look like a lost seat.
      await evaluate(`document.getElementById('resume').click(); true`);
      await waitUntil(`!document.getElementById('game').hidden || document.getElementById('error').textContent.length > 0`, `${label} RESUME answer`, 15000);
      const started = await evaluate(`({
        gameHidden: document.getElementById('game').hidden,
        connection: document.getElementById('connection').textContent,
        error: document.getElementById('error').textContent,
        stored: Boolean(sessionStorage.getItem('rose-session')),
      })`);
      check(`${label}: RESUME starts the recorded world`, Boolean(started.stored) && !started.gameHidden && started.connection === 'HOST CONNECTED' && started.error === '', started);
      await waitUntil(`!document.getElementById('game').hidden && document.getElementById('connection').textContent === 'HOST CONNECTED'`, `${label} resumed seat`, 30000);
      await sleep(400);
    };

    const runSaveResume = async width => {
      const label = `${width} save/resume`;
      const height = width > 760 ? 900 : 844;
      const backupDir = path.join(temp, 'backups');
      await cdp.send('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: 1, mobile: false });
      const checkLayout = async state => {
        const layout = await mainMeasure();
        checkNoOverflow(width, `save/resume ${state}`, layout);
      };
      const routeBefore = await openWorldMap(`${label} before reload`);
      // Entering the local field stops the route but keeps the arrival point.
      check(`${label}: the world map shows the arrival before the reload`, /^STOPPED/.test(routeBefore) && /WORLD \[-9\.80,3\.20\]/.test(routeBefore), routeBefore);
      const before = await pageFacts();
      const seat = await evaluate(`JSON.parse(localStorage.getItem('rose-session'))`);
      const worldBefore = await readState(seat);
      check(`${label}: the page holds the created room and seat`, Boolean(before.stored) && before.worldCode.includes(before.stored.code) && /1\/6 EXPLORERS/.test(before.worldCode), { stored: before.stored, worldCode: before.worldCode });
      check(`${label}: the seat keeps the explorer name`, before.me.includes(`Browser ${width}`), before.me);
      check(`${label}: the seat keeps its supplies`, before.inventory.length > 0, before.inventory);
      check(`${label}: the page has no error before the reload`, before.error === '', before.error);

      // A plain reload keeps the tab seat, so the page resumes without RESUME.
      check(`${label}: the tab and the browser hold the same seat before the plain reload`, Boolean(before.stored) && before.stored.id === seat.id && before.stored.code === seat.code, { tab: before.stored, recorded: { id: seat.id, code: seat.code } });
      const plainLoaded = cdp.waitFor('Page.loadEventFired');
      await cdp.send('Page.reload', { ignoreCache: true });
      await plainLoaded;
      await waitUntil(`document.readyState === 'complete' && document.getElementById('entry').hidden && !document.getElementById('game').hidden && document.getElementById('connection').textContent === 'HOST CONNECTED' && window.RoseCreator && window.RoseCreator.ready`, `${label} automatic resume after a plain reload`, 30000);
      await sleep(400);
      await checkLayout('game panel after plain reload');
      const auto = await pageFacts();
      check(`${label}: a plain reload resumes automatically without RESUME`, auto.entryHidden && !auto.gameHidden && auto.connection === 'HOST CONNECTED' && auto.error === '', auto);
      check(`${label}: the plain reload resumes the same seat`, Boolean(auto.stored) && auto.stored.id === before.stored.id && auto.stored.code === before.stored.code && auto.worldCode.includes(before.stored.code), { before: before.stored, after: auto.stored, worldCode: auto.worldCode });
      check(`${label}: the plain reload keeps the explorer, supplies and character sheet`, auto.me.includes(`Browser ${width}`) && auto.inventory === before.inventory && auto.sheet === before.sheet, { me: auto.me, inventory: auto.inventory, sameSheet: auto.sheet === before.sheet });
      const autoSeat = await evaluate(`JSON.parse(sessionStorage.getItem('rose-session'))`);
      const worldAfterPlain = await readState(autoSeat);
      const plainDiff = worldDiff(worldBefore, worldAfterPlain);
      check(`${label}: the plain reload keeps the saved world`, plainDiff.length === 0, { changed: plainDiff });
      const routeAfterPlain = await openWorldMap(`${label} after plain reload`);
      await checkLayout('world map after plain reload');
      check(`${label}: the plain reload keeps the traveled point`, /^STOPPED/.test(routeAfterPlain) && /WORLD \[-9\.80,3\.20\]/.test(routeAfterPlain), routeAfterPlain);

      // A closed tab loses its sessionStorage seat but keeps the recorded seat in localStorage.
      await evaluate(`sessionStorage.removeItem('rose-session'); true`);
      const loaded = cdp.waitFor('Page.loadEventFired');
      await cdp.send('Page.reload', { ignoreCache: true });
      await loaded;
      await waitUntil(`document.readyState === 'complete' && document.getElementById('launcher') && !document.getElementById('launcher').hidden && !document.getElementById('resume').hidden`, `${label} launcher after reload`, 20000);
      await checkLayout('launcher after reload');
      await waitUntil(`/^Last copy: \\d{4}-\\d{2}-\\d{2} \\d{2}:\\d{2}:\\d{2}$/.test(document.getElementById('save-last-copy').textContent)`, `${label} last-copy time`, 15000);
      const savePanel = await evaluate(`(() => {
        const panel = document.getElementById('save-protection'), button = document.getElementById('save-download'), backupNow = document.getElementById('save-backup-now'), lastCopy = document.getElementById('save-last-copy'), input = document.getElementById('save-restore-file'), confirm = document.getElementById('save-restore');
        const rect = panel.getBoundingClientRect();
        return { visible: !panel.hidden && !document.getElementById('launcher').hidden && panel.offsetParent !== null && button.offsetParent !== null && backupNow.offsetParent !== null && lastCopy.offsetParent !== null && input.offsetParent !== null && confirm.hidden, download: button.textContent, backupNow: backupNow.textContent, lastCopy: lastCopy.textContent, file: input.type, left: Math.round(rect.left), right: Math.round(rect.right), width: innerWidth };
      })()`);
      check(`${label}: the launcher offers save copy download and restore`, savePanel.visible && savePanel.download === 'DOWNLOAD SAVE COPY →' && savePanel.backupNow === 'BACK UP NOW →' && /^Last copy: \d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$/.test(savePanel.lastCopy) && savePanel.file === 'file' && savePanel.left >= 0 && savePanel.right <= savePanel.width, savePanel);
      const copiesBefore = await evaluate(`document.getElementById('save-backup-select').children.length`);
      await evaluate(`document.getElementById('save-backup-now').click(); true`);
      await waitUntil(`/^Saved worlds-\\d{4}-\\d{2}-\\d{2}-\\d{6}(-\\d+)?\\.rose-save with \\d+ saved worlds? and \\d+ lore entr(?:y|ies)\\.$/.test(document.getElementById('save-message').textContent) && document.getElementById('save-backup-select').children.length > ${copiesBefore}`, `${label} BACK UP NOW`, 30000);
      const backedUp = await evaluate(`({ message: document.getElementById('save-message').textContent, lastCopy: document.getElementById('save-last-copy').textContent, disabled: document.getElementById('save-backup-now').disabled })`);
      check(`${label}: BACK UP NOW makes a dated copy and updates the last-copy time`, /^Saved worlds-.*\.rose-save with \d+ saved worlds? and \d+ lore entr(?:y|ies)\.$/.test(backedUp.message) && /^Last copy: \d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$/.test(backedUp.lastCopy) && !backedUp.disabled, backedUp);
      const saveCopy = await evaluate(`fetch('/save-copy').then(async response => { const bytes = new Uint8Array(await response.arrayBuffer()); let binary = ''; for (let i = 0; i < bytes.length; i += 32768) binary += String.fromCharCode(...bytes.subarray(i, i + 32768)); return { status: response.status, type: response.headers.get('Content-Type'), disposition: response.headers.get('Content-Disposition'), head: String.fromCharCode(...bytes.slice(0, 4)), hasLore: binary.includes('lore-pack/pack.json'), size: bytes.length, base64: btoa(binary) }; })`);
      check(`${label}: the host serves a dated save copy with the lore pack`, saveCopy.status === 200 && saveCopy.type === 'application/vnd.rose.save' && /^attachment; filename="Rose-save-copy-\d{4}-\d{2}-\d{2}-\d{6}(-\d+)?\.rose-save"$/.test(saveCopy.disposition) && saveCopy.head.startsWith('PK') && saveCopy.hasLore && saveCopy.size > 0 && saveCopy.base64.length > 0, { ...saveCopy, base64: 'omitted' });
      const copyFile = path.join(temp, 'Rose-save-copy-browser.rose-save');
      fs.writeFileSync(copyFile, Buffer.from(saveCopy.base64, 'base64'));
      const doc = await cdp.send('DOM.getDocument', { depth: 0 });
      const { nodeId: restoreInput } = await cdp.send('DOM.querySelector', { nodeId: doc.root.nodeId, selector: '#save-restore-file' });
      await cdp.send('DOM.setFileInputFiles', { nodeId: restoreInput, files: [copyFile] });
      await waitUntil(`!document.getElementById('save-restore').hidden && /^Selected “Rose-save-copy-browser\\.rose-save”\\./.test(document.getElementById('save-message').textContent)`, `${label} save copy chosen`, 10000);
      const chosenCopy = await evaluate(`({ message: document.getElementById('save-message').textContent, confirm: document.getElementById('save-restore').textContent, hidden: document.getElementById('save-restore').hidden })`);
      check(`${label}: the launcher asks before replacing worlds`, !chosenCopy.hidden && chosenCopy.confirm === 'REPLACE ALL WORLDS →' && /Press REPLACE ALL WORLDS to restore it/.test(chosenCopy.message), chosenCopy);
      await evaluate(`document.getElementById('save-restore').click(); true`);
      await waitUntil(`/^Restored \\d+ saved worlds? from Rose-save-copy-browser\\.rose-save\\. The previous database and lore pack are kept as worlds-before-restore-/.test(document.getElementById('save-message').textContent)`, `${label} save copy restored`, 30000);
      const restoredCopy = await evaluate(`({ message: document.getElementById('save-message').textContent, confirmHidden: document.getElementById('save-restore').hidden, inputValue: document.getElementById('save-restore-file').value, panelVisible: document.getElementById('save-protection').offsetParent !== null })`);
      const safetyMatch = restoredCopy.message.match(/kept as (worlds-before-restore-[\w-]+\.rose-save)\.$/);
      const safetyPath = safetyMatch ? path.join(backupDir, safetyMatch[1]) : '';
      const safetyHeader = safetyPath && fs.existsSync(safetyPath) ? zipDatabaseBytes(safetyPath).subarray(0, 15).toString('ascii') : '';
      const restoredWorlds = Number((restoredCopy.message.match(/^Restored (\d+) saved worlds?/) || [])[1]);
      check(`${label}: the launcher restores the chosen save copy`, restoredWorlds >= 1 && restoredCopy.confirmHidden && restoredCopy.inputValue === '' && restoredCopy.panelVisible, restoredCopy);
      check(`${label}: the restore keeps a dated safety copy`, Boolean(safetyPath) && safetyHeader === 'SQLite format 3', { safetyPath, safetyHeader });
      await checkLayout('launcher after restore');
      const reloaded = await launcherFacts();
      check(`${label}: a reload without the tab seat offers RESUME`, !reloaded.resumeHidden && reloaded.resumeText === 'RESUME SAVED SESSION →' && reloaded.session === null && reloaded.error === '', reloaded);
      check(`${label}: the launcher names the recorded seat and room`, reloaded.seat === `RECORDED SEAT · ROOM ${before.stored.code}` && reloaded.error === '', { seat: reloaded.seat, error: reloaded.error });
      await resumeSeat(`${label} after reload`);
      await checkLayout('game panel after reload resume');
      const resumed = await pageFacts();
      check(`${label}: the reload resumes the same seat`, Boolean(resumed.stored) && resumed.stored.id === before.stored.id && resumed.stored.code === before.stored.code && resumed.worldCode.includes(before.stored.code), { before: before.stored, after: resumed.stored, worldCode: resumed.worldCode });
      check(`${label}: the reload keeps the explorer, supplies and character sheet`, resumed.me.includes(`Browser ${width}`) && resumed.inventory === before.inventory && resumed.sheet === before.sheet, { me: resumed.me, inventory: resumed.inventory, sameSheet: resumed.sheet === before.sheet });
      check(`${label}: the resumed page shows no error`, resumed.error === '' && !resumed.gameHidden && resumed.connection === 'HOST CONNECTED', resumed);
      const resumedSeat = await evaluate(`JSON.parse(sessionStorage.getItem('rose-session'))`);
      const worldAfterReload = await readState(resumedSeat);
      const reloadDiff = worldDiff(worldBefore, worldAfterReload);
      check(`${label}: the reload keeps the saved world`, reloadDiff.length === 0, { changed: reloadDiff });
      const routeAfterReload = await openWorldMap(`${label} after reload`);
      await checkLayout('world map after reload resume');
      check(`${label}: the resumed seat stands at the traveled point`, /^STOPPED/.test(routeAfterReload) && /WORLD \[-9\.80,3\.20\]/.test(routeAfterReload), routeAfterReload);

      await evaluate(`sessionStorage.removeItem('rose-session'); true`);
      await cdp.send('Page.navigate', { url: 'about:blank' });
      let blank = false;
      for (let attempt = 0; attempt < 100 && !blank; attempt++) {
        try { blank = await evaluate(`location.href === 'about:blank' && document.readyState === 'complete'`); } catch {}
        if (!blank) await sleep(100);
      }
      check(`${label}: the page is closed before the host stops`, blank, blank);
      await sleep(500);
      await stopProcess(host, 'Rose host');
      host = null;
      const databaseBefore = fs.existsSync(database) ? fs.statSync(database).size : -1;
      check(`${label}: the world database is on disk before the restart`, databaseBefore > 0, { database, size: databaseBefore });
      await startHostWithRetry();
      const databaseAfter = fs.existsSync(database) ? fs.statSync(database).size : -1;
      check(`${label}: the world database survives the restart`, databaseAfter > 0, { size: databaseAfter });
      const backupNames = fs.existsSync(backupDir) ? fs.readdirSync(backupDir).filter(name => /^worlds-\d{4}-\d{2}-\d{2}-\d{6}(-\d+)?\.rose-save$/.test(name)).sort() : [];
      const latestBackup = backupNames.length ? path.join(backupDir, backupNames[backupNames.length - 1]) : '';
      const latestBackupDb = latestBackup ? zipDatabaseBytes(latestBackup) : Buffer.alloc(0);
      check(`${label}: the host made a dated startup copy on each start`, backupNames.length >= 2 && latestBackupDb.length > 0 && latestBackupDb.subarray(0, 15).toString('ascii') === 'SQLite format 3', { backupNames, latestSize: latestBackupDb.length });
      const loadedAgain = cdp.waitFor('Page.loadEventFired');
      await cdp.send('Page.navigate', { url: base + '/' });
      await loadedAgain;
      await waitUntil(`document.readyState === 'complete' && document.getElementById('launcher') && !document.getElementById('launcher').hidden && !document.getElementById('resume').hidden`, `${label} launcher after host restart`, 20000);
      await checkLayout('launcher after host restart');
      const restarted = await launcherFacts();
      check(`${label}: the restarted host offers the recorded seat`, !restarted.resumeHidden && restarted.seat === `RECORDED SEAT · ROOM ${before.stored.code}` && restarted.error === '', { seat: restarted.seat, error: restarted.error });
      await resumeSeat(`${label} after host restart`);
      await checkLayout('game panel after host restart resume');
      const afterRestart = await pageFacts();
      check(`${label}: the restarted host resumes the same seat`, Boolean(afterRestart.stored) && afterRestart.stored.id === before.stored.id && afterRestart.stored.code === before.stored.code && afterRestart.worldCode.includes(before.stored.code), { before: before.stored, after: afterRestart.stored, worldCode: afterRestart.worldCode });
      check(`${label}: the restarted world keeps the explorer, supplies and character sheet`, afterRestart.me.includes(`Browser ${width}`) && afterRestart.inventory === before.inventory && afterRestart.sheet === before.sheet, { me: afterRestart.me, inventory: afterRestart.inventory, sameSheet: afterRestart.sheet === before.sheet });
      check(`${label}: the restarted page shows no error`, afterRestart.error === '' && !afterRestart.gameHidden && afterRestart.connection === 'HOST CONNECTED', afterRestart);
      const restartedSeat = await evaluate(`JSON.parse(sessionStorage.getItem('rose-session'))`);
      const worldAfterRestart = await readState(restartedSeat);
      const restartDiff = worldDiff(worldBefore, worldAfterRestart);
      check(`${label}: the restart keeps the saved world`, restartDiff.length === 0, { changed: restartDiff });
      const routeAfterRestart = await openWorldMap(`${label} after host restart`);
      await checkLayout('world map after host restart resume');
      check(`${label}: the restarted world keeps the traveled point`, /^STOPPED/.test(routeAfterRestart) && /WORLD \[-9\.80,3\.20\]/.test(routeAfterRestart), routeAfterRestart);
    };

    const runRecovery = async () => {
      const backupDir = path.join(temp, 'backups');
      const closePage = async label => {
        await evaluate(`sessionStorage.removeItem('rose-session'); true`);
        await cdp.send('Page.navigate', { url: 'about:blank' });
        let blank = false;
        for (let attempt = 0; attempt < 100 && !blank; attempt++) {
          try { blank = await evaluate(`location.href === 'about:blank' && document.readyState === 'complete'`); } catch {}
          if (!blank) await sleep(100);
        }
        check(`${label}: the page is closed before the host stops`, blank, blank);
        await sleep(500);
        await stopProcess(host, 'Rose host');
        host = null;
      };
      const openRecoveryLauncher = async (width, height, label) => {
        await cdp.send('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: 1, mobile: false });
        const loaded = cdp.waitFor('Page.loadEventFired');
        await cdp.send('Page.navigate', { url: base + '/' });
        await loaded;
        await waitUntil(`document.readyState === 'complete' && document.getElementById('save-recovery') && !document.getElementById('save-recovery').hidden && /not a SQLite database/.test(document.getElementById('save-recovery-reason').textContent)`, `${label} recovery launcher`, 20000);
        await sleep(250);
        const facts = await evaluate(`(() => {
          const panel = document.getElementById('save-recovery'), reason = document.getElementById('save-recovery-reason');
          const select = document.getElementById('save-backup-select'), wrap = document.getElementById('save-backups');
          const grid = document.getElementById('launcher-grid'), download = document.getElementById('save-download'), backupNow = document.getElementById('save-backup-now');
          const rect = panel.getBoundingClientRect();
          return {
            visible: !panel.hidden && panel.offsetParent !== null,
            reason: reason.textContent,
            gridHidden: grid.hidden && grid.offsetParent === null,
            downloadHidden: download.hidden && download.offsetParent === null,
            backupNowHidden: backupNow.hidden && backupNow.offsetParent === null,
            wrapVisible: !wrap.hidden && wrap.offsetParent !== null,
            options: [...select.options].map(option => ({ value: option.value, text: option.textContent })),
            placeholder: select.value,
            intro: document.getElementById('save-protection-intro').textContent,
            left: Math.round(rect.left), right: Math.round(rect.right), width: innerWidth,
            error: document.getElementById('error').textContent,
          };
        })()`);
        check(`${label}: the recovery panel is visible and explains the damage`, facts.visible && /recovery mode/.test(facts.reason) && /not a SQLite database/.test(facts.reason) && facts.reason.includes(database) && facts.reason.includes('backups') && facts.left >= 0 && facts.right <= facts.width, facts);
        check(`${label}: the launcher hides project creation and download during recovery`, facts.gridHidden && facts.downloadHidden && facts.backupNowHidden && /recovery mode/.test(facts.intro), facts);
        check(`${label}: the launcher lists checked dated backups`, facts.wrapVisible && facts.options.length >= 2 && facts.options[0].value === '' && facts.options.slice(1).every(option => /^worlds-(?:before-restore-)?\d{4}-\d{2}-\d{2}-\d{6}(?:-\d+)?\.rose-save$/.test(option.value) && /saved worlds?/.test(option.text)), facts.options);
        check(`${label}: no launcher error appears with the recovery panel`, facts.error === '', facts.error);
        return facts;
      };
      const restoredFacts = async label => {
        const facts = await evaluate(`({
          message: document.getElementById('save-message').textContent,
          recoveryHidden: document.getElementById('save-recovery').hidden,
          gridHidden: document.getElementById('launcher-grid').hidden,
          downloadHidden: document.getElementById('save-download').hidden,
          backupNowHidden: document.getElementById('save-backup-now').hidden,
          lastCopy: document.getElementById('save-last-copy').textContent,
          selectValue: document.getElementById('save-backup-select').value,
          backupConfirmHidden: document.getElementById('save-backup-restore').hidden,
          fileConfirmHidden: document.getElementById('save-restore').hidden,
          inputValue: document.getElementById('save-restore-file').value,
          intro: document.getElementById('save-protection-intro').textContent,
          error: document.getElementById('error').textContent,
        })`);
        check(`${label}: recovery mode clears after the restore`, facts.recoveryHidden && !facts.gridHidden && !facts.downloadHidden && !facts.backupNowHidden && /^Last copy: \d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$/.test(facts.lastCopy) && /Rose copies the saved-worlds database/.test(facts.intro) && facts.selectValue === '' && facts.backupConfirmHidden && facts.fileConfirmHidden && facts.inputValue === '' && facts.error === '', facts);
        return facts;
      };

      // First recovery: restore the newest dated startup backup through the launcher at 1440px.
      const label = '1440 recovery';
      await closePage(label);
      const damaged = Buffer.from('damaged startup database bytes '.repeat(80));
      fs.writeFileSync(database, damaged);
      const outputStart = hostOutput.length;
      await startHostWithRetry();
      const health = await fetchWithTimeout(base + '/health').then(response => response.json());
      check(`${label}: a damaged database starts the host in recovery mode`, health.recovery === true, health);
      const startupText = hostOutput.slice(outputStart);
      check(`${label}: the host prints the recovery message`, /recovery mode/.test(startupText) && /not a SQLite database/.test(startupText) && startupText.includes(database) && startupText.includes('backups'), startupText);
      check(`${label}: the damaged database file is unchanged on startup`, fs.readFileSync(database).equals(damaged), { size: fs.readFileSync(database).length });
      const status = await fetchWithTimeout(base + '/save-status').then(response => response.json());
      check(`${label}: the status route reports recovery and lists dated backups`, status.recovery === true && /not a SQLite database/.test(status.error) && Array.isArray(status.backups) && status.backups.length >= 1, status);
      const apiRefused = await fetchWithTimeout(base + '/api', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ op: 'state', code: 'AAAAAAAA', id: 'x', token: 'y' }) });
      const apiBody = await apiRefused.json();
      check(`${label}: game requests are refused with a recovery message`, apiRefused.status === 503 && /recovery mode/.test(apiBody.error), { status: apiRefused.status, body: apiBody });
      const facts = await openRecoveryLauncher(1440, 900, label);
      const recoveryLayout = await mainMeasure();
      checkNoOverflow(1440, 'launcher in recovery', recoveryLayout);
      await cdp.send('Emulation.setDeviceMetricsOverride', { width: 390, height: 844, deviceScaleFactor: 1, mobile: false });
      await sleep(250);
      const narrowLayout = await mainMeasure();
      checkNoOverflow(390, 'launcher in recovery', narrowLayout);
      await cdp.send('Emulation.setDeviceMetricsOverride', { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
      await sleep(200);
      const backupName = facts.options.find(option => option.value).value;
      const backupWorlds = Number((facts.options.find(option => option.value === backupName).text.match(/(\d+) saved worlds?/) || [])[1]);
      await evaluate(`(() => { const select = document.getElementById('save-backup-select'); select.value = ${JSON.stringify(backupName)}; select.dispatchEvent(new Event('change', { bubbles: true })); return select.value; })()`);
      await waitUntil(`!document.getElementById('save-backup-restore').hidden && document.getElementById('save-message').textContent.startsWith('Selected dated backup ')`, `${label} dated backup chosen`, 10000);
      const chosen = await evaluate(`({ message: document.getElementById('save-message').textContent, confirm: document.getElementById('save-backup-restore').textContent, hidden: document.getElementById('save-backup-restore').hidden, fileHidden: document.getElementById('save-restore').hidden })`);
      check(`${label}: the launcher asks before restoring the dated backup`, !chosen.hidden && chosen.fileHidden && chosen.confirm === 'REPLACE ALL WORLDS →' && chosen.message.includes(backupName) && /Press REPLACE ALL WORLDS to restore it/.test(chosen.message), chosen);
      await evaluate(`document.getElementById('save-backup-restore').click(); true`);
      await waitUntil(`(() => { const m = document.getElementById('save-message').textContent; return /^Restored \\d+ saved worlds? from /.test(m) && m.includes(${JSON.stringify(backupName)}) && m.includes('worlds-before-restore-') && m.endsWith('.rose-save.'); })()`, `${label} dated backup restored`, 30000);
      await waitUntil(`document.getElementById('save-recovery').hidden && !document.getElementById('launcher-grid').hidden && !document.getElementById('save-download').hidden && document.getElementById('save-backup-select').value === ''`, `${label} launcher back to normal`, 10000);
      const restored = await restoredFacts(label);
      const restoredCount = Number((restored.message.match(/^Restored (\d+) saved worlds?/) || [])[1]);
      const safetyMatch = restored.message.match(/kept as (worlds-before-restore-[\w-]+\.rose-save)\.$/);
      const safetyPath = safetyMatch ? path.join(backupDir, safetyMatch[1]) : '';
      check(`${label}: the dated backup restores its saved worlds through the launcher`, restoredCount === backupWorlds && restoredCount >= 1, { restoredCount, backupWorlds, message: restored.message });
      check(`${label}: recovery keeps the damaged bytes as the safety copy`, Boolean(safetyPath) && fs.existsSync(safetyPath) && zipDatabaseBytes(safetyPath).equals(damaged), { safetyPath, size: safetyPath && fs.existsSync(safetyPath) ? fs.statSync(safetyPath).size : 0 });
      check(`${label}: the restored database is a SQLite file again`, fs.readFileSync(database).subarray(0, 15).toString('ascii') === 'SQLite format 3', { size: fs.statSync(database).size });
      const restoredLore = await fetchWithTimeout(base + '/lore-pack.json').then(response => response.json());
      check(`${label}: recovery restores the lore pack from the dated backup`, Array.isArray(restoredLore.entries) && restoredLore.entries.length >= 1, restoredLore);
      const restoredLayout = await mainMeasure();
      checkNoOverflow(1440, 'launcher after recovery restore', restoredLayout);
      const healthAfter = await fetchWithTimeout(base + '/health').then(response => response.json());
      const statusAfter = await fetchWithTimeout(base + '/save-status').then(response => response.json());
      check(`${label}: the host leaves recovery mode and reports the restored database`, healthAfter.recovery === false && statusAfter.recovery === false && Array.isArray(statusAfter.backups) && statusAfter.backups.length >= 1, { healthAfter, statusAfter });
      const created = await fetchWithTimeout(base + '/api', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ op: 'create', name: 'Recovery Check', build: 'Surveyor', seed: 'recovered', layout: 'legacy' }) });
      const createdBody = await created.json();
      check(`${label}: the recovered host creates a new saved world`, created.status === 200 && /^[A-Z2-9]{8}$/.test(createdBody.code || ''), { status: created.status, code: createdBody.code, error: createdBody.error });

      // Second recovery: upload a downloaded save copy through the launcher at 390px.
      const uploadLabel = '390 recovery';
      const copyResponse = await fetchWithTimeout(base + '/save-copy');
      const copyBytes = Buffer.from(await copyResponse.arrayBuffer());
      const copyFile = path.join(temp, 'Rose-save-copy-recovery.rose-save');
      fs.writeFileSync(copyFile, copyBytes);
      check(`${uploadLabel}: a save copy is downloaded before the damage`, copyResponse.status === 200 && copyBytes.subarray(0, 2).toString('ascii') === 'PK' && copyBytes.includes('lore-pack/pack.json'), { status: copyResponse.status, size: copyBytes.length });
      await closePage(uploadLabel);
      const damagedAgain = Buffer.from('damaged database before upload restore '.repeat(80));
      fs.writeFileSync(database, damagedAgain);
      await startHostWithRetry();
      const factsAgain = await openRecoveryLauncher(390, 844, uploadLabel);
      const uploadLayout = await mainMeasure();
      checkNoOverflow(390, 'launcher in recovery for upload', uploadLayout);
      const doc = await cdp.send('DOM.getDocument', { depth: 0 });
      const { nodeId: restoreInput } = await cdp.send('DOM.querySelector', { nodeId: doc.root.nodeId, selector: '#save-restore-file' });
      await cdp.send('DOM.setFileInputFiles', { nodeId: restoreInput, files: [copyFile] });
      await waitUntil(`!document.getElementById('save-restore').hidden && /^Selected “Rose-save-copy-recovery\\.rose-save”\\./.test(document.getElementById('save-message').textContent)`, `${uploadLabel} chosen`, 10000);
      const chosenUpload = await evaluate(`({ message: document.getElementById('save-message').textContent, confirm: document.getElementById('save-restore').textContent, hidden: document.getElementById('save-restore').hidden, backupValue: document.getElementById('save-backup-select').value, backupHidden: document.getElementById('save-backup-restore').hidden })`);
      check(`${uploadLabel}: the launcher asks before restoring the uploaded copy`, !chosenUpload.hidden && chosenUpload.backupHidden && chosenUpload.backupValue === '' && chosenUpload.confirm === 'REPLACE ALL WORLDS →' && /Press REPLACE ALL WORLDS to restore it/.test(chosenUpload.message), chosenUpload);
      await evaluate(`document.getElementById('save-restore').click(); true`);
      await waitUntil(`(() => { const m = document.getElementById('save-message').textContent; return /^Restored \\d+ saved worlds? from Rose-save-copy-recovery\\.rose-save\\./.test(m) && m.includes('worlds-before-restore-') && m.endsWith('.rose-save.'); })()`, `${uploadLabel} uploaded copy restored`, 30000);
      await waitUntil(`document.getElementById('save-recovery').hidden && !document.getElementById('launcher-grid').hidden && !document.getElementById('save-download').hidden && document.getElementById('save-backup-select').value === ''`, `${uploadLabel} launcher back to normal`, 10000);
      const restoredUpload = await restoredFacts(uploadLabel);
      const uploadSafety = (restoredUpload.message.match(/kept as (worlds-before-restore-[\w-]+\.rose-save)\.$/) || [])[1];
      const uploadSafetyPath = uploadSafety ? path.join(backupDir, uploadSafety) : '';
      const uploadCount = Number((restoredUpload.message.match(/^Restored (\d+) saved worlds?/) || [])[1]);
      check(`${uploadLabel}: the downloaded save copy restores through the recovery launcher`, uploadCount >= 1, { uploadCount, message: restoredUpload.message });
      check(`${uploadLabel}: recovery keeps the damaged bytes before the upload restore`, Boolean(uploadSafetyPath) && fs.existsSync(uploadSafetyPath) && zipDatabaseBytes(uploadSafetyPath).equals(damagedAgain), { uploadSafetyPath });
      const uploadLore = await fetchWithTimeout(base + '/lore-pack.json').then(response => response.json());
      check(`${uploadLabel}: recovery restores the lore pack from the uploaded save copy`, Array.isArray(uploadLore.entries) && uploadLore.entries.length >= 1, uploadLore);
      const uploadHealth = await fetchWithTimeout(base + '/health').then(response => response.json());
      check(`${uploadLabel}: the host leaves recovery mode after the uploaded restore`, uploadHealth.recovery === false && factsAgain.visible, { uploadHealth, factsAgain: factsAgain.visible });
      const uploadRestoredLayout = await mainMeasure();
      checkNoOverflow(390, 'launcher after recovery upload', uploadRestoredLayout);
    };

    const getPack = async () => {
      const response = await fetchWithTimeout(base + '/lore-pack.json', { cache: 'no-store' });
      if (!response.ok) throw new Error('GET /lore-pack.json failed: ' + response.status);
      return response.json();
    };
    const clearPack = async () => {
      const pack = await getPack();
      for (const entry of pack.entries) {
        const response = await fetchWithTimeout(base + '/lore-pack/' + entry.id, { method: 'DELETE' });
        if (!response.ok) throw new Error('Could not clear the test pack: ' + response.status);
      }
    };
    const seedImage = async title => {
      const response = await fetchWithTimeout(base + '/lore-pack', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ title, text: 'A photo reference.', data: JPEG.toString('base64') }),
      });
      if (response.status !== 201) throw new Error('Could not seed the JPEG entry: ' + response.status);
      return (await response.json()).entry;
    };
    const responseStatus = async id => {
      for (let attempt = 0; attempt < 100 && !statuses.has(id); attempt++) await sleep(50);
      return statuses.get(id);
    };

    const runWidth = async width => {
      writes.length = 0;
      statuses.clear();
      await clearPack();
      const imageEntry = await seedImage(`Reference ${width}`);
      await cdp.send('Emulation.setDeviceMetricsOverride', { width, height: 844, deviceScaleFactor: 1, mobile: false });
      const loaded = cdp.waitFor('Page.loadEventFired');
      await cdp.send('Page.navigate', { url: base + PAGE });
      await loaded;
      await waitUntil(`document.readyState === 'complete' && document.querySelectorAll('#lore-entries li').length === 1`, `${width}px page ready`);
      await evaluate("document.querySelector('#lore-entries img')?.scrollIntoView({ block: 'center' })");
      await waitUntil("(() => { const img = document.querySelector('#lore-entries img'); return Boolean(img && img.complete && img.naturalWidth > 0); })()", `${width}px JPEG decoded`);
      const image = await evaluate(`(() => {
        const img = document.querySelector('#lore-entries img');
        const item = img.closest('li');
        const rect = img.getBoundingClientRect();
        return { complete: img.complete, naturalWidth: img.naturalWidth, width: Math.round(rect.width), entryWidth: Math.round(item.getBoundingClientRect().width) };
      })()`);
      check(`${width} base: the JPEG decoded before layout checks`, image.complete && image.naturalWidth > 0 && image.width > 0, image);
      check(`${width} base: the JPEG stays inside its entry`, image.width <= image.entryWidth + 1, image);

      await setFields(`Gate ${width}`, 'First line.\nSecond line.');
      await clickSelector('#lore-save');
      await waitUntil(`document.getElementById('lore-status').textContent.indexOf(${JSON.stringify(`Saved “Gate ${width}”`)}) === 0`, `${width}px create confirmation`);
      await waitUntil(`document.querySelectorAll('#lore-entries li').length === 2`, `${width}px two entries`);
      let data = await measure();
      noOverflow(width, 'base', data);
      actionLayout(width, data);
      check(`${width} base: action labels are EDIT and DELETE`, data.entries.every(entry => entry.buttons[0]?.text === 'EDIT' && entry.buttons[1]?.text === 'DELETE'), data.entries.map(entry => entry.buttons.map(button => button.text)));
      check(`${width} base: two named entries`, data.entries.some(entry => entry.title === `Gate ${width}`) && data.entries.some(entry => entry.title === `Reference ${width}`), data.entries.map(entry => entry.title));
      const created = await getPack();
      const textEntry = created.entries.find(entry => entry.title === `Gate ${width}`);
      check(`${width} base: the text entry is saved`, Boolean(textEntry) && textEntry.text === 'First line.\nSecond line.', textEntry);

      await clickEntryButton(`Gate ${width}`, 'EDIT');
      await waitUntil(`document.getElementById('lore-save').textContent === 'SAVE CHANGES'`, `${width}px edit form`);
      let edit = await evaluate(`({
        title: document.getElementById('lore-title').value,
        text: document.getElementById('lore-text').value,
        pickerDisabled: document.getElementById('lore-image').disabled,
        note: document.getElementById('lore-edit-note').textContent,
        noteHidden: document.getElementById('lore-edit-note').hidden,
        removeHidden: document.getElementById('lore-remove-image-label').hidden,
        cancelHidden: document.getElementById('lore-cancel').hidden,
        saveLabel: document.getElementById('lore-save').textContent
      })`);
      check(`${width} edit: the form is filled for the entry`, edit.title === `Gate ${width}` && edit.text === 'First line.\nSecond line.' && edit.pickerDisabled && !edit.cancelHidden && edit.saveLabel === 'SAVE CHANGES', edit);
      check(`${width} edit: a text-only edit explains that a new JPEG needs a new entry`, !edit.noteHidden && edit.removeHidden && /Add a new entry if you need a JPEG/.test(edit.note), edit);
      data = await measure();
      noOverflow(width, 'edit form', data);

      let mark = writes.length;
      await setFields(`Edited ${width}`, 'First line.\nSecond line.\nThird line.');
      await clickSelector('#lore-save');
      await waitUntil(`document.getElementById('lore-status').textContent.indexOf(${JSON.stringify(`Updated “Edited ${width}”`)}) === 0`, `${width}px text update`);
      const patch = writes.slice(mark).find(write => write.method === 'PATCH');
      check(`${width} edit: PATCH targets the entry`, patch && patch.url === `${base}/lore-pack/${textEntry.id}` && JSON.parse(patch.body).title === `Edited ${width}` && JSON.parse(patch.body).text.split('\n').length === 3, patch);
      const patchStatus = patch ? await responseStatus(patch.id) : null;
      check(`${width} edit: PATCH returns 200`, patchStatus === 200, { patch, status: patchStatus });
      const afterEdit = await getPack();
      const editedText = afterEdit.entries.find(entry => entry.title === `Edited ${width}`);
      check(`${width} edit: the record has the new text and no duplicate`, Boolean(editedText) && editedText.id === textEntry.id && editedText.text.split('\n').length === 3 && afterEdit.entries.length === 2, editedText);
      data = await measure();
      noOverflow(width, 'after text edit', data);

      const beforeImage = await getPack();
      const photo = beforeImage.entries.find(entry => entry.title === `Reference ${width}`);
      const imageBefore = await fetchWithTimeout(`${base}/lore-pack/images/${imageEntry.image.file}`);
      check(`${width} image edit: the JPEG is served before removal`, imageBefore.status === 200, { status: imageBefore.status, file: imageEntry.image.file });
      await clickEntryButton(`Reference ${width}`, 'EDIT');
      await waitUntil(`document.getElementById('lore-save').textContent === 'SAVE CHANGES'`, `${width}px image edit form`);
      edit = await evaluate(`({
        pickerDisabled: document.getElementById('lore-image').disabled,
        note: document.getElementById('lore-edit-note').textContent,
        noteHidden: document.getElementById('lore-edit-note').hidden,
        removeHidden: document.getElementById('lore-remove-image-label').hidden,
        title: document.getElementById('lore-title').value
      })`);
      check(`${width} image edit: REMOVE is visible and the note is correct`, edit.pickerDisabled && !edit.removeHidden && !edit.noteHidden && edit.title === `Reference ${width}` && /remove this JPEG and add a new entry/.test(edit.note), edit);
      data = await measure();
      noOverflow(width, 'image edit form', data);
      check(`${width} image edit: REMOVE stays inside the form`, data.removeLabel && data.removeLabel.left >= 0 && data.removeLabel.right <= data.innerWidth, data.removeLabel);

      mark = writes.length;
      await evaluate("document.getElementById('lore-remove-image').checked = true");
      await clickSelector('#lore-save');
      await waitUntil(`document.getElementById('lore-status').textContent.indexOf(${JSON.stringify(`Updated “Reference ${width}”`)}) === 0`, `${width}px image removal`);
      const removePatch = writes.slice(mark).find(write => write.method === 'PATCH');
      check(`${width} image removal: PATCH sends remove_image`, removePatch && JSON.parse(removePatch.body).remove_image === true, removePatch);
      const removeStatus = removePatch ? await responseStatus(removePatch.id) : null;
      check(`${width} image removal: PATCH returns 200`, removeStatus === 200, { patch: removePatch, status: removeStatus });
      const afterImage = await getPack();
      const photoAfter = afterImage.entries.find(entry => entry.id === photo.id);
      check(`${width} image removal: the record has no image`, photoAfter && photoAfter.image === null && photoAfter.text === 'A photo reference.', photoAfter);
      const removedImage = await fetchWithTimeout(`${base}/lore-pack/images/${imageEntry.image.file}`);
      check(`${width} image removal: the image route is 404`, removedImage.status === 404, { status: removedImage.status, file: imageEntry.image.file });
      data = await measure();
      noOverflow(width, 'after image removal', data);

      mark = writes.length;
      await clickEntryButton(`Edited ${width}`, 'DELETE');
      const confirm = await evaluate(`(() => {
        const item = [...document.querySelectorAll('#lore-entries li')].find(li => li.querySelector('h2')?.textContent === ${JSON.stringify(`Edited ${width}`)});
        const button = item && [...item.querySelectorAll('.lore-entry-actions button')].find(button => button.textContent === 'CONFIRM DELETE');
        return button ? { text: button.textContent, label: button.getAttribute('aria-label'), status: document.getElementById('lore-status').textContent } : null;
      })()`);
      check(`${width} delete: the first click asks for confirmation`, confirm && confirm.text === 'CONFIRM DELETE' && confirm.label === `Confirm delete Edited ${width}` && /Press CONFIRM DELETE/.test(confirm.status) && writes.length === mark, { confirm, writes: writes.slice(mark) });
      data = await measure();
      noOverflow(width, 'delete confirmation', data);
      actionLayout(width, data);

      await clickEntryButton(`Edited ${width}`, 'CONFIRM DELETE');
      await waitUntil(`document.getElementById('lore-status').textContent.indexOf(${JSON.stringify(`Deleted “Edited ${width}”`)}) === 0`, `${width}px delete confirmation`);
      const deleted = writes.slice(mark).find(write => write.method === 'DELETE');
      check(`${width} delete: DELETE targets the entry`, deleted && deleted.url === `${base}/lore-pack/${textEntry.id}`, deleted);
      const deleteStatus = deleted ? await responseStatus(deleted.id) : null;
      check(`${width} delete: DELETE returns 200`, deleteStatus === 200, { request: deleted, status: deleteStatus });
      const finalPack = await getPack();
      check(`${width} delete: only the image-less note remains`, finalPack.entries.length === 1 && finalPack.entries[0].id === photo.id && finalPack.entries[0].title === `Reference ${width}` && finalPack.entries[0].image === null, finalPack);
      await waitUntil(`document.querySelectorAll('#lore-entries li').length === 1`, `${width}px final entry`);
      data = await measure();
      noOverflow(width, 'final', data);
      actionLayout(width, data);
      check(`${width} final: the remaining entry has no image`, data.entries.length === 1 && data.entries[0].title === `Reference ${width}` && data.entries[0].hasImage === false, data.entries);
    };

    await runWidth(390);
    await runWidth(320);
    await runMain(1440, 'desktop');
    await runSaveResume(1440);
    await runMain(390, 'mobile');
    await runSaveResume(390);
    await runRecovery();

    const relevantLogs = logs.filter(entry => !/favicon\.ico/.test(entry.url || ''));
    check('no page console error or exception', exceptions.length === 0 && consoleMessages.every(entry => entry.type !== 'error') && relevantLogs.every(entry => entry.level !== 'error'), { consoleMessages, exceptions, relevantLogs });
    const failures = checks.filter(entry => !entry.ok);
    if (failures.length) throw new Error(`${failures.length} of ${checks.length} checks failed.`);
    summary = `PASS: browser checks — ${checks.length} checks: lore edit/delete at 390px and 320px, main creation/travel/field at 1440px and 390px, save/resume after a plain reload, a reload without the tab seat and a host restart at 1440px and 390px, dated startup copies, the save copy download and restore on the launcher, recovery mode after startup damage with dated backup restore at 1440px and downloaded copy restore at 390px, with keyboard focus.`;
  } finally {
    await cleanup();
  }
  console.log(summary);
}

main().catch(error => {
  console.error('ERROR ' + (error && error.stack || error));
  process.exitCode = 1;
});
