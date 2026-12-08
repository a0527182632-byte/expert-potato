"""Shufersal (incl. Yesh Chesed products): does the online site show kashrut per product? Discovery run.

Runs on the Jerusalem server (Shufersal's site answers Israeli addresses only).
Asks the site about a few known barcodes, and writes what it answered around
kashrut words to OUT_DIR/kashrut-shufersal-debug.txt. A handful of requests, slowly.

    python kashrut_shufersal.py OUT_DIR
"""
import json, os, re, sys, time, urllib.request, urllib.error

SITE = "https://www.shufersal.co.il"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"
SAMPLE = ["7290004131074", "7290000042015", "7290000042435", "7290110115302", "7290000068886"]
WORDS = re.compile(r"כשר|השגח|בד\"?ץ|בד&quot;ץ|רבנות|kosher|kashr|supervis", re.I)

out_dir = sys.argv[1] if len(sys.argv) > 1 else "."
os.makedirs(out_dir, exist_ok=True)
dbg = open(os.path.join(out_dir, "kashrut-shufersal-debug.txt"), "w", encoding="utf-8")


def log(*a):
    s = " ".join(str(x) for x in a)
    print(s, flush=True)
    dbg.write(s + "\n")
    dbg.flush()


def get(path, accept="application/json, text/html"):
    req = urllib.request.Request(SITE + path, headers={"User-Agent": UA, "Accept": accept,
                                                       "X-Requested-With": "XMLHttpRequest"})
    try:
        r = urllib.request.urlopen(req, timeout=40)
        return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")[:300]
    except Exception as e:
        return 0, repr(e)


def around(text, n=12, width=220):
    out = []
    for m in WORDS.finditer(text):
        out.append(re.sub(r"\s+", " ", text[max(0, m.start() - width): m.end() + width]))
        if len(out) >= n:
            break
    return out


log("kashrut_shufersal", time.strftime("%F %T"))
for bc in SAMPLE:
    code = "P_" + (str(int(bc[6:])) if bc.startswith("729000") else bc)
    st, t = get(f"/online/he/search/results?q={bc}&limit=5")
    log(f"== search {bc} -> {st} len {len(t)}")
    j = None
    try:
        j = json.loads(t)
    except Exception:
        log("   not json:", t[:200].replace("\n", " "))
    if isinstance(j, dict):
        res = j.get("results") or []
        log("   keys", list(j)[:20], "results", len(res))
        if res:
            log("   first result keys", sorted(res[0]))
            log("   first result", json.dumps(res[0], ensure_ascii=False)[:2500])
            code = res[0].get("code") or code
    time.sleep(2)
    for path in (f"/online/he/p/{code}", f"/online/he/p/{code}/json"):
        st, t = get(path)
        log(f"== {path} -> {st} len {len(t)}")
        for c in around(t):
            log("   ..", c)
        time.sleep(2)
log("done", time.strftime("%F %T"))
