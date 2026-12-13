"""Run: python -m unittest discover -s tests   (from the smartcart-parser folder)"""
import gzip
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from smartcart_parser import parse_prices, parse_promos, parse_stores, file_info  # noqa: E402
from smartcart_parser import db as dbm, selfpoint  # noqa: E402
from smartcart_parser.cli import main  # noqa: E402
from smartcart_parser.parsers import effective_unit_price  # noqa: E402

FX = os.path.join(HERE, "fixtures")


def fx(*p):
    return os.path.join(FX, *p)


class RealFilesTest(unittest.TestCase):
    """Fixtures trimmed from files the chains published on 2026-12-01."""

    def test_shufersal_prices(self):
        rows = list(parse_prices(fx("PriceFull7290027600007-001-002-20261201-030000.xml")))
        self.assertEqual(len(rows), 7)
        flour = next(r for r in rows if r["item_code"] == "8033020444501")
        self.assertEqual(flour["price"], 13.90)
        self.assertEqual(flour["store_id"], "2")
        self.assertTrue(flour["is_barcode"])
        cheese = next(r for r in rows if r["item_code"] == "5711953103285")
        self.assertTrue(cheese["is_weighted"])
        self.assertEqual(cheese["price_updated_at"], "2024-12-11T10:00:00")

    def test_shufersal_promos_unified_format(self):
        promos = {p["promotion_id"]: p for p in parse_promos(fx("PromoFull7290027600007-001-002-20261201-030000.xml"))}
        self.assertEqual(len(promos), 6)
        two_for_18 = promos["4700329"]
        self.assertEqual(len(two_for_18["items"]), 2)
        self.assertAlmostEqual(two_for_18["items"][0]["unit_price"], 9.0)
        self.assertEqual(promos["4700661"]["items"][0]["unit_price"], 9.95)
        self.assertEqual(promos["4700666"]["items"][0]["unit_price"], 9.90)
        gift = promos["3732861"]["items"][0]
        self.assertTrue(gift["is_gift_item"])
        self.assertTrue(promos["3732861"]["is_coupon"])
        cart_coupon = promos["2553848"]
        self.assertEqual(cart_coupon["items"], [])          # ItemCode 0000000000000 = whole cart
        self.assertEqual(cart_coupon["min_purchase_amount"], 50.0)
        self.assertEqual(two_for_18["club_id"], "0")
        self.assertEqual(two_for_18["club_name"], "כלל הלקוחות")
        self.assertEqual(two_for_18["end_at"], "2026-12-13T02:59:00")

    def test_shufersal_stores_city_codes(self):
        stores = list(parse_stores(fx("Stores7290027600007-000-20261201-020.xml")))
        self.assertEqual(len(stores), 3)
        jlm = next(s for s in stores if s["store_id"] == "2")
        self.assertEqual(jlm["city"], "ירושלים")
        self.assertEqual(jlm["city_code"], "3000")
        self.assertEqual(jlm["sub_chain_name"], "שופרסל שלי")

    def test_carrefour_utf16_stores_and_club(self):
        stores = list(parse_stores(fx("Stores7290055700007-000-20261201-000100.xml")))
        self.assertEqual([s["store_id"] for s in stores], ["2", "9"])
        self.assertEqual(stores[1]["city"], "רעננה")
        promos = {p["promotion_id"]: p for p in parse_promos(fx("PromoFull7290055700007-001-422-20261201-132039.xml"))}
        club = promos["0011460809"]
        self.assertTrue(club["requires_club"])
        self.assertEqual(club["club_name"], "מועדון קרפור אשראי")
        self.assertEqual(club["items"][0]["unit_price"], 135.20)

    def test_carrefour_store_id_mismatch_uses_filename(self):
        rows = list(parse_prices(fx("PriceFull7290055700007-001-422-20261201-132002.xml")))
        self.assertTrue(all(r["store_id"] == "422" for r in rows))
        self.assertEqual(rows[0]["store_id_in_file"], "219")

    def test_victory_internal_codes_and_text_city(self):
        rows = list(parse_prices(fx("PriceFull7290696200003-001-097-20261201-051747.xml")))
        self.assertEqual(rows[0]["item_code"], "79")
        self.assertFalse(rows[0]["is_barcode"])
        stores = list(parse_stores(fx("Stores7290696200003-000-20261201060100-060100.xml")))
        self.assertEqual(stores[0]["city"], "גן יבנה")
        self.assertEqual(stores[0]["sub_chain_id"], "1")
        self.assertEqual(stores[0]["zip_code"], "7080000")

    def test_hazi_hinam_bundle(self):
        promo = next(parse_promos(fx("PromoFull7290700100008-000-103-20261201-132320.xml")))
        item = promo["items"][0]
        self.assertEqual(item["min_qty"], 24)
        self.assertAlmostEqual(item["unit_price"], 2.5208, places=3)
        price = next(parse_prices(fx("PriceFull7290700100008-000-103-20261201-132306.xml")))
        self.assertIsNone(price["quantity"])
        self.assertEqual(price["price"], 69.60)


