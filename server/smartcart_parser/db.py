"""SQLite storage for the normalized dataset.

Tables
  chains            one row per chain / online store
  stores            branches (physical and online)
  products          catalog keyed by product_key (= barcode, or 'chain:code' for internal codes)
  prices            current price per (chain, store, item_code), plus stock for online sources
  promotions        promotion header per (chain, store, promotion_id)
  promotion_items   items inside a promotion, with effective unit price
  product_kashrut   kashrut supervisions per product, by source (e.g. Mehadrin Online)
  ingested_files    which files were loaded, to skip repeats

View
  v_offers          price + best currently-active, non-club, non-coupon promo per row
"""
import json
import sqlite3
from datetime import datetime

from .chains import CHAIN_ALIASES, chain_name, is_kosher_focus

SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS chains (
  chain_id TEXT PRIMARY KEY,
  name TEXT,
  source TEXT,                 -- 'transparency' | 'selfpoint'
  kosher_focus INTEGER DEFAULT 0,
  website TEXT
);
CREATE TABLE IF NOT EXISTS stores (
  chain_id TEXT, store_id TEXT, sub_chain_id TEXT, sub_chain_name TEXT,
  name TEXT, address TEXT, city TEXT, city_code TEXT, zip_code TEXT,
  store_type TEXT, is_online INTEGER DEFAULT 0,
  PRIMARY KEY (chain_id, store_id)
);
CREATE TABLE IF NOT EXISTS products (
  product_key TEXT PRIMARY KEY,
  barcode TEXT,
  name TEXT, manufacturer TEXT, manufacture_country TEXT,
  unit_qty TEXT, quantity REAL, unit_of_measure TEXT, is_weighted INTEGER,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS prices (
  chain_id TEXT, store_id TEXT, item_code TEXT,
  product_key TEXT, item_name TEXT,
  price REAL, unit_of_measure_price REAL, is_weighted INTEGER,
  qty_in_package REAL, allow_discount INTEGER,
  in_stock INTEGER,            -- NULL for transparency files (no stock data), 0/1 for online stores
  sale_price REAL,             -- online stores: price after the site's own sale
  price_updated_at TEXT, file_name TEXT, loaded_at TEXT,
  PRIMARY KEY (chain_id, store_id, item_code)
);
CREATE INDEX IF NOT EXISTS ix_prices_product ON prices(product_key);
CREATE TABLE IF NOT EXISTS promotions (
  chain_id TEXT, store_id TEXT, promotion_id TEXT,
  description TEXT, start_at TEXT, end_at TEXT, updated_at TEXT,
  club_id TEXT, club_name TEXT, requires_club INTEGER, is_coupon INTEGER, is_gift INTEGER,
  allow_multiple_discounts INTEGER, redemption_limit REAL, min_purchase_amount REAL,
  remarks TEXT, format TEXT, file_name TEXT,
  PRIMARY KEY (chain_id, store_id, promotion_id)
);
CREATE TABLE IF NOT EXISTS promotion_items (
  chain_id TEXT, store_id TEXT, promotion_id TEXT, item_code TEXT, group_id TEXT,
  reward_type TEXT, min_qty REAL, max_qty REAL, discount_rate REAL,
  discounted_price REAL, discounted_price_per_mida REAL, unit_price REAL,
  is_gift_item INTEGER, min_purchase_amount REAL,
  PRIMARY KEY (chain_id, store_id, promotion_id, item_code, group_id)
);
CREATE INDEX IF NOT EXISTS ix_promo_items_item ON promotion_items(chain_id, store_id, item_code);
CREATE TABLE IF NOT EXISTS product_kashrut (
  product_key TEXT, source TEXT, supervision TEXT, tags TEXT,
  PRIMARY KEY (product_key, source, supervision)
);
CREATE TABLE IF NOT EXISTS ingested_files (
  file_name TEXT PRIMARY KEY, kind TEXT, chain_id TEXT, store_id TEXT, rows INTEGER, loaded_at TEXT
);

DROP VIEW IF EXISTS v_offers;
CREATE VIEW v_offers AS
SELECT p.chain_id, c.name AS chain_name, p.store_id, s.name AS store_name, s.city,
       p.product_key, p.item_code, p.item_name, p.price, p.sale_price, p.in_stock,
       (SELECT MIN(pi.unit_price) FROM promotion_items pi
          JOIN promotions pr ON pr.chain_id = pi.chain_id AND pr.store_id = pi.store_id
                            AND pr.promotion_id = pi.promotion_id
         WHERE pi.chain_id = p.chain_id AND pi.store_id = p.store_id AND pi.item_code = p.item_code
           AND pr.requires_club = 0 AND pr.is_coupon = 0 AND pi.is_gift_item = 0
           AND pi.unit_price > 0
           AND (pr.start_at IS NULL OR pr.start_at <= strftime('%Y-%m-%dT%H:%M:%S','now','localtime'))
           AND (pr.end_at   IS NULL OR pr.end_at   >= strftime('%Y-%m-%dT%H:%M:%S','now','localtime'))
       ) AS promo_unit_price,
       c.kosher_focus
FROM prices p
LEFT JOIN chains c ON c.chain_id = p.chain_id
LEFT JOIN stores s ON s.chain_id = p.chain_id AND s.store_id = p.store_id;
"""


def connect(path):
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    _drop_old_chain_ids(con)
    return con


def _drop_old_chain_ids(con):
    """Rows saved under a chain id that is now folded into another one (CHAIN_ALIASES) or is
    junk (all zeros): the next files bring them back under the right id (19.12.2026)."""
    old = list(CHAIN_ALIASES) + ["0000000000000"]
    marks = ",".join("?" * len(old))
    if not con.execute(f"SELECT 1 FROM prices WHERE chain_id IN ({marks}) LIMIT 1", old).fetchone() \
            and not con.execute(f"SELECT 1 FROM stores WHERE chain_id IN ({marks}) LIMIT 1", old).fetchone():
        return
    for table in ("prices", "promotions", "promotion_items", "stores", "chains"):
        con.execute(f"DELETE FROM {table} WHERE chain_id IN ({marks})", old)
    # let today's files of those ids load again (now under the right id)
    con.execute(f"DELETE FROM ingested_files WHERE chain_id IN ({marks})", old)
    con.commit()


def _now():
    return datetime.now().isoformat(timespec="seconds")


def product_key(chain_id, item_code, is_barcode):
    return item_code if is_barcode else f"{chain_id}:{item_code}"


def upsert_chain(con, chain_id, name=None, source="transparency", kosher_focus=None, website=None):
    con.execute(
        """INSERT INTO chains(chain_id, name, source, kosher_focus, website) VALUES (?,?,?,?,?)
           ON CONFLICT(chain_id) DO UPDATE SET
             name=COALESCE(excluded.name, chains.name),
             kosher_focus=MAX(chains.kosher_focus, excluded.kosher_focus),
             website=COALESCE(excluded.website, chains.website)""",
        (chain_id, name or chain_name(chain_id), source,
         int(kosher_focus if kosher_focus is not None else is_kosher_focus(chain_id)), website),
    )


def load_stores(con, rows):
    n = 0
    for r in rows:
        upsert_chain(con, r["chain_id"], r.get("chain_name"))
        con.execute(
            """INSERT OR REPLACE INTO stores(chain_id, store_id, sub_chain_id, sub_chain_name, name, address,
               city, city_code, zip_code, store_type, is_online) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (r["chain_id"], r["store_id"], r.get("sub_chain_id"), r.get("sub_chain_name"), r.get("name"),
             r.get("address"), r.get("city"), r.get("city_code"), r.get("zip_code"), r.get("store_type"),
             int(r.get("is_online") or r.get("store_type") == "2")),
        )
        n += 1
    return n


