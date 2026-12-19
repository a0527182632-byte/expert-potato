"""Online kosher supermarkets built on the Self Point (Stor.ai) platform.

Mehadrin Online and Express Mehadrin are small online-only stores. They are
NOT covered by the price-transparency law (it applies to large retailers), so
they publish no XML files. Their sites are Self Point storefronts that load
data from a public JSON API on the same domain:

  GET https://<domain>/v2/retailers/<retailer>/branches                       -> branches
  GET https://<domain>/v2/retailers/<retailer>/branches/<branch>/products
        ?appId=4&from=0&size=100&filters=<json>                               -> catalog page
  GET https://<domain>/v2/retailers/<retailer>/branches/<branch>/products/<id>?appId=4
                                                                              -> product detail (has barcode)

What we get that the transparency files do NOT have:
  * branch.isOutOfStock   -> real stock flag
  * supervisions          -> kashrut (e.g. 'בד"צ העדה החרדית', 'בעלזא'), source GS1
  * productTagsData       -> tags such as 'כשר', 'כשר לפסח', 'בד"ץ העדה החרדית'
  * branch.salePrice / specials -> the site's own sale price

Notes (checked 2026-12-01 from an Israeli connection):
  * List responses omit the barcode; filter by barcode works
    (filters={"must":{"term":{"barcode":[...]}}}) and the detail endpoint returns it.
  * The sites sit behind Cloudflare. A few hundred quick requests triggered a
    'Just a moment...' challenge. Keep a delay between requests, run from an
    Israeli IP, and if blocked use the Playwright mode (a real browser session).
    Do not try to bypass the challenge.
"""
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

STORES = {
    "mehadrin_online": {
        "key": "mehadrin_online",
        "chain_id": "selfpoint:1520",
        "name": "מהדרין אונליין",
        "domain": "www.mehadrinonline.co.il",
        "retailer_id": 1520,
        "branch_id": 2771,
        "city": "ירושלים",
        "address": "עוצמה 14",
        "verified": True,   # API checked 2026-12-01: 4,691 active products
    },
    "express_mehadrin": {
        "key": "express_mehadrin",
        "chain_id": "selfpoint:30",
        "name": "אקספרס מהדרין",
        "domain": "www.expressmehadrin.co.il",
        "retailer_id": 30,
        "branch_id": 2143,
        "city": "בני ברק",
        "address": "שלמה המלך 6",
        "verified": False,  # branches endpoint answered; product calls hit the Cloudflare challenge
    },
}

ACTIVE_FILTER = {
    "must": {"exists": ["family.id", "branch.regularPrice"],
             "term": {"branch.isActive": True, "branch.isVisible": True}},
}

USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")


class Blocked(RuntimeError):
    """The site answered with an HTML challenge page instead of JSON."""


# ---------- fetchers ----------

def urllib_fetcher(timeout=30):
    def fetch(url):
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403, 429, 503):
                raise Blocked(f"HTTP {exc.code} from {url[:80]}...") from exc
            raise
        if not body.lstrip().startswith(("{", "[")):
            raise Blocked(f"non-JSON answer from {url[:80]}...")
        return json.loads(body)
    return fetch


def playwright_fetcher(domain, headless=True):
    """Fetch through a real Chromium page on the store's domain (same-origin fetch).

    Requires `pip install playwright && playwright install chromium`.
    Returns (fetch, close).
    """
    from playwright.sync_api import sync_playwright  # optional dependency
    pw = sync_playwright().start()
    browser = pw.chromium.launch(headless=headless)
    page = browser.new_page(user_agent=USER_AGENT, locale="he-IL")
    page.goto(f"https://{domain}/", wait_until="domcontentloaded")

    def fetch(url):
        body = page.evaluate("async u => (await fetch(u)).text()", url)
        if not body.lstrip().startswith(("{", "[")):
            raise Blocked(f"non-JSON answer from {url[:80]}...")
        return json.loads(body)

    def close():
        browser.close()
        pw.stop()

    return fetch, close


# ---------- URLs ----------

def _base(store):
    return f"https://{store['domain']}/v2/retailers/{store['retailer_id']}"


def products_url(store, filters, start=0, size=100):
    q = urllib.parse.urlencode({"appId": 4, "from": start, "size": size,
                                "filters": json.dumps(filters, ensure_ascii=False)})
    return f"{_base(store)}/branches/{store['branch_id']}/products?{q}"


def detail_url(store, product_id):
    return f"{_base(store)}/branches/{store['branch_id']}/products/{product_id}?appId=4"


# ---------- normalization ----------

def _name(p):
    names = p.get("names") or {}
    he = names.get("1") or {}
    return p.get("localName") or he.get("short") or he.get("long")


def normalize_product(p, store):
    """Self Point product JSON -> (price_row, kashrut dict)."""
    branch = p.get("branch") or {}
    barcode = p.get("barcode") or p.get("localBarcode")
    item_code = str(barcode) if barcode else f"sp{p.get('id')}"
    brand = ((p.get("brand") or {}).get("names") or {}).get("1")
    uom = ((p.get("unitOfMeasure") or {}).get("names") or {}).get("1")
    sale = branch.get("salePrice")
    regular = branch.get("regularPrice")
    row = {
        "chain_id": store["chain_id"],
        "store_id": str(store["branch_id"]),
        "item_code": item_code,
        "is_barcode": bool(barcode),
        "name": _name(p),
        "manufacturer": brand,
        "quantity": p.get("weight"),
        "unit_qty": uom,
        "unit_of_measure": uom,
        "is_weighted": bool(p.get("isWeighable")),
        "price": regular,
        "sale_price": round(sale, 2) if isinstance(sale, (int, float)) and sale and sale < (regular or 0) else None,
        "in_stock": 0 if branch.get("isOutOfStock") else 1,
        "selfpoint_id": p.get("id"),
        "category": " > ".join(
            (c.get("names") or {}).get("1", "") for c in ((p.get("family") or {}).get("categoriesPaths") or [[]])[0]
        ) or None,
    }
    supervisions = [s.get("name") for s in (p.get("supervisions") or []) if s.get("name")]
    tags = [((t.get("names") or {}).get("1") or {}).get("name") for t in (p.get("productTagsData") or [])]
    tags = [t for t in tags if t]
    kashrut = {"supervisions": supervisions, "tags": tags}
    return row, kashrut


