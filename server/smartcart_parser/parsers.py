"""Parse PriceFull / Price / PromoFull / Promo / Stores files into normalized dicts.

One generic parser covers all chains. It does not rely on exact tag names or
wrappers; it looks for records by role and reads fields through alias lists:

* prices:  <Item> / <Product> / <Detail>  that contain <ItemCode>
* promos:  <Promotion> / <Sale>           that contain <PromotionId>
           - unified format (2024+): Groups/Group/PromotionItems/PromotionItem,
             price and quantity per item
           - legacy format: price, MinQty, RewardType at promotion level,
             PromotionItems/Item lists the barcodes, Clubs/ClubId
* stores:  <Store> / <Branch>             that contain <StoreId>

Output dicts are plain Python (str / float / int / bool / None), ready for
db.py or JSON.
"""
import os
import re
from datetime import datetime

from .xmlio import read_bytes, to_utf8, iter_records, element_to_dict, local
from .chains import canon_chain, chain_name, CITY_CODES, store_city

FILE_RE = re.compile(
    r"(?P<kind>PriceFull|PromoFull|Price|Promo|StoresFull|Stores|Store)"
    r"(?P<chain>\d{7,13})"
    r"(?:-(?P<sub>\d{1,4})(?=[-_.]|$))?(?:-(?P<store>\d{1,4})(?=[-_.]|$))?"
    r"(?:-(?P<ts>\d{8,14}(?:-\d{3,6})?))?",
    re.I,
)

# ---------- small helpers ----------

def first(d, *keys, default=None):
    for k in keys:
        v = d.get(k)
        if v not in (None, ""):
            return v
    return default


def num(v):
    if v in (None, ""):
        return None
    try:
        return float(str(v).replace(",", "").strip())
    except ValueError:
        return None


def flag(v):
    if v in (None, ""):
        return None
    return str(v).strip() in ("1", "true", "True", "כן", "Y", "y")


def norm_id(v):
    """'002' -> '2'. Store / sub-chain ids are zero-padded inconsistently between files."""
    if v in (None, ""):
        return None
    s = str(v).strip()
    return s.lstrip("0") or "0" if s.isdigit() else s


_DT_FORMATS = (
    "%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M",
    "%Y/%m/%d %H:%M:%S", "%Y/%m/%d %H:%M", "%Y-%m-%d", "%Y/%m/%d", "%Y%m%d%H%M%S", "%Y%m%d%H%M", "%Y%m%d",
)


def parse_dt(v, time_part=None):
    """Return ISO 'YYYY-MM-DDTHH:MM:SS' or None."""
    if v in (None, ""):
        return None
    s = str(v).strip()
    if time_part and len(s) <= 10:
        s = f"{s} {str(time_part).strip()}"
    for fmt in _DT_FORMATS:
        try:
            return datetime.strptime(s, fmt).isoformat(timespec="seconds")
        except ValueError:
            continue
    return s  # keep raw value rather than lose it


def split_club(v):
    """'0 - כלל הלקוחות' / '2=מועדון קרפור אשראי' / '3' -> ('3', name|None)."""
    if v in (None, ""):
        return "0", None
    m = re.match(r"\s*(\d+)\s*[-=:]?\s*(.*)$", str(v))
    if not m:
        return None, str(v).strip()
    return m.group(1), (m.group(2).strip() or None)


def file_info(path):
    """Metadata from the official file name, e.g. PriceFull7290027600007-001-002-20261201-030000.gz"""
    name = os.path.basename(str(path))
    m = FILE_RE.search(name)
    if not m:
        return {"kind": None, "file_name": name}
    kind = m.group("kind").lower()
    kind = {"storesfull": "stores", "store": "stores"}.get(kind, kind)
    store = m.group("store")
    sub = m.group("sub")
    if kind == "stores":
        store, sub = None, None
    return {
        "kind": kind,
        "file_name": name,
        "chain_id": m.group("chain"),
        "sub_chain_id": norm_id(sub),
        "store_id": norm_id(store),
        "file_ts": m.group("ts"),
    }


