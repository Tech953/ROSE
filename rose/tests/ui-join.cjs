/* Join links and the launcher QR: path parsing, a reference-checked encoder and the real link flow. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

const fixtures = JSON.parse(fs.readFileSync(path.join(__dirname, 'join-qr-fixtures.json'), 'utf8'));

const hexRow = (row, size) => {
  let hex = '';
  for (let col = 0; col < size; col += 4) {
    let nibble = 0;
    for (let bit = 0; bit < 4; bit++) nibble = (nibble << 1) | (col + bit < size && row[col + bit] ? 1 : 0);
    hex += nibble.toString(16);
  }
  return hex;
};
const storage = (seed = {}) => ({
  items: { ...seed },
  getItem(key) { return this.items[key] ?? null; },
  setItem(key, value) { this.items[key] = String(value); },
  removeItem(key) { delete this.items[key]; }
});
const tempDir = () => fs.mkdtempSync(path.join(os.tmpdir(), 'rose-join-'));

module.exports = async ({ context, ids, base, setupInterface }) => {
  const Q = context.RoseJoinQr;
  assert.ok(Q, 'The join link module loads with the interface');

  // A link is only a link: one eight-character room code from the host's own alphabet.
  assert.equal(Q.codeFromPath('/j/ABCD2345'), 'ABCD2345');
  assert.equal(Q.codeFromPath('/j/abcd2345'), 'ABCD2345');
  assert.equal(Q.codeFromPath('/j/ABCD2345/'), 'ABCD2345');
  for (const bad of ['/j/', '/j/ABCD234', '/j/ABCD23456', '/j/ABCD2340', '/j/IIIIIIII', '/j/ABCD-345', '/', '/ABCD2345', '', null])
    assert.equal(Q.codeFromPath(bad), '', 'Refuses an unusable join path: ' + bad);
  assert.equal(Q.url('http://192.168.1.50:8778', 'ABCD2345'), 'http://192.168.1.50:8778/j/ABCD2345');
  assert.equal(Q.url('http://192.168.1.50:8778/', 'ABCD2345'), 'http://192.168.1.50:8778/j/ABCD2345');
  assert.equal(Q.url('', 'ABCD2345'), '', 'No address means no link');
  assert.equal(Q.isLocalHost('localhost'), true);
  assert.equal(Q.isLocalHost('127.0.0.1'), true);
  assert.equal(Q.isLocalHost('192.168.1.50'), false);

  // Every matrix must match the reference encoder's bytes for the same version and mask.
  const bySize = new Map();
  for (const entry of fixtures.entries) {
    const ours = Q.encode(entry.text, { mask: entry.mask });
    assert.equal(ours.version, entry.version, 'Version for ' + entry.text.slice(0, 24));
    assert.equal(ours.size, entry.size);
    // Rows cross the vm realm boundary, so compare their serialized form rather than array prototypes.
    assert.equal(ours.modules.map(row => hexRow(row, ours.size)).join('|'), entry.rows.join('|'),
      `Mask ${entry.mask} must reproduce the reference matrix`);
    bySize.set(entry.size, (bySize.get(entry.size) || 0) + 1);
  }
  assert.equal([...bySize.keys()].sort((a, b) => a - b).join(','), '29,41', 'Both a local and a public address are covered');

  // The default encoding chooses its own mask and agrees with that forced mask.
  const chosen = Q.encode('http://192.168.1.50:8778/j/ABCD2345');
  assert.ok(chosen.mask >= 0 && chosen.mask <= 7);
  assert.equal(JSON.stringify(chosen.modules), JSON.stringify(Q.encode('http://192.168.1.50:8778/j/ABCD2345', { mask: chosen.mask }).modules));
  assert.throws(() => Q.encode('x'.repeat(123)), /larger QR/, 'An address too long for the symbol is refused');

  const svg = Q.svg('http://192.168.1.50:8778/j/ABCD2345', { scale: 5, border: 3, label: 'Join link' });
  assert.match(svg.markup, /^<svg [^>]*viewBox="0 0 \d+ \d+" width="\d+" height="\d+"/);
  assert.match(svg.markup, /role="img" aria-label="Join link"/);
  assert.match(svg.markup, /fill="#ffffff"/, 'The code keeps a light background for cameras');
  assert.ok(!/<script/i.test(svg.markup));
  const dark = svg.modules.flat().filter(Boolean).length;
  assert.equal((svg.markup.match(/h1v1h-1z/g) || []).length, dark, 'Every dark module is drawn once');
  assert.equal(svg.units, svg.size + 6);

  // A fresh launcher has nothing to share yet.
  assert.equal(ids['launcher-invite'].hidden, true);
  assert.equal(ids['launcher-join-url'].textContent, '');

  // Create a real room, then arrive the way a phone would: on its join link.
  const created = await fetch(base + '/api', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ op: 'create', name: 'Link host', build: 'Fractech Archivist' })
  }).then(response => response.json());
  assert.match(created.code, /^[A-HJ-NP-Z2-9]{8}$/, 'The host issues a room code from its own alphabet');
  const arrival = {
    origin: 'http://rose.test:8778', hostname: 'rose.test', port: '8778',
    protocol: 'http:', pathname: '/j/' + created.code
  };

  // A remembered name joins straight from the link.
  const known = setupInterface(base, tempDir(), { location: arrival, localStorage: storage({ 'rose-name': 'Link Scout' }) });
  let joined = null;
  for (let attempt = 0; attempt < 250 && !joined; attempt++) {
    await new Promise(resolve => setTimeout(resolve, 20));
    // The session lands before the first state render, so wait for the field itself.
    if (known.ids.game.hidden === false) joined = known.context.sessionStorage.getItem('rose-session');
  }
  assert.ok(joined, 'A join link with a remembered name joins the room');
  assert.equal(JSON.parse(joined).code, created.code);
  assert.equal(known.ids.game.hidden, false, 'The joined field is shown: ' + (known.ids.error.textContent || 'no error shown'));
  assert.equal(known.ids.entry.hidden, true, 'The entry screen closes once the field is joined');
  assert.match(known.ids['entry-mode'].textContent, /SAVED PROJECT/);

  // Back on the launcher the recorded room offers a scannable link.
  known.ids.disconnect.click();
  assert.equal(known.ids.launcher.hidden, false);
  assert.equal(known.ids['launcher-invite'].hidden, false, 'The recorded room is shareable');
  assert.equal(known.ids['launcher-join-url'].textContent, `http://rose.test:8778/j/${created.code}`);
  const markup = known.ids['launcher-qr'].innerHTML;
  assert.match(markup, /^<svg /);
  assert.match(markup, /role="img"/);
  assert.equal(known.ids['launcher-join-note'].textContent, '', 'The ordinary share needs no extra explanation');

  // A browser that already holds a seat in this room resumes it on the same link.
  const stored = { ...known.context.localStorage.items };
  const roomState = () => fetch(base + '/api', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ...created, op: 'state' })
  }).then(response => response.json());
  const before = await roomState();
  const again = setupInterface(base, tempDir(), { location: arrival, localStorage: storage(stored) });
  let resumed = null;
  for (let attempt = 0; attempt < 250 && !resumed; attempt++) {
    await new Promise(resolve => setTimeout(resolve, 20));
    if (again.ids.game.hidden === false) resumed = again.context.sessionStorage.getItem('rose-session');
  }
  assert.ok(resumed, 'A link in a browser that already holds this seat resumes it: ' + (again.ids.error.textContent || 'no error shown'));
  assert.equal(JSON.parse(resumed).id, JSON.parse(joined).id, 'The recorded seat is reused rather than replaced');
  assert.equal(again.ids.game.hidden, false);
  assert.equal(again.ids.entry.hidden, true, 'Resuming closes the entry screen');
  assert.equal(again.ids['entry-note'].hidden, true, 'The link note clears once the field is restored');
  assert.equal(again.ids['entry-mode'].textContent, 'SAVED PROJECT / REJOIN FIELD');
  const after = await roomState();
  assert.equal(after.players.length, before.players.length, 'Resuming adds no explorer to the room');
  assert.deepEqual(after.players.map(p => p.id).sort(), before.players.map(p => p.id).sort(), 'The room keeps exactly the seats it had');
  assert.equal(JSON.parse(stored['rose-session']).id, JSON.parse(joined).id, 'The remembered seat was the one that joined');

  // A seat the host no longer recognises is dropped, and the link joins fresh instead of failing.
  const stale = { ...JSON.parse(joined), token: 'stale-seat-token-0001' };
  const expired = setupInterface(base, tempDir(), {
    location: arrival, localStorage: storage({ 'rose-name': 'Link Scout', 'rose-session': JSON.stringify(stale) })
  });
  let fresh = null;
  for (let attempt = 0; attempt < 250 && !fresh; attempt++) {
    await new Promise(resolve => setTimeout(resolve, 20));
    if (expired.ids.game.hidden === false) fresh = expired.context.sessionStorage.getItem('rose-session');
  }
  assert.ok(fresh, 'An expired seat falls back to the ordinary join: ' + (expired.ids.error.textContent || 'no error shown'));
  assert.notEqual(JSON.parse(fresh).id, JSON.parse(joined).id, 'An expired seat is not reused');
  assert.equal(JSON.parse(expired.context.localStorage.getItem('rose-session')).id, JSON.parse(fresh).id, 'The new seat replaces the expired record');

  // Without a remembered name the link still opens the room and asks for a name.
  const unknown = setupInterface(base, tempDir(), { location: arrival, localStorage: storage() });
  await new Promise(resolve => setTimeout(resolve, 600));
  assert.equal(unknown.ids['entry-form-panel'].hidden, false, 'A link opens the rejoin form');
  assert.equal(unknown.ids['join-code'].hidden, false);
  assert.equal(unknown.ids.code.value, created.code, 'The room code is already filled');
  assert.match(unknown.ids['entry-note'].textContent, /ENTER YOUR NAME/);
  assert.equal(unknown.context.sessionStorage.getItem('rose-session'), null, 'A nameless link arrival creates nothing');
  assert.equal(unknown.ids.game.hidden, true);

  // A malformed link does not pretend to be one.
  const malformed = setupInterface(base, tempDir(), {
    location: { ...arrival, pathname: '/j/ABCD234' }, localStorage: storage({ 'rose-name': 'Link Scout' })
  });
  assert.equal(malformed.ids.launcher.hidden, false);
  assert.equal(malformed.ids['entry-form-panel'].hidden, true);
  assert.equal(malformed.ids['launcher-invite'].hidden, true);

  console.log('PASS: join links — eight-character path links, reference-matched QR matrices at both address sizes, a real room joined from its link with a remembered name, a link resuming the seat this browser already holds without adding an explorer, an expired seat falling back to a fresh join, launcher sharing, a name prompt when none is remembered and a malformed link refused.');
};
