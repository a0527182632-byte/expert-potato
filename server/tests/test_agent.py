"""AI agent of the WhatsApp bot, with a scripted fake Claude client (no network, no API key)."""
import json
import os
import shutil
import tempfile
import sys
import unittest
from types import SimpleNamespace as NS

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from smartcart_bot.agent import Agent
from smartcart_bot.bot import Bot
from smartcart_bot.lists import AppList
from smartcart_bot.prices import PriceData, barcode_variants
from smartcart_bot.store import ListStore

HERE = os.path.dirname(os.path.abspath(__file__))
DEMO = os.path.join(HERE, "..", "smartcart_bot", "demo_web")
CITY = "ירושלים (דמו)"


def tool(name, args, id_="t1"):
    return NS(type="tool_use", id=id_, name=name, input=args)


def text(t):
    return NS(type="text", text=t)


class FakeClient:
    """Returns scripted responses; records the tool results it was given."""

    def __init__(self, script):
        self.script = list(script)
        self.calls = []
        self.messages = self.beta = self       # client.messages.create / client.beta.messages.create

    def create(self, **kw):
        self.calls.append(kw)
        content = self.script.pop(0)
        stop = "tool_use" if any(b.type == "tool_use" for b in content) else "end_turn"
        return NS(content=content, stop_reason=stop)

    def tool_results(self, n):
        last = self.calls[n]["messages"][-1]["content"]
        return [json.loads(r["content"]) for r in last if r.get("type") == "tool_result"]


class FakeFirestore:
    def __init__(self):
        self.docs = {"uid1": {"list": [], "city": CITY, "mode": "store"}}
        self.codes = {"123456": "uid1"}
        self.saves = 0

    def get_state(self, uid):
        return json.loads(json.dumps(self.docs.get(uid))) if uid in self.docs else None

    def save_state(self, uid, state):
        self.docs[uid] = json.loads(json.dumps(state))
        self.saves += 1

    def uid_for_code(self, code):
        return self.codes.pop(code, None)


class AgentTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.store = ListStore(os.path.join(self.tmp, "l.db"), default_city=CITY)
        self.bot = Bot(self.store, PriceData(DEMO))

    def tearDown(self):
        self.store.con.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def agent(self, script, fs=None):
        c = FakeClient(script)
        return Agent(self.bot, c, fs=fs), c

    def test_free_text_add_then_reply(self):
        a, c = self.agent([
            [tool("add_items", {"items": [{"query": "חלב", "qty": 2}, {"query": "עגבניות", "qty": 1.5, "unit": "kg"}]})],
            [text("הוספתי 2 חלב ו-1.5 ק\"ג עגבניות ✅")],
        ])
        r = a.handle("0501", "תכניס לי שתי חלב וקילו וחצי עגבניות בבקשה")
        self.assertIn("הוספתי", r)
        res = c.tool_results(1)[0]["results"]
        self.assertTrue(res[0]["added"])
        self.assertIn("חלב", res[0]["product"])
        self.assertEqual(res[1]["unit"], "kg")
        items = self.store.items(self.store.list_for("0501")["id"])
        self.assertEqual([(i["qty"], i["unit"]) for i in items], [(2, None), (1.5, "kg")])
        self.assertEqual(items[0]["barcode"], "7290004131074")
        # the user's words and the reply are remembered for the next message
        self.assertEqual([h["role"] for h in self.store.recent("0501")], ["user", "assistant"])
        # the chosen model (Haiku) and effort are sent; Haiku has no server-side refusal fallback
        self.assertEqual(c.calls[0]["model"], "claude-haiku-5-5")
        self.assertEqual(c.calls[0]["output_config"], {"effort": "low"})
        self.assertNotIn("fallbacks", c.calls[0])
        b = Agent(self.bot, FakeClient([[text("x")]]), model="claude-opus-5-5")
        b.handle("0599", "היי")
        self.assertEqual(b.client.calls[0]["fallbacks"], "default")

    def test_history_is_sent_next_time(self):
        a, c = self.agent([[text("שלום")], [text("בטח")]])
        a.handle("0502", "היי")
        a.handle("0502", "ועוד אחד כזה")
        msgs = c.calls[1]["messages"]
        self.assertEqual([m["role"] for m in msgs], ["user", "assistant", "user"])
        self.assertEqual(msgs[0]["content"], "היי")

    def test_compare_list_and_barcode(self):
        a, c = self.agent([
            [tool("add_items", {"items": [{"query": "במבה", "qty": 2}, {"query": "ביצים"}]})],
            [tool("compare_list", {}, "t2"), tool("product_prices", {"barcode": "07290000066318"}, "t3")],
            [text("הכי זול ב...")],
        ])
        a.handle("0503", "במבה פעמיים וביצים, ואיפה הכי זול? וכמה עולה 07290000066318")
        cmp_, pp = c.tool_results(2)
        self.assertEqual(cmp_["city"], CITY)
        keys = [(len(r["missing"]) + len(r["out_of_stock"]), r["total"]) for r in cmp_["ranking"]]
        self.assertEqual(keys, sorted(keys))           # full baskets first, then cheapest
        self.assertTrue(cmp_["ranking"][0]["chain"])
        self.assertIn("במבה", pp["product"]["name"])
        prices = [o["price"] for o in pp["offers"] if o["in_stock"]]
        self.assertEqual(prices, sorted(prices))

    def test_compare_products_does_not_touch_list(self):
        a, c = self.agent([[tool("compare_products", {"items": [{"query": "חלב"}, {"query": "לחם"}]})], [text("ok")]])
        a.handle("0504", "כמה עולים חלב ולחם בכל רשת?")
        self.assertEqual(c.tool_results(1)[0]["ranking"][0]["missing"], [])
        self.assertEqual(self.store.items(self.store.list_for("0504")["id"]), [])

    def test_remove_by_line_and_name(self):
        a, c = self.agent([
            [tool("add_items", {"items": [{"query": "חלב"}, {"query": "ביצים"}, {"query": "במבה"}]})],
            [tool("remove_items", {"items": [{"line": 1}, {"name": "במבה"}]}, "t2")],
            [text("ok")]])
        a.handle("0505", "...")
        self.assertEqual(sorted(c.tool_results(2)[0]["removed"]), sorted(["חלב טרה 3% שומן בקרטון", "במבה 80 גרם"]))
        self.assertEqual([i["product_name"] for i in self.store.items(self.store.list_for("0505")["id"])],
                         ["ביצים L 12 יחידות"])

    def test_api_failure_falls_back_to_rules(self):
        class Broken:
            def __init__(self):
                self.messages = self.beta = self

            def create(self, **kw):
                raise RuntimeError("network down")
        a = Agent(self.bot, Broken())
        r = a.handle("0506", "תוסיף חלב")
        self.assertIn("נוסף לרשימה", r)

    def test_refusal(self):
        a, c = self.agent([])
        c.script = [[]]
        c.create = lambda **kw: NS(content=[], stop_reason="refusal")
        self.assertIn("רשימת הקניות", a.handle("0507", "משהו אחר"))

    def test_link_and_app_list(self):
        fs = FakeFirestore()
        a, c = self.agent([
            [tool("add_items", {"items": [{"query": "במבה", "qty": 3}, {"query": "משהו שלא קיים בכלל"}]})],
            [text("נוסף")]], fs=fs)
        self.assertIn("לא נמצא", a.handle("0508", "חבר 999999"))
        self.assertIn("מחובר לאפליקציה", a.handle("0508", "חבר 123456"))
        a.handle("0508", "שלוש במבה ומשהו שלא קיים")
        res = c.tool_results(1)[0]["results"]
        self.assertTrue(res[0]["added"])
        self.assertFalse(res[1]["added"])            # the app list only holds real products
        lst = fs.docs["uid1"]["list"]
        self.assertEqual(len(lst), 1)
        self.assertEqual((lst[0]["bc"], lst[0]["q"]), ("7290000066318", 3))
        self.assertEqual(set(lst[0]), {"bc", "n", "b", "s", "kg", "k", "sup", "q"})   # the app's item shape
        # a family member who joins the same bot list works on the same app list
        code = self.store.list_for("0508")["code"]
        self.bot.handle("0509", "הצטרף " + code)
        self.assertEqual(a._list(self.store.list_for("0509")).kind, "app")

    def test_app_list_ops(self):
        fs = FakeFirestore()
        L = AppList(fs, "uid1")
        cd = PriceData(DEMO).city(CITY)
        L.add("עגבניות", None, None, cd.products[2])
        self.assertEqual(fs.docs["uid1"]["list"][0]["q"], 0.5)      # by weight: half a kilo by default
        L.add("במבה", 1, None, cd.products[5])
        L.add("במבה", 2, None, cd.products[5])
        self.assertEqual(fs.docs["uid1"]["list"][1]["q"], 3)
        L.set_qty(L.find("במבה")["id"], 5)
        L.remove(0)
        self.assertEqual([(x["n"], x["q"]) for x in fs.docs["uid1"]["list"]], [("במבה 80 גרם", 5)])

    def test_barcode_variants(self):
        self.assertIn("7290000066318", barcode_variants("007290000066318"))
        self.assertIn("0729000006631", barcode_variants("729000006631"))


if __name__ == "__main__":
    unittest.main()