def sniff_kind(xml_bytes):
    head = xml_bytes[:4000].lower()
    if b"<promotion" in head or b"<sales" in head or b"<sale>" in head:
        return "promofull"
    if b"<store" in head or b"<branch" in head or b"<subchains" in head:
        return "stores"
    return "pricefull"


def _has_child(el, *names):
    names = set(names)
    return any(local(c.tag) in names for c in el)


# ---------- prices ----------

PRICE_RECORD_TAGS = {"item", "product", "detail"}


def _price_from(rec, header, info):
    chain_id = canon_chain(first(header, "chainid") or info.get("chain_id"))
    item_code = first(rec, "itemcode")
    item_type = first(rec, "itemtype")
    weighted = flag(first(rec, "bisweighted", "blsweighted", "isweighted"))
    barcode_like = item_code and item_code.isdigit() and len(item_code) >= 8
    return {
        "chain_id": chain_id,
        # File name first, header as fallback. They can disagree: Carrefour's
        # PriceFull...-001-422-... (Dec 2026) says <StoreID>219</StoreID> while the
        # matching PromoFull says 422. The file name is what the portal lists per
        # branch, so it wins; the header value is kept for debugging.
        "store_id": info.get("store_id") or norm_id(first(header, "storeid")),
        "store_id_in_file": norm_id(first(header, "storeid")),
        "sub_chain_id": norm_id(first(header, "subchainid")) or info.get("sub_chain_id"),
        "item_code": item_code,
        # ItemType 0 = internal code (delivery fees, bulk produce); 1 = real barcode
        "is_barcode": bool(barcode_like and item_type != "0"),
        "item_type": item_type,
        "name": first(rec, "itemname", "itemnm", "manufactureritemdescription", "manufactureitemdescription"),
        "manufacturer": first(rec, "manufacturename", "manufacturername"),
        "manufacture_country": first(rec, "manufacturecountry"),
        "description": first(rec, "manufactureitemdescription", "manufactureritemdescription"),
        "unit_qty": first(rec, "unitqty"),
        "quantity": num(first(rec, "quantity")),
        "unit_of_measure": first(rec, "unitofmeasure"),
        "is_weighted": weighted,
        "qty_in_package": num(first(rec, "qtyinpackage")),
        "price": num(first(rec, "itemprice")),
        "unit_of_measure_price": num(first(rec, "unitofmeasureprice")),
        "allow_discount": flag(first(rec, "allowdiscount")),
        "item_status": first(rec, "itemstatus"),
        "price_updated_at": parse_dt(first(rec, "priceupdatetime", "priceupdatedate")),
        "last_sale_at": parse_dt(first(rec, "lastsaledatetime")),
    }


def parse_prices(path_or_bytes, file_name=None):
    info = file_info(file_name or path_or_bytes) if (file_name or isinstance(path_or_bytes, str)) else {}
    xml = to_utf8(read_bytes(path_or_bytes))
    for header, el in iter_records(xml, PRICE_RECORD_TAGS, accept=lambda e: _has_child(e, "itemcode")):
        row = _price_from(element_to_dict(el), header, info)
        if row["chain_id"] and row["item_code"] and row["price"] is not None:
            yield row


# ---------- promotions ----------

PROMO_RECORD_TAGS = {"promotion", "sale"}

GIFT_REWARD_TYPES = set()  # gifts are detected by price 0 + rate 100, not by type


def effective_unit_price(discounted_price, min_qty, discount_rate=None):
    """Price per single unit when buying the promo quantity.

    Real examples (Dec 2026 files):
      '2ב18'  MinQty 2, DiscountedPrice 18.00   -> 9.00
      '2 ב19.90' MinQty 2, DiscountedPrice 19.90 -> 9.95
      '9.90'  MinQty 1, DiscountedPrice 9.90    -> 9.90
      24-pack MinQty 24, DiscountedPrice 60.50  -> 2.52
    DiscountedPrice 0 with DiscountRate 100 is a gift / compensation coupon -> 0.0
    """
    if discounted_price is None:
        return None
    q = min_qty if (min_qty and min_qty > 0) else 1.0
    if discounted_price == 0:
        return 0.0 if (discount_rate or 0) >= 100 else None
    return round(discounted_price / q, 4)


