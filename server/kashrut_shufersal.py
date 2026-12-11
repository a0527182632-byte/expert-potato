"""Kashrut per product from Shufersal's online site (also covers Yesh Chesed products), on the server.

Checked 2026-12-08 in a browser on an Israeli connection:
  * product code = "P_" + barcode, except barcodes starting 729000: "P_" + the rest without
    leading zeros (7290000042015 -> P_42015, 7290004131074 -> P_4131074)
  * GET /online/he/p/<code>/json (HTML, 20-270 KB) shows
      <div class="name">כשרות:</div> <div class="text ..." title="ועדת מהדרין תנובה">
    (a separate "כשרות פסח:" row is ignored); 404 = not sold online. The product's own name
    is the last part of "pageName" in the page's analytics data.
One page per product, so the work is spread over nights: up to --minutes a night, products
that no other source covers first (Yesh Chesed's own catalog, server/yesh-chesed.tsv, before
the rest), the ones sold in the most cities first. Results (also
"no kashrut shown" and "not found") are kept in OUT_DIR/sh-cache.json for 30 days.
The page's product name must share a word with ours, otherwise the result is dropped.

    python kashrut_shufersal.py OUT_DIR WEB_DIR [--minutes 90]

Writes OUT_DIR/kashrut-sh.json {barcode: [names]} and OUT_DIR/kashrut-sh-debug.txt.
"""
import glob, html, json, os, re, shutil, subprocess, sys, time, urllib.request, urllib.error

SITE = "https://www.shufersal.co.il"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"
RE_K = re.compile(r'<div class="name">\s*כשרות:\s*</div>\s*<div class="text[^"]*" title="([^"]*)"')
RE_PAGE = re.compile(r'pageName&#034;:&#034;(.*?)&#034;')

out_dir, web_dir = sys.argv[1], sys.argv[2]
minutes = int(sys.argv[sys.argv.index("--minutes") + 1]) if "--minutes" in sys.argv else 90
deadline = time.time() + minutes * 60
# --build SCRIPT: publish what was found so far every 1,000 pages (long daytime runs)
builder = sys.argv[sys.argv.index("--build") + 1] if "--build" in sys.argv else None
os.makedirs(out_dir, exist_ok=True)
dbg = open(os.path.join(out_dir, "kashrut-sh-debug.txt"), "w", encoding="utf-8")
cache_path = os.path.join(out_dir, "sh-cache.json")
cache = json.load(open(cache_path, encoding="utf-8")) if os.path.exists(cache_path) else {}
# cache: {barcode: [checked_at_unix, [names] | [] (none shown) | None (not found / name mismatch)]}


def log(*a):
    s = " ".join(str(x) for x in a)
    print(s, flush=True)
    dbg.write(s + "\n")
    dbg.flush()


def code_of(bc):
    return "P_" + (str(int(bc[6:])) if bc.startswith("729000") and bc[6:].isdigit() else bc)


def words(s):
    # spelling differences are common (צ'יפס/ציפס, איטריות/אטריות): drop quotes and the letters ו, י
    s = re.sub(r"[\"'׳״`]", "", s or "")
    return {re.sub(r"[וי]", "", w) for w in re.findall(r"[\w֐-׿]{3,}", s)} - {""}


def get(path):
    req = urllib.request.Request(SITE + path, headers={"User-Agent": UA, "X-Requested-With": "XMLHttpRequest"})
    try:
        r = urllib.request.urlopen(req, timeout=40)
        return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except Exception as e:
        return 0, ""


# our products: barcode -> (name, number of cities)
ours = {}
for f in sorted(glob.glob(os.path.join(web_dir, "city-*.json"))):
    try:
        d = json.load(open(f, encoding="utf-8"))
    except Exception:
        continue
    for r in d.get("products") or []:
        bc = str(r[0])
        n, c = ours.get(bc, (r[1], 0))
        ours[bc] = (n, c + 1)
# Yesh Chesed catalog (barcode<TAB>name, from Avi's file of branch 300, Dec 2): checked first
yc = set()
try:
    for line in open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "yesh-chesed.tsv"), encoding="utf-8"):
        bc, _, name = line.rstrip("\n").partition("\t")
        bc = bc.strip().lstrip("0")
        if bc.isdigit():
            yc.add(bc)
            if bc not in ours:
                ours[bc] = (name, 0)
except OSError:
    pass
known = set()
for f in ("kashrut-rl.json", "kashrut-sp.json", "kashrut-spb.json"):
    try:
        known |= set(json.load(open(os.path.join(out_dir, f), encoding="utf-8")))
    except Exception:
        pass
now = time.time()
todo = [bc for bc in ours if bc.isdigit() and len(bc) >= 7
        and (bc not in cache or now - cache[bc][0] > 30 * 86400)]
todo.sort(key=lambda b: (b in known, b not in yc, -ours[b][1]))
log("kashrut_shufersal", time.strftime("%F %T"), "our products", len(ours), "to check", len(todo),
    "(not covered elsewhere:", sum(1 for b in todo if b not in known),
    "; Yesh Chesed:", sum(1 for b in todo if b in yc and b not in known), ")")

def save_out():
    out = {bc: v[1] for bc, v in cache.items() if v[1]}
    with open(os.path.join(out_dir, "kashrut-sh.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False)
    if builder:
        k = os.path.join(out_dir, "kashrut.json")
        if subprocess.run([sys.executable, builder, out_dir, k]).returncode == 0:
            shutil.copy(k, os.path.join(web_dir, "kashrut.json"))
    return out


n = found = 0
for bc in todo:
    if time.time() > deadline:
        break
    st, t = get(f"/online/he/p/{code_of(bc)}/json")
    n += 1
    if st in (403, 429, 503):
        log("blocked", st, "- stop for tonight")
        break
    if st != 200 or not t:
        cache[bc] = [now, None]
    else:
        m = RE_PAGE.search(t)
        their = html.unescape(m.group(1)).split("->")[-1].strip() if m else ""
        if not their or not (words(their) & words(ours[bc][0])):
            cache[bc] = [now, None]
            if n <= 300:
                log("name mismatch", bc, ours[bc][0], "|", their)
        else:
            k = RE_K.search(t)
            names = [x.strip() for x in html.unescape(k.group(1)).split(",") if x.strip()] if k else []
            cache[bc] = [now, names]
            found += bool(names)
    if n % 100 == 0:
        json.dump(cache, open(cache_path, "w", encoding="utf-8"), ensure_ascii=False)
        log("checked", n, "with kashrut", found)
        if builder and n % 1000 == 0:
            save_out()
    time.sleep(2.5)
json.dump(cache, open(cache_path, "w", encoding="utf-8"), ensure_ascii=False)
builder = None   # kashrut_all.sh builds once more after this step
out = save_out()
log("tonight", n, "pages,", found, "with kashrut; all nights:", len(out), "products with kashrut,",
    len(cache), "checked;", time.strftime("%F %T"))
