"""Shared shopping lists for the WhatsApp bot (SQLite, standard library only).

A list belongs to a household. Every phone number is a member of exactly one
list; family members join the same list with a short code ("הצטרף ABC123"),
so whatever one of them adds, the others see.

Tables
  lists    id, code (6 chars, for joining), city (for price comparison), created_at
  members  phone -> list_id, name
  items    one row per product on a list (name as typed, quantity, unit,
           matched barcode + product name from the price data)
"""
import random
import sqlite3
import string
import threading
from datetime import datetime

SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS lists (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  code TEXT UNIQUE,
  city TEXT,
  created_at TEXT
);
CREATE TABLE IF NOT EXISTS members (
  phone TEXT PRIMARY KEY,
  list_id INTEGER,
  name TEXT,
  joined_at TEXT
);
CREATE TABLE IF NOT EXISTS items (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  list_id INTEGER,
  name TEXT,
  qty REAL DEFAULT 1,
  unit TEXT,                 -- NULL = units, 'kg' = kilograms
  barcode TEXT,
  product_name TEXT,
  added_by TEXT,
  added_at TEXT
);
CREATE INDEX IF NOT EXISTS ix_items_list ON items(list_id);
CREATE TABLE IF NOT EXISTS app_links (      -- list -> SmartCart app account (Firebase uid)
  list_id INTEGER PRIMARY KEY,
  uid TEXT,
  linked_at TEXT
);
CREATE TABLE IF NOT EXISTS chat (           -- recent messages, so the AI understands "and two more of those"
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  phone TEXT,
  role TEXT,
  text TEXT,
  at REAL
);
CREATE INDEX IF NOT EXISTS ix_chat_phone ON chat(phone, id);
"""

CODE_CHARS = "".join(c for c in string.ascii_uppercase + string.digits if c not in "O0I1")


def _now():
    return datetime.now().isoformat(timespec="seconds")


class ListStore:
    def __init__(self, path, default_city=None):
        self.con = sqlite3.connect(path, check_same_thread=False)
        self.con.row_factory = sqlite3.Row
        self.con.executescript(SCHEMA)
        self.lock = threading.RLock()
        self.default_city = default_city

    # ---- lists and members -------------------------------------------------
    def list_for(self, phone, name=None):
        """Return the list row of this phone, creating a private list on first contact."""
        with self.lock:
            m = self.con.execute("SELECT list_id FROM members WHERE phone=?", (phone,)).fetchone()
            if m:
                if name:
                    self.con.execute("UPDATE members SET name=COALESCE(name, ?) WHERE phone=?", (name, phone))
                    self.con.commit()
                return self.get_list(m["list_id"])
            list_id = self._new_list()
            self.con.execute("INSERT INTO members(phone, list_id, name, joined_at) VALUES (?,?,?,?)",
                             (phone, list_id, name, _now()))
            self.con.commit()
            return self.get_list(list_id)

    def _new_list(self):
        while True:
            code = "".join(random.choice(CODE_CHARS) for _ in range(6))
            if not self.con.execute("SELECT 1 FROM lists WHERE code=?", (code,)).fetchone():
                break
        cur = self.con.execute("INSERT INTO lists(code, city, created_at) VALUES (?,?,?)",
                               (code, self.default_city, _now()))
        return cur.lastrowid

    def get_list(self, list_id):
        return self.con.execute("SELECT * FROM lists WHERE id=?", (list_id,)).fetchone()

    def list_by_code(self, code):
        return self.con.execute("SELECT * FROM lists WHERE code=?", ((code or "").strip().upper(),)).fetchone()

    def join(self, phone, code):
        """Move a phone to the list with this code. Returns the list row or None."""
        with self.lock:
            target = self.list_by_code(code)
            if not target:
                return None
            self.list_for(phone)
            self.con.execute("UPDATE members SET list_id=? WHERE phone=?", (target["id"], phone))
            self.con.commit()
            return target

    def members(self, list_id):
        return [dict(r) for r in self.con.execute("SELECT phone, name FROM members WHERE list_id=?", (list_id,))]

    def set_city(self, list_id, city):
        with self.lock:
            self.con.execute("UPDATE lists SET city=? WHERE id=?", (city, list_id))
            self.con.commit()

    # ---- items -------------------------------------------------------------
    def items(self, list_id):
        return [dict(r) for r in self.con.execute("SELECT * FROM items WHERE list_id=? ORDER BY id", (list_id,))]

    def add(self, list_id, name, qty=1, unit=None, barcode=None, product_name=None, added_by=None):
        """Add an item, or raise the quantity if the same item is already on the list.
        Returns (item, merged)."""
        with self.lock:
            existing = self.find(list_id, name)
            if existing:
                new_qty = (existing["qty"] or 1) + (qty or 1)
                self.con.execute("UPDATE items SET qty=?, unit=COALESCE(?, unit) WHERE id=?",
                                 (new_qty, unit, existing["id"]))
                self.con.commit()
                existing.update(qty=new_qty, unit=unit or existing["unit"])
                return existing, True
            cur = self.con.execute(
                "INSERT INTO items(list_id, name, qty, unit, barcode, product_name, added_by, added_at) "
                "VALUES (?,?,?,?,?,?,?,?)", (list_id, name, qty or 1, unit, barcode, product_name, added_by, _now()))
            self.con.commit()
            return dict(self.con.execute("SELECT * FROM items WHERE id=?", (cur.lastrowid,)).fetchone()), False

    def find(self, list_id, name):
        """Find an item on the list by what the user typed (ignores ה/את prefixes, plural-ish endings)."""
        want = _key(name)
        if not want:
            return None
        rows = self.items(list_id)
        for r in rows:
            if _key(r["name"]) == want:
                return r
        for r in rows:            # "חלב" matches "חלב 3%" and the other way round
            k = _key(r["name"])
            if k.startswith(want + " ") or want.startswith(k + " "):
                return r
        for r in rows:
            if want in _key(r["name"]) or (r["product_name"] and want in _key(r["product_name"])):
                return r
        return None

    def remove(self, list_id, item_id):
        with self.lock:
            self.con.execute("DELETE FROM items WHERE id=? AND list_id=?", (item_id, list_id))
            self.con.commit()

    def set_qty(self, item_id, qty):
        with self.lock:
            self.con.execute("UPDATE items SET qty=? WHERE id=?", (qty, item_id))
            self.con.commit()

    def clear(self, list_id):
        with self.lock:
            n = self.con.execute("DELETE FROM items WHERE list_id=?", (list_id,)).rowcount
            self.con.commit()
            return n


    # ---- app account link ----------------------------------------------------
    def app_uid(self, list_id):
        r = self.con.execute("SELECT uid FROM app_links WHERE list_id=?", (list_id,)).fetchone()
        return r["uid"] if r else None

    def link_app(self, list_id, uid):
        with self.lock:
            self.con.execute("INSERT OR REPLACE INTO app_links(list_id, uid, linked_at) VALUES (?,?,?)",
                             (list_id, uid, _now()))
            self.con.commit()

    def unlink_app(self, list_id):
        with self.lock:
            n = self.con.execute("DELETE FROM app_links WHERE list_id=?", (list_id,)).rowcount
            self.con.commit()
            return n

    # ---- conversation memory -------------------------------------------------
    def remember(self, phone, role, text):
        import time
        with self.lock:
            self.con.execute("INSERT INTO chat(phone, role, text, at) VALUES (?,?,?,?)",
                             (phone, role, text, time.time()))
            self.con.execute("DELETE FROM chat WHERE phone=? AND id NOT IN "
                             "(SELECT id FROM chat WHERE phone=? ORDER BY id DESC LIMIT 40)", (phone, phone))
            self.con.commit()

    def recent(self, phone, limit=10, max_age=6 * 3600):
        """Last messages of this phone (oldest first), only from the last few hours."""
        import time
        rows = self.con.execute("SELECT role, text FROM chat WHERE phone=? AND at>? ORDER BY id DESC LIMIT ?",
                                (phone, time.time() - max_age, limit)).fetchall()
        return [dict(r) for r in reversed(rows)]

    def forget(self, phone):
        with self.lock:
            self.con.execute("DELETE FROM chat WHERE phone=?", (phone,))
            self.con.commit()


def _key(text):
    """Normalized comparison key: strip 'את', the definite article and final-letter variants."""
    words = []
    for w in (text or "").replace("״", '"').split():
        if w == "את":
            continue
        if len(w) > 3 and w.startswith("ה"):
            w = w[1:]
        words.append(w.translate(_FINALS))
    return " ".join(words)


_FINALS = str.maketrans("ךםןףץ", "כמנפצ")