class LegacyFormatsTest(unittest.TestCase):
    """Older layouts (synthetic values) that some chains or archives still use."""

    def test_legacy_promo_level_fields(self):
        promos = {p["promotion_id"]: p for p in parse_promos(fx("legacy", "PromoFull7290058140886-001-039-20261201-0600.xml"))}
        bamba = promos["90001"]
        self.assertEqual(bamba["format"], "legacy")
        self.assertAlmostEqual(bamba["items"][0]["unit_price"], 3.3333, places=3)
        self.assertEqual(bamba["start_at"], "2026-11-28T00:00:00")
        self.assertTrue(promos["90002"]["requires_club"])

    def test_cp1255_with_wrong_declaration(self):
        rows = list(parse_prices(fx("legacy", "PriceFull7290058160839-001-012-20261201-0500.xml")))
        self.assertEqual(rows[0]["name"], "חלב טרי 3% מהדרין")
        self.assertEqual(rows[0]["price"], 6.90)
        self.assertFalse(rows[0]["is_weighted"])   # <blsWeighted> typo variant

    def test_uppercase_namespaced_stores(self):
        stores = list(parse_stores(fx("legacy", "Stores7290027600007-000-202401010201.xml")))
        self.assertEqual(stores[0]["name"], 'שלי ת"א- בן יהודה')
        self.assertEqual(stores[0]["chain_id"], "7290027600007")

    def test_gzip_input(self):
        src = fx("PriceFull7290027600007-001-002-20261201-030000.xml")
        with open(src, "rb") as fh:
            data = gzip.compress(fh.read())
        rows = list(parse_prices(data, file_name="PriceFull7290027600007-001-002-20261201-030000.gz"))
        self.assertEqual(len(rows), 7)


class UnitPriceTest(unittest.TestCase):
    def test_rules(self):
        self.assertEqual(effective_unit_price(18.0, 2.0), 9.0)
        self.assertEqual(effective_unit_price(9.9, 1.0), 9.9)
        self.assertEqual(effective_unit_price(0.0, 2.0, 100), 0.0)
        self.assertIsNone(effective_unit_price(0.0, 1.0, None))
        self.assertIsNone(effective_unit_price(None, 1.0))


class SelfPointTest(unittest.TestCase):
    def test_normalize(self):
        with open(fx("selfpoint", "mehadrin_products_page.json"), encoding="utf-8") as fh:
            page = json.load(fh)
        store = selfpoint.STORES["mehadrin_online"]
        row, k = selfpoint.normalize_product(page["products"][0], store)
        self.assertEqual(row["price"], 19.9)
        self.assertEqual(row["in_stock"], 1)
        self.assertEqual(k["supervisions"], ["בעלזא"])
        self.assertIn("נטול גלוטן", k["tags"])
        self.assertFalse(row["is_barcode"])          # list endpoint has no barcode
        row2, _ = selfpoint.normalize_product(page["products"][1], store)
        self.assertEqual(row2["in_stock"], 0)
        row3, _ = selfpoint.normalize_product(page["products"][2], store)
        self.assertEqual(row3["sale_price"], 71.91)

    def test_lookup_barcodes_resolves_via_detail(self):
        with open(fx("selfpoint", "mehadrin_products_page.json"), encoding="utf-8") as fh:
            page = json.load(fh)
        with open(fx("selfpoint", "product_detail_18438293.json"), encoding="utf-8") as fh:
            detail = json.load(fh)
        calls = []

        def fake_fetch(url):
            calls.append(url)
            if "/products/18438293" in url:
                return detail
            return {"total": 1, "products": [page["products"][0]]}

        store = selfpoint.STORES["mehadrin_online"]
        found = selfpoint.lookup_barcodes(store, ["7290018677636", "7290004131074"], fake_fetch, delay=0)
        self.assertIn("7290018677636", found)
        self.assertEqual(len(calls), 2)


