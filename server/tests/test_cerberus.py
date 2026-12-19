import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from smartcart_parser.cerberus_web import pick_latest


class PickLatestTest(unittest.TestCase):
    def test_today_locked_older_and_folders(self):
        names = [
            "PriceFull7290103152017-001-034-20261218-140501.gz",     # yesterday, store 34
            "PriceFull7290103152017-001-034-20261218-110501.gz",
            "PriceFull7290103152017-001-034-20261219-080003.gz.locked",  # encrypted on the portal
            "PriceFull7290103152017-001-035-20261219-080003.gz",     # today, store 35
            "PriceFull7290103152017-001-035-20261219-110003.gz",
            "PriceFull7290103152017-001-036-20261201-080003.gz",     # too old
            "Yuda/PriceFull7290058177776-001-201-20261219-070016.gz",  # in a sub-folder
            "Stores7290103152017-000-20261218-080500.xml.locked",
        ]
        self.assertEqual(pick_latest(names, "20261219"), [
            "PriceFull7290103152017-001-034-20261218-140501.gz",
            "PriceFull7290103152017-001-035-20261219-110003.gz",
            "Yuda/PriceFull7290058177776-001-201-20261219-070016.gz",
        ])


if __name__ == "__main__":
    unittest.main()
