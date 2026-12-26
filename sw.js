// SmartCart offline cache.
// - Price files (data/city-N.json?v=<date of the prices>): kept until the prices change, so a returning user
//   doesn't download megabytes again and the app opens without internet.
// - The page and the small files: always fresh from the network; the saved copy is used only when offline.
// - Everything else (other sites, the APK, live checks with ?t=...) is not touched.
const SHELL = 'sc-shell-v1', DATA = 'sc-data-v1';

// on install, save the page itself right away, so the very next opening works without signal too
const SHELL_FILES = ['./', 'manifest.webmanifest', 'icon-192.png', 'icon.svg', 'branches.json', 'kosher-extra.json', 'depts.js', 'data/index.json'];
self.addEventListener('install', e => {
  self.skipWaiting();
  e.waitUntil(caches.open(SHELL).then(c => Promise.all(SHELL_FILES.map(f =>
    fetch(f, { cache: 'no-cache' }).then(r => { if (r.ok) return c.put(new URL(f, self.registration.scope).pathname, r); }).catch(() => {})))));
});
self.addEventListener('activate', e => e.waitUntil((async () => {
  for (const k of await caches.keys()) if (k !== SHELL && k !== DATA) await caches.delete(k);
  await self.clients.claim();
})()));

self.addEventListener('fetch', e => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== location.origin) return;
  const path = url.pathname;
  if (path.endsWith('.apk') || path.endsWith('/status.json')) return;

  // a price file of a given day (a city, its parts, or the branch the user picked): from the cache, or once from the network
  if (/\/data\/(city-\d+(\.json|\/[\w-]+\.json)|b\/[\w-]+\.json(\.gz)?)$/.test(path) && url.searchParams.has('v')) {
    e.respondWith(priceFile(req, url));
    return;
  }
  if (url.search && !(req.mode === 'navigate')) return; // live checks and anything with parameters
  e.respondWith(networkFirst(req));
});

async function priceFile(req, url) {
  const c = await caches.open(DATA);
  const hit = await c.match(req);
  if (hit) return hit;
  let res;
  try { res = await fetch(req); } catch (err) {
    const old = await c.match(req, { ignoreSearch: true }); // offline: yesterday's prices beat an error
    if (old) return old;
    throw err;
  }
  if (res.ok) {
    // keep only the newest version of this city
    const base = url.pathname;
    for (const k of await c.keys()) if (new URL(k.url).pathname === base) await c.delete(k);
    await c.put(req, res.clone());
  }
  return res;
}

async function networkFirst(req) {
  const c = await caches.open(SHELL);
  try {
    const res = await fetch(req);
    if (res.ok && res.type === 'basic') {
      const key = req.mode === 'navigate' ? new URL(req.url).pathname : req;
      c.put(key, res.clone());
    }
    return res;
  } catch (err) {
    const hit = await c.match(req.mode === 'navigate' ? new URL(req.url).pathname : req, { ignoreSearch: req.mode === 'navigate' });
    if (hit) return hit;
    // a saved price file of an older day is better than nothing when offline
    if (req.url.includes('/data/')) {
      const d = await caches.open(DATA);
      const old = await d.match(req, { ignoreSearch: true });
      if (old) return old;
    }
    throw err;
  }
}
