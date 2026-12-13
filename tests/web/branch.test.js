// SC-01: the prices of the branch the user picked replace the chain's column, with nothing from another branch.
// The functions are read straight from site/index.html, as in basket.test.js.
// Run: node --test tests/web/branch.test.js
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const SRC = fs.readFileSync(path.join(__dirname, '..', '..', 'site', 'index.html'), 'utf8');
function pick(name) {
  const c = SRC.match(new RegExp('(?:^|[;\\s])(const ' + name + '=[^\\n]*)'));
  if (c) return c[1];
  const at = SRC.search(new RegExp('function ' + name + '\\('));
  if (at < 0) throw new Error('not found in site/index.html: ' + name);
  let i = SRC.indexOf('{', at), depth = 0;
  for (; i < SRC.length; i++) {
    if (SRC[i] === '{') depth++;
    else if (SRC[i] === '}' && --depth === 0) break;
  }
  return SRC.slice(at, i + 1);
}
const ctx = {};
vm.createContext(ctx);
vm.runInContext(['brCell', 'brRow'].map(pick).join('\n') + '\nthis.brCell=brCell;this.brRow=brRow;', ctx);
const { brCell, brRow } = ctx;
const plain = x => JSON.parse(JSON.stringify(x));

test('branch cell becomes a city cell', () => {
  assert.deepEqual(plain(brCell([12.9])), [12.9, null, null, 1]);
  assert.deepEqual(plain(brCell([12.9, 9.9])), [12.9, 9.9, null, 1]);
  assert.deepEqual(plain(brCell([12.9, null, 3, 30, null])), [12.9, null, null, 1, 3, 30, null, 0]);
  assert.deepEqual(plain(brCell([12.9, null, 2, 20, 1, 0])), [12.9, null, 0, 1, 2, 20, 1, 0]);
  assert.equal(brCell(undefined), null);
});

test('the picked branch replaces only its chain, and a product it lacks is not sold there', () => {
  const row = [[10, null, null, 3, null, null, null, 1], [11, null, null, 2]];
  const pk = { 0: { A: [9.5] } };
  const a = brRow(row, pk, 'A');
  assert.deepEqual(plain(a), [[9.5, null, null, 1], [11, null, null, 2]]);
  const b = brRow(row, pk, 'B');            // the branch doesn't sell B: no price from the reference branch
  assert.deepEqual(plain(b), [null, [11, null, null, 2]]);
});

test('picking again or going back starts from the published row', () => {
  const row = [[10, null, null, 3], [11, null, null, 2]];
  const once = brRow(row, { 0: { A: [9.5] } }, 'A');
  const again = brRow(once, { 1: { A: [8] } }, 'A');
  assert.deepEqual(plain(again), [[10, null, null, 3], [8, null, null, 1]]);
  assert.equal(brRow(again, {}, 'A'), row);
  assert.equal(brRow(row, undefined, 'A'), row);
  assert.equal(brRow(undefined, { 0: {} }, 'A'), undefined);
});
