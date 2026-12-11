"""Compact export for the SmartCart web prototype.

The full database holds every branch of every chain (millions of rows), which is
far too big for a web page. This export groups branches by city and keeps, for
each product and chain in that city:

  * the regular price and the promotion exactly as in ONE branch's official files (the chain's
    biggest branch in the city; no medians, no mixing branches), with "X for Y" deals kept as
    quantity + total so the app applies them only when the list has that many,
  * how many of the city's branches sell it,
  * stock (0/1) only where the source really has it (online stores like
    Mehadrin Online). Transparency files have no stock, so it stays null and the
    page shows "sold at the branch" instead.

Output (folder):
  index.json              list of cities with chain names and product counts
  city-<n>.json           one file per city (plus one for online stores)

City file format (arrays keep the file small):
  {
    "v": 1, "generated_at": "...", "city": "ירושלים",
    "chains":  [{"id", "name", "kosher_focus", "online", "stores": [[store_id, name, address], ...]}],
    "products": [[barcode, name, manufacturer, size_text, is_weighted, kosher_level, supervision], ...],
    "prices":   [[ [price, promo, in_stock, n_branches, (deal_qty, deal_total, deal_limit, varies)] | null ], ...]
  }

kosher_level: null = no kashrut data, 1 = some supervision, 2 = mehadrin, 3 = badatz.
"""
import json
import os
import re
from datetime import datetime

from .chains import store_city

ONLINE_CITY = "אונליין"
ONLINE_WORDS = ("אינטרנט", "אונליין", "online", "Online", "ONLINE", "משלוחים")

CITY_ALIASES = {
    "ירושלים": ["י-ם", "ים", "jerusalem", "ירושלם"],
    "תל אביב - יפו": ["תל אביב", "תל-אביב", "תל אביב יפו", "תל אביב-יפו", "ת\"א", "תא", "tel aviv"],
    "בני ברק": ["ב\"ב", "בב", "בני-ברק", "bnei brak"],
    "באר שבע": ["ב\"ש", "באר-שבע"],
    "פתח תקווה": ["פתח תקוה", "פ\"ת", "פתח-תקווה"],
    "ראשון לציון": ["ראשל\"צ", "ראשון-לציון"],
    "מודיעין עילית": ["מודיעין-עילית", "קרית ספר", "קריית ספר"],
    "ביתר עילית": ["ביתר", "ביתר-עילית"],
    "בית שמש": ["בית-שמש"],
    "אלעד": [],
    "קריית גת": ["קרית גת"],
    "קריית אתא": ["קרית אתא"],
    "קריית ביאליק": ["קרית ביאליק"],
    "קריית מוצקין": ["קרית מוצקין"],
    "קריית שמונה": ["קרית שמונה"],
    "קריית מלאכי": ["קרית מלאכי"],
    "קריית אונו": ["קרית אונו"],
    "קריית ים": ["קרית ים"],
    "נוף הגליל": ["נצרת עילית"],
}
_ALIAS = {}
for _canon, _alts in CITY_ALIASES.items():
    for _a in [_canon] + _alts:
        _ALIAS[re.sub(r"[\s\-\"'״׳]", "", _a).lower()] = _canon

BADATZ = ("בד\"ץ", "בד\"צ", "בדץ", "בדצ", "בד״ץ", "בד״צ", "העדה החרדית", "בעלזא")
MEHADRIN = ("מהדרין", "לנדא", "רובין", "מחפוד", "בית יוסף", "שארית ישראל", "חתם סופר", "אגודת ישראל",
            "חוג חתם סופר", "קהילות", "יורה דעה")


def norm_city(city):
    if not city:
        return None
    c = re.sub(r"\s+", " ", str(city)).strip()
    if not c or c.isdigit():
        return None
    return _ALIAS.get(re.sub(r"[\s\-\"'״׳]", "", c).lower(), c)


def kosher_level(supervisions):
    """Map supervision names to the prototype's levels (3 badatz, 2 mehadrin, 1 any)."""
    best = None
    for s in supervisions:
        lvl = 3 if any(w in s for w in BADATZ) else 2 if any(w in s for w in MEHADRIN) else 1
        best = lvl if best is None else max(best, lvl)
    return best


def is_online_store(row):
    if row["is_online"]:
        return True
    name = row["name"] or ""
    return any(w in name for w in ONLINE_WORDS)