def load_prices(con, rows, file_name=None, replace_store=True):
    """Load one price file. A *Full* file replaces that store's previous prices."""
    n = 0
    now = _now()
    cleared = set()
    for r in rows:
        key = (r["chain_id"], r["store_id"])
        if replace_store and key not in cleared:
            con.execute("DELETE FROM prices WHERE chain_id=? AND store_id=? AND in_stock IS NULL", key)
            upsert_chain(con, r["chain_id"])
            cleared.add(key)
        pk = product_key(r["chain_id"], r["item_code"], r.get("is_barcode", True))
        con.execute(
            """INSERT INTO products(product_key, barcode, name, manufacturer, manufacture_country, unit_qty,
                 quantity, unit_of_measure, is_weighted, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(product_key) DO UPDATE SET
                 name=COALESCE(products.name, excluded.name),
                 manufacturer=COALESCE(NULLIF(products.manufacturer,''), excluded.manufacturer),
                 quantity=COALESCE(products.quantity, excluded.quantity),
                 unit_qty=COALESCE(products.unit_qty, excluded.unit_qty),
                 unit_of_measure=COALESCE(products.unit_of_measure, excluded.unit_of_measure),
                 updated_at=excluded.updated_at""",
            (pk, r["item_code"] if r.get("is_barcode", True) else None, r.get("name"), r.get("manufacturer"),
             r.get("manufacture_country"), r.get("unit_qty"), r.get("quantity"), r.get("unit_of_measure"),
             None if r.get("is_weighted") is None else int(r["is_weighted"]), now),
        )
        con.execute(
            """INSERT OR REPLACE INTO prices(chain_id, store_id, item_code, product_key, item_name, price,
                 unit_of_measure_price, is_weighted, qty_in_package, allow_discount, in_stock, sale_price,
                 price_updated_at, file_name, loaded_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (r["chain_id"], r["store_id"], r["item_code"], pk, r.get("name"), r.get("price"),
             r.get("unit_of_measure_price"), None if r.get("is_weighted") is None else int(r["is_weighted"]),
             r.get("qty_in_package"), None if r.get("allow_discount") is None else int(r["allow_discount"]),
             r.get("in_stock"), r.get("sale_price"), r.get("price_updated_at"), file_name, now),
        )
        n += 1
    return n


def load_promos(con, promos, file_name=None, replace_store=True):
    n = 0
    cleared = set()
    for p in promos:
        key = (p["chain_id"], p["store_id"])
        if replace_store and key not in cleared:
            con.execute("DELETE FROM promotion_items WHERE chain_id=? AND store_id=?", key)
            con.execute("DELETE FROM promotions WHERE chain_id=? AND store_id=?", key)
            upsert_chain(con, p["chain_id"])
            cleared.add(key)
        con.execute(
            """INSERT OR REPLACE INTO promotions(chain_id, store_id, promotion_id, description, start_at, end_at,
                 updated_at, club_id, club_name, requires_club, is_coupon, is_gift, allow_multiple_discounts,
                 redemption_limit, min_purchase_amount, remarks, format, file_name)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (p["chain_id"], p["store_id"], p["promotion_id"], p.get("description"), p.get("start_at"),
             p.get("end_at"), p.get("updated_at"), p.get("club_id"), p.get("club_name"),
             int(bool(p.get("requires_club"))), int(bool(p.get("is_coupon"))), int(bool(p.get("is_gift"))),
             None if p.get("allow_multiple_discounts") is None else int(p["allow_multiple_discounts"]),
             p.get("redemption_limit"), p.get("min_purchase_amount"), p.get("remarks"), p.get("format"), file_name),
        )
        for it in p["items"]:
            con.execute(
                """INSERT OR REPLACE INTO promotion_items(chain_id, store_id, promotion_id, item_code, group_id,
                     reward_type, min_qty, max_qty, discount_rate, discounted_price, discounted_price_per_mida,
                     unit_price, is_gift_item, min_purchase_amount) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (p["chain_id"], p["store_id"], p["promotion_id"], it["item_code"], it.get("group_id") or "",
                 it.get("reward_type"), it.get("min_qty"), it.get("max_qty"), it.get("discount_rate"),
                 it.get("discounted_price"), it.get("discounted_price_per_mida"), it.get("unit_price"),
                 int(bool(it.get("is_gift_item"))), it.get("min_purchase_amount")),
            )
        n += 1
    return n


def load_kashrut(con, product_key_, source, supervisions, tags=None):
    tags_json = json.dumps(tags or [], ensure_ascii=False)
    for sup in supervisions or [None]:
        con.execute(
            "INSERT OR REPLACE INTO product_kashrut(product_key, source, supervision, tags) VALUES (?,?,?,?)",
            (product_key_, source, sup or "", tags_json),
        )


def mark_file(con, file_name, kind, chain_id, store_id, rows):
    con.execute("INSERT OR REPLACE INTO ingested_files VALUES (?,?,?,?,?,?)",
                (file_name, kind, chain_id, store_id, rows, _now()))


def already_loaded(con, file_name):
    return con.execute("SELECT 1 FROM ingested_files WHERE file_name=?", (file_name,)).fetchone() is not None


def export_json(con, out_path, barcodes=None):
    """Write a compact JSON the prototype / Google Sheet can read.

    {
      "generated_at": ..., "chains": [...], "stores": [...],
      "products": {barcode: {name, manufacturer, kashrut: [...]}},
      "offers": [{barcode, chain_id, store_id, price, promo_unit_price, sale_price, in_stock}]
    }
    """
    where, args = "", []
    if barcodes:
        where = "WHERE product_key IN (%s)" % ",".join("?" * len(barcodes))
        args = list(barcodes)
    products = {}
    for r in con.execute(f"SELECT * FROM products {where}", args):
        products[r["product_key"]] = {
            "barcode": r["barcode"], "name": r["name"], "manufacturer": r["manufacturer"],
            "quantity": r["quantity"], "unit_qty": r["unit_qty"], "is_weighted": r["is_weighted"],
            "kashrut": [],
        }
    for r in con.execute("SELECT * FROM product_kashrut"):
        if r["product_key"] in products and r["supervision"]:
            products[r["product_key"]]["kashrut"].append({"source": r["source"], "supervision": r["supervision"]})
    offers = [
        {k: r[k] for k in ("product_key", "chain_id", "store_id", "price", "promo_unit_price", "sale_price", "in_stock")}
        for r in con.execute(f"SELECT * FROM v_offers {where}", args)
    ]
    data = {
        "generated_at": _now(),
        "chains": [dict(r) for r in con.execute("SELECT * FROM chains ORDER BY name")],
        "stores": [dict(r) for r in con.execute("SELECT * FROM stores ORDER BY chain_id, store_id")],
        "products": products,
        "offers": offers,
    }
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
    return data
