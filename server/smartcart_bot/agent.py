"""AI understanding for the WhatsApp bot (Claude API with tools).

The user writes freely ("תוסיף לי שני חלב תנובה ומשהו לקפה", "כמה עולה 7290000066318?",
"איפה הכי זול לקנות את כל הרשימה?", "תשווה לי במבה ובמבה נוגט"). Claude decides what
to do and calls the tools below; the tools do the real work on the list and the official
price files, so every price in a reply comes from the files, never from the model.

No API key -> the old rule-based bot (bot.py) answers instead. Any API failure falls back
to it too, so the bot never goes silent.

Settings (bot_config.json): anthropic_api_key (or env ANTHROPIC_API_KEY), ai_model, ai_effort.
"""
import base64
import json
import logging
import re
from datetime import datetime

from .lists import AppList, LocalList
from .prices import compare, offers, summary

log = logging.getLogger("smartcart_bot")

DEFAULT_MODEL = "claude-haiku-5-5"   # Avi chose Haiku (cheapest), 2026-12-17
# models that take the server-side refusal fallback (Haiku has none)
FALLBACK_MODELS = ("claude-opus-5-5", "claude-sonnet-5-5", "claude-fable-5-2", "claude-fable-5-1", "claude-opus-5")
MAX_STEPS = 8
LINK_RE = re.compile(r"^\s*(?:חבר|תחבר|קשר|חיבור|link)\s*(?:לאפליקציה|את האפליקציה)?\s*:?\s*(\d{6})\s*$", re.I)

SYSTEM = """You are SmartCart, a friendly WhatsApp shopping assistant for Israeli families. You manage the user's \
shopping list and compare supermarket prices using official price files that the chains publish every day \
(Israel's price transparency law). Users write freely in Hebrew (sometimes English, slang, typos, voice-to-text). \
Understand what they want and do it with the tools.

What you can do:
- Fill the list: add products with quantities ("2 חלב", "קילו עגבניות", "חצי קילו גבינה צהובה" = 0.5 kg), \
  remove, change quantities, clear, show the list.
- Compare the whole list ("איפה הכי זול", "כמה יעלה לי הסל") with compare_list.
- Compare a few products or a basket without touching the list with compare_products.
- Price of one product, by name or by barcode digits (7-14 digits, usually starting 729), with product_prices.
- Photos: if the user sends a photo of a barcode, read the digits under the bars and look them up; \
  if it is a product or a handwritten list, recognize the products.
- Set the city for price comparison with set_city.

Rules:
- Every price, total, chain name and deal you mention must come from a tool result in this turn. \
  Never guess or remember prices. If a tool finds nothing, say so and suggest a simpler name.
- When adding, the tool picks the best-matching product. If the user named a brand, size or flavour, put it \
  in the query. If the match looks clearly different from what they meant, say what was added and offer the \
  alternatives the tool returned. Don't ask before adding when the request is clear; ask only when it is \
  truly ambiguous.
- Vegetables, fruit, meat and cheese by weight are in kg.
- "קניתי X" / "יש לנו X" means remove X from the list.
- If no city is set and prices are needed, ask which city they shop in (or use the online stores).
- Totals: say they use the official shelf price of the chain's reference branch, including deals open to \
  everyone (no club cards), and mention products a chain doesn't sell.
- Reply in the user's language (normally Hebrew), short and clear for WhatsApp: no tables, no markdown \
  headings; use *bold* for chain names and totals, one item per line, a few emojis at most. \
  Keep replies under about 1200 characters.
- You only help with shopping lists, products and prices. For anything else, say politely that this is \
  what you can help with.
"""