UNIT_WORDS = {"גרם": "גר'", "גרמים": "גר'", "ג": "גר'", "קילוגרם": "ק\"ג", "קילוגרמים": "ק\"ג", "ק\"ג": "ק\"ג",
              "ליטר": "ליטר", "ליטרים": "ליטר", "מיליליטר": "מ\"ל", "מיליליטרים": "מ\"ל", "מ\"ל": "מ\"ל",
              "יחידה": "יח'", "יחידות": "יח'", "יח'": "יח'"}


def size_text(qty, unit, weighted):
    if weighted:
        return "לק\"ג"
    u = UNIT_WORDS.get((unit or "").strip())
    if not qty or not u:
        return ""
    q = int(qty) if float(qty).is_integer() else round(qty, 2)
    if u == "יח'" and q == 1:
        return ""
    return f"{q} {u}"


def _r2(x):
    return None if x is None else round(float(x), 2)


# sub-brands shown as their own chain in the app (same chain id in the price files, different prices):
# chain id -> [(store-name prefix, virtual id suffix, name, kosher_focus)]
SPLIT_BRANDS = {
    "7290027600007": [("יש חסד", "yeshchesed", "יש חסד", 1), ("יש ", "yesh", "יש", 0)],
}


def brand_of(chain_id, store_name):
    """Virtual chain id for a store (a split sub-brand), or the chain id itself."""
    name = (store_name or "").strip()
    for prefix, suffix, _, _ in SPLIT_BRANDS.get(chain_id, []):
        if name.startswith(prefix):
            return f"{chain_id}-{suffix}"
    return chain_id


def _q(x):
    return int(x) if float(x).is_integer() else round(float(x), 3)


def store_deals(con, chain_id, now_s):
    """Active promotions anyone can get (no club card, no coupon, no minimum basket), per branch and item.

    Returns {(store_id, item_code): [deal, ...]}; a deal is one of
      ("tot", q, t, limit)       buy q units, pay t in total   ("2 ב-15.90": q=2, t=15.90; also by weight)
      ("gift", pay, free, limit) buy `pay` at the regular price, get `free` more of it free ("1+1", "2+1")
      ("pct", q, rate, limit)    rate % off when buying q units
    `limit` is how many times the promotion can be used in one purchase (None = no limit).
    """
    out = {}
    rows = con.execute(
        """SELECT pi.store_id, pi.promotion_id, pi.item_code, pi.min_qty, pi.discount_rate, pi.discounted_price,
                  pi.is_gift_item, pi.min_purchase_amount AS item_min, pr.min_purchase_amount AS promo_min,
                  pr.redemption_limit
             FROM promotion_items pi JOIN promotions pr
               ON pr.chain_id = pi.chain_id AND pr.store_id = pi.store_id AND pr.promotion_id = pi.promotion_id
            WHERE pi.chain_id = ? AND pr.requires_club = 0 AND pr.is_coupon = 0
              AND (pr.start_at IS NULL OR pr.start_at <= ?) AND (pr.end_at IS NULL OR pr.end_at >= ?)
            ORDER BY pi.store_id, pi.promotion_id""", (chain_id, now_s, now_s))

    def flush(store_id, items):
        if not items:
            return
        if any((r["item_min"] or 0) > 0 or (r["promo_min"] or 0) > 0 for r in items):
            return  # needs a minimum basket amount: not a price of the product itself
        gifts = [r for r in items if r["is_gift_item"] or (r["discounted_price"] == 0 and (r["discount_rate"] or 0) >= 100)]
        gift_codes = {r["item_code"] for r in gifts}
        free = min((r["min_qty"] or 1) for r in gifts) if gifts else 0
        lim = items[0]["redemption_limit"]
        lim = lim if lim and lim > 0 else None
        for r in items:
            if r in gifts:
                continue
            q = r["min_qty"] if r["min_qty"] and r["min_qty"] > 0 else 1.0
            if gifts:
                if r["item_code"] in gift_codes:   # same product free ("1+1"); a different free product is not a price cut
                    out.setdefault((store_id, r["item_code"]), []).append(("gift", q, free, lim))
                continue
            dp, rate = r["discounted_price"], r["discount_rate"]
            if dp is not None and dp > 0:
                out.setdefault((store_id, r["item_code"]), []).append(("tot", q, dp, lim))
            elif dp is None and rate and 0 < rate < 100:
                out.setdefault((store_id, r["item_code"]), []).append(("pct", q, rate, lim))

    cur_key, items = None, []
    for r in rows:
        key = (r["store_id"], r["promotion_id"])
        if key != cur_key:
            if cur_key:
                flush(cur_key[0], items)
            cur_key, items = key, []
        items.append(r)
    if cur_key:
        flush(cur_key[0], items)
    return out


