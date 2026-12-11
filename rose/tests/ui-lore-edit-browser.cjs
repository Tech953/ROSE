'use strict';
/*
 Repeatable Chromium check for the lore edit, JPEG removal and delete flow.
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

    host = spawn(python.command, [...python.args, path.join(ROOT, 'server.py'),
      '--host', '127.0.0.1', '--port', String(serverPort), '--db', database,
      '--no-browser', '--pulse-seconds', '3600',
    ], { cwd: ROOT, env: { ...process.env, PYTHONDONTWRITEBYTECODE: '1' }, detached: process.platform !== 'win32', stdio: ['ignore', 'pipe', 'pipe'] });
    host.on('error', error => { hostOutput += error.message + '\n'; });
    host.stdout.on('data', chunk => { hostOutput += chunk; });
    host.stderr.on('data', chunk => { hostOutput += chunk; });

    let alive = false;
    for (let attempt = 0; attempt < 150; attempt++) {
      if (host.exitCode !== null) throw new Error('The Rose host stopped before it was ready.\n' + hostOutput);
      try {
        const response = await fetchWithTimeout(base + '/health', {}, 1500);
        if (response.ok) { alive = true; break; }
      } catch {}
      await sleep(100);
    }
    if (!alive) throw new Error('The Rose host did not answer /health.\n' + hostOutput);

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
    cdp.on('Runtime.consoleAPICalled', params => consoleMessages.push({ type: params.type, text: params.args.map(arg => arg.value ?? arg.description).join(' ') }));
    cdp.on('Runtime.exceptionThrown', params => exceptions.push(params.exceptionDetails.text + ' ' + (params.exceptionDetails.exception?.description || '')));
    cdp.on('Log.entryAdded', params => logs.push({ level: params.entry.level, text: params.entry.text, url: params.entry.url }));
    cdp.on('Network.requestWillBeSent', params => {
      if ((params.request.method === 'PATCH' || params.request.method === 'DELETE') && params.request.url.startsWith(base + '/lore-pack/')) {
        writes.push({ method: params.request.method, url: params.request.url, body: params.request.postData, id: params.requestId });
      }
    });
    cdp.on('Network.responseReceived', params => statuses.set(params.requestId, params.response.status));
    for (const domain of ['Page', 'Runtime', 'Network', 'Log']) await cdp.send(domain + '.enable');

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

    const relevantLogs = logs.filter(entry => !/favicon\.ico/.test(entry.url || ''));
    check('no page console error or exception', exceptions.length === 0 && consoleMessages.every(entry => entry.type !== 'error') && relevantLogs.every(entry => entry.level !== 'error'), { consoleMessages, exceptions, relevantLogs });
    const failures = checks.filter(entry => !entry.ok);
    if (failures.length) throw new Error(`${failures.length} of ${checks.length} checks failed.`);
    summary = `PASS: lore edit/delete browser check — ${checks.length} checks at 390px and 320px.`;
  } finally {
    await cleanup();
  }
  console.log(summary);
}

main().catch(error => {
  console.error('ERROR ' + (error && error.stack || error));
  process.exitCode = 1;
});
