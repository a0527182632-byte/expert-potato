"""Kashrut per product from Self Point online stores (Carrefour, Mehadrin Online), on the Jerusalem server.

Self Point stores show each product's supervisions by name (data from GS1 Israel), e.g.
'בד"צ העדה החרדית', 'בעלזא'. The catalog list has the supervisions but not the barcode;
the barcode comes from one detail call per product, so the work is spread over nights and
kept in a cache (OUT_DIR/sp-cache.json). Slow on purpose; stops at the first block
(Cloudflare challenge), never tries to get around it.

    python kashrut_sp.py OUT_DIR [--minutes 120]

Writes OUT_DIR/kashrut-sp-debug.txt and OUT_DIR/kashrut-sp.json {barcode: [names]}.
"""
import json, os, re, sys, time, urllib.parse, urllib.request, urllib.error

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"
STORES = [
    {"key": "carrefour", "domain": "www.carrefour.co.il", "rid": None, "bid": None},
    {"key": "mehadrin", "domain": "www.mehadrinonline.co.il", "rid": 1520, "bid": 2771},
]
out_dir = sys.argv[1] if len(sys.argv) > 1 else "."
minutes = int(sys.argv[sys.argv.index("--minutes") + 1]) if "--minutes" in sys.argv else 120
deadline = time.time() + minutes * 60
os.makedirs(out_dir, exist_ok=True)
dbg = open(os.path.join(out_dir, "kashrut-sp-debug.txt"), "w", encoding="utf-8")
cache_path = os.path.join(out_dir, "sp-cache.json")
cache = json.load(open(cache_path, encoding="utf-8")) if os.path.exists(cache_path) else {}
# cache: {store_key: {"ids": {product_id: [supervision names]}, "bc": {product_id: barcode}}}


class Blocked(Exception):
    pass


def log(*a):
    s = " ".join(str(x) for x in a)
    print(s, flush=True)
    dbg.write(s + "\n")
    dbg.flush()


def get(url, want_json=True):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json, text/html"})
    try:
        body = urllib.request.urlopen(req, timeout=40).read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 429, 503):
            raise Blocked(f"HTTP {e.code}")
        raise
    if want_json:
        if not body.lstrip().startswith(("{", "[")):
            raise Blocked("non-JSON answer: " + body[:120].replace("\n", " "))
        return json.loads(body)
    return body


def save():
    with open(cache_path, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False)


def find_ids(st):
    if st["rid"] and st["bid"]:
        return True
    html = get(f"https://{st['domain']}/", want_json=False)
    m = re.search(r'retailers/(\d+)', html) or re.search(r'retailerId["\'\s:=]+(\d+)', html, re.I)
    log(st["key"], "home page", len(html), "retailer match", m and m.group(1))
    if not m:
        log("  head:", html[:600].replace("\n", " "))
        return False
    st["rid"] = int(m.group(1))
    br = get(f"https://{st['domain']}/v2/retailers/{st['rid']}/branches?appId=4")
    lst = br.get("branches") if isinstance(br, dict) else br
    log("  branches:", json.dumps([(b.get("id"), b.get("name"), b.get("isOnline"), b.get("isActive")) for b in (lst or [])][:15], ensure_ascii=False))
    ok = [b for b in (lst or []) if b.get("isActive", True)]
    if not ok:
        return False
    st["bid"] = ok[0]["id"]
    return True


def products(st, start, size=100):
    flt = {"must": {"exists": ["family.id", "supervisions"], "term": {"branch.isActive": True}}}
    q = urllib.parse.urlencode({"appId": 4, "from": start, "size": size, "filters": json.dumps(flt, ensure_ascii=False)})
    return get(f"https://{st['domain']}/v2/retailers/{st['rid']}/branches/{st['bid']}/products?{q}")


def run_store(st):
    c = cache.setdefault(st["key"], {"ids": {}, "bc": {}})
    if not find_ids(st):
        log(st["key"], "no retailer/branch id, skipped")
        return
    log(st["key"], "retailer", st["rid"], "branch", st["bid"])
    # 1) catalog pages: products that have supervisions (names), cheap (100 per call)
    start, total = 0, None
    while time.time() < deadline:
        j = products(st, start)
        total = j.get("total", total)
        for p in j.get("products") or []:
            names = [s.get("name") for s in (p.get("supervisions") or []) if s.get("name")]
            if names:
                c["ids"][str(p["id"])] = names
        start += 100
        if not j.get("products") or start >= (total or 0):
            break
        time.sleep(1.5)
    log(st["key"], "catalog total with supervisions", total, "kept", len(c["ids"]))
    save()
    # 2) barcode of each one (one call each, spread over nights)
    n = 0
    for pid in list(c["ids"]):
        if pid in c["bc"]:
            continue
        if time.time() > deadline:
            break
        d = get(f"https://{st['domain']}/v2/retailers/{st['rid']}/branches/{st['bid']}/products/{pid}?appId=4")
        c["bc"][pid] = str(d.get("barcode") or d.get("localBarcode") or "")
        n += 1
        if n % 100 == 0:
            save()
        time.sleep(1.5)
    save()
    log(st["key"], "barcodes known", sum(1 for v in c["bc"].values() if v), "of", len(c["ids"]), "(+%d tonight)" % n)


log("kashrut_sp", time.strftime("%F %T"), "minutes", minutes)
for st in STORES:
    try:
        run_store(st)
    except Blocked as e:
        log(st["key"], "BLOCKED, stopping this store for tonight:", e)
        save()
    except Exception as e:
        log(st["key"], "ERROR", repr(e))
        save()
out = {}
for key, c in cache.items():
    for pid, names in c["ids"].items():
        bc = c["bc"].get(pid)
        if bc:
            cur = out.setdefault(bc, [])
            cur += [x for x in names if x not in cur]
with open(os.path.join(out_dir, "kashrut-sp.json"), "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False)
log("kashrut-sp.json products", len(out), time.strftime("%F %T"))