def best_deal(price, deals, sale_price=None):
    """The cheapest deal per unit for this branch's regular price, as (q, total, limit), or None."""
    best = None
    cands = []
    if sale_price and sale_price < price:
        cands.append((1, sale_price, None))
    for d in deals:
        kind, q = d[0], d[1]
        if kind == "tot":
            cands.append((q, d[2], d[3]))
        elif kind == "gift":
            cands.append((q + d[2], q * price, d[3]))
        elif kind == "pct":
            cands.append((q, q * price * (1 - d[2] / 100.0), d[3]))
    for q, t, lim in cands:
        if t <= 0 or t / q >= price - 0.005:
            continue
        if best is None or t / q < best[1] / best[0] - 1e-9 or (abs(t / q - best[1] / best[0]) < 1e-9 and q < best[0]):
            best = (q, t, lim)
    return None if best is None else (_q(best[0]), round(best[1], 2), best[2] and int(best[2]))


def cell(price, deal, stock, n_branches, lo, hi):
    """[price, promo, stock, n, (q, total, limit, varies)]: price/promo exactly as in ONE branch's files.

    promo (2nd value) is the price per unit when the deal needs a single unit (or a weight up to 1 kg);
    a deal for several units ("3 ב-10") is given as q + total, and the app applies it only when the
    list has that many.  varies = 1 when the regular price differs between the chain's branches here.
    """
    unit1 = round(deal[1] / deal[0], 2) if deal and deal[0] <= 1 else None
    c = [_r2(price), unit1, stock, n_branches]
    varies = 1 if hi - lo > 0.005 else 0
    if (deal and deal[0] > 1) or varies:
        c += [deal[0], deal[1], deal[2]] if deal and deal[0] > 1 else [None, None, None]
        c.append(varies)
    return c


def branch_cell(price, deal, stock):
    """Short cell for a branch file: [price, unit1, deal_qty, deal_total, deal_limit, stock], with the
    empty values at the end left out (most products are just [price]). unit1 as in cell()."""
    unit1 = round(deal[1] / deal[0], 2) if deal and deal[0] <= 1 else None
    c = [_r2(price), unit1]
    if deal and deal[0] > 1:
        c += [deal[0], deal[1], deal[2]]
    else:
        c += [None, None, None]
    c.append(stock)
    while len(c) > 1 and c[-1] is None:
        c.pop()
    return c


def ref_store(stores, ranks):
    """[store_id, name, address] of the branch whose prices are shown."""
    for s in stores:
        if ranks.get(s[0]) == 0:
            return s
    return None


def file_date(loaded_at, file_name):
    """YYYY-MM-DD of a branch's price file: the date in the official file name
    (PriceFull<chain>-<sub>-<store>-YYYYMMDD...), else the day it was loaded."""
    m = re.search(r"-(20\d\d)(\d\d)(\d\d)", file_name or "")
    if m:
        return f"{m[1]}-{m[2]}-{m[3]}"
    return (loaded_at or "")[:10] or None


def ref_date(chain_id, ref, loaded):
    """{"date": ...} of the reference branch's price file for a city file chain entry ({} if unknown).
    A product the reference branch lacks may come from another branch of the chain, so this is the
    date of the prices shown for most products, not of every single one."""
    if not ref:
        return {}
    at, src = loaded.get((str(chain_id).split("-")[0], ref[0]), (None, None))
    d = file_date(at, src)
    return {"date": d} if d else {}


DELIVERY_SKIP = ("איסוף", "אקספרס", "מהיר", "חינם", "החזר", "זיכוי")


def delivery_fees(con, store_group):
    """Home-delivery fee of each chain's online store, from the "משלוח" line in its official price file."""
    fees = {}
    for r in con.execute("""SELECT chain_id, store_id, item_name, price FROM prices
                             WHERE price > 0 AND price < 100 AND item_name LIKE '%משלוח%'"""):
        sg = store_group.get((r["chain_id"], r["store_id"]))
        if not sg or ONLINE_CITY not in sg[0]:
            continue
        name = r["item_name"] or ""
        if any(w in name for w in DELIVERY_SKIP):
            continue
        vid = sg[1]
        fees[vid] = min(fees.get(vid, 1e9), round(r["price"], 2))
    return fees


