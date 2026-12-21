"""Kashrut by barcode from Self Point stores that the server can reach (Fresh Market).

Avi (11.12.2026): never use Tiv Taam as a source. 21.12.2026: Avi asked again for kashrut on every product,
so this runs (Fresh Market, Super Dosh) beside Shufersal.

Found by kashrut_probe.py on 2026-12-11 from the Jerusalem server: these stores run the same
Self Point platform as Carrefour and Mehadrin Online (whose Cloudflare blocks the server) and
answer a lookup by barcode with the product's supervisions (names from GS1 Israel), e.g.
3046920028004 -> ['משולש K', 'חלב נוכרי', 'הרבנות הראשית לישראל'].

One call per barcode, one store per thread, a pause between calls; a store that answers
401/403/429/503 or a non-JSON page is left alone until the next run. Products that no other
source covers are asked first; results (also "none shown" and "not sold there") are kept in
OUT_DIR/spb-cache.json for 30 days.

    python kashrut_spb.py OUT_DIR WEB_DIR [--minutes 600] [--build kashrut_build.py]

Writes OUT_DIR/kashrut-spb.json {barcode: [names]} and OUT_DIR/kashrut-spb-debug.txt.
"""
import glob, json, os, shutil, subprocess, sys, threading, time, urllib.parse, urllib.request, urllib.error

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"
STORES = [  # domain, retailer id, branch id (from the probe)
    ("www.freshmarket.co.il", 1522, 2792),
    ("www.superdosh.co.il", 1582, 3522),     # probe v3, 21.12.2026: open to the server, same answers
]
PAUSE = 1.5

out_dir, web_dir = sys.argv[1], sys.argv[2]
minutes = int(sys.argv[sys.argv.index("--minutes") + 1]) if "--minutes" in sys.argv else 600
builder = sys.argv[sys.argv.index("--build") + 1] if "--build" in sys.argv else None
deadline = time.time() + minutes * 60
os.makedirs(out_dir, exist_ok=True)
dbg = open(os.path.join(out_dir, "kashrut-spb-debug.txt"), "w", encoding="utf-8")
cache_path = os.path.join(out_dir, "spb-cache.json")
cache = json.load(open(cache_path, encoding="utf-8")) if os.path.exists(cache_path) else {}
# cache: {barcode: [checked_at_unix, [names] | [] (sold, none shown) | None (not sold in these stores)]}
lock = threading.Lock()


def log(*a):
    s = " ".join(str(x) for x in a)
    with lock:
        print(s, flush=True)
        dbg.write(s + "\n")
        dbg.flush()


class Blocked(Exception):
    pass


def lookup(store, bc):
    dom, rid, bid = store
    flt = json.dumps({"must": {"term": {"barcode": bc}}})
    url = (f"https://{dom}/v2/retailers/{rid}/branches/{bid}/products?appId=4&from=0&size=3&filters="
           + urllib.parse.quote(flt))
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    try:
        body = urllib.request.urlopen(req, timeout=40).read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 429, 503):
            raise Blocked(f"HTTP {e.code}")
        return "error"
    except Exception:
        return "error"
    if not body.lstrip().startswith("{"):
        raise Blocked("non-JSON answer: " + body[:120].replace("\n", " "))
    items = json.loads(body).get("products") or []
    if len(items) != 1:          # not sold there (0), or an unclear answer (2+): no result
        return None
    return [s.get("name").strip() for s in items[0].get("supervisions") or [] if (s.get("name") or "").strip()]


# our products: barcode -> number of cities (+ Yesh Chesed's catalog)
ours = {}
for f in sorted(glob.glob(os.path.join(web_dir, "city-*.json"))):
    try:
        for r in json.load(open(f, encoding="utf-8")).get("products") or []:
            ours[str(r[0])] = ours.get(str(r[0]), 0) + 1
    except Exception:
        pass
try:
    for line in open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "yesh-chesed.tsv"), encoding="utf-8"):
        bc = line.split("\t")[0].strip().lstrip("0")
        if bc.isdigit():
            ours.setdefault(bc, 0)
except OSError:
    pass
known = set()
for f in ("kashrut-rl.json", "kashrut-sp.json", "kashrut-sh.json"):
    try:
        known |= {b for b, v in json.load(open(os.path.join(out_dir, f), encoding="utf-8")).items() if v}
    except Exception:
        pass
now = time.time()
todo = [bc for bc in ours if bc.isdigit() and len(bc) >= 7
        and (bc not in cache or now - cache[bc][0] > 30 * 86400)]
# not-food products (cleaning, cosmetics, kitchenware...) last: the app already says "לא מזון" for them
try:
    nonfood = {l.strip() for l in open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "nonfood.txt"), encoding="utf-8")
               if l.strip() and not l.startswith("#")}
except OSError:
    nonfood = set()
todo.sort(key=lambda b: (b in known, b.lstrip("0") in nonfood, -ours[b]))
log("kashrut_spb", time.strftime("%F %T"), "minutes", minutes, "our products", len(ours), "to check", len(todo),
    "(not covered elsewhere:", sum(1 for b in todo if b not in known), ")")


def save_out():
    with lock:
        json.dump(cache, open(cache_path + ".tmp", "w", encoding="utf-8"), ensure_ascii=False)
        os.replace(cache_path + ".tmp", cache_path)
        out = {bc: v[1] for bc, v in cache.items() if v[1]}
        with open(os.path.join(out_dir, "kashrut-spb.json"), "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False)
    if builder:
        k = os.path.join(out_dir, "kashrut.json")
        if subprocess.run([sys.executable, builder, out_dir, k]).returncode == 0:
            shutil.copy(k, os.path.join(web_dir, "kashrut.json"))
    return out


# Each barcode goes to the first store; if that store doesn't sell it, the second store is asked.
queue = list(todo)
qpos = [0]
count = {"n": 0, "found": 0}
alive = {s[0]: True for s in STORES}


def worker(i):
    store = STORES[i]
    while time.time() < deadline and alive[store[0]]:
        with lock:
            if qpos[0] >= len(queue):
                return
            bc = queue[qpos[0]]
            qpos[0] += 1
        res = None
        for s in [store] + [x for x in STORES if x is not store]:
            if not alive[s[0]]:
                continue
            try:
                r = lookup(s, bc)
            except Blocked as e:
                log(s[0], "BLOCKED, leaving this store until the next run:", e)
                alive[s[0]] = False
                continue
            time.sleep(PAUSE)
            if r == "error":
                res = "error"
                continue
            res = r
            if r is not None:
                break
        if res == "error":
            continue
        with lock:
            cache[bc] = [now, res]
            count["n"] += 1
            count["found"] += bool(res)
            n = count["n"]
        if n % 200 == 0:
            log("checked", n, "with kashrut", count["found"])
            if n % 1000 == 0:
                save_out()


threads = [threading.Thread(target=worker, args=(i,)) for i in range(len(STORES))]
for t in threads:
    t.start()
for t in threads:
    t.join()
builder = None   # kashrut_all.sh builds once more after this step
out = save_out()
log("this run", count["n"], "checked,", count["found"], "with kashrut; all runs:", len(out), "products with kashrut,",
    len(cache), "checked;", time.strftime("%F %T"))
