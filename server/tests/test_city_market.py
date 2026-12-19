import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from smartcart_parser import db as dbm
from smartcart_parser.parsers import parse_prices, parse_stores

STORES = """<?xml version="1.0" encoding="utf-8"?>
<Root><ChainID>7290058266241</ChainID><ChainName>סיטי מרקט חברה ראשית</ChainName>
<SubChains><SubChain><SubChainID>000</SubChainID><Stores>
<Store><StoreID>013</StoreID><StoreName>בן גוריון</StoreName><Address>בן גוריון 4</Address><City>8300</City></Store>
<Store><StoreID>013</StoreID><StoreName>ראשל"צ בן גוריון</StoreName><Address>unknown</Address><City>0</City></Store>
<Store><StoreID>009</StoreID><StoreName>איפוס ספירות מלאי</StoreName><Address>unknown</Address><City>0</City></Store>
<Store><StoreID>059</StoreID><StoreName>סיטי מרקט כרמי גת</StoreName><Address>שדרות לכיש 181</Address><City>0</City></Store>
</Stores></SubChain></SubChains></Root>""".encode()

PRICES = """<?xml version="1.0" encoding="utf-8"?>
<Root><ChainId>{chain}</ChainId><SubChainId>000</SubChainId><StoreId>010</StoreId>
<Items><Item><ItemCode>7290000000001</ItemCode><ItemType>1</ItemType><ItemName>חלב</ItemName>
<ItemPrice>6.50</ItemPrice></Item></Items></Root>"""


class CityMarketTest(unittest.TestCase):
    def test_stores_best_record_and_city(self):
        rows = {r["store_id"]: r for r in parse_stores(STORES, "Stores7290058266241-000-20261219-030540.xml")}
        self.assertEqual(rows["13"]["address"], "בן גוריון 4")
        self.assertEqual(rows["13"]["chain_name"], "סיטי מרקט")
        self.assertEqual(rows["59"]["city"], "קריית גת")

    def test_alias_and_zero_chain(self):
        p = list(parse_prices(PRICES.format(chain="7290058288090").encode(),
                              "PriceFull7290058288090-000-010-20261219-030511.xml"))
        self.assertEqual(p[0]["chain_id"], "7290058266241")
        z = list(parse_prices(PRICES.format(chain="0000000000000").encode(),
                              "PriceFull0000000000000-029-202612190028.xml"))
        self.assertEqual(z, [])

    def test_old_ids_dropped(self):
        con = dbm.connect(":memory:")
        con.execute("INSERT INTO stores(chain_id, store_id) VALUES ('7290058288090','10')")
        con.execute("INSERT INTO ingested_files(file_name, chain_id) VALUES ('x','7290058288090')")
        dbm._drop_old_chain_ids(con)
        self.assertIsNone(con.execute("SELECT 1 FROM stores").fetchone())
        self.assertIsNone(con.execute("SELECT 1 FROM ingested_files").fetchone())


if __name__ == "__main__":
    unittest.main()