BRANCH_DIR = "branches"


def _write_branch(out_dir, chain_id, store_id, cells, info):
    """branches/<chain>-<store>.json: one branch's own prices, nothing from any other branch."""
    fname = re.sub(r"[^\w-]", "_", f"{chain_id}-{store_id}") + ".json"
    data = {"v": 1, **info, "p": cells}
    with open(os.path.join(out_dir, BRANCH_DIR, fname), "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, separators=(",", ":"))
    return fname


def export_web(con, out_dir, cities=None, min_chains=3, chains=None, log=print, branches=True):
    """Write index.json + one JSON per city (+ one per branch). Returns the index dict.

    With branches=True it also writes, for EVERY branch of every chain that has prices (also
    branches whose town has no city file):
      branches/<chain>-<store>.json  {"v", "chain", "chain_name", "store", "name", "address", "city",
                                      "online", "file", "date", "generated_at",
                                      "p": {barcode: [price, unit1, deal_qty, deal_total,
                                                       deal_limit, stock]}}  (see branch_cell)
      branches/index.json            {"generated_at", "branches": [[chain, chain_name, store, name,
                                      address, city, city_file, products, date], ...]}
    so the app can load the one branch the user picked (about 50-150 KB gzipped).
    """
    os.makedirs(out_dir, exist_ok=True)
    if branches:
        os.makedirs(os.path.join(out_dir, BRANCH_DIR), exist_ok=True)
    now = datetime.now()
    now_s = now.strftime("%Y-%m-%dT%H:%M:%S")

    chain_rows = {r["chain_id"]: dict(r) for r in con.execute("SELECT * FROM chains")}
    if chains:
        chain_rows = {k: v for k, v in chain_rows.items() if k in set(chains)}
    real_chains = sorted(chain_rows)
    for cid, brands in SPLIT_BRANDS.items():
        if cid in chain_rows:
            for _, suffix, name, kosher in brands:
                chain_rows[f"{cid}-{suffix}"] = {**chain_rows[cid], "chain_id": f"{cid}-{suffix}", "name": name,
                                                 "kosher_focus": kosher or chain_rows[cid]["kosher_focus"]}

    # stores -> city group(s)
    store_group = {}          # (chain, store) -> [group names]
    group_stores = {}         # group -> chain -> [[store_id, name, address]]
    sub_of = {}               # (chain, store) -> sub-chain id (Shufersal Deal / Be / Express...)
    for r in con.execute("SELECT * FROM stores"):
        if r["chain_id"] not in chain_rows:
            continue
        sub_of[(r["chain_id"], r["store_id"])] = (r["sub_chain_id"] or "").strip()
        groups = []
        city = norm_city(store_city(r["chain_id"], r["store_id"], r["city"]))
        online = is_online_store(r)
        if online:
            groups.append(ONLINE_CITY)
        if city and (not online or chain_rows[r["chain_id"]]["source"] == "selfpoint"):
            groups.append(city)
        if not groups:
            continue
        vid = brand_of(r["chain_id"], r["name"])
        store_group[(r["chain_id"], r["store_id"])] = (groups, vid)
        for g in groups:
            group_stores.setdefault(g, {}).setdefault(vid, []).append(
                [r["store_id"], (r["name"] or "").strip(), (r["address"] or "").strip()])

    wanted = set(norm_city(c) or c for c in cities) if cities else None
    keep_groups = {g for g, ch in group_stores.items()
                   if (wanted is None and (len(ch) >= min_chains or g == ONLINE_CITY))
                   or (wanted is not None and (g in wanted or g == ONLINE_CITY))}
    log(f"cities: {len(keep_groups)} of {len(group_stores)}")

    # Exact prices: every value shown comes from ONE real branch's official file (no medians, no
    # mixing a promo of one branch with the price of another). Per chain and city the "reference
    # branch" is the branch with the most products; a product it doesn't sell comes from the next
    # biggest branch that does - and only a branch of the same chain AND the same sub-chain as the
    # reference branch (no Be-pharmacy or Express prices filling in for a Shufersal Deal).
    size = {}
    for r in con.execute("SELECT chain_id, store_id, COUNT(*) AS n FROM prices WHERE price > 0 GROUP BY chain_id, store_id"):
        size[(r["chain_id"], r["store_id"])] = r["n"]
    rank_of = {}              # (group, vid) -> {store_id: rank}  (0 = reference branch)
    for g, ch in group_stores.items():
        if g not in keep_groups:
            continue
        for vid, stores in ch.items():
            real = vid.split("-")[0]
            order = sorted((s[0] for s in stores), key=lambda sid: (-size.get((real, sid), 0), sid))
            ref_sub = sub_of.get((real, order[0]), "")
            order = [sid for sid in order if sub_of.get((real, sid), "") == ref_sub]
            rank_of[(g, vid)] = {sid: i for i, sid in enumerate(order)}

    # every branch: name, address, city, online, sub-brand (also branches with no city group)
    store_info = {}
    if branches:
        for r in con.execute("SELECT * FROM stores"):
            if r["chain_id"] in chain_rows:
                store_info[(r["chain_id"], r["store_id"])] = r
    # when each branch's prices were loaded, and from which official file (its name carries the file date)
    loaded = {}
    for r in con.execute("""SELECT chain_id, store_id, MAX(loaded_at) AS at, MAX(file_name) AS f
                              FROM prices GROUP BY chain_id, store_id"""):
        loaded[(r["chain_id"], r["store_id"])] = (r["at"], r["f"])
    branch_index = []

    def flush_branch(chain_id, sid, cells):
        if sid is None or not cells:
            return
        st = store_info.get((chain_id, sid))
        name = ((st["name"] if st else None) or "").strip()
        vid = brand_of(chain_id, name)
        sg = store_group.get((chain_id, sid))
        city = norm_city(store_city(chain_id, sid, st["city"])) if st is not None else None
        at, src = loaded.get((chain_id, sid), (None, None))
        at = file_date(at, src)
        info = {"chain": vid, "chain_name": chain_rows.get(vid, chain_rows[chain_id])["name"],
                "store": sid, "name": name, "address": ((st["address"] if st else None) or "").strip(),
                "city": city, "online": int(bool(sg and ONLINE_CITY in sg[0])),
                "date": at, "src": src, "generated_at": now_s}
        fname = _write_branch(out_dir, chain_id, sid, cells, info)
        branch_index.append([vid, info["chain_name"], sid, name, info["address"], city,
                             sg[0] if sg else [], fname, len(cells), at])

    city_file_of = {}         # group -> city file name (filled below, after the city files are named)

    # agg[group][product][chain] = [rank, price, deal, stock, n_branches, min_price, max_price]
    agg = {g: {} for g in keep_groups}
    for chain_id in real_chains:
        deals = store_deals(con, chain_id, now_s)
        n = 0
        nb = len(branch_index)
        cur_store, cur_cells = None, {}   # one branch at a time (rows come sorted by branch)
        for r in con.execute(
            """SELECT store_id, item_code, product_key, price, sale_price, in_stock FROM prices
                WHERE chain_id = ? AND price > 0 AND price < 5000 AND product_key NOT LIKE '%:%'
                ORDER BY store_id""", (chain_id,)):
            if branches and r["store_id"] != cur_store:
                flush_branch(chain_id, cur_store, cur_cells)
                cur_store, cur_cells = r["store_id"], {}
            price = r["price"]
            deal = best_deal(price, deals.get((r["store_id"], r["item_code"]), []), r["sale_price"])
            if branches:
                cur_cells[r["product_key"]] = branch_cell(price, deal, r["in_stock"])
            sg = store_group.get((chain_id, r["store_id"]))
            if not sg:
                continue
            groups, vid = sg
            for g in groups:
                if g not in agg:
                    continue
                rank = rank_of[(g, vid)].get(r["store_id"])
                if rank is None:
                    continue  # another sub-chain of this chain: its prices are not used here
                slot = agg[g].setdefault(r["product_key"], {}).get(vid)
                if slot is None:
                    agg[g][r["product_key"]][vid] = [rank, price, deal, r["in_stock"], 1, price, price]
                    continue
                slot[4] += 1
                slot[5] = min(slot[5], price)
                slot[6] = max(slot[6], price)
                if rank < slot[0]:
                    slot[0], slot[1], slot[2], slot[3] = rank, price, deal, r["in_stock"]
            n += 1
        if branches:
            flush_branch(chain_id, cur_store, cur_cells)
            log(f"  {chain_rows[chain_id]['name']}: {n} price rows, {len(branch_index) - nb} branch files")
        else:
            log(f"  {chain_rows[chain_id]['name']}: {n} price rows")

    delivery = delivery_fees(con, store_group)

    # product details + kashrut
    keys = set()
    for g in agg.values():
        keys.update(g)
    products = {}
    for r in con.execute("SELECT product_key, barcode, name, manufacturer, quantity, unit_qty, is_weighted FROM products"):
        if r["product_key"] in keys:
            products[r["product_key"]] = r
    sup = {}
    for r in con.execute("SELECT product_key, supervision FROM product_kashrut WHERE supervision <> ''"):
        if r["product_key"] in keys:
            sup.setdefault(r["product_key"], []).append(r["supervision"])

    index = {"v": 1, "generated_at": now_s, "cities": []}
    for i, g in enumerate(sorted(keep_groups, key=lambda g: (g != ONLINE_CITY, -len(group_stores[g]), g))):
        chain_ids = sorted(group_stores[g], key=lambda c: chain_rows[c]["name"])
        cidx = {c: j for j, c in enumerate(chain_ids)}
        prods, prices = [], []
        for key, per_chain in agg[g].items():
            p = products.get(key)
            if p is None or not p["name"]:
                continue
            row = [None] * len(chain_ids)
            for c, (rank, price, deal, stock, nb, lo, hi) in per_chain.items():
                row[cidx[c]] = cell(price, deal, stock, nb, lo, hi)
            s = sup.get(key, [])
            prods.append([p["barcode"] or key, p["name"].strip(), (p["manufacturer"] or "").strip(" ,"),
                          size_text(p["quantity"], p["unit_qty"], p["is_weighted"]), int(bool(p["is_weighted"])),
                          kosher_level(s), " / ".join(dict.fromkeys(s)) or None])
            prices.append(row)
        if not prods:
            continue
        fname = f"city-{i}.json"
        data = {
            "v": 1, "generated_at": now_s, "city": g,
            "chains": [{"id": c, "name": chain_rows[c]["name"], "kosher_focus": int(chain_rows[c]["kosher_focus"] or 0),
                        "online": int(g == ONLINE_CITY or chain_rows[c]["source"] == "selfpoint"),
                        "website": chain_rows[c]["website"],
                        "stores": sorted(group_stores[g][c]),
                        "ref": ref_store(group_stores[g][c], rank_of[(g, c)]),
                        **ref_date(c, ref_store(group_stores[g][c], rank_of[(g, c)]), loaded),
                        **({"delivery": delivery[c]} if c in delivery and g == ONLINE_CITY else {})}
                       for c in chain_ids],
            "products": prods, "prices": prices,
        }
        with open(os.path.join(out_dir, fname), "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, separators=(",", ":"))
        city_file_of[g] = fname
        index["cities"].append({"city": g, "file": fname, "chains": [chain_rows[c]["name"] for c in chain_ids],
                                "branches": sum(len(v) for v in group_stores[g].values()),
                                "products": len(prods)})
        log(f"  {g}: {len(chain_ids)} chains, {len(prods)} products -> {fname}")
    if branches:
        # the city file each branch's town is in ("" = no city file: town with too few chains)
        rows = [b[:6] + [next((city_file_of[g] for g in b[6] if g in city_file_of), "")] + b[7:]
                for b in branch_index]
        # branches in the chains' Stores files that have no price file at all (so none is missed silently)
        done = {(b[0].split("-")[0], b[2]) for b in branch_index}
        no_prices = [[cid, chain_rows[cid]["name"], sid, (st["name"] or "").strip(),
                      norm_city(store_city(cid, sid, st["city"]))]
                     for (cid, sid), st in sorted(store_info.items()) if (cid, sid) not in done]
        with open(os.path.join(out_dir, BRANCH_DIR, "index.json"), "w", encoding="utf-8") as fh:
            json.dump({"v": 1, "generated_at": now_s, "no_prices": no_prices,
                       "cols": ["chain", "chain_name", "store", "name", "address", "city", "city_file",
                                "file", "products", "date"],
                       "branches": rows}, fh, ensure_ascii=False, separators=(",", ":"))
        index["branches"] = len(rows)
        log(f"branches: {len(rows)} files in {BRANCH_DIR}/")
    with open(os.path.join(out_dir, "index.json"), "w", encoding="utf-8") as fh:
        json.dump(index, fh, ensure_ascii=False, indent=1)
    return index
