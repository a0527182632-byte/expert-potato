"""Price lookups for the bot, from the per-city JSON the parser already exports.

Uses data/web/index.json + city-N.json (written every morning by
`python -m smartcart_parser export-web --out data\\web`). Those files hold, per
city and chain, the typical shelf price, the cheapest active promotion, branch
count and stock (online stores only), so the bot needs no extra database work.

City file rows:
  products[i] = [barcode, name, manufacturer, size_text, is_weighted, kosher_level, supervision]
  prices[i]   = [[price, promo, in_stock, n_branches, (deal_qty, deal_total, deal_limit, varies)] | None  per chain]
"""
import json
import os
import re
import threading

from .store import _key

ONLINE_CITY = "אונליין"
VARIANT_WORDS = ("סויה", "שקדים", "שיבולת", "אורז", "קוקוס", "לקטוז", "שוקו", "רסק", "מיץ", "ממרח", "תרסיס",
                 "קפוא", "קפואה", "קפואים", "משומר", "משומרים", "מיובש", "מיובשים", "טבעוני", "אבקת", "תבלין")


def _norm(s):
    s = (s or "").replace("״", '"').replace("׳", "'")
    s = re.sub(r"[^\w\s%\"'.]", " ", s)
    return re.sub(r"\s+", " ", s).strip().lower()


def _city_key(c):
    return re.sub(r"[\s\-\"'״׳]", "", c or "").lower()


class CityData:
    def __init__(self, data):
        self.city = data["city"]
        self.chains = data["chains"]
        self.products = data["products"]
        self.prices = data["prices"]
        self.by_barcode = {p[0]: i for i, p in enumerate(self.products)}
        self.norm_names = [_key(_norm(p[1])) for p in self.products]
        self.brands = [_key(_norm(p[2])) if p[2] and p[2] not in ("כללי", "לא ידוע") else "" for p in self.products]
        # how many chains sell each product: popular products make better default matches
        self.coverage = [sum(1 for c in row if c) for row in self.prices]

    def best_unit_price(self, i, j):
        cell = self.prices[i][j]
        if not cell:
            return None
        price, promo = cell[0], cell[1]
        return min(x for x in (price, promo) if x is not None)

    def cost(self, i, j, qty=1):
        """Exact cost of qty units: an "X for Y" deal (cell[4] units for cell[5], at most cell[6]
        times) counts only for full sets of X; the rest at the price per single unit."""
        cell = self.prices[i][j]
        unit = self.best_unit_price(i, j)
        if not cell or unit is None:
            return None
        if len(cell) > 5 and cell[4] and cell[4] > 1 and cell[5] is not None and cell[5] < cell[4] * cell[0]:
            sets = int(qty / cell[4] + 1e-9)
            if len(cell) > 6 and cell[6]:
                sets = min(sets, cell[6])
            return sets * cell[5] + (qty - sets * cell[4]) * unit
        return unit * qty

    def search(self, query, limit=5, kosher_min=None):
        """Products whose name holds every word of the query (prefix match per word)."""
        q = [w for w in _key(_norm(query)).split() if w]
        if not q:
            return []
        hits = []
        for i, name in enumerate(self.norm_names):
            words = name.split()
            pool = words + self.brands[i].split()       # "חלב תנובה": the brand may be only in the brand field
            ok = True
            for w in q:
                if not any(x.startswith(w) or (len(w) > 3 and w in x) for x in pool):
                    ok = False
                    break
            if not ok:
                continue
            if kosher_min and (self.products[i][5] or 0) < kosher_min:
                continue
            first_word = 1 if words and words[0].startswith(q[0]) else 0
            # "חלב" should find cow's milk, not soy milk, unless the user asked for it
            special = sum(1 for x in words if x.startswith(VARIANT_WORDS) and not any(x.startswith(w) for w in q))
            hits.append((-first_word, special, -self.coverage[i], len(name), i))
        hits.sort()
        return [h[-1] for h in hits[:limit]]


def barcode_variants(code):
    """'0007290000066318' / '7290000066318' / '729000006631' -> forms the price files may use."""
    d = "".join(ch for ch in str(code or "") if ch.isdigit())
    out = [d, d.lstrip("0")]
    for n in (12, 13, 14):
        if len(d.lstrip("0")) < n:
            out.append(d.lstrip("0").zfill(n))
    return [x for i, x in enumerate(out) if x and x not in out[:i]]


def offers(cd, i):
    """Every chain's exact price for product i in this city, cheapest first, with deals."""
    out = []
    for j, ch in enumerate(cd.chains):
        cell = cd.prices[i][j]
        u = cd.best_unit_price(i, j)
        if u is None:
            continue
        o = {"chain": ch["name"], "price": round(u, 2), "regular": cell[0], "online": bool(ch.get("online")),
             "in_stock": cell[2] != 0, "branch": (ch.get("ref") or [None, None])[1]}
        if len(cell) > 5 and cell[4] and cell[4] > 1 and cell[5] is not None and cell[5] < cell[4] * cell[0]:
            o["deal"] = f"{cell[4]:g} ב-{cell[5]:.2f}"
        elif cell[1] is not None and cell[1] < cell[0]:
            o["deal"] = f"מבצע {cell[1]:.2f}"
        out.append(o)
    out.sort(key=lambda o: (not o["in_stock"], o["price"]))
    return out


def summary(cd, i):
    p = cd.products[i]
    best = offers(cd, i)
    return {"barcode": p[0], "name": p[1], "brand": p[2], "size": p[3], "by_kg": bool(p[4]),
            "kosher_level": p[5], "kashrut": p[6], "chains": len(best),
            "cheapest": f"{best[0]['price']:.2f} ב{best[0]['chain']}" if best else None}


