/* SmartCart extension: runs only on pages opened from SmartCart (#smartcart=...) or while an order is pending in this tab (20 minutes). */
(() => {
  const KEY = 'smartcart-pending';
  let pending = /smartcart=/.test(location.hash);
  try { pending = pending || (!!sessionStorage.getItem(KEY) && Date.now() - +(sessionStorage.getItem(KEY + '-ts') || 0) < 20 * 60 * 1000); } catch (e) {}
  if (!pending || window.__smartcartRunning) return;
  window.__smartcartRunning = true;
  const ready = () => {
    if (/(^|\.)hazi-hinam\.co\.il$/.test(location.hostname)) return document.readyState === 'complete';
    if (window.$nuxt && window.$nuxt.$ecomws && window.$nuxt.$store) return true;
    try { const i = window.angular && angular.element(document.body).injector(); return !!(i && i.has('Cart') && i.get('Config').retailer); } catch (e) { return false; }
  };
  let n = 0;
  const t = setInterval(() => { if (ready() || ++n > 60) { clearInterval(t); setTimeout(run, 1000); } }, 500);
  function run() {
/* SmartCart ← עגלה אונליין: ממלא את העגלה באתר הרשת מתוך רשימת SmartCart.
   אתרים נתמכים: רמי לוי, חצי חינם, ואתרי Self Point כמו מהדרין אונליין.
   רץ בדפדפן של המשתמש, על אתר הרשת, עם החשבון שהמשתמש התחבר אליו בעצמו.
   משתמש רק במנגנונים שהאתר עצמו משתמש בהם. לא קורא ולא שומר סיסמאות או טוקנים, ולא נוגע בתשלום. */
(async () => {
  const PID = 'smartcart-cart-panel';
  const KEY = 'smartcart-pending';
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const words = s => String(s || '').replace(/["'׳״.,()*%\-]/g, ' ').split(/\s+/).filter(w => w.length > 1);
  const num = v => (v == null || v === '' || isNaN(+v) || +v <= 0) ? null : +v;
  const SC_SITE = 'https://a0527182632-byte.github.io/expert-potato/';
  const singular = s => words(s).map(w => w.replace(/ות$/, 'ה').replace(/ים$/, '')).join(' ');

  // ---------- adapters ----------
  // רמי לוי: Nuxt; $nuxt.$ecomws הוא השירות שהאתר עצמו משתמש בו לקטלוג ולעגלה
  const ramiLevy = () => {
    const nuxt = window.$nuxt, ws = nuxt && nuxt.$ecomws, store = nuxt && nuxt.$store;
    if (!/(^|\.)rami-levy\.co\.il$/.test(location.hostname) || !ws || !store || typeof ws.getItems !== 'function' || typeof ws.setItemsCart !== 'function') return null;
    const isFee = d => d.is_delivery || /משלוח/.test(d.name || '') || d.department_id === 85;
    const sid = () => store.getters['cart/getStoreId'];
    const norm = d => ({ id: String(d.id), name: d.name, weighed: !!(d.prop && d.prop.sw_shakil), step: 0.5, price: num(d.price && typeof d.price === 'object' ? d.price.price : d.price),
      na: !!(sid() && Array.isArray(d.available_in) && d.available_in.length && !d.available_in.map(String).includes(String(sid()))), oos: false, raw: d });
    const search = async q => {
      const r = await fetch('/api/catalog', { method: 'POST', headers: { 'content-type': 'application/json;charset=UTF-8', locale: 'he' }, body: JSON.stringify({ q, aggs: 0, store: sid() || '331' }) });
      return ((await r.json()).data || []).filter(d => !isFee(d)).map(norm);
    };
    return {
      name: 'רמי לוי',
      loggedIn: () => !!(store.state.auth && store.state.auth.loggedIn),
      byBarcodes: async bcs => {
        const m = new Map();
        for (let i = 0; i < bcs.length; i += 40) {
          const r = await ws.getItems(bcs.slice(i, i + 40), 'barcode');
          (r && r.data || []).forEach(d => { if (!isFee(d)) m.set(String(d.barcode), norm(d)); });
        }
        return m;
      },
      search,
      add: async lines => { // מוסיף לכמות שכבר בעגלה
        const cur = {};
        (store.state.cart.items || []).forEach(i => { if (!i.is_delivery) cur[i.id] = +i.amount || 0; });
        const next = { ...cur };
        lines.forEach(l => { next[l.d.id] = (cur[l.d.id] || 0) + l.q; });
        await ws.setItemsCart(next, true, true, true);
        const ids = lines.map(l => l.d.id);
        for (let t = 0; t < 40 && ids.some(id => !(store.state.cart.items || []).some(i => String(i.id) === id)); t++) await sleep(250);
      },
      inCart: () => new Set((store.state.cart.items || []).map(i => String(i.id))),
      openCart: () => { try { store.commit('preferences/toggleIsMiniCart'); } catch (e) {} },
    };
  };
  // Self Point (מהדרין אונליין ועוד): AngularJS; השירותים Api ו-Cart של האתר עצמו
  const selfPoint = () => {
    let inj = null;
    try { inj = window.angular && (angular.element(document.body).injector() || angular.element(document.querySelector('[ng-app],[data-ng-app]')).injector()); } catch (e) {}
    if (!inj || !inj.has('Cart') || !inj.has('Api') || !inj.has('Config')) return null;
    const Api = inj.get('Api'), Cart = inj.get('Cart'), Config = inj.get('Config'), User = inj.has('User') ? inj.get('User') : null;
    if (!Config.retailer || typeof Cart.addLines !== 'function') return null;
    const nm = p => (p.names && ((p.names[1] && (p.names[1].short || p.names[1].long)) || (p.names[2] && p.names[2].short))) || p.localName || String(p.id);
    const norm = p => ({ id: String(p.id), name: nm(p), weighed: !!p.isWeighable, step: p.isWeighable ? (+p.unitResolution || 0.1) : 1, price: num(p.branch && (p.branch.regularPrice ?? p.branch.salePrice)) ?? num(p.price),
      na: false, off: !!(p.branch && (p.branch.isActive === false || p.branch.isVisible === false || p.branch.isForSaleOnline === false)), oos: !!(p.branch && p.branch.isOutOfStock), raw: p });
    const products = params => Api.request({ method: 'GET', url: '/v2/retailers/:rid/branches/:bid/products', params: { appId: 4, ...params } });
    return {
      name: (document.title || 'האתר').split(/[|\-–]/)[0].trim(),
      loggedIn: () => !!(User && User.session && User.session.userId),
      byBarcodes: async (bcs, progress) => {
        // האתר לא תמיד מחזיר את הברקוד בתשובה, ולכן שואלים על כל ברקוד בנפרד, בקצב איטי
        const m = new Map();
        for (let i = 0; i < bcs.length; i++) {
          progress && progress(i + 1, bcs.length);
          const r = await products({ size: 5, filters: JSON.stringify({ must: { term: { barcode: [bcs[i]] } } }) });
          const ps = (r && r.products || []);
          const live = p => p.branch && p.branch.isActive !== false && p.branch.isVisible !== false && !p.branch.isOutOfStock;
          const p = ps.find(live) || ps.find(p => p.branch && p.branch.isActive !== false) || ps[0];
          if (p) m.set(bcs[i], norm(p));
          await sleep(250);
        }
        return m;
      },
      search: null, // חיפוש חופשי חסום לבקשות שלא מהממשק של האתר, אז מתאימים רק לפי ברקוד
      add: async lines => { await Cart.addLines(lines.map(l => ({ product: l.d.raw, quantity: l.q }))); await sleep(1500); },
      inCart: () => new Set(Object.values(Cart.lines || {}).filter(l => !l.removed && l.quantity > 0).map(l => String(l.product && l.product.id))),
      openCart: () => { const b = document.querySelector('[aria-label*="עגל"],[class*="cart-button"],.cart-header'); if (b) b.click(); },
    };
  };

  // חצי חינם: האתר שולח בקשות ל-/proxy/api עם העוגיות של הדפדפן; addItemToCart מקבל את הכמות הסופית
  const haziHinam = () => {
    if (!/(^|\.)hazi-hinam\.co\.il$/.test(location.hostname)) return null;
    const H = { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-cache, no-store', Pragma: 'no-cache', Expires: 'Sat, 01 Jan 2000 00:00:00 GMT' };
    const api = async (path, opt = {}) => { const r = await fetch('/proxy/api/' + path, { credentials: 'include', ...opt, headers: H }); if (!r.ok) throw { status: r.status }; return r.json(); };
    const typeOf = it => { const t = it && it.ItemQuantityTypes && it.ItemQuantityTypes.Types; return (t && t[0] && +t[0].Type) || 1; };
    const norm = it => ({ id: String(it.Id), name: it.Name || String(it.Id), weighed: typeOf(it) === 2, step: typeOf(it) === 2 ? 0.1 : 1, price: num(it.Price_NET ?? it.Price_Regular),
      na: false, oos: it.IsInStock === false, raw: it });
    const cartList = async () => { try { const r = await api('item/getItemsInCart?SortBy=-1&IsDescending=false'); const R = r && r.Results;
      const arr = Array.isArray(R) ? R : (R && (R.Items || R.CartItems || R.Categories && R.Categories.flatMap(c => c.Items || []))) || [];
      return arr.map(x => ({ id: String(x.ItemId ?? x.Id ?? (x.Item && x.Item.Id)), q: +(x.Quantity ?? x.Amount ?? 0) || 0 })); } catch (e) { return []; } };
    let errs = [], lastCount = null, inCartIds = new Set();
    return {
      name: 'חצי חינם',
      loggedIn: () => /access_token=/.test(document.cookie),
      byBarcodes: async (bcs, progress) => {
        const m = new Map();
        for (let i = 0; i < bcs.length; i++) {
          progress && progress(i + 1, bcs.length);
          try { const r = await api('item/getItemByBarkod/' + encodeURIComponent(bcs[i])); const it = r && r.Results && (r.Results.Item || r.Results); if (it && it.Id) m.set(bcs[i], norm(it)); } catch (e) { if (e && e.status >= 500) throw e; }
          await sleep(700);
        }
        return m;
      },
      search: null,
      add: async lines => {
        const cur = {}; (await cartList()).forEach(x => { cur[x.id] = x.q; });
        for (const l of lines) {
          const q = Math.round(((cur[l.d.id] || 0) + l.q) * 1000) / 1000;
          const r = await api('item/addItemToCart', { method: 'POST', body: JSON.stringify({ ItemId: +l.d.id, Quantity: q, Type: typeOf(l.d.raw), IsCalculateCart: !!cur[l.d.id] }) });
          if (!r || r.IsOK === false) { errs.push((r && (r.ErrorMessage || r.Message || r.Error || (r.Errors && JSON.stringify(r.Errors)))) || 'האתר לא אישר'); }
          else { cur[l.d.id] = q; }
          lastCount = r && r.Results && r.Results.CartItemsCount;
          await sleep(700);
        }
        // בודקים מול העגלה עצמה באתר מה באמת נכנס
        const real = await cartList();
        inCartIds = new Set(real.filter(x => x.q > 0).map(x => x.id));
        if (!real.length && lastCount) Object.keys(cur).forEach(id => { if (cur[id] > 0) inCartIds.add(id); });
        if (errs.length) throw { message: 'האתר לא הכניס חלק מהמוצרים: ' + errs[0] };
      },
      inCart: () => inCartIds,
      openCart: () => { location.reload(); },
    };
  };

  // ---------- panel ----------
  document.getElementById(PID)?.remove();
  const box = document.createElement('div');
  box.id = PID; box.dir = 'rtl';
  box.style.cssText = 'position:fixed;z-index:2147483647;top:16px;left:16px;width:min(420px,calc(100vw - 32px));max-height:calc(100vh - 32px);overflow:auto;background:#fff;color:#1d2433;border-radius:16px;box-shadow:0 12px 40px rgba(0,0,0,.25);font:15px/1.5 Arial,sans-serif;padding:18px;text-align:right';
  document.body.appendChild(box);
  let title = '🛒 SmartCart';
  const show = html => { box.innerHTML = `<button id="${PID}-x" style="float:left;border:0;background:none;font-size:22px;cursor:pointer;color:#1d2433" aria-label="סגירה">×</button><div style="font-weight:700;font-size:18px;margin-bottom:8px">${esc(title)}</div>${html}`; box.querySelector(`#${PID}-x`).onclick = () => { box.remove(); try { sessionStorage.removeItem(KEY); } catch (e) {} }; };
  const btn = (id, text, primary) => `<button id="${id}" style="margin-top:8px;background:${primary ? '#1e56c8' : '#eef2fb'};color:${primary ? '#fff' : '#1e56c8'};border:0;border-radius:10px;padding:8px 16px;font-size:15px;cursor:pointer">${text}</button>`;

  const A = ramiLevy() || selfPoint() || haziHinam();
  if (!A) {
    show('<p>הכלי עובד באתרי רמי לוי, מהדרין אונליין וחצי חינם. פתחו את האתר (מהכפתור ב־SmartCart), חכו שייטען, ולחצו שוב על הסימנייה.</p><p style="color:#667;font-size:13px">אם זה כן האתר הנכון, ייתכן שהאתר השתנה. אפשר לרענן את הדף ולנסות שוב.</p>');
    return;
  }
  title = '🛒 SmartCart ← ' + A.name;

  // 1. הרשימה: מהקישור (#smartcart=...), מהזיכרון של הלשונית, או מהדבקה
  const decode = s => JSON.parse(decodeURIComponent(escape(atob(s.replace(/-/g, '+').replace(/_/g, '/')))));
  let list = null;
  const m = location.hash.match(/smartcart=([\w-]+)/);
  try { if (m) { list = decode(m[1]); sessionStorage.setItem(KEY, JSON.stringify(list)); sessionStorage.setItem(KEY + '-ts', String(Date.now())); history.replaceState(null, '', location.pathname + location.search); } } catch (e) {}
  if (!list) try { list = JSON.parse(sessionStorage.getItem(KEY) || 'null'); } catch (e) {}
  if (!list) {
    list = await new Promise(res => {
      show('<p>לא מצאתי רשימה. ב־SmartCart לחצו על כפתור ההזמנה (זה גם מעתיק את הרשימה), והדביקו כאן:</p><textarea id="sc-paste" style="width:100%;height:110px;box-sizing:border-box;border:1px solid #ccd;border-radius:8px;padding:6px" placeholder="הדביקו כאן"></textarea>' + btn('sc-go', 'המשך', true));
      box.querySelector('#sc-go').onclick = () => { const t = box.querySelector('#sc-paste').value.trim(); try { res(t.startsWith('{') ? JSON.parse(t) : decode((t.match(/smartcart=([\w-]+)/) || [, t])[1])); } catch (e) { box.querySelector('#sc-paste').style.borderColor = '#c0392b'; } };
    });
    try { sessionStorage.setItem(KEY, JSON.stringify(list)); sessionStorage.setItem(KEY + '-ts', String(Date.now())); } catch (e) {}
  }
  const items = (list.items || []).filter(x => x && (x.bc || x.n));
  if (!items.length) { show('<p>הרשימה ריקה.</p>'); return; }

  // 2. התחברות: המשתמש מתחבר בעצמו באתר
  if (!A.loggedIn()) {
    // מחכים שהמשתמש יתחבר בעצמו; ממשיכים לבד ברגע שהוא מחובר
    await new Promise(res => {
      show(`<p>יש ${items.length} מוצרים להוספה.</p><p><b>התחברו לחשבון שלכם באתר</b> (כפתור "התחברות" או "כניסה" למעלה). ברגע שתתחברו, המוצרים ייכנסו לעגלה לבד.</p>` + btn('sc-go2', 'התחברתי, המשך', true) + ' ' + btn('sc-guest', 'להמשיך בלי התחברות'));
      const t = setInterval(() => { if (A.loggedIn()) { clearInterval(t); res(true); } }, 1000);
      box.querySelector('#sc-go2').onclick = () => { clearInterval(t); res(true); };
      box.querySelector('#sc-guest').onclick = () => { clearInterval(t); res(true); };
    });
    await sleep(1500); // לתת לאתר לטעון את העגלה של החשבון אחרי ההתחברות
  }

  // 3. איתור: קודם לפי ברקוד, ואם האתר מאפשר, לפי שם
  show(`<p>מאתר ${items.length} מוצרים באתר…</p>`);
  let found = new Map();
  const bcs = [...new Set(items.map(x => String(x.bc || '')).filter(b => /^\d{5,14}$/.test(b)))];
  try { found = await A.byBarcodes(bcs, (i, n) => show(`<p>מאתר מוצרים באתר… ${i} מתוך ${n}</p>`)); } catch (e) { show(`<p>האתר לא ענה על חיפוש המוצרים (${esc(e && (e.status || e.message) || '')}). נסו לרענן את הדף ולהפעיל שוב.</p>`); return; }
  const byName1 = async x => {
    const want = words(x.n), q = want.slice(0, 4).join(' ');
    if (!q) return null;
    try {
      let best = null, bs = 0;
      (await A.search(q)).slice(0, 15).forEach(d => {
        const have = words(d.name);
        const hit = want.filter(w => have.some(h => h.startsWith(w) || w.startsWith(h))).length;
        // יותר מילים תואמות עדיף; שם קצר עדיף; לפריט במשקל עדיף מוצר שקיל
        const s = hit / want.length - 0.04 * Math.max(0, have.length - hit) + (x.kg && d.weighed ? 0.3 : 0);
        if (s > bs) { bs = s; best = d; }
      });
      return bs >= 0.45 ? best : null;
    } catch (e) { return null; }
  };
  const byName = async x => {
    if (!A.search) return null;
    let d = await byName1(x);
    if (x.kg && !(d && d.weighed) && singular(x.n) !== words(x.n).join(' ')) {
      const d2 = await byName1({ ...x, n: singular(x.n) });
      if (d2 && (d2.weighed || !d)) d = d2;
    }
    return d;
  };
  const lines = [], report = [];
  for (const x of items) {
    let d = found.get(String(x.bc || '')), how = 'ok';
    if (!d) { d = await byName(x); how = 'name'; }
    if (!d) { report.push({ x, st: 'miss' }); continue; }
    if (d.na) { report.push({ x, d, st: 'na' }); continue; }
    if (d.off) { report.push({ x, d, st: 'off' }); continue; }
    if (d.oos) { report.push({ x, d, st: 'oos' }); continue; }
    let q = +x.q || 1;
    q = d.weighed ? Math.max(d.step, Math.round(q / d.step) * d.step) : Math.max(1, Math.ceil(q));
    q = Math.round(q * 1000) / 1000;
    const same = lines.find(l => l.d.id === d.id);
    if (same) same.q += q; else lines.push({ d, q });
    report.push({ x, d, st: how });
  }

  // 4. הוספה לעגלה, בנוסף למה שכבר יש בה
  if (lines.length) {
    show(`<p>מוסיף ${lines.length} מוצרים לעגלה…</p>`);
    try { await A.add(lines); } catch (e) { show(`<p>ההוספה לעגלה נכשלה: ${esc(e && (e.message || e.status) || '')}</p>`); return; }
  }
  const inCart = A.inCart();
  const ok = report.filter(r => (r.st === 'ok' || r.st === 'name') && inCart.has(r.d.id));
  const nameM = ok.filter(r => r.st === 'name');
  const why = { miss: 'לא נמצא באתר', na: 'לא זמין באזור המשלוח שלכם', oos: 'חסר במלאי באתר', off: 'לא נמכר כרגע באתר', fail: 'לא נכנס לעגלה' };
  const miss = report.filter(r => !ok.includes(r)).map(r => ({ ...r, st: r.st === 'ok' || r.st === 'name' ? 'fail' : r.st }));
  try { sessionStorage.removeItem(KEY); sessionStorage.removeItem(KEY + '-ts'); } catch (e) {}
  const li = (r, extra) => `<li>${esc(r.x.n || r.x.bc)}${extra ? ` <span style="color:#667">${extra}</span>` : ''}</li>`;

  // 5. חלופות: למוצר שלא נכנס, מציעים עד 3 מוצרים דומים של חברות אחרות שזמינים באתר
  const alts = new Map();
  // first the similar products SmartCart sent with the list (works on every site), then a name search where the site allows it
  if (miss.length) {
    const want = [...new Set(miss.flatMap(r => (r.x.alt || []).slice(0, 4)))].slice(0, 40);
    if (want.length) {
      show(`<p>נוספו ${ok.length} מתוך ${items.length}. מחפש חלופות ל-${miss.length} מוצרים שחסרים…</p>`);
      let m = new Map();
      try { m = await A.byBarcodes(want, (i, n) => show(`<p>מחפש חלופות… ${i} מתוך ${n}</p>`)); } catch (e) {}
      const taken0 = A.inCart();
      miss.forEach(r => {
        const g = (r.x.alt || []).map(b => m.get(String(b))).filter(d => d && !d.na && !d.oos && !d.off && !taken0.has(d.id)).slice(0, 3);
        if (g.length) alts.set(r, g);
      });
    }
  }
  if (A.search && miss.some(r => !alts.has(r))) {
    show(`<p>נוספו ${ok.length} מתוך ${items.length}. מחפש חלופות ל-${miss.length} מוצרים שחסרים…</p>`);
    const taken = new Set([...A.inCart()]);
    for (const r of miss) {
      if (alts.has(r)) continue;
      const w = words(r.x.n).filter(x => !/^\d/.test(x));
      const tries = [w.slice(0, 2).join(' '), w[0]].filter((q, i, a) => q && a.indexOf(q) === i);
      let got = [];
      for (const q of tries) {
        try {
          got = (await A.search(q)).filter(d => !d.na && !d.oos && !d.off && !taken.has(d.id) && (!r.d || d.id !== r.d.id))
            .map(d => ({ d, s: w.filter(x => words(d.name).some(h => h.startsWith(x) || x.startsWith(h))).length }))
            .filter(o => o.s > 0).sort((a, b) => b.s - a.s).slice(0, 3).map(o => o.d);
        } catch (e) { got = []; }
        if (got.length) break;
      }
      if (got.length) alts.set(r, got);
    }
  }
  const qOf = (r, d) => { const q = +r.x.q || 1; return d.weighed ? Math.max(d.step, Math.round(q / d.step) * d.step) : Math.max(1, Math.ceil(q)); };
  // prices the site itself shows for the list's products, so SmartCart can compare this store too
  // the total counts every product that went into the cart, also ones found by name (like loose vegetables);
  // only products matched by barcode are saved for the price comparison, since only they are the same product
  const priced = report.filter(r => r.d && r.d.price && (r.st === 'ok' || r.st === 'name') && inCart.has(r.d.id));
  const saved = priced.filter(r => r.st === 'ok' && r.x.bc);
  const total = priced.reduce((t, r) => t + r.d.price * qOf(r, r.d), 0);
  const shopKey = /mehadrin/.test(location.hostname) ? 'מהדרין אונליין' : A.name;
  const priceHtml = priced.length ? `<p style="margin:10px 0 2px;font-weight:700">מחירים ב${esc(shopKey)}: ₪${total.toFixed(2)} ל-${priced.length} מתוך ${items.length} מוצרים</p>
    <ul style="margin:0;padding-inline-start:18px;font-size:14px">${priced.map(r => { const q = qOf(r, r.d); return `<li>${esc(r.x.n || r.d.name)}: ₪${r.d.price.toFixed(2)}${q !== 1 ? ' × ' + q : ''}</li>`; }).join('')}</ul>` : '';
  const altHtml = r => {
    const g = alts.get(r); if (!g) return li(r, why[r.st] + ', לא מצאתי חלופה');
    return `<li style="margin-bottom:6px">${esc(r.x.n || r.x.bc)} <span style="color:#667">${why[r.st]}. אפשר במקום:</span>
      <div style="display:grid;gap:4px;margin-top:4px">${g.map(d => `<button data-alt="${esc(d.id)}" style="text-align:right;border:1px solid #cfd8ea;background:#f6f8fd;border-radius:8px;padding:6px 8px;font-size:14px;cursor:pointer">+ ${esc(d.name)}</button>`).join('')}</div></li>`;
  };
  show(`<p style="font-size:16px"><b>נוספו ${ok.length} מתוך ${items.length} מוצרים.</b></p>
    ${nameM.length ? `<p style="margin:8px 0 2px;color:#a65f00;font-weight:700">נמצאו לפי שם, כדאי לבדוק (${nameM.length}):</p><ul style="margin:0;padding-inline-start:18px">${nameM.map(r => li(r, '← ' + esc(r.d.name))).join('')}</ul>` : ''}
    ${miss.length ? `<p style="margin:8px 0 2px;color:#c0392b;font-weight:700">חסרים (${miss.length})${alts.size ? ', לחצו על חלופה כדי להוסיף אותה:' : ':'}</p><ul style="margin:0;padding-inline-start:18px">${miss.map(altHtml).join('')}</ul>` : ''}
    ${priceHtml}
    <p style="margin-top:10px">עכשיו עברו על העגלה, בחרו מועד משלוח ושלמו בעצמכם. התשלום תמיד נשאר אצלכם.</p>` + btn('sc-cart', 'לעגלה', true) + (saved.length ? ' ' + btn('sc-save', 'שמירת המחירים להשוואה ב-SmartCart') : ''));
  box.querySelectorAll('[data-alt]').forEach(b => b.onclick = async () => {
    const r = [...alts.keys()].find(k => alts.get(k).some(d => d.id === b.dataset.alt)); const d = r && alts.get(r).find(d => d.id === b.dataset.alt);
    if (!d || b.disabled) return;
    b.disabled = true; b.textContent = 'מוסיף…';
    try { await A.add([{ d, q: qOf(r, d) }]); b.textContent = '✓ נוסף: ' + d.name; b.style.background = '#e3f6ec'; b.style.borderColor = '#0a8f55'; }
    catch (e) { b.disabled = false; b.textContent = 'ההוספה נכשלה, נסו שוב: ' + d.name; }
  });
  box.querySelector('#sc-cart').onclick = () => { box.remove(); A.openCart(); };
  const sv = box.querySelector('#sc-save');
  if (sv) sv.onclick = () => {
    const p = {}; saved.forEach(r => { p[r.x.bc] = Math.round(r.d.price * 100) / 100; });
    const enc = btoa(unescape(encodeURIComponent(JSON.stringify({ s: shopKey, t: Date.now(), p })))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
    location.href = SC_SITE + '#shopprices=' + enc;
  };
})();

  }
})();
