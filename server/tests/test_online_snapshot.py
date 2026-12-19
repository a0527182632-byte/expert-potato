import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from smartcart_parser import cli, selfpoint


def product(i, price):
    return {"id": i, "localName": f"מוצר {i}", "branch": {"regularPrice": price, "isOutOfStock": False},
            "supervisions": [{"name": "בד\"צ העדה החרדית"}]}


class SnapshotTest(unittest.TestCase):
    def test_snapshot_then_load(self):
        store = selfpoint.STORES["mehadrin_online"]
        calls = []

        def fetch(url):
            calls.append(url)
            if "/products/" in url:              # detail call
                pid = int(url.split("/products/")[1].split("?")[0])
                return {"barcode": f"72900000{pid:05d}"}
            return {"total": 150, "products": [product(i, 5 + i) for i in range(150)]
                    if "from=0" in url else []}

        with tempfile.TemporaryDirectory() as d:
            cache = os.path.join(d, "bc.json")
            snap = selfpoint.snapshot(store, fetch, cache_path=cache, delay=0, log=lambda *a: None)
            self.assertEqual(snap["with_barcode"], 150)
            details = sum("/products/" in u for u in calls)
            calls.clear()
            selfpoint.snapshot(store, fetch, cache_path=cache, delay=0, log=lambda *a: None)
            self.assertEqual(sum("/products/" in u for u in calls), 0)   # cached
            self.assertEqual(details, 150)
            out = os.path.join(d, "mehadrin_online.json")
            with open(out, "w", encoding="utf-8") as fh:
                json.dump(snap, fh, ensure_ascii=False)
            db = os.path.join(d, "t.db")
            self.assertEqual(cli.main(["--db", db, "online-load", out]), 0)
            import sqlite3
            con = sqlite3.connect(db)
            n, = con.execute("SELECT COUNT(*) FROM prices WHERE chain_id='selfpoint:1520' "
                             "AND product_key LIKE '72900000%'").fetchone()
            con.close()
            self.assertEqual(n, 150)


if __name__ == "__main__":
    unittest.main()
