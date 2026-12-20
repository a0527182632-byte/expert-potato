"""Merge the kashrut sources into one small file for the app (runs on the Jerusalem server).

    python kashrut_build.py KASHRUT_DIR OUT_FILE

Reads kashrut-rl.json (Rami Levy), kashrut-sp.json (Carrefour, Mehadrin Online),
kashrut-sh.json (Shufersal), kashrut-spb.json (Fresh Market, Super Dosh), each {barcode: [certifier names]}, and writes
{"v":1, "date":..., "labels":[name], "srcs":[store], "p":{barcode: [[label idx], [src idx]]}}.
Names are only tidied (spelling variants of the same body joined), never invented.
"""
import json, os, re, sys, time

SOURCES = [("kashrut-rl.json", "רמי לוי"), ("kashrut-sp.json", "קרפור / מהדרין אונליין"),
           ("kashrut-sh.json", "שופרסל"), ("kashrut-spb.json", "פרש מרקט / סופר דוש")]


def tidy(name):
    s = re.sub(r"\s+", " ", (name or "").replace("&#034;", '"').replace("''", '"').replace("״", '"')).strip(" .,")
    s = re.sub(r'בד"צ|בד"ץ|בדצ\b|בד״ץ', 'בד"ץ', s)
    s = re.sub(r'^(בד"ץ )?(ה)?עדה החרדית$', 'בד"ץ העדה החרדית', s)
    s = re.sub(r"^רבנות ראשית ", "הרבנות הראשית ", s)
    s = re.sub(r'\s*שליט"א$', "", s)          # "הרב צפניה דרורי שליט"א" = "הרב צפניה דרורי"
    return s


kdir, out_file = sys.argv[1], sys.argv[2]
labels, lidx, p = [], {}, {}
for si, (fname, _) in enumerate(SOURCES):
    try:
        data = json.load(open(os.path.join(kdir, fname), encoding="utf-8"))
    except Exception:
        continue
    for bc, names in data.items():
        key = str(bc).lstrip("0") or str(bc)
        ent = p.setdefault(key, [[], []])
        for nm in names:
            nm = tidy(nm)
            if not nm:
                continue
            if nm not in lidx:
                lidx[nm] = len(labels)
                labels.append(nm)
            if lidx[nm] not in ent[0]:
                ent[0].append(lidx[nm])
        if si not in ent[1]:
            ent[1].append(si)
# the same body written with and without "הרב " (צפניה דרורי / הרב צפניה דרורי): keep the longer form
for v in p.values():
    names = {labels[i] for i in v[0]}
    v[0] = [i for i in v[0] if "הרב " + labels[i] not in names]
p = {k: v for k, v in p.items() if v[0]}
out = {"v": 1, "date": time.strftime("%Y-%m-%dT%H:%M:%S"), "labels": labels,
       "srcs": [s for _, s in SOURCES], "p": p}
tmp = f"{out_file}.{os.getpid()}.tmp"   # two steps may build at the same time
with open(tmp, "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
os.replace(tmp, out_file)
print("kashrut.json:", len(p), "products,", len(labels), "certifier names")
