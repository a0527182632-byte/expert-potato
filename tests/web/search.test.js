// Spelling-forgiving free search (SRCH in site/index.html), read straight from the page source.
// Run: node --test tests/web/search.test.js
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const SRC = fs.readFileSync(path.join(__dirname, '..', '..', 'site', 'index.html'), 'utf8');
const a = SRC.indexOf('const SRCH=(()=>{'), b = SRC.indexOf('})();', a) + 5;
const names = ['במבה אסם 80 גרם', 'במבה נוגט 60 גרם', 'ביסלי גריל 70 גרם', 'טחינה גולמית 500 גרם', 'קוטג תנובה 5%',
  'נייר טואלט 32 גלילים', 'חלב טרי 3% תנובה', 'מים מינרלים 1.5 ליטר', 'שוקולד פרה חלב', 'כלב חטיף'];
const ctx = { D: { products: names.map((n, i) => [String(1000 + i), n, '', '', 0, null, null]) }, esc: s => s };
vm.createContext(ctx);
vm.runInContext(SRC.slice(a, b) + ';this.SRCH=SRCH', ctx);
const find = q => { const r = ctx.SRCH.find(q); return { names: r.hits.map(h => names[h.i]), r }; };

test('typos find the right product', () => {
  for (const [q, want] of [['במבא', 'במבה'], ['בסלי', 'ביסלי'], ['תחינה', 'טחינה'], ['קוטג תנובא', 'קוטג'],
    ['ניר טואלת', 'נייר טואלט'], ['מים מנירלים', 'מינרלים']]) {
    const { names: n } = find(q);
    assert.ok(n.length && n.every(x => x.includes(want)), `${q} -> ${n}`);
  }
});
test('words in any order, partial words, filler words', () => {
  // with fewer than 5 exact matches, look-alikes may follow, but the exact ones come first
  const first = q => { const r = ctx.SRCH.find(q); return names[[...r.hits].sort((x, y) => x.lv - y.lv)[0].i]; };
  assert.equal(first('פרה שוקולד'), 'שוקולד פרה חלב');
  assert.equal(first('טואל'), 'נייר טואלט 32 גלילים');
  assert.equal(first('חלב של תנובה'), 'חלב טרי 3% תנובה');
});
test('English keyboard is read as Hebrew', () => {
  const { names: n, r } = find('jkc');
  assert.equal(r.kb, 'חלב');
  assert.ok(n.includes('חלב טרי 3% תנובה'));
});
test('when no product has every word, the ones with most words show', () => {
  const { names: n, r } = find('במבה טעימה');
  assert.ok(r.part);
  assert.ok(n.length && n.every(x => x.startsWith('במבה')));
});
test('look-alikes always rank below exact matches', () => {
  const r = ctx.SRCH.find('חלב'), lv = n => r.hits.find(h => names[h.i] === n);
  assert.equal(lv('חלב טרי 3% תנובה').lv, 0);
  const dog = lv('כלב חטיף');
  assert.ok(!dog || dog.lv > 0);
});
