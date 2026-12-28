// Kashrut filter (choose certifiers) in site/index.html, read straight from the page source.
// Run: node --test tests/web/kashrut.test.js
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const SRC = fs.readFileSync(path.join(__dirname, '..', '..', 'site', 'index.html'), 'utf8');
const cut = (from, to) => { const a = SRC.indexOf(from), b = SRC.indexOf(to, a); assert.ok(a > 0 && b > a, from); return SRC.slice(a, b); };
const labels = ['בד"ץ העדה החרדית', 'הרבנות הראשית לישראל', 'בד״ץ בית יוסף', 'בית יוסף', 'הרב לנדא', 'פרווה', '0', 'כשרות חדשה', 'בעל"ז / שארית ישראל', 'בד"ץ חדש', 'רבנות מודיעין היתר מכירה'];
const p = Object.fromEntries(labels.map((_, i) => [String(1000 + i), [[i], [0]]]));
p['2000'] = [[1, 0], [0]];
const ctx = { st: { k: true, lvl: 1 } };
vm.createContext(ctx);
vm.runInContext('let KS=' + JSON.stringify({ labels, p }) + ';const nonfood=p=>!!p.soap;'
  + cut('const bcVariants=raw=>', '// the prices of a city (or ONLINE)') + cut('const kent=bc=>', 'const kmark=p=>') + cut('const pass=p=>', '\n')
  + ';this.pass=pass;this.kgOf=kgOf;this.kcert=kcert;this.kshow=kshow;this.noData=()=>{KS={p:{}};KGC.clear()}', ctx);
const show = (st, x) => { ctx.st = { k: true, ...st }; return ctx.pass({ k: null, ...x }); };
const bc = i => ({ bc: String(1000 + i) });

test('spellings of one certifier are joined, other names stay as written', () => {
  assert.deepEqual([...ctx.kgOf('1002')], [...ctx.kgOf('1003')]);
  assert.deepEqual([...ctx.kgOf('1007')], ['כשרות חדשה']);
  assert.equal(ctx.kgOf('1008').length, 2);
  assert.deepEqual([...ctx.kgOf('1010')], ['רבנות מודיעין היתר מכירה']);
});
test('"pareve" or "0" alone is not a kashrut', () => {
  for (const i of [5, 6]) { assert.equal(ctx.kcert(String(1000 + i)), null); assert.equal(show({ lvl: 1 }, bc(i)), false); }
});
test('chosen certifiers: only their products show', () => {
  const st = { lvl: 4, kc: ['בד"ץ העדה החרדית'] };
  assert.equal(show(st, bc(0)), true);
  assert.equal(show(st, { bc: '2000' }), true);
  assert.equal(show(st, bc(1)), false);
  assert.equal(show({ ...st, unk: true }, bc(1)), false, 'another certifier stays hidden even when unknown ones are shown');
  assert.equal(show(st, { bc: '9999' }), false);
  assert.equal(show({ ...st, unk: true }, { bc: '9999' }), true);
  assert.equal(show(st, { bc: '9999', k: 2 }), false, 'sold in a mehadrin chain, certifier not known');
});
test('the certifiers that were chosen are written first, the others only as a number', () => {
  const at = (st, i) => { ctx.st = { k: true, ...st }; return ctx.kshow(String(i)); };
  assert.deepEqual([...at({ lvl: 4, kc: ['בד"ץ העדה החרדית'] }, 2000)], ['בד"ץ העדה החרדית', 'ועוד 1']);
  assert.deepEqual([...at({ lvl: 3 }, 2000)], ['בד"ץ העדה החרדית', 'ועוד 1']);
  assert.equal(at({ lvl: 1 }, 2000).length, 2, 'every known kashrut: all the names');
  assert.deepEqual([...at({ lvl: 4, kc: ['הרב לנדא'] }, 2000)], [...ctx.kcert('2000')], 'nothing chosen on it: names as they are');
  assert.equal(at({ lvl: 1 }, 9999), null);
});
test('swallowed supplements are not "not food", cosmetics are', () => {
  const c = {}; c.window = c; vm.createContext(c);
  vm.runInContext(fs.readFileSync(path.join(__dirname, '..', '..', 'site', 'depts.js'), 'utf8') + ';' + cut('const NFD=', 'const NFTXT') + ';this.nonfood=nonfood', c);
  const nf = (n, i) => c.nonfood({ bc: 'x' + i, n, b: '' });
  assert.equal(nf('סופהרב - קולגן קומפלקס 60 כמוסות', 1), false);
  assert.equal(nf('ביוטי קולגן 120 יח', 2), false);
  assert.equal(nf('קרם פנים קולגן 50 מ"ל', 3), true);
  assert.equal(nf('שמפו לשיער צבוע', 4), true);
});
test('levels', () => {
  assert.equal(show({ lvl: 1 }, bc(1)), true);
  assert.equal(show({ lvl: 2 }, bc(1)), false);
  assert.equal(show({ lvl: 2 }, { bc: '9999', k: 2 }), true);
  assert.equal(show({ lvl: 3 }, { bc: '9999', k: 2 }), false);
  assert.equal(show({ lvl: 3 }, bc(9)), true);
  assert.equal(show({ lvl: 3 }, bc(4)), false);
});
test('non-food shows unless turned off; filter off shows everything', () => {
  assert.equal(show({ lvl: 3 }, { bc: '9999', soap: 1 }), true);
  assert.equal(show({ lvl: 3, nf: false }, { bc: '9999', soap: 1 }), false);
  assert.equal(show({ lvl: 4, kc: ['הרב לנדא'] }, { bc: '1001', soap: 1 }), false, 'non-food with another certifier is hidden');
  assert.equal(show({ k: false }, { bc: '9999' }), true);
});
test('kashrut data did not load: food stays hidden, nothing is guessed', () => {
  ctx.noData(); assert.equal(show({ lvl: 1 }, bc(0)), false);
});