def _promo_items_unified(rec_children):
    """Groups/Group/PromotionItems/PromotionItem -> list of item dicts with group info."""
    items = []
    for name, child in rec_children:
        if name != "groups":
            continue
        for group in child:
            g = element_to_dict(group)
            for gname, gchild in g.get("_children", []):
                if gname != "promotionitems":
                    continue
                for it in gchild:
                    d = element_to_dict(it)
                    d["_group_id"] = g.get("groupid")
                    d["_min_purchase_amount"] = g.get("minpurchaseamount")
                    d["_discount_type"] = g.get("discounttype")
                    items.append(d)
    return items


def _promo_items_legacy(rec_children):
    items, clubs = [], []
    for name, child in rec_children:
        if name == "promotionitems":
            items.extend(element_to_dict(it) for it in child)
        elif name == "clubs":
            clubs.extend((c.text or "").strip() for c in child)
    return items, clubs


def _promo_from(el, header, info):
    rec = element_to_dict(el)
    children = rec.pop("_children", [])
    chain_id = canon_chain(first(header, "chainid") or info.get("chain_id"))
    store_id = info.get("store_id") or norm_id(first(header, "storeid"))

    unified = _promo_items_unified(children)
    legacy_items, legacy_clubs = _promo_items_legacy(children)
    club_raw = first(rec, "clubid") or (legacy_clubs[0] if legacy_clubs else None)
    club_id, club_name = split_club(club_raw)

    start = parse_dt(first(rec, "promotionstartdatetime", "promotionstartdate"), first(rec, "promotionstarthour"))
    end = parse_dt(first(rec, "promotionenddatetime", "promotionenddate"), first(rec, "promotionendhour"))

    promo = {
        "chain_id": chain_id,
        "store_id": store_id,
        "promotion_id": first(rec, "promotionid"),
        "description": first(rec, "promotiondescription"),
        "start_at": start,
        "end_at": end,
        "updated_at": parse_dt(first(rec, "promotionupdatetime", "promotionupdatedate")),
        "club_id": club_id,
        "club_name": club_name,
        "requires_club": club_id not in (None, "0"),
        "is_coupon": bool(flag(first(rec, "additionaliscoupon"))),
        "is_gift": bool(flag(first(rec, "isgiftitem"))),
        "allow_multiple_discounts": flag(first(rec, "allowmultiplediscounts")),
        "redemption_limit": num(first(rec, "redemptionlimit")),
        "min_no_of_items_offered": num(first(rec, "minnoofitemoffered", "minnoofitemofered")),
        "remarks": first(rec, "remarks", "additionalrestrictions"),
        "format": "unified" if unified else "legacy",
        "items": [],
    }

    if unified:
        for it in unified:
            dp = num(first(it, "discountedprice"))
            mq = num(first(it, "minqty"))
            rate = num(first(it, "discountrate"))
            code = first(it, "itemcode")
            if not code or set(code) == {"0"}:
                # cart-level coupon (e.g. "spend 50, get X") - keep promo, no item row
                promo.setdefault("min_purchase_amount", num(it.get("_min_purchase_amount")))
                continue
            promo["items"].append({
                "item_code": code,
                "group_id": it.get("_group_id"),
                "reward_type": first(it, "rewardtype"),
                "min_qty": mq,
                "max_qty": num(first(it, "maxqty")),
                "discount_rate": rate,
                "discounted_price": dp,
                "discounted_price_per_mida": num(first(it, "discountedpricepermida")),
                "unit_price": effective_unit_price(dp, mq, rate),
                "is_gift_item": bool(flag(first(it, "isgiftitem"))) or (dp == 0 and (rate or 0) >= 100),
                "min_purchase_amount": num(it.get("_min_purchase_amount")),
            })
    else:
        dp = num(first(rec, "discountedprice"))
        mq = num(first(rec, "minqty"))
        rate = num(first(rec, "discountrate"))
        codes = legacy_items or ([{"itemcode": first(rec, "itemcode")}] if first(rec, "itemcode") else [])
        for it in codes:
            code = first(it, "itemcode")
            if not code:
                continue
            promo["items"].append({
                "item_code": code,
                "group_id": None,
                "reward_type": first(rec, "rewardtype"),
                "min_qty": mq,
                "max_qty": num(first(rec, "maxqty")),
                "discount_rate": rate,
                "discounted_price": dp,
                "discounted_price_per_mida": num(first(rec, "discountedpricepermida")),
                "unit_price": effective_unit_price(dp, mq, rate),
                "is_gift_item": bool(flag(first(it, "isgiftitem"))),
                "min_purchase_amount": num(first(rec, "minpurchaseamnt", "minpurchaseamount")),
            })
    return promo