TOOLS = [
    {"name": "get_list", "description": "Show the current shopping list (numbered lines, quantities, matched products).",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "add_items",
     "description": "Add products to the shopping list. Each item is matched to a real product in the price files "
                    "(by barcode if given, else by the query words). Adding a product that is already on the list "
                    "raises its quantity. Returns what was added plus alternative products.",
     "input_schema": {"type": "object", "properties": {"items": {"type": "array", "items": {
         "type": "object", "properties": {
             "query": {"type": "string", "description": "Product in Hebrew, with brand/size/flavour if the user said, e.g. 'חלב תנובה 3% 1 ליטר'"},
             "qty": {"type": "number", "description": "Units, or kg when unit is kg. Default 1."},
             "unit": {"type": "string", "enum": ["unit", "kg"]},
             "barcode": {"type": "string", "description": "Exact barcode when known"}},
         "required": ["query"]}}}, "required": ["items"]}},
    {"name": "remove_items", "description": "Remove items from the list, by line number (from get_list) or by name.",
     "input_schema": {"type": "object", "properties": {"items": {"type": "array", "items": {
         "type": "object", "properties": {"line": {"type": "integer"}, "name": {"type": "string"}}}}},
         "required": ["items"]}},
    {"name": "set_quantity", "description": "Set the quantity of one list item (line number or name).",
     "input_schema": {"type": "object", "properties": {"line": {"type": "integer"}, "name": {"type": "string"},
                                                       "qty": {"type": "number"}}, "required": ["qty"]}},
    {"name": "clear_list", "description": "Delete everything on the list. Only when the user clearly asked.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "set_city", "description": "Set the city whose supermarkets are compared. Use 'אונליין' for online stores.",
     "input_schema": {"type": "object", "properties": {"city": {"type": "string"}}, "required": ["city"]}},
    {"name": "compare_list",
     "description": "Rank chains in the user's city by the exact total of the whole shopping list (deals by quantity "
                    "included), with missing products per chain.",
     "input_schema": {"type": "object", "properties": {"top": {"type": "integer", "description": "How many chains, default 5"}}}},
    {"name": "compare_products",
     "description": "Rank chains for a basket of products WITHOUT changing the list (e.g. 'how much are milk and eggs "
                    "in each chain').",
     "input_schema": {"type": "object", "properties": {"items": {"type": "array", "items": {
         "type": "object", "properties": {"query": {"type": "string"}, "barcode": {"type": "string"},
                                          "qty": {"type": "number"}}}}, "top": {"type": "integer"}},
         "required": ["items"]}},
    {"name": "search_products",
     "description": "Find products in the price files by words (name, brand, size). Returns barcodes, names, sizes "
                    "and the cheapest price. Use it to pick a specific product or show options.",
     "input_schema": {"type": "object", "properties": {"query": {"type": "string"},
                                                       "limit": {"type": "integer", "description": "max 8"}},
                      "required": ["query"]}},
    {"name": "product_prices",
     "description": "Exact price of one product in every chain in the user's city (and online stores), cheapest first, "
                    "with deals and stock. Give a barcode when known, else a query.",
     "input_schema": {"type": "object", "properties": {"barcode": {"type": "string"}, "query": {"type": "string"}}}},
]


def _dump(x):
    return json.dumps(x, ensure_ascii=False, separators=(",", ":"))


