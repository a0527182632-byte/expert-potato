"""Kashrut per product from Rami Levy's online catalog (runs on the Jerusalem server).

Rami Levy's site gives each product its kashrut (supervision ids) next to the barcode.
The official price files have no kashrut at all, so this is the only per-product source
we have. Nothing is guessed: a product that Rami Levy doesn't list stays "unknown".

    python kashrut_rl.py OUT_DIR [--discover-only]

Writes OUT_DIR/kashrut-debug.txt (what the site answered, to read from the cloud) and,
when the catalog can be read, OUT_DIR/kashrut-raw.json {barcode: {...kashrut fields...}}.
Goes slowly (one request at a time, with pauses).
"""
import json, os, re, sys, time, urllib.request, urllib.error

SITE = "https://www.rami-levy.co.il"
STORE = "331"  # online store
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"
KEYS = re.compile(r"kosher|kashr|supervision|rabbinate|bdatz|badatz|hechsher|sabbath|israel_milk|cooking_israel|sheviit|passover", re.I)

out_dir = sys.argv[1] if len(sys.argv) > 1 else "."
discover_only = "--discover-only" in sys.argv
os.makedirs(out_dir, exist_ok=True)
dbg = open(os.path.join(out_dir, "kashrut-debug.txt"), "w", encoding="utf-8")


def log(*a):
    s = " ".join(str(x) for x in a)
    print(s, flush=True)
    dbg.write(s + "\n")
    dbg.flush()


def req(path, body=None, tries=3):
    url = path if path.startswith("http") else SITE + path
    data = json.dumps(body).encode() if body is not None else None
    h = {"User-Agent": UA, "Accept": "application/json, text/plain, */*", "locale": "he",
         "Origin": SITE, "Referer": SITE + "/he/online/market"}
    if data is not None:
        h["Content-Type"] = "application/json;charset=UTF-8"
    for t in range(tries):
        try:
            r = urllib.request.urlopen(urllib.request.Request(url, data=data, headers=h), timeout=40)
            return r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code in (400, 401, 403, 404, 405):
                return e.code, e.read().decode("utf-8", "replace")[:500]
            err = e.code
        except Exception as e:  # network
            err = repr(e)
        time.sleep(5 * (t + 1))
    return 0, str(err)


def jload(s):
    try:
        return json.loads(s)
    except Exception:
        return None


def kfields(item):
    """Every kashrut-like field of one catalog item (top level and gs)."""
    k = {}
    for key, v in item.items():
        if key == "gs" or v in (None, [], "", {}):
            continue
        if KEYS.search(key) or key == "kashruts":
            k[key] = v
    for key, v in (item.get("gs") or {}).items():
        if v in (None, [], "", {}):
            continue
        if KEYS.search(key) or (key == "Product_Description_English" and re.search(r"mehadrin|badatz|kosher|bd\"?z", str(v), re.I)):
            k["gs." + key] = v
    return k


def discover():
    log("== market page")
    st, html = req("/he/online/market")
    log("status", st, "len", len(html))
    js = sorted(set(re.findall(r'(/_nuxt/[\w./-]+\.js)', html)))
    log("nuxt js files:", len(js))
    apis, ctx = set(), []
    for p in js[:80]:
        s, code = req(p)
        if s != 200:
            continue
        apis.update(re.findall(r'["\'`](/api/[\w/${}.-]+)', code))
        for m in re.finditer(r'Board_of_Supervision|Kosher_Supervision_Type|kashruts|getItems|Rabbinate', code):
            ctx.append(p + ": " + code[max(0, m.start() - 300): m.end() + 300].replace("\n", " "))
        time.sleep(0.3)
    log("== api paths in site code")
    for a in sorted(apis):
        log("  ", a)
    log("== code around kashrut words (first 25)")
    for c in ctx[:25]:
        log("--", c)

    log("== catalog search (חלב)")
    st, t = req("/api/catalog", {"q": "חלב", "aggs": 1, "store": STORE})
    j = jload(t)
    log("status", st, "keys", list(j) if isinstance(j, dict) else t[:300])
    if isinstance(j, dict):
        log("total", j.get("total"), "items", len(j.get("data") or []))
        for it in (j.get("data") or [])[:3]:
            log("item keys", sorted(it))
            log("gs keys", sorted((it.get("gs") or {})))
            log("kashrut fields", json.dumps({"bc": it.get("barcode"), "name": it.get("name"), **kfields(it)}, ensure_ascii=False)[:1500])
        log("filters", json.dumps(j.get("filters"), ensure_ascii=False)[:4000])
    for body in ({"store": STORE, "aggs": 1}, {"q": "", "store": STORE, "from": 0, "size": 100},
                 {"store": STORE, "from": 100, "size": 100}, {"q": "7290000042435", "store": STORE},
                 {"ids": "7290000042435,7290004131074", "type": "barcode", "store": STORE}):
        for path in ("/api/catalog", "/api/items"):
            if path == "/api/items" and "ids" not in body:
                continue
            st, t = req(path, body)
            j = jload(t)
            tot = j.get("total") if isinstance(j, dict) else None
            n = len(j.get("data") or []) if isinstance(j, dict) and isinstance(j.get("data"), list) else None
            log("==", path, json.dumps(body), "->", st, "total", tot, "items", n,
                "" if n else t[:300])
            time.sleep(1)


def harvest():
    """Page through the whole online catalog if the API allows paging; else nothing."""
    out, page, size, total, prev = {}, 0, 100, None, None
    while True:
        st, t = req("/api/catalog", {"store": STORE, "from": page * size, "size": size})
        j = jload(t)
        if st != 200 or not isinstance(j, dict) or not j.get("data"):
            log("harvest stop at page", page, "status", st)
            break
        total = j.get("total") or total
        first = str(j["data"][0].get("barcode"))
        if first == prev:
            log("harvest: the site ignores paging (same page again), stop at page", page)
            break
        prev = first
        if page % 20 == 0:
            log("harvest page", page, "of", (total or 0) // size, "products so far", len(out))
        for it in j["data"]:
            bc = str(it.get("barcode") or "").strip()
            if bc:
                out[bc] = {"n": it.get("name"), **kfields(it)}
        page += 1
        if page * size >= (total or 0) or page > 800:
            break
        time.sleep(0.8)
    log("harvest: total", total, "pages", page, "products", len(out),
        "with kashrut fields", sum(1 for v in out.values() if len(v) > 1))
    if out:
        with open(os.path.join(out_dir, "kashrut-raw.json"), "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False)


log("kashrut_rl", time.strftime("%F %T"))
try:
    discover()
    if not discover_only:
        harvest()
except Exception as e:
    log("ERROR", repr(e))
log("done", time.strftime("%F %T"))