def parse_promos(path_or_bytes, file_name=None):
    info = file_info(file_name or path_or_bytes) if (file_name or isinstance(path_or_bytes, str)) else {}
    xml = to_utf8(read_bytes(path_or_bytes))
    for header, el in iter_records(xml, PROMO_RECORD_TAGS, accept=lambda e: _has_child(e, "promotionid")):
        promo = _promo_from(el, header, info)
        if promo["chain_id"] and promo["promotion_id"]:
            yield promo


# ---------- stores ----------

STORE_RECORD_TAGS = {"store", "branch"}


def _store_score(r):
    """How useful a store record is: some Stores files list one branch several times, some
    copies with address "unknown" / city 0 or a bookkeeping name (City Market, Dec 2026)."""
    city, addr, name = r.get("city") or "", (r.get("address") or "").lower(), r.get("name") or ""
    return (bool(city) and not str(city).isdigit() and city.lower() != "unknown",
            bool(addr) and addr != "unknown", "ספירות מלאי" not in name, bool(name))


def parse_stores(path_or_bytes, file_name=None, city_codes=None):
    info = file_info(file_name or path_or_bytes) if (file_name or isinstance(path_or_bytes, str)) else {}
    cities = dict(CITY_CODES)
    if city_codes:
        cities.update(city_codes)
    xml = to_utf8(read_bytes(path_or_bytes))
    best = {}
    for header, el in iter_records(xml, STORE_RECORD_TAGS, accept=lambda e: _has_child(e, "storeid")):
        rec = element_to_dict(el)
        raw_chain = first(rec, "chainid") or first(header, "chainid") or info.get("chain_id")
        chain_id = canon_chain(raw_chain)
        if chain_id is None:
            continue
        city_raw = first(rec, "city")
        city_code = city_raw if (city_raw and city_raw.isdigit() and city_raw.strip("0")) else None
        if city_raw and city_raw.isdigit() and not city_code:
            city_raw = None   # "0" = no city
        store_id = norm_id(first(rec, "storeid"))
        city = cities.get(city_code, city_raw) if city_code else city_raw
        city = store_city(chain_id, store_id, city)
        row = {
            "chain_id": chain_id,
            "chain_name": chain_name(chain_id, first(rec, "chainname") or first(header, "chainname")),
            "sub_chain_id": norm_id(first(rec, "subchainid") or first(header, "subchainid")),
            "sub_chain_name": first(rec, "subchainname") or first(header, "subchainname"),
            "store_id": store_id,
            "name": first(rec, "storename"),
            "address": first(rec, "address"),
            "city": city,
            "city_code": city_code,
            "zip_code": first(rec, "zipcode"),
            "store_type": first(rec, "storetype"),  # 1 physical, 2 online, 3 both
        }
        key = (chain_id, store_id)
        if key not in best or _store_score(row) > _store_score(best[key]):
            best[key] = row
    yield from best.values()


# ---------- dispatcher ----------

def parse_file(path, city_codes=None):
    """Return (kind, info, iterator) for any transparency file."""
    info = file_info(path)
    kind = info.get("kind")
    if kind is None:
        kind = sniff_kind(to_utf8(read_bytes(path)))
        info["kind"] = kind
    if kind in ("pricefull", "price"):
        return kind, info, parse_prices(path)
    if kind in ("promofull", "promo"):
        return kind, info, parse_promos(path)
    return "stores", info, parse_stores(path, city_codes=city_codes)
