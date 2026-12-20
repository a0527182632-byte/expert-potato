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
log("kashrut_probe v3", time.strftime("%F %T"), "sample:", [(b, ours[b][0], rl.get(b)) for b in sample])
Q = urllib.parse.quote

# 2) Self Point stores without Cloudflare: is the API open, and can it look up a barcode?
# v3 (21.12.2026, Avi: kashrut for every product, look everywhere): more store sites. Never Tiv Taam (Avi, 11.12);
# Carrefour / Mehadrin Online / Keshet Teamim / Shuk City answer 403 to the server and are left alone.
SP = ["www.freshmarket.co.il", "www.superyuda.co.il", "www.kingstore.co.il", "www.zolbegadol.co.il",
      "www.maayan2000.co.il", "www.supersapir.co.il", "www.mishnatyosef.co.il", "www.netivhahesed.co.il",
      "www.machsanei-hashuk.co.il", "www.stopmarket.co.il", "www.citymarket.co.il", "www.bareket-online.co.il",
      "www.superdosh.co.il", "www.ampm.co.il", "www.quik.co.il", "www.osherad.co.il", "www.yellow.co.il",
      "www.goodpharm.co.il", "www.ybitan.co.il", "www.bitan.co.il", "www.hashukhagadol.co.il", "www.shefa-birkat.co.il",
      "www.nitzat.co.il", "www.super-hesed.co.il", "www.maadanei-hacarmel.co.il", "www.lahmanina.co.il"]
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

# 3) the makers' own sites (Avi 21.12: "check by barcode with the companies themselves"): home page, then a
#    search for one of their barcodes; log what the page says around "כשר"
MAKERS = [("תנובה", "www.tnuva.co.il"), ("אסם", "www.osem.co.il"), ("שטראוס", "www.strauss-group.co.il"),
          ("עלית", "www.elite.co.il"), ("יוניליוור", "www.unilever.co.il"), ("תלמה", "www.telma.co.il"),
          ("טרה", "www.tara.co.il"), ("יטבתה", "www.yotvata.co.il"), ("זוגלובק", "www.zoglowek.co.il"),
          ("עוף טוב", "www.of-tov.co.il"), ("מעדני מיקי", "www.miki.co.il"), ("אנג'ל", "www.angel.co.il"),
          ("ברמן", "www.berman.co.il"), ("סוגת", "www.sugat.com"), ("ויליפוד", "www.willi-food.co.il"),
          ("פריגת", "www.prigat.co.il"), ("שמיר", "www.shamir-salads.co.il"), ("טעמן", "www.taaman.co.il"),
          ("ויטה", "www.vita.co.il"), ("מיה", "www.maya.co.il"), ("נטו", "www.neto.co.il"), ("גד", "www.gad-dairies.co.il"),
          ("החברה המרכזית", "www.cbc.co.il"), ("יכין", "www.yachin.co.il"), ("פרי הגליל", "www.pri-hagalil.co.il"),
          ("כרמית", "www.carmit.co.il"), ("בייגל", "www.baigel.co.il"), ("עוף ירושלים", "www.of-jerusalem.co.il")]
makers = {}
for f in sorted(glob.glob(os.path.join(web_dir, "city-*.json")))[:3]:
    try:
        for r in json.load(open(f, encoding="utf-8")).get("products") or []:
            for word, dom in MAKERS:
                if dom not in makers and word in str(r[2] or "") and len(str(r[0])) == 13:
                    makers[dom] = (str(r[0]), r[1])
    except Exception:
        pass
for word, dom in MAKERS:
    bc, name = makers.get(dom, ("", ""))
    st, t, final = req(f"https://{dom}/")
    log(f"\n## maker {word} {dom}: home {st} {len(t)}B {final[:100]} | sample {bc} {name}")
    for s_ in around(t or "", "כשר", 2, 100):
        log("   כשר>", s_)
    time.sleep(1)
    if not bc or st != 200:
        continue
    for path in (f"/?s={bc}", f"/search?q={bc}", f"/he/search?q={bc}"):
        st2, t2, f2 = req(f"https://{dom}{path}")
        hit = bc in (t2 or "")
        log(f"   search {path}: {st2} {len(t2)}B barcode on page: {hit}")
        if hit:
            for s_ in around(t2, "כשר", 4, 160):
                log("   כשר>", s_)
        time.sleep(1)
log("\nprobe done", time.strftime("%F %T"))
