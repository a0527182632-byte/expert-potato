/* SmartCart extension: runs only on pages opened from SmartCart (#smartcart=...) or while an order is pending in this tab (20 minutes). */
(() => {
  const KEY = 'smartcart-pending';
  let pending = /smartcart=/.test(location.hash);
  try { pending = pending || (!!sessionStorage.getItem(KEY) && Date.now() - +(sessionStorage.getItem(KEY + '-ts') || 0) < 20 * 60 * 1000); } catch (e) {}
  if (!pending || window.__smartcartRunning) return;
  window.__smartcartRunning = true;
  const ready = () => {
    if (/(^|\.)hazi-hinam\.co\.il$/.test(location.hostname)) return document.readyState === 'complete';
    if (/(^|\.)(victoryonline|yochananof)\.co\.il$/.test(location.hostname)) return document.readyState === 'complete';
    if (/(^|\.)shufersal\.co\.il$/.test(location.hostname)) return document.readyState === 'complete' && !!(window.miglog && miglog.cart);
    if (window.$nuxt && window.$nuxt.$ecomws && window.$nuxt.$store) return true;
    try { const i = window.angular && angular.element(document.body).injector(); return !!(i && i.has('Cart') && i.get('Config').retailer); } catch (e) { return false; }
  };
  let n = 0;
  const t = setInterval(() => { if (ready() || ++n > 60) { clearInterval(t); setTimeout(run, 1000); } }, 500);
  function run() {
/* SmartCart ← עגלה אונליין: ממלא את העגלה באתר הרשת מתוך רשימת SmartCart.
   אתרים נתמכים: רמי לוי, חצי חינם, שופרסל, ויקטורי, יוחננוף, ואתרי Self Point כמו מהדרין אונליין וקרפור.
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

  // יוחננוף: Next.js מעל Magento; השירות api.yochananof.co.il/graphql שהאתר עצמו משתמש בו (המק"ט הוא הברקוד)
  const yochananof = () => {
    if (!/(^|\.)yochananof\.co\.il$/.test(location.hostname)) return null;
    const ls = k => { try { return localStorage.getItem(k); } catch (e) { return null; } };
    const ck = k => (document.cookie.match(new RegExp('(?:^|; )' + k + '=([^;]*)')) || [])[1];
    const token = () => ls('token') || (ck('customer_token') && decodeURIComponent(ck('customer_token'))) || '';
    const gql = async (query, variables) => {
      const h = { 'content-type': 'application/json' }, t = token(), st = ls('storeId');
      if (t) h.Authorization = 'Bearer ' + t.replace(/^"|"$/g, '');
      if (st) h.Store = st.replace(/^"|"$/g, '');
      const ac = new AbortController(); const tm = setTimeout(() => ac.abort(), 30000);
      try {
        const r = await fetch('https://api.yochananof.co.il/graphql', { method: 'POST', headers: h, body: JSON.stringify({ query, variables }), signal: ac.signal });
        if (!r.ok) throw { status: r.status };
        const j = await r.json(); if (j.errors && j.errors.length && !j.data) throw { message: j.errors[0].message }; return j;
      } finally { clearTimeout(tm); }
    };
    const F = 'items{sku name stock_status price_range{minimum_price{final_price{value}}}}';
    const norm = p => ({ id: String(p.sku), name: p.name, weighed: false, step: 1, price: num(p.price_range && p.price_range.minimum_price && p.price_range.minimum_price.final_price.value),
      na: false, oos: p.stock_status === 'OUT_OF_STOCK', raw: p });
    let cartId = null, inCartIds = new Set();
    const getCart = async () => {
      if (token()) { try { const j = await gql('query{customerCart{id}}'); if (j.data && j.data.customerCart) return j.data.customerCart.id; } catch (e) {} }
      let id = ls('cartId'); if (id) return id.replace(/^"|"$/g, '');
      const j = await gql('mutation{createEmptyCart}'); id = j.data.createEmptyCart; try { localStorage.setItem('cartId', id); } catch (e) {} return id;
    };
    return {
      name: 'יוחננוף',
      loggedIn: () => !!token(),
      byBarcodes: async (bcs, progress) => {
        const m = new Map();
        for (let i = 0; i < bcs.length; i += 20) {
          progress && progress(Math.min(i + 20, bcs.length), bcs.length);
          const j = await gql(`query($s:[String]){products(filter:{sku:{in:$s}},pageSize:40){${F}}}`, { s: bcs.slice(i, i + 20) });
          ((j.data && j.data.products && j.data.products.items) || []).forEach(p => m.set(String(p.sku), norm(p)));
        }
        return m;
      },
      search: async q => { const j = await gql(`query($q:String){products(search:$q,pageSize:15){${F}}}`, { q }); return ((j.data && j.data.products && j.data.products.items) || []).map(norm); },
      add: async lines => {
        cartId = cartId || await getCart();
        const j = await gql('mutation($c:String!,$i:[CartItemInput!]!){addProductsToCart(cartId:$c,cartItems:$i){cart{items{quantity product{sku}}}user_errors{code message}}}',
          { c: cartId, i: lines.map(l => ({ sku: l.d.id, quantity: l.q })) });
        const a = j.data && j.data.addProductsToCart;
        inCartIds = new Set(((a && a.cart && a.cart.items) || []).filter(x => x && x.quantity > 0).map(x => String(x.product.sku)));
        const ue = (a && a.user_errors) || [];
        if (!a) throw { message: 'האתר לא אישר' };
        if (ue.length && !inCartIds.size) throw { message: ue[0].message };
      },
      inCart: () => inCartIds,
      openCart: () => { location.reload(); },
    };
  };

  // שופרסל: האתר עצמו (Hybris) - חיפוש ב-/search/results ו-miglog.cart.addToCart, אותה פונקציה שכפתור "הוספה" באתר מפעיל
  const shufersal = () => {
    if (!/(^|\.)shufersal\.co\.il$/.test(location.hostname) || !window.miglog || !miglog.cart || typeof miglog.cart.addToCart !== 'function') return null;
    const base = (window.ACC && ACC.config && ACC.config.encodedContextPath) || '/online/he';
    const code = bc => /^729000\d{7}$/.test(bc) ? String(+bc.slice(6)) : bc; // ברקוד ישראלי: שופרסל משמיטה את 729000
    const norm = p => { const w = p.sellingMethod && p.sellingMethod.code === 'BY_WEIGHT';
      return { id: p.code, name: p.name, weighed: w, step: w ? (+p.weightIncrement || 0.1) : 1, price: num(p.price && p.price.value), sm: (p.sellingMethod && p.sellingMethod.code) || 'BY_UNIT',
        na: false, oos: !!(p.stock && p.stock.stockLevelStatus && p.stock.stockLevelStatus.code === 'outOfStock'), raw: p }; };
    const search = async (q, n = 15) => { const r = await fetch(base + '/search/results?q=' + encodeURIComponent(q) + '&limit=' + n, { headers: { accept: 'application/json' }, credentials: 'include' });
      if (!r.ok) throw { status: r.status }; return ((await r.json()).results || []).map(norm); };
    const added = new Set();
    let auth = false, authBusy = false;
    const modal = () => [...document.querySelectorAll('.modal.in,.modal.show')].some(m => m.offsetParent !== null || getComputedStyle(m).display !== 'none');
    return {
      name: 'שופרסל',
      loggedIn: () => { if (!authBusy) { authBusy = true; fetch(base + '/authentication/get-status-includes-otp', { credentials: 'include' }).then(r => r.text()).then(t => { auth = /true/.test(t); }).catch(() => {}).finally(() => { authBusy = false; }); } return auth; },
      byBarcodes: async (bcs, progress) => {
        const m = new Map();
        for (let i = 0; i < bcs.length; i++) {
          progress && progress(i + 1, bcs.length);
          const c = code(bcs[i]);
          try { const d = (await search(c, 5)).find(d => d.id === 'P_' + c || String(d.raw.sku) === c || String(d.raw.ean || '') === bcs[i]); if (d) m.set(bcs[i], d); } catch (e) { if (e && e.status >= 500) throw e; }
          await sleep(300);
        }
        return m;
      },
      search: q => search(q),
      add: async (lines, note) => {
        // בחלק מהעמודים של שופרסל שירות המשלוחים של האתר לא נטען; עוברים ל-/online/ (שנפתח גם דרך סינון בטלפון), והרשימה ממשיכה שם לבד
        if (!(window.ACC && ACC.deliveryService)) { location.href = '/online/'; await new Promise(() => {}); }
        for (const l of lines) {
          // אם האתר מבקש קודם לבחור משלוח או איסוף, מחכים שהמשתמש יבחר בחלון של האתר
          const p = Promise.resolve(miglog.cart.addToCart(l.d.id, l.q, l.d.sm, '', miglog.cart.getDefaultCartContext ? miglog.cart.getDefaultCartContext() : undefined));
          let done = false; p.then(() => { done = true; }, () => { done = true; });
          for (let t = 0; !done && t < 1200; t++) { if (t === 6 && modal() && note) note('האתר של שופרסל מבקש לבחור משלוח או איסוף עצמי. בחרו בחלון של האתר, וההוספה תמשיך לבד.'); await sleep(500); }
          if (done) added.add(l.d.id);
          await sleep(400);
        }
      },
      inCart: () => added,
      openCart: () => { try { miglog.cart.reload(); } catch (e) { location.reload(); } },
    };
  };

  // ויקטורי: Next.js בלי שירות עגלה פתוח, ולכן עושים בדיוק מה שהמשתמש היה עושה: מחפשים את הברקוד באתר (בחלון נסתר) ולוחצים "הוספה לסל"
  const victory = () => {
    if (!/(^|\.)victoryonline\.co\.il$/.test(location.hostname)) return null;
    const lab = b => (b.getAttribute('aria-label') || b.innerText || '').trim();
    let f = null;
    const frame = () => { if (!f) { f = document.createElement('iframe'); f.setAttribute('aria-hidden', 'true'); f.style.cssText = 'position:fixed;left:-10000px;top:0;width:420px;height:800px;border:0;opacity:0'; document.body.appendChild(f); } return f; };
    const cartLabel = d => { const b = [...d.querySelectorAll('button')].find(b => /סל קניות/.test(lab(b))); return b ? lab(b) : ''; };
    const cardOf = el => { let c = el; while (c && c !== c.ownerDocument.body && !([...c.querySelectorAll('button')].some(b => /הוספה לסל|הוספת כמות/.test(lab(b))) && /₪/.test(c.innerText))) c = c.parentElement; return c && c !== c.ownerDocument.body ? c : null; };
    const open = async q => { // טוען את דף החיפוש בחלון הנסתר ומחכה שהתוצאות והעגלה ייטענו
      const fr = frame(); fr.src = '/search?q=' + encodeURIComponent(q) + '&sc=' + Date.now();
      for (let t = 0; t < 60; t++) { await sleep(400); try { const d = fr.contentDocument; const main = d && d.querySelector('main');
        if (main && d.readyState === 'complete' && (main.querySelector('a[href^="/product/"]') || /0 תוצאות|לא נמצאו|לא מצאנו/.test(main.innerText))) { await sleep(1200); return d; } } catch (e) {} }
      return fr.contentDocument;
    };
    const cardInfo = (c, bc) => { const a = c.querySelector('a[href^="/product/"]'); const t = c.innerText.split('\n').map(s => s.trim()).filter(Boolean);
      const pi = t.indexOf('₪'); const price = pi >= 0 ? num(String(t[pi + 1]).replace(/,/g, '')) : null;
      const name = (pi > 0 && t[pi - 1]) || (a && (a.getAttribute('aria-label') || a.innerText.trim())) || bc;
      return { id: bc, name, weighed: /ק״ג|ק"ג/.test(c.innerText) && /גרם|ק״ג/.test(t.slice(0, 6).join(' ')), step: 1, price, na: false, oos: /אזל|חסר במלאי/.test(c.innerText), raw: { bc } }; };
    const added = new Set();
    return {
      name: 'ויקטורי',
      loggedIn: () => !document.querySelector('button[aria-label="פתיחת התחברות"]'),
      byBarcodes: async (bcs, progress) => {
        const m = new Map();
        for (let i = 0; i < bcs.length; i++) {
          progress && progress(i + 1, bcs.length);
          const d = await open(bcs[i]); if (!d) continue;
          const im = d.querySelector(`main img[src*="/${bcs[i]}/"],main img[src*="/${bcs[i]}_"]`); const c = im && cardOf(im);
          if (c) m.set(bcs[i], cardInfo(c, bcs[i]));
        }
        return m;
      },
      search: async q => {
        const d = await open(q); if (!d) return [];
        return [...d.querySelectorAll('main img')].map(im => { const bc = (im.src.match(/\/(\d{8,14})\//) || [])[1]; const c = bc && cardOf(im); return c ? cardInfo(c, bc) : null; }).filter((x, i, arr) => x && arr.findIndex(y => y && y.id === x.id) === i).slice(0, 15);
      },
      add: async lines => {
        for (const l of lines) {
          const d = await open(l.d.id); if (!d) continue;
          const im = d.querySelector(`main img[src*="/${l.d.id}/"],main img[src*="/${l.d.id}_"]`); const c = im && cardOf(im); if (!c) continue;
          const changed = async before => { for (let t = 0; t < 24; t++) { await sleep(400); if (cartLabel(d) !== before) return true; } return false; };
          let before = cartLabel(d);
          const addB = [...c.querySelectorAll('button')].find(b => /הוספה לסל/.test(lab(b)));
          if (addB) { addB.click(); if (!(await changed(before))) { before = cartLabel(d); addB.click(); if (!(await changed(before))) continue; } }
          for (let k = addB ? 1 : 0; k < l.q; k++) { const plus = [...c.querySelectorAll('button')].find(b => lab(b) === 'הוספת כמות'); if (!plus) break; before = cartLabel(d); plus.click(); await changed(before); }
          await sleep(3000); // לתת לאתר לשמור את העגלה בשרת לפני שעוברים למוצר הבא
        }
        // בודקים בטעינה חדשה של האתר מה באמת נשמר בעגלה
        for (const l of lines) {
          const d = await open(l.d.id); const im = d && d.querySelector(`main img[src*="/${l.d.id}/"],main img[src*="/${l.d.id}_"]`); const c = im && cardOf(im);
          if (c && [...c.querySelectorAll('button')].some(b => lab(b) === 'הוספת כמות')) added.add(l.d.id);
        }
        if (f) { f.remove(); f = null; }
      },
      inCart: () => added,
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

  const A = ramiLevy() || selfPoint() || haziHinam() || yochananof() || shufersal() || victory();
  if (!A) {
    show('<p>הכלי עובד באתרי רמי לוי, חצי חינם, שופרסל, ויקטורי, יוחננוף, קרפור ומהדרין אונליין. פתחו את האתר (מהכפתור ב־SmartCart), חכו שייטען, ולחצו שוב על הסימנייה.</p><p style="color:#667;font-size:13px">אם זה כן האתר הנכון, ייתכן שהאתר השתנה. אפשר לרענן את הדף ולנסות שוב.</p>');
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
    try { await A.add(lines, t => { show(`<p>${esc(t)}</p>`); box.style.top = 'auto'; box.style.bottom = '16px'; }); box.style.top = '16px'; box.style.bottom = 'auto'; } catch (e) { show(`<p>ההוספה לעגלה נכשלה: ${esc(e && (e.message || e.status) || '')}</p>`); return; }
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
  // the store's own search says nothing about kashrut: with a kashrut filter on in SmartCart only the checked products above are offered
  if (A.search && !list.kf && miss.some(r => !alts.has(r))) {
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
  const shopKey = /mehadrin/.test(location.hostname) ? 'מהדרין אונליין' : /carrefour|ybitan/.test(location.hostname) ? 'קרפור / יינות ביתן' : A.name;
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
  if (sv) {
    const p = {}; saved.forEach(r => { p[r.x.bc] = Math.round(r.d.price * 100) / 100; });
    const enc = btoa(unescape(encodeURIComponent(JSON.stringify({ s: shopKey, t: Date.now(), p })))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
    sv.onclick = () => { location.href = SC_SITE + '#shopprices=' + enc; };
    // saves the prices in SmartCart by itself, in the background (a hidden SmartCart page writes them to SmartCart's storage);
    // the button stays only where the browser keeps that page's storage separate
    sv.style.display = 'none';
    const fr = document.createElement('iframe'); fr.setAttribute('aria-hidden', 'true');
    fr.style.cssText = 'position:fixed;left:-10000px;top:0;width:10px;height:10px;border:0;opacity:0';
    const done = ok => { removeEventListener('message', onMsg); fr.remove(); clearTimeout(tm);
      if (ok) { const n = document.createElement('p'); n.style.cssText = 'margin:8px 0 0;color:#0a8f55;font-weight:700'; n.textContent = '✓ המחירים מהאתר נשמרו ב-SmartCart להשוואה'; sv.after(n); }
      else sv.style.display = ''; };
    const onMsg = e => { if (e.origin === new URL(SC_SITE).origin && e.data && e.data.sc === 'shopprices') done(!!e.data.ok); };
    addEventListener('message', onMsg);
    const tm = setTimeout(() => done(false), 15000);
    fr.src = SC_SITE + 'sp.html#shopprices=' + enc; document.body.appendChild(fr);
  }
})();

  }
})();
