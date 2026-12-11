// SC-04: regression tests for the basket price engine in site/index.html.
// The functions are read straight from site/index.html (not copied), so a change to the engine
// that breaks one of these expected results fails here.
// Run: node --test tests/web/basket.test.js      (Node 18+, no packages needed)
//
// A price cell (one product in one chain) is:
//   [price, promo, in_stock, n_branches, deal_qty, deal_total, deal_limit, varies]
//   promo      = single-unit sale price (applies to every unit)
//   deal_qty/deal_total/deal_limit = "X for Y" deal, at most deal_limit times (null = no limit)
//   in_stock   = 0 out of stock, 1 in stock, null unknown (transparency files)
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const SRC = fs.readFileSync(path.join(__dirname, '..', '..', 'site', 'index.html'), 'utf8');

// the source of `const NAME=...;` (one line) or `function NAME(...){...}` (balanced braces)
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

const NAMES = ['nis', 'cell', 'r2', 'unitPrice', 'costOf', 'dealTxt', 'FEES', 'feeOf', 'KNOWN_FEES', 'knownFee', 'feeLabel', 'compute'];

// a fresh engine with a stub app state: chains, products (by index), the list, the mode
function engine({ chains, prices, list, mode = 'store', shop = {} }) {
  const ctx = {
    D: { chains, prices },
    st: { list, mode, k: false },
    P: x => ({ n: x.bc, bc: x.bc, i: x.i == null ? -1 : x.i }),
    pass: () => true,
    shopPrices: () => shop,
    SHOPS: Object.fromEntries(chains.map(c => [c.name, 'https://example.invalid/'])),
  };
  vm.createContext(ctx);
  vm.runInContext(NAMES.map(pick).join('\n') + '\n;this.api={costOf,unitPrice,dealTxt,compute,feeLabel,r2};', ctx);
  return ctx.api;
}
const E = engine({ chains: [], prices: [], list: [] });
const cellOf = (price, o = {}) => [price, o.promo ?? null, o.stock ?? null, 1, o.dq ?? null, o.dt ?? null, o.dl ?? null, null];

test('regular price × quantity', () => {
  assert.equal(E.costOf(cellOf(6.9), 1), 6.9);
  assert.equal(E.costOf(cellOf(6.9), 3), 20.7);
});

test('single-unit promo applies to every unit; a promo dearer than the price is ignored', () => {
  assert.equal(E.costOf(cellOf(10, { promo: 7.9 }), 2), 15.8);
  assert.equal(E.unitPrice(cellOf(10, { promo: 12 })), 10);
});

test('"X for Y" applies only to full sets, the rest at the regular price', () => {
  const c = cellOf(8, { dq: 3, dt: 20 });
  assert.equal(E.costOf(c, 1), 8);
  assert.equal(E.costOf(c, 2), 16);
  assert.equal(E.costOf(c, 3), 20);
  assert.equal(E.costOf(c, 4), 28);
  assert.equal(E.costOf(c, 6), 40);
  assert.equal(E.dealTxt(c), '3 ב-20.00');
});

test('"2+1" is a 3-for-2×price deal', () => {
  const c = cellOf(5.9, { dq: 3, dt: 11.8 });
  assert.equal(E.costOf(c, 3), 11.8);
  assert.equal(E.costOf(c, 5), 23.6);
});

test('deal limit: at most deal_limit sets, then the regular price', () => {
  const c = cellOf(10, { dq: 2, dt: 15, dl: 1 });
  assert.equal(E.costOf(c, 2), 15);
  assert.equal(E.costOf(c, 4), 35);
});

test('a deal that is not cheaper than the regular price is not used', () => {
  assert.equal(E.costOf(cellOf(5, { dq: 2, dt: 12 }), 2), 10);
});

test('weighed product: price per kg × kg, rounded to agorot', () => {
  assert.equal(E.costOf(cellOf(12.9), 1.5), 19.35);
  assert.equal(E.costOf(cellOf(9.99), 0.75), 7.49);
});

test('unit price from a deal is rounded to 2 decimals as on the shelf', () => {
  const c = cellOf(8, { dq: 3, dt: 20 });
  assert.equal(Math.round(E.costOf(c, 3) / 3 * 100) / 100, 6.67);
  assert.equal(E.r2(1.005), 1.01);
});