class EndToEndTest(unittest.TestCase):
    def test_ingest_online_export_compare(self):
        tmp = tempfile.mkdtemp()
        try:
            dbp = os.path.join(tmp, "t.db")
            self.assertEqual(main(["--db", dbp, "ingest", FX]), 0)
            con = dbm.connect(dbp)
            # v_offers only counts promotions running now, and the real flour promotion in the
            # fixture ended on 2026-12-13, so keep it running here to stay independent of today's date.
            con.execute("UPDATE promotions SET end_at='2099-12-31T02:59:00' "
                        "WHERE chain_id='7290027600007' AND promotion_id='4700329'")
            con.commit()
            # Shufersal flour: list 13.90, '2 for 18' -> 9.00
            r = con.execute("SELECT price, promo_unit_price, store_name, city FROM v_offers "
                            "WHERE chain_id='7290027600007' AND item_code='8033020444501'").fetchone()
            self.assertEqual((r["price"], r["promo_unit_price"]), (13.90, 9.0))
            self.assertEqual(r["city"], "ירושלים")
            # gift coupon must not count as a price
            r = con.execute("SELECT promo_unit_price FROM v_offers WHERE item_code='7290002026402'").fetchone()
            self.assertIsNone(r["promo_unit_price"])
            # club-only promo ignored in v_offers
            r = con.execute("SELECT promo_unit_price FROM v_offers WHERE item_code='7290109407098'").fetchone()
            self.assertIsNone(r["promo_unit_price"])
            # milk is in two chains (legacy fixtures)
            n = con.execute("SELECT COUNT(*) FROM v_offers WHERE product_key='7290004131074'").fetchone()[0]
            self.assertEqual(n, 2)
            # re-ingesting skips files already loaded
            before = con.execute("SELECT COUNT(*) FROM ingested_files").fetchone()[0]
            main(["--db", dbp, "ingest", FX])
            self.assertEqual(con.execute("SELECT COUNT(*) FROM ingested_files").fetchone()[0], before)

            # kosher online store from fixture JSON
            with open(fx("selfpoint", "mehadrin_products_page.json"), encoding="utf-8") as fh:
                page = json.load(fh)
            store = selfpoint.STORES["mehadrin_online"]
            selfpoint.load_into_db(con, store, page["products"], dbm)
            con.commit()
            r = con.execute("SELECT price, in_stock, chain_name, kosher_focus FROM v_offers "
                            "WHERE chain_id='selfpoint:1520' AND product_key='7290004131074'").fetchone()
            self.assertEqual((r["price"], r["in_stock"], r["kosher_focus"]), (7.28, 1, 1))
            self.assertEqual(r["chain_name"], "מהדרין אונליין")
            sup = con.execute("SELECT supervision FROM product_kashrut WHERE product_key='7290004131074'").fetchone()
            self.assertEqual(sup[0], "ועדת מהדרין פסח")

            out = os.path.join(tmp, "out.json")
            main(["--db", dbp, "export", "--out", out])
            with open(out, encoding="utf-8") as fh:
                data = json.load(fh)
            self.assertIn("7290004131074", data["products"])
            self.assertEqual(data["products"]["7290004131074"]["kashrut"][0]["supervision"], "ועדת מהדרין פסח")
            self.assertTrue(any(o["chain_id"] == "selfpoint:1520" for o in data["offers"]))
            self.assertEqual(main(["--db", dbp, "compare", "7290004131074"]), 0)

            # compact per-city export for the web page
            web = os.path.join(tmp, "web")
            main(["--db", dbp, "export-web", "--out", web, "--min-chains", "1"])
            with open(os.path.join(web, "index.json"), encoding="utf-8") as fh:
                idx = json.load(fh)
            jer = next(c for c in idx["cities"] if c["city"] == "ירושלים")
            with open(os.path.join(web, jer["file"]), encoding="utf-8") as fh:
                city = json.load(fh)
            names = [c["name"] for c in city["chains"]]
            i = next(k for k, p in enumerate(city["products"]) if p[0] == "7290004131074")
            self.assertEqual(city["products"][i][5], 2)            # mehadrin level from supervision
            meh = city["prices"][i][names.index("מהדרין אונליין")]
            self.assertEqual((meh[0], meh[2]), (7.28, 1))           # price, real stock
            shuf = [r[names.index("שופרסל")] for r in city["prices"] if r[names.index("שופרסל")]]
            self.assertTrue(shuf and all(r[2] is None for r in shuf))  # no stock data in chain files
            # SC-02: each chain carries the date of its reference branch's official price file
            shufc = city["chains"][names.index("שופרסל")]
            self.assertEqual(shufc["date"], "2026-12-01")           # from PriceFull...-20261201-...
        finally:
            shutil.rmtree(tmp)


if __name__ == "__main__":
    unittest.main()


class ExactDealsTest(unittest.TestCase):
    """Deals exactly as the official files say (2026-12-03, checked against Victory online store 097)."""

    def test_best_deal(self):
        from smartcart_parser.webexport import best_deal, cell
        self.assertEqual(best_deal(24.9, [("tot", 3, 45.0, None)]), (3, 45.0, None))        # 3 ב-45
        self.assertEqual(best_deal(24.9, [("gift", 2, 1, None)]), (3, 49.8, None))          # 2+1
        self.assertEqual(best_deal(12.9, [("gift", 1, 1, None)]), (2, 12.9, None))          # 1+1
        self.assertEqual(best_deal(87.0, [("tot", 0.25, 20.0, None)]), (0.25, 20.0, None))  # 20 ש"ח ל-250 גרם
        self.assertIsNone(best_deal(10.0, [("tot", 2, 25.0, None)]))                        # not cheaper
        self.assertEqual(best_deal(10.0, [("tot", 2, 18.0, None)], sale_price=8.5), (1, 8.5, None))
        # single-unit deal -> 2nd value; multi-unit deal -> qty + total, never as a single-unit price
        self.assertEqual(cell(23.9, (1, 15.9, None), None, 3, 23.9, 23.9), [23.9, 15.9, None, 3])
        self.assertEqual(cell(24.9, (3, 45.0, None), None, 1, 24.9, 24.9), [24.9, None, None, 1, 3, 45.0, None, 0])
        self.assertEqual(cell(5.0, None, None, 3, 4.5, 5.0), [5.0, None, None, 3, None, None, None, 1])