class PriceData:
    """Loads city files lazily from a folder (data/web)."""

    def __init__(self, web_dir):
        self.web_dir = web_dir
        self.lock = threading.Lock()
        self.cache = {}
        self.index = None
        self.index_mtime = None

    def available(self):
        return os.path.exists(os.path.join(self.web_dir, "index.json"))

    def _load_index(self):
        path = os.path.join(self.web_dir, "index.json")
        mt = os.path.getmtime(path)
        if self.index is None or mt != self.index_mtime:      # new export since last time: drop cache
            with open(path, encoding="utf-8") as fh:
                self.index = json.load(fh)
            self.index_mtime = mt
            self.cache = {}
        return self.index

    def cities(self):
        if not self.available():
            return []
        with self.lock:
            return [c["city"] for c in self._load_index()["cities"]]

    def generated_at(self):
        if not self.available():
            return None
        with self.lock:
            return self._load_index().get("generated_at")

    def resolve_city(self, name):
        """Match what the user typed to a city that has data. Returns the canonical name or None."""
        cities = self.cities()
        k = _city_key(name)
        try:
            from smartcart_parser.webexport import norm_city
            canon = norm_city(name)
        except Exception:
            canon = name
        for c in cities:
            if c == canon or _city_key(c) == k:
                return c
        for c in cities:
            if k and (_city_key(c).startswith(k) or k in _city_key(c)):
                return c
        return None

    def online_city(self):
        return ONLINE_CITY if ONLINE_CITY in self.cities() else None

    def find_barcode(self, code, city=None):
        """(CityData, product index) for a barcode: the user's city first, then online stores."""
        for c in [x for x in (city, self.online_city()) if x]:
            cd = self.city(c)
            if not cd:
                continue
            for v in barcode_variants(code):
                if v in cd.by_barcode:
                    return cd, cd.by_barcode[v]
        return None, None

    def city(self, name):
        if not self.available():
            return None
        with self.lock:
            idx = self._load_index()
            entry = next((c for c in idx["cities"] if c["city"] == name), None)
            if not entry:
                return None
            if entry["file"] not in self.cache:
                while len(self.cache) >= 4:              # a city file is big: keep only a few in memory
                    self.cache.pop(next(iter(self.cache)))
                with open(os.path.join(self.web_dir, entry["file"]), encoding="utf-8") as fh:
                    self.cache[entry["file"]] = CityData(json.load(fh))
            return self.cache[entry["file"]]


def match_item(cd, item, kosher_min=None):
    """Find the product for a list item in this city. Returns product index or None."""
    if item.get("barcode") and item["barcode"] in cd.by_barcode:
        i = cd.by_barcode[item["barcode"]]
        if not kosher_min or (cd.products[i][5] or 0) >= kosher_min:
            return i
    hits = cd.search(item["name"], limit=1, kosher_min=kosher_min)
    return hits[0] if hits else None


def compare(cd, items, kosher_min=None):
    """Rank chains for a list. Returns dict with matched products and per-chain totals.

    Each chain total uses, per product, min(typical price, cheapest active promotion)
    times the quantity. Products a chain does not sell (or has out of stock online)
    are counted as missing for that chain.
    """
    matched = []
    for it in items:
        i = match_item(cd, it, kosher_min)
        matched.append((it, i))
    rows = []
    for j, ch in enumerate(cd.chains):
        total, missing, out_of_stock, promo_hits = 0.0, [], [], 0
        for it, i in matched:
            if i is None:
                continue
            cell = cd.prices[i][j]
            unit = cd.best_unit_price(i, j)
            if unit is None:
                missing.append(it["name"])
                continue
            if cell[2] == 0:
                out_of_stock.append(it["name"])
                continue
            qty = it.get("qty") or 1
            cost = cd.cost(i, j, qty)
            if cost < cell[0] * qty - 0.005:
                promo_hits += 1
            total += cost
        ref = ch.get("ref") or []
        rows.append({"chain": ch["name"], "online": bool(ch.get("online")), "website": ch.get("website"),
                     "branch": ref[1] if len(ref) > 1 else None, "date": ch.get("date"),
                     "branches": len(ch.get("stores") or []), "total": round(total, 2),
                     "missing": missing, "out_of_stock": out_of_stock, "promos": promo_hits})
    found = sum(1 for _, i in matched if i is not None)
    # a chain must carry at least half the matched items to be ranked at all
    ranked = [r for r in rows if found and (found - len(r["missing"]) - len(r["out_of_stock"])) >= max(1, found / 2)]
    ranked.sort(key=lambda r: (len(r["missing"]) + len(r["out_of_stock"]), r["total"]))
    return {"city": cd.city, "matched": matched, "ranked": ranked,
            "unmatched": [it["name"] for it, i in matched if i is None]}


def price_of(cd, query, limit=3):
    """Prices of the best matching products across chains in this city."""
    out = []
    for i in cd.search(query, limit=limit):
        offers = []
        for j, ch in enumerate(cd.chains):
            u = cd.best_unit_price(i, j)
            if u is not None:
                cell = cd.prices[i][j]
                offers.append({"chain": ch["name"], "price": u, "regular": cell[0],
                               "promo": cell[1] is not None and cell[1] < cell[0], "in_stock": cell[2]})
        offers.sort(key=lambda o: o["price"])
        p = cd.products[i]
        out.append({"barcode": p[0], "name": p[1], "size": p[3], "weighted": bool(p[4]), "offers": offers})
    return out
