"""One shopping list, wherever it lives.

LocalList  the bot's own SQLite list (store.py), shared by family numbers with "הצטרף CODE".
AppList    the list of a SmartCart app account (Firestore users/{uid}.state), after the
           user linked WhatsApp from the app ("חבר 123456"). The app listens to that
           document live, so whatever the bot changes shows up in the app at once.

Both give the AI agent the same small interface:
  items() -> [{"id", "name", "qty", "unit", "barcode", "product_name"}]
  add(name, qty, unit, product) -> (item, merged)      product = price-file row or None
  remove(item_id) / set_qty(item_id, qty) / clear() / find(name)
  city / set_city(city)
"""
import json

from .store import _key


def _match(rows, name):
    want = _key(name)
    if not want:
        return None
    for r in rows:
        if _key(r["name"]) == want or (r.get("product_name") and _key(r["product_name"]) == want):
            return r
    for r in rows:
        k = _key(r["name"])
        if k.startswith(want + " ") or want.startswith(k + " "):
            return r
    for r in rows:
        if want in _key(r["name"]) or (r.get("product_name") and want in _key(r["product_name"])):
            return r
    return None


class LocalList:
    kind = "local"

    def __init__(self, store, row):
        self.store = store
        self.id = row["id"]
        self.code = row["code"]
        self.city = row["city"]

    def items(self):
        return self.store.items(self.id)

    def add(self, name, qty=1, unit=None, product=None):
        barcode = product[0] if product else None
        pname = product[1] if product else None
        if product and product[4] and not unit:
            unit = "kg"
        if barcode:                                  # the same product again = more of it
            for r in self.items():
                if r.get("barcode") == barcode:
                    self.store.set_qty(r["id"], (r["qty"] or 1) + (qty or 1))
                    r["qty"] = (r["qty"] or 1) + (qty or 1)
                    return r, True
        return self.store.add(self.id, name, qty, unit, barcode, pname)

    def remove(self, item_id):
        self.store.remove(self.id, item_id)

    def set_qty(self, item_id, qty):
        self.store.set_qty(item_id, qty)

    def clear(self):
        return self.store.clear(self.id)

    def find(self, name):
        return _match(self.items(), name)

    def set_city(self, city):
        self.store.set_city(self.id, city)
        self.city = city


class AppList:
    """The app's own list: state JSON {"list": [{bc,n,b,s,kg,k,sup,q}], "city", "mode", ...}."""
    kind = "app"

    def __init__(self, fs, uid):
        self.fs = fs
        self.uid = uid
        self.state = fs.get_state(uid) or {}
        self.state.setdefault("list", [])
        self.city = self.state.get("city")

    def _save(self):
        self.fs.save_state(self.uid, self.state)

    def items(self):
        out = []
        for n, x in enumerate(self.state["list"]):
            out.append({"id": n, "name": x.get("n") or x.get("bc"), "qty": x.get("q") or 1,
                        "unit": "kg" if x.get("kg") else None, "barcode": x.get("bc"),
                        "product_name": x.get("n")})
        return out

    def add(self, name, qty=1, unit=None, product=None):
        if not product:
            raise ValueError("the app list only holds products from the price files: search first")
        lst = self.state["list"]
        for n, x in enumerate(lst):
            if x.get("bc") == product[0]:
                x["q"] = round((x.get("q") or 1) + (qty or 1), 3)
                self._save()
                return self.items()[n], True
        lst.append({"bc": product[0], "n": product[1], "b": product[2], "s": product[3], "kg": bool(product[4]),
                    "k": product[5], "sup": product[6], "q": qty or (0.5 if product[4] else 1)})
        self._save()
        return self.items()[-1], False

    def remove(self, item_id):
        del self.state["list"][item_id]
        self._save()

    def set_qty(self, item_id, qty):
        self.state["list"][item_id]["q"] = qty
        self._save()

    def clear(self):
        n = len(self.state["list"])
        self.state["list"] = []
        self._save()
        return n

    def find(self, name):
        return _match(self.items(), name)

    def set_city(self, city):
        self.state["city"] = city
        self.city = city
        self._save()


def dumps(state):
    return json.dumps(state, ensure_ascii=False, separators=(",", ":"))