class Agent:
    def __init__(self, bot, client, model=None, effort="low", fs=None, app_url=None):
        self.bot = bot                     # rule-based fallback + store + prices
        self.store = bot.store
        self.prices = bot.prices
        self.client = client
        self.model = model or DEFAULT_MODEL
        self.effort = effort or "low"
        self.fs = fs                       # Firestore (applink.Firestore) or None
        self.app_url = app_url or bot.app_url

    # ------------------------------------------------------------------
    def handle(self, phone, text, name=None, image=None):
        """image = (bytes, mime) or None. Returns the reply text."""
        text = (text or "").strip()
        m = LINK_RE.match(text)
        if m:
            return self.link(phone, m.group(1), name)
        row = self.store.list_for(phone, name)
        try:
            lst = self._list(row)
            reply = self._run(phone, lst, text, image)
        except Exception:
            log.exception("AI agent failed, using the rule-based bot")
            if not text:
                return "😬 לא הצלחתי לקרוא את התמונה כרגע. נסה לכתוב את הברקוד או את שם המוצר."
            return self.bot.handle(phone, text, name)
        self.store.remember(phone, "user", text or "[תמונה]")
        self.store.remember(phone, "assistant", reply)
        return reply

    def link(self, phone, code, name=None):
        if not self.fs:
            return "החיבור לאפליקציה עוד לא הופעל בשרת של הבוט."
        uid = self.fs.uid_for_code(code)
        if not uid:
            return "❓ הקוד לא נמצא או שפג תוקפו (15 דקות). צור קוד חדש באפליקציה: כפתור החשבון ← חיבור לוואטסאפ."
        row = self.store.list_for(phone, name)
        self.store.link_app(row["id"], uid)
        n = len(AppList(self.fs, uid).items())
        return (f"✅ מחובר לאפליקציה! מעכשיו אני עובד על הרשימה שלך באפליקציה ({n} מוצרים), "
                f"וכל שינוי כאן מופיע שם מיד.\nנסה: *תוסיף 2 חלב וביצים*")

    def _list(self, row):
        uid = self.store.app_uid(row["id"]) if self.fs else None
        return AppList(self.fs, uid) if uid else LocalList(self.store, row)

    # ------------------------------------------------------------------
    def _run(self, phone, lst, text, image):
        history = []
        for h in self.store.recent(phone):
            role = "user" if h["role"] == "user" else "assistant"
            if history and history[-1]["role"] == role:
                history[-1]["content"] += "\n" + h["text"]
            elif history or role == "user":
                history.append({"role": role, "content": h["text"]})
        if history and history[-1]["role"] == "user":
            history.pop()                  # an unanswered message (e.g. after an error): drop it
        content = [{"type": "text", "text": self._context(lst)}]
        if image:
            content.append({"type": "image", "source": {"type": "base64", "media_type": image[1],
                                                        "data": base64.standard_b64encode(image[0]).decode()}})
        content.append({"type": "text", "text": text or "(the user sent this photo without text)"})
        messages = history + [{"role": "user", "content": content}]
        system = [{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}]

        for _ in range(MAX_STEPS):
            resp = self._create(system, messages)
            if resp.stop_reason == "refusal":
                return "מצטער, בזה אני לא יכול לעזור. אני כאן בשביל רשימת הקניות והמחירים 🛒"
            if resp.stop_reason == "pause_turn":
                messages.append({"role": "assistant", "content": resp.content})
                continue
            calls = [b for b in resp.content if b.type == "tool_use"]
            if not calls:
                out = "\n".join(b.text for b in resp.content if b.type == "text").strip()
                return out or "👍"
            messages.append({"role": "assistant", "content": resp.content})
            results = []
            for c in calls:
                try:
                    res = self.run_tool(lst, c.name, c.input or {})
                    results.append({"type": "tool_result", "tool_use_id": c.id, "content": _dump(res)})
                except Exception as e:
                    log.exception("tool %s failed", c.name)
                    results.append({"type": "tool_result", "tool_use_id": c.id, "is_error": True,
                                    "content": f"{type(e).__name__}: {e}"})
            messages.append({"role": "user", "content": results})
        return "סיימתי חלק מהבקשה. כתוב *רשימה* כדי לראות מה יש עכשיו."

    def _create(self, system, messages):
        kw = dict(model=self.model, max_tokens=8000, system=system, tools=TOOLS, messages=messages,
                  output_config={"effort": self.effort})
        if self.model in FALLBACK_MODELS:
            return self.client.beta.messages.create(betas=["server-side-fallback-2026-07-01"],
                                                    fallbacks="default", **kw)
        return self.client.messages.create(**kw)

    def _context(self, lst):
        gen = self.prices.generated_at() or "?"
        where = "the user's SmartCart app account (live)" if lst.kind == "app" else "the bot's own list"
        return (f"[context] today {datetime.now():%Y-%m-%d %H:%M}; city for prices: {lst.city or 'not set'}; "
                f"list: {where}, {len(lst.items())} items; price files from {gen}; app: {self.app_url}")

    # ---- tools -----------------------------------------------------------------
    def _cd(self, lst, online_ok=True):
        if lst.city:
            cd = self.prices.city(lst.city)
            if cd:
                return cd
        if online_ok and self.prices.online_city():
            return self.prices.city(self.prices.online_city())
        return None

    def _product(self, cd, query=None, barcode=None, by_kg=False):
        """(product row, other matches) for a query or barcode."""
        if barcode:
            c2, i = self.prices.find_barcode(barcode, cd.city if cd else None)
            if i is not None:
                return c2.products[i], []
        if cd and query:
            hits = cd.search(query, limit=300 if by_kg else 4)
            if by_kg:      # "קילו עגבניות" = fresh tomatoes sold by weight, not canned
                hits = ([h for h in hits if cd.products[h][4]] + [h for h in hits if not cd.products[h][4]])[:4]
            if hits:
                return cd.products[hits[0]], [cd.products[h][1] + (" " + cd.products[h][3] if cd.products[h][3] else "")
                                              for h in hits[1:]]
        return None, []

    def _find(self, lst, line=None, name=None):
        items = lst.items()
        if line:
            return items[line - 1] if 1 <= line <= len(items) else None
        return lst.find(name) if name else None

    def run_tool(self, lst, name, a):
        if name == "get_list":
            return {"city": lst.city, "items": [
                {"line": n, "name": it["product_name"] or it["name"], "qty": it["qty"], "unit": it["unit"] or "unit"}
                for n, it in enumerate(lst.items(), 1)]}

        if name == "add_items":
            cd = self._cd(lst)
            done = []
            for it in a.get("items") or []:
                q = (it.get("query") or "").strip()
                prod, alts = self._product(cd, q, it.get("barcode"), by_kg=it.get("unit") == "kg")
                qty = it.get("qty") or None
                unit = "kg" if it.get("unit") == "kg" else None
                if lst.kind == "app" and not prod:
                    done.append({"query": q, "added": False, "why": "no such product in the price files"})
                    continue
                if prod and prod[4]:
                    unit = "kg"
                row, merged = lst.add(q or prod[1], qty or (0.5 if unit == "kg" and lst.kind == "app" else 1), unit, prod)
                done.append({"query": q, "added": True, "product": prod[1] + (" " + prod[3] if prod and prod[3] else "") if prod else None,
                             "qty_now": row["qty"], "unit": row.get("unit") or "unit", "was_on_list": merged,
                             "alternatives": alts})
            return {"results": done, "items_on_list": len(lst.items())}

        if name == "remove_items":
            targets, missing = [], []
            for it in a.get("items") or []:
                r = self._find(lst, it.get("line"), it.get("name"))
                (targets.append(r) if r and r not in targets else missing.append(it.get("name") or it.get("line")))
            for r in sorted(targets, key=lambda r: r["id"], reverse=True):   # app ids are positions
                lst.remove(r["id"])
            return {"removed": [r["product_name"] or r["name"] for r in targets], "not_found": missing,
                    "items_left": len(lst.items())}

        if name == "set_quantity":
            r = self._find(lst, a.get("line"), a.get("name"))
            if not r:
                return {"error": "item not on the list"}
            if not a["qty"] or a["qty"] <= 0:
                lst.remove(r["id"])
                return {"removed": r["product_name"] or r["name"]}
            lst.set_qty(r["id"], a["qty"])
            return {"item": r["product_name"] or r["name"], "qty": a["qty"]}

        if name == "clear_list":
            return {"removed_count": lst.clear()}

        if name == "set_city":
            c = self.prices.resolve_city(a.get("city"))
            if not c:
                return {"error": "no prices for this city", "some_cities": self.prices.cities()[:25]}
            lst.set_city(c)
            return {"city": c}

        if name in ("compare_list", "compare_products"):
            if not lst.city:
                return {"error": "no city set: ask the user for the city, or use set_city 'אונליין'"}
            cd = self.prices.city(lst.city)
            if not cd:
                return {"error": f"no current prices for {lst.city}"}
            if name == "compare_list":
                items = lst.items()
                if not items:
                    return {"error": "the list is empty"}
            else:
                items = [{"name": x.get("query") or x.get("barcode"), "barcode": x.get("barcode"),
                          "qty": x.get("qty") or 1} for x in a.get("items") or []]
                for x in items:                  # a barcode in another form (leading zeros)
                    if x["barcode"]:
                        c2, i = self.prices.find_barcode(x["barcode"], cd.city)
                        if c2 is cd:
                            x["barcode"] = cd.products[i][0]
            res = compare(cd, items)
            top = max(1, min(int(a.get("top") or 5), 10))
            return {"city": cd.city, "price_files": self.prices.generated_at(),
                    "matched": [{"asked": it["name"], "product": cd.products[i][1] if i is not None else None}
                                for it, i in res["matched"]],
                    "ranking": [{k: r[k] for k in ("chain", "total", "online", "branch", "date", "missing",
                                                   "out_of_stock", "promos")} for r in res["ranked"][:top]],
                    "not_found_anywhere": res["unmatched"]}

        if name == "search_products":
            cd = self._cd(lst)
            if not cd:
                return {"error": "price files not available"}
            hits = cd.search(a.get("query") or "", limit=max(1, min(int(a.get("limit") or 5), 8)))
            return {"city": cd.city, "products": [summary(cd, i) for i in hits]}

        if name == "product_prices":
            cd = self._cd(lst)
            c2, i = (None, None)
            if a.get("barcode"):
                c2, i = self.prices.find_barcode(a["barcode"], lst.city)
            if i is None and a.get("query") and cd:
                hits = cd.search(a["query"], limit=1)
                c2, i = (cd, hits[0]) if hits else (None, None)
            if i is None:
                return {"error": "product not found in the price files"}
            out = {"product": summary(c2, i), "where": c2.city, "offers": offers(c2, i)[:12]}
            online = self.prices.online_city()
            if online and c2.city != online:
                oc = self.prices.city(online)
                j = oc.by_barcode.get(c2.products[i][0]) if oc else None
                if j is not None:
                    out["online_offers"] = offers(oc, j)[:6]
            return out

        raise ValueError("unknown tool " + name)
