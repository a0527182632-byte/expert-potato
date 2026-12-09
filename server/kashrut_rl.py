"""Kashrut per product from Rami Levy's online catalog (runs on the Jerusalem server).

Checked 2026-12-08 in a browser on an Israeli connection:
  * POST https://www-api.rami-levy.co.il/api/v2/site/static/menu  {}  -> the site's label lists;
    "kashruts": [{id, name}], e.g. 1 = 'בד"ץ העדה החרדית', 16 = 'הרבנות הראשית לישראל'
  * POST https://www.rami-levy.co.il/api/catalog {store:"331", aggs:0, from, size:100}
    -> {total, data:[{barcode, name, kashruts:[ids], ...}]}; total 7,736, 4,497 with kashruts.
Nothing is guessed: a product Rami Levy doesn't list stays "unknown".

    python kashrut_rl.py OUT_DIR

Writes OUT_DIR/kashrut-rl.json {barcode: [names]} and OUT_DIR/kashrut-rl-debug.txt.
"""
import json, os, sys, time, urllib.request

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"
out_dir = sys.argv[1] if len(sys.argv) > 1 else "."
os.makedirs(out_dir, exist_ok=True)
dbg = open(os.path.join(out_dir, "kashrut-rl-debug.txt"), "w", encoding="utf-8")


def log(*a):
    s = " ".join(str(x) for x in a)
    print(s, flush=True)
    dbg.write(s + "\n")
    dbg.flush()


def post(url, body, tries=3):
    data = json.dumps(body).encode()
    h = {"User-Agent": UA, "Accept": "application/json", "Content-Type": "application/json;charset=UTF-8",
         "locale": "he", "Origin": "https://www.rami-levy.co.il", "Referer": "https://www.rami-levy.co.il/he/online/market"}
    for t in range(tries):
        try:
            return json.loads(urllib.request.urlopen(urllib.request.Request(url, data=data, headers=h), timeout=60).read())
        except Exception as e:
            log("  retry", t + 1, url, repr(e)[:200])
            time.sleep(10 * (t + 1))
    raise RuntimeError("no answer from " + url)


log("kashrut_rl", time.strftime("%F %T"))
menu = post("https://www-api.rami-levy.co.il/api/v2/site/static/menu", {})
names = {int(k["id"]): k["name"].strip() for k in menu.get("kashruts") or [] if k.get("name")}
log("labels", len(names))
out, start, total = {}, 0, None
while total is None or start < total:
    j = post("https://www.rami-levy.co.il/api/catalog", {"store": "331", "aggs": 0, "from": start, "size": 100})
    total = j.get("total") or 0
    for it in j.get("data") or []:
        ks = [names[i] for i in (it.get("kashruts") or []) if i in names]
        if ks and it.get("barcode"):
            out[str(it["barcode"])] = ks
    start += 100
    if start > 60000:
        break
    time.sleep(1)
log("catalog", total, "products,", len(out), "with kashrut")
with open(os.path.join(out_dir, "kashrut-rl.json"), "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False)
log("done", time.strftime("%F %T"))
