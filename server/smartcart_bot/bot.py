"""The bot itself: one function from (phone, text) to a WhatsApp reply.

Transport-agnostic: the Meta Cloud API webhook, the Twilio webhook and the
local simulator all call Bot.handle() and send back what it returns.
WhatsApp formatting: *bold*, _italic_, ~strike~.
"""
from . import nlu
from .prices import compare, price_of

APP_URL = "https://a0527182632-byte.github.io/expert-potato/"

HELP = """🛒 *SmartCart* – רשימת הקניות שלך בוואטסאפ

*הוספה:* תוסיף 2 חלב, לחם אחיד ועגבניות
*הסרה:* תוריד את החלב  /  קניתי ביצים  /  תוריד 3
*הרשימה:* רשימה
*איפה הכי זול:* איפה הכי משתלם?
*מחיר מוצר:* כמה עולה במבה
*עיר להשוואה:* עיר ירושלים
*רשימה משותפת:* שתף  →  בן משפחה שולח: הצטרף ABC123
*ניקוי:* נקה רשימה

אפשר גם פשוט לכתוב שמות מוצרים, והם יתווספו לרשימה."""


def fmt_qty(qty, unit):
    if unit == "kg":
        q = f"{qty:g}"
        return f"{q} ק\"ג"
    return f"x{qty:g}" if qty and qty != 1 else ""


def money(x):
    return f"₪{x:,.2f}"


