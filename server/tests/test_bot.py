import base64
import hashlib
import hmac
import json
import os
import shutil
import tempfile
import threading
import sys
import unittest
import urllib.request
from http.server import ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from smartcart_bot import nlu, whatsapp as wa
from smartcart_bot.bot import Bot
from smartcart_bot.prices import PriceData
from smartcart_bot.server import App, make_handler, norm_phone
from smartcart_bot.store import ListStore

HERE = os.path.dirname(os.path.abspath(__file__))
DEMO = os.path.join(HERE, "..", "smartcart_bot", "demo_web")
FX = os.path.join(HERE, "fixtures")


def names(intent):
    return [(i.name, i.qty, i.unit) for i in intent.items]


class NluTest(unittest.TestCase):
    def test_add_sentence_from_spec(self):
        i = nlu.parse("תוסיף 2 חלב, לחם אחיד ועגבניות")
        self.assertEqual(i.kind, "add")
        self.assertEqual(names(i), [("חלב", 2, None), ("לחם אחיד", 1, None), ("עגבניות", 1, None)])

    def test_remove_with_article(self):
        i = nlu.parse("תוריד את החלב")
        self.assertEqual((i.kind, names(i)), ("remove", [("חלב", 1, None)]))
        self.assertEqual(nlu.parse("קניתי ביצים").kind, "remove")
        self.assertEqual(names(nlu.parse("תוריד 3")), [("3", 1, None)])

    def test_quantities(self):
        self.assertEqual(names(nlu.parse("1.5 קילו עגבניות")), [("עגבניות", 1.5, "kg")])
        self.assertEqual(names(nlu.parse("שני קוטג'")), [("קוטג'", 2, None)])
        self.assertEqual(names(nlu.parse("במבה x3")), [("במבה", 3, None)])
        self.assertEqual(names(nlu.parse("חלב 3%")), [("חלב 3%", 1, None)])
        self.assertEqual(names(nlu.parse("500 גרם גבינה צהובה")), [("גבינה צהובה", 0.5, "kg")])

    def test_vav_words_not_split(self):
        self.assertEqual(names(nlu.parse("תוסיף וופלים ושוקולד")), [("וופלים", 1, None), ("שוקולד", 1, None)])
        self.assertEqual(names(nlu.parse("תוסיף סוכר וניל")), [("סוכר וניל", 1, None)])

    def test_other_intents(self):
        self.assertEqual(nlu.parse("איפה הכי משתלם לקנות עכשיו?").kind, "cheapest")
        self.assertEqual(nlu.parse("תן לי סיכום מחירים").kind, "cheapest")
        self.assertEqual(nlu.parse("רשימה").kind, "show")
        self.assertEqual(nlu.parse("נקה רשימה").kind, "clear")
        self.assertEqual(nlu.parse("עזרה").kind, "help")
        p = nlu.parse("כמה עולה הבמבה?")
        self.assertEqual((p.kind, p.arg), ("price", "במבה"))
        c = nlu.parse("עיר בני ברק")
        self.assertEqual((c.kind, c.arg), ("city", "בני ברק"))
        j = nlu.parse("הצטרף ab12cd")
        self.assertEqual((j.kind, j.arg), ("join", "AB12CD"))
        self.assertEqual(nlu.parse("בלה בלה מה קורה איתך היום חבר שלי").kind, "unknown")


class BotTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.store = ListStore(os.path.join(self.tmp, "l.db"), default_city="ירושלים (דמו)")
        self.bot = Bot(self.store, PriceData(DEMO))

    def tearDown(self):
        self.store.con.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_flow(self):
        b = self.bot
        r = b.handle("a", "תוסיף 2 חלב, לחם אחיד ועגבניות")
        self.assertIn("חלב טרה", r)               # cow's milk, not soy
        b.handle("a", "חלב")                        # same item again -> quantity 3
        lst = self.store.list_for("a")
        items = self.store.items(lst["id"])
        self.assertEqual([(i["name"], i["qty"]) for i in items], [("חלב", 3), ("לחם אחיד", 1), ("עגבניות", 1)])
        self.assertEqual(items[2]["unit"], "kg")    # tomatoes are weighted
        r = b.handle("a", "איפה הכי זול?")
        self.assertIn("🥇", r)
        self.assertIn("רמי לוי", r)
        self.assertIn("הורדתי: חלב", b.handle("a", "תוריד את החלב"))
        self.assertIn("לא מצאתי", b.handle("a", "תוריד אננס"))
        self.assertIn("הורדתי: לחם אחיד", b.handle("a", "תוריד 1"))
        self.assertIn("במבה 80 גרם", b.handle("a", "כמה עולה במבה"))

    def test_shared_list(self):
        r = self.bot.handle("a", "שתף")
        code = self.store.list_for("a")["code"]
        self.assertIn(code, r)
        self.bot.handle("a", "ביצים")
        self.assertIn("הצטרפת", self.bot.handle("b", f"הצטרף {code}"))
        self.bot.handle("b", "במבה")
        self.assertIn("במבה", self.bot.handle("a", "רשימה"))
        self.assertIn("ביצים", self.bot.handle("b", "רשימה"))

    def test_city_needed_without_default(self):
        store = ListStore(os.path.join(self.tmp, "l2.db"))
        bot = Bot(store, PriceData(DEMO))
        bot.handle("c", "חלב")
        self.assertIn("באיזו עיר", bot.handle("c", "איפה הכי זול"))
        self.assertIn("מעכשיו", bot.handle("c", "עיר ירושלים"))
        self.assertIn("🥇", bot.handle("c", "איפה הכי זול"))
        store.con.close()

    def test_real_export_from_parser_fixtures(self):
        from smartcart_parser import db as dbm
        from smartcart_parser.cli import main as parser_main
        from smartcart_parser.webexport import export_web
        dbp, web = os.path.join(self.tmp, "p.db"), os.path.join(self.tmp, "web")
        parser_main(["--db", dbp, "ingest", FX])
        con = dbm.connect(dbp)
        # the fixture's real '2 for 18' flour promotion ended 2026-12-13: keep it running here
        con.execute("UPDATE promotions SET end_at='2099-12-31T02:59:00' "
                    "WHERE chain_id='7290027600007' AND promotion_id='4700329'")
        con.commit()
        export_web(con, web, min_chains=1, log=lambda *a: None)
        con.close()
        store = ListStore(os.path.join(self.tmp, "l3.db"))
        bot = Bot(store, PriceData(web))
        self.assertIn("ירושלים", bot.handle("d", "עיר ירושלים"))
        bot.handle("d", "קמח")
        r = bot.handle("d", "איפה הכי זול")
        self.assertIn("שופרסל", r)
        self.assertIn("13.90", r)                   # one bag: '2 for 18' doesn't apply, regular price
        bot.handle("d", "נקה")
        bot.handle("d", "2 קמח")
        r = bot.handle("d", "איפה הכי זול")
        self.assertIn("18.00", r)                   # two bags: '2 for 18' 
        store.con.close()


class WebhookTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.store = ListStore(os.path.join(self.tmp, "l.db"), default_city="ירושלים (דמו)")
        bot = Bot(self.store, PriceData(DEMO))
        self.cfg = {"verify_token": "vt", "app_secret": "sec", "access_token": "tok", "phone_number_id": "123",
                    "allowed_numbers": ["050-111-1111"], "twilio_auth_token": "tw", "public_url": "https://x.test"}
        self.sent = []
        self.done = threading.Event()
        self._orig = (wa.meta_send, wa.meta_mark_read)

        def fake_send(to, body, token, pid, timeout=20):
            self.sent.append((to, body))
            self.done.set()
        wa.meta_send, wa.meta_mark_read = fake_send, lambda *a, **k: None
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(App(bot, self.cfg)))
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def tearDown(self):
        wa.meta_send, wa.meta_mark_read = self._orig
        self.httpd.shutdown()
        self.httpd.server_close()
        self.store.con.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _post(self, path, body, headers):
        req = urllib.request.Request(self.base + path, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, r.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode()

    def _meta_payload(self, phone, text, mid="wamid.1"):
        return json.dumps({"object": "whatsapp_business_account", "entry": [{"changes": [{"field": "messages", "value": {
            "contacts": [{"wa_id": phone, "profile": {"name": "Avi"}}],
            "messages": [{"id": mid, "from": phone, "type": "text", "text": {"body": text}}]}}]}]}).encode()

    def test_verify(self):
        with urllib.request.urlopen(self.base + "/webhook?hub.mode=subscribe&hub.verify_token=vt&hub.challenge=42") as r:
            self.assertEqual(r.read().decode(), "42")

    def test_meta_message_signed(self):
        body = self._meta_payload("972501111111", "תוסיף חלב")
        sig = "sha256=" + hmac.new(b"sec", body, hashlib.sha256).hexdigest()
        self.assertEqual(self._post("/webhook", body, {"X-Hub-Signature-256": sig})[0], 200)
        self.assertTrue(self.done.wait(5))
        self.assertEqual(self.sent[0][0], "972501111111")
        self.assertIn("חלב", self.sent[0][1])
        # same message id again is ignored
        self.done.clear()
        self._post("/webhook", body, {"X-Hub-Signature-256": sig})
        self.assertFalse(self.done.wait(0.5))

    def test_meta_bad_signature_and_unknown_number(self):
        body = self._meta_payload("972501111111", "חלב")
        self.assertEqual(self._post("/webhook", body, {"X-Hub-Signature-256": "sha256=00"})[0], 401)
        body = self._meta_payload("972509999999", "חלב", "wamid.2")
        sig = "sha256=" + hmac.new(b"sec", body, hashlib.sha256).hexdigest()
        self._post("/webhook", body, {"X-Hub-Signature-256": sig})
        self.assertFalse(self.done.wait(0.5))

    def test_twilio(self):
        params = {"From": "whatsapp:+972501111111", "Body": "רשימה", "MessageSid": "SM1"}
        s = "https://x.test/twilio" + "".join(k + params[k] for k in sorted(params))
        sig = base64.b64encode(hmac.new(b"tw", s.encode(), hashlib.sha1).digest()).decode()
        body = urllib.parse.urlencode(params).encode()
        st, xml = self._post("/twilio", body, {"X-Twilio-Signature": sig,
                                               "Content-Type": "application/x-www-form-urlencoded"})
        self.assertEqual(st, 200)
        self.assertIn("<Message>", xml)
        self.assertIn("הרשימה ריקה", xml)

    def test_simulator_and_list_api(self):
        st, out = self._post("/sim/send", json.dumps({"phone": "0501111111", "text": "ביצים"}).encode(),
                             {"Content-Type": "application/json"})
        self.assertIn("ביצים", json.loads(out)["reply"])
        code = self.store.list_for(norm_phone("0501111111"))["code"]
        with urllib.request.urlopen(self.base + "/api/list?code=" + code) as r:
            data = json.loads(r.read().decode())
        self.assertEqual(data["items"][0]["name"], "ביצים")


if __name__ == "__main__":
    unittest.main()
