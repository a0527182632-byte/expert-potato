"""Look for more places that show a product's kashrut (runs on the Jerusalem server, a few minutes).

    python kashrut_probe.py OUT_DIR WEB_DIR

For a few of our products, asks each candidate store site from the server's Israeli IP and
writes what it answers (HTTP status, and the text around "כשר") to OUT_DIR/kashrut-probe-debug.txt,
which server-probe.yml shows. Nothing is saved for the app: a store becomes a real source only
after its answers were read and checked by hand.
"""
import glob, json, os, re, sys, time, urllib.parse, urllib.request, urllib.error

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"
out_dir, web_dir = sys.argv[1], sys.argv[2]
os.makedirs(out_dir, exist_ok=True)
dbg = open(os.path.join(out_dir, "kashrut-probe-debug.txt"), "w", encoding="utf-8")


def log(*a):
    s = " ".join(str(x) for x in a)
    print(s, flush=True)
    dbg.write(s + "\n")
    dbg.flush()


def req(url, data=None, headers=None, timeout=30):
    h = {"User-Agent": UA, "Accept": "*/*", "Accept-Language": "he-IL,he;q=0.9"}
    h.update(headers or {})
    if isinstance(data, (dict, list)):
        data = json.dumps(data).encode()
        h.setdefault("Content-Type", "application/json")
    try:
        r = urllib.request.urlopen(urllib.request.Request(url, data=data, headers=h), timeout=timeout)
        return r.status, r.read().decode("utf-8", "replace"), r.geturl()
    except urllib.error.HTTPError as e:
        try:
            body = e.read().decode("utf-8", "replace")
        except Exception:
            body = ""
        return e.code, body, url
    except Exception as e:
        return 0, repr(e)[:200], url


def around(t, word="כשר", n=4, width=160):
    out = []
    for m in re.finditer(word, t):
        out.append(re.sub(r"\s+", " ", t[max(0, m.start() - width): m.end() + width]))
        if len(out) >= n:
            break
    return out


def show(label, url, data=None, headers=None, extra=None, dump=0):
    st, t, final = req(url, data, headers)
    log(f"\n## {label}: {st} {len(t)}B {final[:150]}")
    if dump:
        log("   body:", t[:dump])
    for s in around(t):
        log("   כשר>", s)
    if not around(t):
        log("   (no כשר) start:", re.sub(r"\s+", " ", t[:300]))
    if extra:
        for pat in extra:
            for m in re.findall(pat, t)[:8]:
                log("   found>", str(m)[:300])
    time.sleep(1.5)
    return st, t


# products that Rami Levy already says are kosher (so we can see what other stores show for them)
ours = {}
for f in sorted(glob.glob(os.path.join(web_dir, "city-*.json")))[:6]:
    try:
        for r in json.load(open(f, encoding="utf-8")).get("products") or []:
            bc = str(r[0])
            n, c = ours.get(bc, (r[1], 0))
            ours[bc] = (n, c + 1)
    except Exception:
        pass
try:
    rl = json.load(open(os.path.join(out_dir, "kashrut-rl.json"), encoding="utf-8"))
except Exception:
    rl = {}
sample = [b for b, _ in sorted(ours.items(), key=lambda kv: -kv[1][1])
          if b in rl and len(b) == 13 and not b.startswith("7290000")][:3]
log("kashrut_probe v2", time.strftime("%F %T"), "sample:", [(b, ours[b][0], rl.get(b)) for b in sample])
Q = urllib.parse.quote

# 1) Victory: search by barcode, then the product page whose image carries the barcode
for bc in sample:
    st, t = show(f"victory search {bc} {ours[bc][0]}", f"https://www.victoryonline.co.il/search?q={bc}")
    links = re.findall(r'href="(/product/[^"]+)"', t or "")
    hit = None
    for m in re.finditer(r'href="(/product/[^"]+)"', t or ""):
        if bc in (t or "")[m.start(): m.start() + 3000]:
            hit = m.group(1)
            break
    log("   victory links:", len(set(links)), "with our barcode nearby:", hit)
    url = hit or (links[0] if links else None)
    if url:
        st, t = show("victory product", "https://www.victoryonline.co.il" + Q(url, safe="/-"),
                     extra=[r'.{0,80}(?:kosher|kashrut|Kashrut|Kosher|supervision).{0,120}'])
        log("   our barcode on page:", bc in (t or ""))

# 2) Self Point stores without Cloudflare: is the API open, and can it look up a barcode?
SP = ["www.tivtaam.co.il", "www.keshet-teamim.co.il", "www.superyuda.co.il", "www.freshmarket.co.il",
      "www.shukcity.co.il", "www.kingstore.co.il", "www.zolbegadol.co.il", "www.maayan2000.co.il",
      "www.mehadrinonline.co.il", "www.carrefour.co.il"]
for dom in SP:
    st, t, _ = req(f"https://{dom}/")
    rid = re.search(r'retailers/(\d+)', t or "") or re.search(r'retailerId["\'\s:=]+(\d+)', t or "", re.I)
    log(f"\n## selfpoint {dom}: home {st} {len(t)}B retailer {rid.group(1) if rid else None}")
    time.sleep(1.5)
    if not rid:
        continue
    rid = rid.group(1)
    st, t, _ = req(f"https://{dom}/v2/retailers/{rid}/branches?appId=4")
    bid = None
    try:
        brs = json.loads(t).get("branches") or []
        bid = next((b["id"] for b in brs if b.get("isOnline") or b.get("isActive")), brs[0]["id"] if brs else None)
    except Exception:
        pass
    log("   branches:", st, "branch", bid)
    time.sleep(1.5)
    if not bid:
        continue
    for bc in sample[:2]:
        flt = {"must": {"term": {"barcode": bc}}}
        url = (f"https://{dom}/v2/retailers/{rid}/branches/{bid}/products?appId=4&from=0&size=5&filters="
               + Q(json.dumps(flt)))
        st, t, _ = req(url)
        try:
            items = json.loads(t).get("products") or []
            log("   barcode", bc, "->", st, [(p.get("barcode"), (p.get("names") or {}).get("1", {}).get("short") if isinstance(p.get("names"), dict) else None,
                                              [x.get("name") for x in p.get("supervisions") or []]) for p in items][:3])
        except Exception:
            log("   barcode", bc, "->", st, (t or "")[:200])
        time.sleep(1.5)

# 3) Hazi Hinam: a single-page app; look in its scripts for the product API
st, t, _ = req("https://shop.hazi-hinam.co.il/")
for src in re.findall(r'<script[^>]+src="([^"]+)"', t or "")[:6]:
    u = src if src.startswith("http") else "https://shop.hazi-hinam.co.il" + ("" if src.startswith("/") else "/") + src
    st2, js, _ = req(u)
    apis = sorted(set(re.findall(r'["\'`](/?api/[A-Za-z0-9/_\-{}$.]+|https://[a-z0-9.-]*hazi[a-z0-9.-]*/[A-Za-z0-9/_\-]*)', js or "")))[:40]
    keys = sorted(set(re.findall(r'[A-Za-z]*(?:[Kk]osher|[Kk]ashrut|[Kk]ashrut|Supervis)[A-Za-z]*', js or "")))[:20]
    log(f"\n## hazi hinam script {u[:120]}: {st2} {len(js)}B\n   apis: {apis}\n   kosher words: {keys}")
    for s_ in around(js or "", "כשרות", 3, 120):
        log("   כשרות>", s_)
    time.sleep(1)
log("\nprobe done", time.strftime("%F %T"))
