/* Rose-survey v1 browser validator and source-trace geometry, without a browser. */
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const root = path.resolve(__dirname, '..');
const context = {window: {}, console};
vm.createContext(context);
vm.runInContext(fs.readFileSync(path.join(root, 'static', 'survey-trace.js'), 'utf8'), context, {filename: 'survey-trace.js'});
const Trace = context.window.RoseSurveyTrace;
assert.ok(Trace, 'The trace module is published on window.');
const legacy = JSON.parse(fs.readFileSync(path.join(root, 'static', 'continental-survey.json'), 'utf8'));
const approaches = ['foothills', 'red_gate'];
const document = Trace.fromLegacy(legacy, approaches);

assert.equal(document.format, 'Rose-survey');
assert.equal(document.version, 1);
assert.equal(document.features.length, 19);
assert.equal(document.features.filter(feature => feature.geometry === 'polygon').length, 12);
assert.equal(document.features.filter(feature => feature.geometry === 'point').length, 7);
assert.equal(document.features.filter(feature => feature.approach_landmark).length, 2);
assert.deepEqual(Trace.check(JSON.parse(JSON.stringify(document)), approaches), document);

assert.equal(Trace.slug('ENACT HILLS', 1), 'enact-hills');
assert.equal(Trace.slug('red>gate<', 2), 'red-gate');
assert.equal(Trace.slug('   ', 3), 'trace-3');
assert.deepEqual(Array.from(Trace.pointFrom({left: 10, top: 20, width: 100, height: 200}, 60, 120)), [0.5, 0.5]);
assert.equal(Trace.pointFrom({left: 0, top: 0, width: 0, height: 200}, 10, 10), null);
assert.deepEqual(Array.from(Trace.pixelFrom({left: 0, top: 0, width: 100, height: 200}, 50, 100,
  {width: 1000, height: 2000})), [500, 1000]);

function copy() {
  return JSON.parse(JSON.stringify(document));
}
const rejects = [
  ['unknown root', raw => raw.permissions = ['admin'], true],
  ['wrong version', raw => raw.version = 2, true],
  ['metric transform', raw => raw.scale.metric_transform = 'meters', true],
  ['empty features', raw => raw.features = [], true],
  ['remote drawing', raw => raw.drawing.url = 'https://example.invalid/map.jpg', true],
  ['directory drawing', raw => raw.drawing.url = '/maps/', true],
  ['duplicate id', raw => raw.features[1].id = raw.features[0].id, true],
  ['unknown approach', raw => raw.features[12].approach_landmark = 'nowhere', true],
  ['approach on non-anchor', raw => raw.features[0].approach_landmark = 'foothills', true],
  ['outside point', raw => raw.features[15].points = [[1.1, 0.2]], true],
  ['repeated vertex', raw => raw.features[0].points = [[0.1, 0.1], [0.1, 0.1], [0.2, 0.2]], true],
  ['unknown feature field', raw => raw.features[0].route = 'foothills', true],
  ['bad geometry', raw => raw.features[0].geometry = 'line', true],
  ['aliases not a list', raw => raw.features[13].aliases = 'red<gate<', true],
];
for (const [label, mutate] of rejects) {
  const raw = copy();
  mutate(raw);
  assert.throws(() => Trace.check(raw, approaches), undefined, label);
}
assert.throws(() => Trace.fromLegacy(Object.assign({}, legacy, {schema: 2}), approaches), /schema 1/);
console.log('PASS: Rose-survey v1 browser validation, legacy conversion, normalized coordinates and export-shaped round trip.');