class Bot:
    def __init__(self, store, prices, app_url=APP_URL, top_chains=4):
        self.store = store
        self.prices = prices
        self.app_url = app_url
        self.top_chains = top_chains

    # ------------------------------------------------------------------
    def handle(self, phone, text, name=None):
        lst = self.store.list_for(phone, name)
        intent = nlu.parse(text)
        fn = getattr(self, "do_" + intent.kind)
        return fn(phone, lst, intent)

    # ---- commands ----------------------------------------------------
    def do_help(self, phone, lst, intent):
        extra = ""
        if not lst["city"]:
            extra = "\n\n📍 כדי להשוות מחירים, כתוב באיזו עיר אתה קונה, למשל: *עיר בני ברק*"
        return HELP + extra

    def do_thanks(self, phone, lst, intent):
        return "בשמחה 🙂 כתוב *רשימה* כדי לראות מה צריך, או *איפה הכי זול* להשוואה."

    def do_unknown(self, phone, lst, intent):
        return "לא הבנתי 🤔 נסה למשל: *תוסיף חלב* או *איפה הכי זול*. כתוב *עזרה* לכל הפקודות."

    def do_add(self, phone, lst, intent):
        cd = self._city_data(lst)
        lines = []
        for it in intent.items:
            barcode = product_name = None
            if cd:
                hits = cd.search(it.name, limit=1)
                if hits:
                    p = cd.products[hits[0]]
                    barcode, product_name = p[0], p[1]
                    if p[4] and not it.unit:        # weighted product (vegetables etc.) -> kg
                        it.unit = "kg"
            row, merged = self.store.add(lst["id"], it.name, it.qty, it.unit, barcode, product_name, phone)
            q = fmt_qty(row["qty"], row["unit"])
            mark = "🔁" if merged else "✅"
            hint = f"  _({product_name})_" if product_name and product_name != it.name else ""
            lines.append(f"{mark} {row['name']} {q}".rstrip() + hint)
        n = len(self.store.items(lst["id"]))
        return "נוסף לרשימה:\n" + "\n".join(lines) + f"\n\n📋 ברשימה עכשיו {n} מוצרים. כתוב *רשימה* לצפייה."

    def do_remove(self, phone, lst, intent):
        items = self.store.items(lst["id"])
        done, notfound = [], []
        for it in intent.items:
            if it.name.isdigit():                       # "תוריד 3" = line 3 of the list
                k = int(it.name)
                row = items[k - 1] if 1 <= k <= len(items) else None
            else:
                row = self.store.find(lst["id"], it.name)
            if row:
                self.store.remove(lst["id"], row["id"])
                done.append(row["name"])
            else:
                notfound.append(it.name)
        out = []
        if done:
            out.append("🗑️ הורדתי: " + ", ".join(done))
        if notfound:
            out.append("❓ לא מצאתי ברשימה: " + ", ".join(notfound))
        left = len(self.store.items(lst["id"]))
        out.append(f"📋 נשארו {left} מוצרים." if left else "📋 הרשימה ריקה 🎉")
        return "\n".join(out)

    def do_clear(self, phone, lst, intent):
        n = self.store.clear(lst["id"])
        return f"🧹 ניקיתי את הרשימה ({n} מוצרים)." if n else "הרשימה כבר ריקה."

    def do_show(self, phone, lst, intent):
        items = self.store.items(lst["id"])
        if not items:
            return "📋 הרשימה ריקה. כתוב למשל: *תוסיף חלב, ביצים ולחם*"
        lines = [f"📋 *רשימת הקניות* ({len(items)})"]
        for n, it in enumerate(items, 1):
            q = fmt_qty(it["qty"], it["unit"])
            lines.append(f"{n}. {it['name']} {q}".rstrip())
        members = self.store.members(lst["id"])
        if len(members) > 1:
            lines.append(f"\n👨‍👩‍👧 רשימה משותפת ל-{len(members)} מספרים")
        lines.append("\nלהשוואת מחירים: *איפה הכי זול*")
        return "\n".join(lines)

    def do_cheapest(self, phone, lst, intent):
        items = self.store.items(lst["id"])
        if not items:
            return "📋 הרשימה ריקה, אין מה להשוות. הוסף קודם מוצרים."
        cd, err = self._need_city(lst)
        if err:
            return err
        res = compare(cd, items)
        found = len(items) - len(res["unmatched"])
        if not res["ranked"]:
            return (f"😕 לא מצאתי מספיק מוצרים מהרשימה במחירונים של {cd.city}.\n"
                    f"נסה שמות כלליים יותר (למשל *חלב 3%* במקום שם מותג), או עיר אחרת.")
        lines = [f"💰 *איפה הכי משתלם ב{cd.city}*", f"_לפי {found} מתוך {len(items)} מוצרים ברשימה_", ""]
        medals = ["🥇", "🥈", "🥉"] + ["▫️"] * 10
        best = res["ranked"][0]["total"]
        for k, r in enumerate(res["ranked"][: self.top_chains]):
            gaps = len(r["missing"]) + len(r["out_of_stock"])
            diff = "" if k == 0 or gaps else f"  (+{money(r['total'] - best)})"
            kind = "🛵 אונליין" if r["online"] else f"🏬 {r['branches']} סניפים"
            partial = f"  (בלי {gaps} מוצרים)" if gaps > 1 else ("  (בלי מוצר אחד)" if gaps else "")
            lines.append(f"{medals[k]} *{r['chain']}* – {money(r['total'])}{diff}{partial}")
            sub = [kind]
            if r["promos"]:
                sub.append(f"🏷️ {r['promos']} במבצע")
            lines.append("    " + " · ".join(sub))
            if r["missing"]:
                lines.append("    ⚠️ לא נמכר שם: " + ", ".join(r["missing"]))
            if r["out_of_stock"]:
                lines.append("    🔴 חסר במלאי: " + ", ".join(r["out_of_stock"]))
        if res["unmatched"]:
            lines.append("\n❓ לא נמצאו במחירונים: " + ", ".join(res["unmatched"]))
        gen = self.prices.generated_at()
        if gen:
            lines.append(f"\n🕖 מחירים מעודכנים ל-{gen[8:10]}/{gen[5:7]} {gen[11:16]}. מחיר רגיל או מבצע פתוח לכולם (בלי מועדון).")
        if self.app_url:
            lines.append(f"🛒 לקנייה אונליין ולפרטים: {self.app_url}")
        return "\n".join(lines)

    def do_price(self, phone, lst, intent):
        cd, err = self._need_city(lst)
        if err:
            return err
        res = price_of(cd, intent.arg)
        if not res:
            return f"❓ לא מצאתי \"{intent.arg}\" במחירונים של {cd.city}."
        lines = [f"🔎 *{intent.arg}* ב{cd.city}"]
        for p in res:
            unit = " לק\"ג" if p["weighted"] else ""
            lines.append(f"\n*{p['name']}* {p['size']}".rstrip())
            for o in p["offers"][:4]:
                tag = " 🏷️" if o["promo"] else ""
                stock = " 🔴 חסר" if o["in_stock"] == 0 else ""
                lines.append(f"  {money(o['price'])}{unit}  {o['chain']}{tag}{stock}")
        lines.append("\nלהוספה: *תוסיף " + intent.arg + "*")
        return "\n".join(lines)

    def do_city(self, phone, lst, intent):
        if not self.prices.available():
            self.store.set_city(lst["id"], intent.arg)
            return f"📍 שמרתי: {intent.arg}. (קובצי המחירים עוד לא זמינים במחשב הזה.)"
        c = self.prices.resolve_city(intent.arg)
        if not c:
            some = ", ".join(self.prices.cities()[:12])
            return f"❓ אין לי מחירים ל\"{intent.arg}\". ערים זמינות למשל: {some}"
        self.store.set_city(lst["id"], c)
        return f"📍 מעכשיו משווה מחירים ב*{c}*. כתוב *איפה הכי זול* להשוואה."

    def do_share(self, phone, lst, intent):
        return (f"👨‍👩‍👧 קוד הרשימה שלך: *{lst['code']}*\n"
                f"מי שרוצה לעבוד על אותה רשימה שולח לבוט:\n*הצטרף {lst['code']}*")

    def do_join(self, phone, lst, intent):
        if lst["code"] == intent.arg:
            return "אתה כבר ברשימה הזאת 🙂"
        target = self.store.join(phone, intent.arg)
        if not target:
            return f"❓ לא מצאתי רשימה עם הקוד {intent.arg}."
        n = len(self.store.items(target["id"]))
        return f"✅ הצטרפת לרשימה המשותפת ({n} מוצרים). כתוב *רשימה* לצפייה."

    # ---- helpers -----------------------------------------------------
    def _city_data(self, lst):
        if not lst["city"] or not self.prices.available():
            return None
        return self.prices.city(lst["city"])

    def _need_city(self, lst):
        if not self.prices.available():
            return None, "⚠️ קובצי המחירים עוד לא נוצרו במחשב (data\\web). הם נוצרים בהרצה היומית של 07:00."
        if not lst["city"]:
            some = ", ".join(self.prices.cities()[:10])
            return None, f"📍 באיזו עיר אתה קונה? כתוב למשל *עיר ירושלים*.\nערים זמינות: {some}"
        cd = self.prices.city(lst["city"])
        if not cd:
            return None, f"❓ אין לי מחירים עדכניים ל{lst['city']}. בחר עיר אחרת: *עיר ...*"
        return cd, None