# ---------- high-level operations ----------

def iter_catalog(store, fetch, page_size=100, delay=1.0, limit=None):
    """Yield raw product dicts for the whole active catalog of the branch."""
    start, seen = 0, 0
    while True:
        page = fetch(products_url(store, ACTIVE_FILTER, start, page_size))
        products = page.get("products") or []
        for p in products:
            yield p
            seen += 1
            if limit and seen >= limit:
                return
        start += page_size
        if not products or start >= (page.get("total") or 0):
            return
        time.sleep(delay)


def lookup_barcodes(store, barcodes, fetch, batch=40, delay=1.0):
    """Find specific barcodes (e.g. the user's shopping list). Returns {barcode: product}.

    The list endpoint filters by barcode but does not return it, so each hit is
    resolved with one detail call to learn which barcode it was.
    """
    found = {}
    barcodes = [str(b) for b in barcodes]
    for i in range(0, len(barcodes), batch):
        chunk = barcodes[i:i + batch]
        filters = {"must": {"term": {"barcode": chunk}}}
        page = fetch(products_url(store, filters, 0, len(chunk) * 2))
        for p in page.get("products") or []:
            bc = p.get("barcode") or p.get("localBarcode")
            if not bc:
                if len(chunk) == 1:
                    bc = chunk[0]
                else:
                    time.sleep(delay)
                    detail = fetch(detail_url(store, p["id"]))
                    bc = detail.get("barcode") or detail.get("localBarcode")
                    p = {**p, "barcode": bc}
            if bc:
                p["barcode"] = str(bc)
                found[str(bc)] = p
        time.sleep(delay)
    return found


def load_into_db(con, store, products, db_module, replace=True):
    """Write normalized Self Point products into the SQLite dataset.

    replace=True (full catalog) drops the branch's previous rows first;
    replace=False (barcode lookup) only updates the rows it got.
    """
    db_module.upsert_chain(con, store["chain_id"], store["name"], source="selfpoint",
                           kosher_focus=True, website=f"https://{store['domain']}/")
    db_module.load_stores(con, [{
        "chain_id": store["chain_id"], "chain_name": store["name"], "store_id": str(store["branch_id"]),
        "name": store["name"], "address": store.get("address"), "city": store.get("city"),
        "store_type": "2", "is_online": 1,
    }])
    rows, n = [], 0
    for p in products:
        row, kashrut = normalize_product(p, store)
        rows.append(row)
        pk = db_module.product_key(row["chain_id"], row["item_code"], row["is_barcode"])
        if kashrut["supervisions"] or kashrut["tags"]:
            db_module.load_kashrut(con, pk, store["chain_id"], kashrut["supervisions"], kashrut["tags"])
        n += 1
    if replace:
        con.execute("DELETE FROM prices WHERE chain_id=? AND store_id=?", (store["chain_id"], str(store["branch_id"])))
    db_module.load_prices(con, rows, file_name=f"selfpoint:{store['domain']}", replace_store=False)
    return n


# ---------- daily snapshot (run from a home connection, loaded on the server) ----------
# 19.12.2026: Cloudflare answers 403 to cloud servers (the Jerusalem Oracle server and GitHub
# both get blocked), so the daily pull runs on Avi's home computer, writes one JSON file, and the
# server loads that file into its daily build (cli: online-load).

def snapshot(store, fetch, cache_path=None, delay=1.0, max_details=None, log=print):
    """Whole active catalog with real barcodes. The list has no barcode, so each new product id
    costs one detail call; ids already resolved are kept in a cache file between days.
    Returns the snapshot dict (raw products with "barcode" filled where known)."""
    cache = {}
    if cache_path and os.path.exists(cache_path):
        with open(cache_path, encoding="utf-8") as fh:
            cache = json.load(fh)
    products = list(iter_catalog(store, fetch, delay=delay))
    log(f"{store['name']}: {len(products)} products in the catalog")
    looked = 0
    try:
        for p in products:
            pid = str(p.get("id"))
            bc = p.get("barcode") or p.get("localBarcode") or cache.get(pid)
            if not bc and pid not in cache and (max_details is None or looked < max_details):
                time.sleep(delay)
                d = fetch(detail_url(store, p["id"]))
                looked += 1
                bc = d.get("barcode") or d.get("localBarcode") or ""
                cache[pid] = str(bc)
                if looked % 200 == 0:
                    log(f"  {looked} barcodes looked up")
            if bc:
                p["barcode"] = str(bc)
    finally:
        if cache_path:
            tmp = cache_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(cache, fh)
            os.replace(tmp, cache_path)
    with_bc = sum(1 for p in products if p.get("barcode"))
    log(f"  {looked} new barcode lookups, {with_bc}/{len(products)} products with a barcode")
    return {"v": 1, "store": store["key"], "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "count": len(products), "with_barcode": with_bc, "products": products}
