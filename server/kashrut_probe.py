"""Look for more places that show a product's kashrut (runs on the Jerusalem server, a few minutes).

    python kashrut_probe.py OUT_DIR WEB_DIR

For a few of our products, asks each candidate store site from the server's Israeli IP and
writes what it answers (HTTP status, and the text around "כשר") to OUT_DIR/kashrut-probe-debug.txt,
which server-probe.yml shows. Nothing is saved for the app: a store becomes a real source only
after its answers were read and checked by hand.
"""
import glob, json, os, re, sys, time, urllib.request, urllib.error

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


# a few of our products sold in many cities (well-known brands, so every store should have them)
ours = {}
for f in sorted(glob.glob(os.path.join(web_dir, "city-*.json")))[:6]:
    try:
        for r in json.load(open(f, encoding="utf-8")).get("products") or []:
            bc = str(r[0])
            n, c = ours.get(bc, (r[1], 0))
            ours[bc] = (n, c + 1)
    except Exception:
        pass
sample = [b for b, _ in sorted(ours.items(), key=lambda kv: -kv[1][1]) if b.startswith("729") and len(b) == 13][:4]
log("kashrut_probe", time.strftime("%F %T"), "sample:", [(b, ours[b][0]) for b in sample])

for bc in sample[:2]:
    log("\n######## product", bc, ours[bc][0])
    # Yochananof (Magento GraphQL, sku = barcode)
    q = ('{products(filter:{sku:{eq:"%s"}}){items{sku name url_key '
         'custom_attributesV2{items{code ... on AttributeValue{value} '
         '... on AttributeSelectedOptions{selected_options{label value}}}}}}}') % bc
    show("yochananof graphql", "https://api.yochananof.co.il/graphql", {"query": q},
         {"Store": "default"}, dump=4000, extra=[r'"code":"([^"]*(?:kosher|kashrut|kashr|hechsher|supervis)[^"]*)"[^}]*'])
    # Victory (Next.js): search page, then the first product page
    st, t = show("victory search", f"https://www.victoryonline.co.il/search?q={bc}",
                 extra=[r'href="(/product[^"]+)"'])
    m = re.search(r'href="(/product[^"]+)"', t or "")
    if m:
        show("victory product", "https://www.victoryonline.co.il" + m.group(1))
    # Hazi Hinam
    show("hazi hinam search", f"https://shop.hazi-hinam.co.il/catalog/search?term={bc}",
         extra=[r'(/api/[A-Za-z0-9/_\-.?=]+)'])
    # Osher Ad online
    show("osher ad", f"https://www.osherad.co.il/search?q={bc}")
    # Tiv Taam online
    show("tiv taam", f"https://www.tivtaam.co.il/search?q={bc}")
    # Carrefour / Self Point (blocked last nights: is it still?)
    show("carrefour home", "https://www.carrefour.co.il/")

# site homes once: what platform, any api paths
for label, url in [("yochananof home", "https://yochananof.co.il/"),
                   ("hazi hinam home", "https://shop.hazi-hinam.co.il/"),
                   ("osher ad home", "https://www.osherad.co.il/"),
                   ("victory home", "https://www.victoryonline.co.il/")]:
    show(label, url, extra=[r'(https?://api[.\w-]+/[\w/.-]*)', r'(/api/[\w/.-]+)', r'(retailers/\d+)'])

# Yochananof: which product attributes exist at all (looking for a kashrut one)
q = '{customAttributeMetadataV2(attributes:[{attribute_code:"kosher",entity_type:"catalog_product"},{attribute_code:"kashrut",entity_type:"catalog_product"},{attribute_code:"kashrut_type",entity_type:"catalog_product"}]){items{code label} errors{type message}}}'
show("yochananof attributes", "https://api.yochananof.co.il/graphql", {"query": q}, {"Store": "default"}, dump=1500)
log("\nprobe done", time.strftime("%F %T"))