// basket over two chains
const chains = [{ name: 'רמי לוי' }, { name: 'שופרסל' }];
const prices = [
  [cellOf(6.9), cellOf(7.5)],                       // 0 milk
  [cellOf(8, { dq: 3, dt: 20 }), cellOf(7)],       // 1 deal only in the first chain
  [null, cellOf(13.9)],                             // 2 not sold in the first chain
  [cellOf(4.9, { stock: 0 }), cellOf(5.2)],         // 3 out of stock in the first chain
];
const list = [{ bc: 'milk', i: 0, q: 2 }, { bc: 'deal', i: 1, q: 3 }, { bc: 'eggs', i: 2, q: 1 }, { bc: 'bamba', i: 3, q: 1 }];

test('basket total: deals by quantity, missing and out-of-stock items are never priced as zero', () => {
  const rows = engine({ chains, prices, list }).compute();
  const rl = rows.find(r => r.c.name === 'רמי לוי'), sh = rows.find(r => r.c.name === 'שופרסל');
  assert.equal(rl.tot, 33.8);                  // 2×6.9 + 3 for 20
  assert.deepEqual([...rl.miss], ['eggs']);
  assert.deepEqual([...rl.out], ['bamba']);
  assert.equal(rl.gone, 2);
  assert.equal(rl.save, 4);                    // 3×8 − 20
  assert.equal(sh.tot, 55.1);                  // 15 + 21 + 13.9 + 5.2
  assert.equal(sh.gone, 0);
  assert.equal(rows[0].c.name, 'שופרסל');      // the full basket comes first even though it costs more
  assert.equal(rl.fee, 0);                     // no delivery fee when comparing branches
});

test('online mode adds the published delivery fee; the bill is rounded to 10 agorot', () => {
  const rows = engine({ chains, prices, list: list.slice(0, 2), mode: 'online' }).compute();
  const rl = rows.find(r => r.c.name === 'רמי לוי'), sh = rows.find(r => r.c.name === 'שופרסל');
  assert.equal(rl.fee, 35.9);
  assert.equal(rl.feeX, true);
  assert.equal(rl.sum, 69.7);                  // 33.8 + 35.9
  assert.equal(sh.sum, 71.9);                  // 15 + 21 + 35.9
  assert.equal(rows[0].c.name, 'רמי לוי');
  assert.match(E.feeLabel(rl), /כולל משלוח ₪35\.90$/);
});

test('an unknown chain gets an estimated fee, labelled as an estimate', () => {
  const ch = [{ name: 'רשת בדיקה' }];
  const rows = engine({ chains: ch, prices: [[cellOf(10)]], list: [{ bc: 'x', i: 0, q: 1 }], mode: 'online' }).compute();
  assert.equal(rows[0].feeX, false);
  assert.match(E.feeLabel(rows[0]), /\(משוער\)$/);
});

test('a price saved from the chain website wins over the transparency file', () => {
  const rows = engine({ chains, prices, list: [{ bc: 'milk', i: 0, q: 2 }], shop: { 'רמי לוי': { p: { milk: 6 }, t: 1 } } }).compute();
  const rl = rows.find(r => r.c.name === 'רמי לוי');
  assert.equal(rl.tot, 12);
  assert.equal(rl.site, 1);
});

test('empty list: every chain total is zero and no fee is added', () => {
  const rows = engine({ chains, prices, list: [], mode: 'online' }).compute();
  assert.ok(rows.every(r => r.sum === 0 && r.fee === 0));
});

// SC-02: price source and file date per chain
function srcEngine(generated_at, mode = 'store') {
  const ctx = { D: { generated_at }, st: { mode } };
  vm.createContext(ctx);
  vm.runInContext(pick('srcTag') + ';this.srcTag=srcTag;', ctx);
  return ctx.srcTag;
}
test('price source and file date are shown; an old file is marked old', () => {
  const tag = srcEngine('2026-12-10T08:00:00');
  const fresh = tag({ date: '2026-12-10' });
  assert.match(fresh, /מחירון רשמי של הסניף מ-10\.12/);
  assert.doesNotMatch(fresh, /ישן/);
  const old = tag({ date: '2026-12-07' });
  assert.match(old, /class="psrc old"/);
  assert.match(old, /מחירון ישן מ-7\.12, ייתכן שהמחיר השתנה/);
  assert.match(tag({ date: '2026-12-10' }, 1), /^<span class="psrc">מחירון מ-10\.12<\/span>$/);
  assert.equal(tag({}), '');                                   // old data without a date: nothing, no guess
  assert.match(srcEngine('2026-12-10T08:00:00', 'online')({ date: '2026-12-10' }), /מחירון רשמי של האתר/);
});
