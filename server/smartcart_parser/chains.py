"""Chain registry: chain id (GLN from the transparency files) -> metadata.

Chain ids come from the official files and from the open-source
il-supermarket-scraper project (OpenIsraeliSupermarkets).
`kosher_focus` marks chains whose whole assortment is aimed at the
Haredi / mehadrin market. It is a hint for the UI, not a kashrut
certificate: product-level kashrut must come from a kashrut source
(see selfpoint.py and the `product_kashrut` table).
"""

CHAINS = {
    # Target chains of the SmartCart prototype
    "7290058140886": {"name": "רמי לוי", "scraper": "RAMI_LEVY"},
    "7290027600007": {"name": "שופרסל", "scraper": "SHUFERSAL"},
    "7290803800003": {"name": "יוחננוף", "scraper": "YOHANANOF"},
    "7290696200003": {"name": "ויקטורי", "scraper": "VICTORY_NEW_SOURCE"},
    "7290058103393": {"name": "ויקטורי", "scraper": "VICTORY_NEW_SOURCE"},
    "7290103152017": {"name": "אושר עד", "scraper": "OSHER_AD", "kosher_focus": True},
    "7290055700007": {"name": "קרפור / יינות ביתן", "scraper": "YAYNO_BITAN_AND_CARREFOUR"},
    "7290700100008": {"name": "חצי חינם", "scraper": "HAZI_HINAM"},
    # Chains focused on the Haredi / mehadrin market (all publish transparency files)
    "7290058160839": {"name": "נתיב החסד - סופר חסד (כולל ברכל)", "scraper": "NETIV_HASED", "kosher_focus": True},
    "7290058134977": {"name": "שפע ברכת השם", "scraper": "SHEFA_BARCART_ASHEM", "kosher_focus": True},
    "5144744100002": {"name": "משנת יוסף", "scraper": "MESHMAT_YOSEF_1", "kosher_focus": True},
    "5144744100001": {"name": "משנת יוסף", "scraper": "MESHMAT_YOSEF_2", "kosher_focus": True},
    "7290058289400": {"name": "משנת יוסף", "scraper": "MESHMAT_YOSEF_2", "kosher_focus": True},
    "7290058198450": {"name": "סופר יודה", "scraper": "SUPER_YUDA"},
    "7290058177776": {"name": "סופר יודה", "scraper": "SUPER_YUDA"},
    # City Market (19.12.2026): the Bina portal (CITY_MARKET_KIRYATGAT) publishes prices under three
    # chain ids, but only 7290058266241 has a Stores file, and it lists the branches of all three
    # (their branch numbers don't overlap). They are folded into one chain (CHAIN_ALIASES).
    "7290058266241": {"name": "סיטי מרקט", "scraper": "CITY_MARKET_KIRYATGAT"},
    # franchise shops on citymarket-shops.co.il (its own label "סיטי מרקט - חנויות כללי")
    "7290000000003": {"name": "סיטי מרקט - חנויות", "scraper": "CITY_MARKET_SHOPS"},
    # Other chains the scraper supports
    "7290875100001": {"name": "ברקת", "scraper": "BAREKET"},
    "7290785400000": {"name": "קשת טעמים", "scraper": "KESHET"},
    "7290873255550": {"name": "טיב טעם", "scraper": "TIV_TAAM"},
    "7290661400001": {"name": "מחסני השוק", "scraper": "MAHSANI_ASHUK_NEW_SOURCE"},
    "7290633800006": {"name": "מחסני השוק", "scraper": "MAHSANI_ASHUK_NEW_SOURCE"},
    "7290492000005": {"name": "דור אלון", "scraper": "DOR_ALON"},
    "7290172900007": {"name": "סופר פארם", "scraper": "SUPER_PHARM"},
    "7290058197699": {"name": "גוד פארם", "scraper": "GOOD_PHARM"},
    "7290058108879": {"name": "קינג סטור", "scraper": "KING_STORE"},
    "7290058159628": {"name": "מעיין אלפיים", "scraper": "MAAYAN_2000"},
    "7291059100008": {"name": "פוליצר", "scraper": "POLIZER"},
    "7290526500006": {"name": "סאלח דבאח", "scraper": "SALACH_DABACH"},
    "7290058148776": {"name": "שוק העיר", "scraper": "SHUK_AHIR"},
    "7290058156016": {"name": "סופר ספיר", "scraper": "SUPER_SAPIR"},
    "7290876100000": {"name": "פרשמרקט / סופר דוש", "scraper": "FRESH_MARKET_AND_SUPER_DOSH"},
    "7290644700005": {"name": "יילו", "scraper": "YELLOW"},
    "7290058173198": {"name": "זול ובגדול", "scraper": "ZOL_VEBEGADOL"},
    "7290455000004": {"name": "ח. כהן", "scraper": "HET_COHEN_NEW_SOURCE"},
    "7290058249350": {"name": "וולט מרקט", "scraper": "WOLT"},
    "7291056200008": {"name": "סופר קופיקס", "scraper": "COFIX"},
    "7291029710008": {"name": "קוויק", "scraper": "QUIK"},
}

# Scraper names for the 7 target chains + the mehadrin-focused ones
DEFAULT_SCRAPERS = [
    "RAMI_LEVY", "SHUFERSAL", "YOHANANOF", "VICTORY_NEW_SOURCE", "OSHER_AD",
    "YAYNO_BITAN_AND_CARREFOUR", "HAZI_HINAM",
    "NETIV_HASED", "SHEFA_BARCART_ASHEM", "MESHMAT_YOSEF_1", "MESHMAT_YOSEF_2",
    "SUPER_SAPIR",  # 2 branches in Elad (Neto / Super Zol Mehadrin), added 6.12.2026
]

# Every chain the price-transparency law covers that il-supermarket-scraper knows (10.12.2026:
# Avi wants every branch of every chain). `fetch --chains all` uses the scraper's own list when
# it can, so a chain the scraper adds later is picked up too; this list is the fallback.
ALL_SCRAPERS = DEFAULT_SCRAPERS + [
    "BAREKET", "CITY_MARKET_KIRYATGAT", "CITY_MARKET_SHOPS", "DOR_ALON", "GOOD_PHARM",
    "HET_COHEN_NEW_SOURCE", "KESHET", "KING_STORE", "MAAYAN_2000", "MAHSANI_ASHUK_NEW_SOURCE",
    "POLIZER", "SALACH_DABACH", "SHUK_AHIR", "STOP_MARKET", "SUPER_PHARM", "SUPER_YUDA",
    "FRESH_MARKET_AND_SUPER_DOSH", "TIV_TAAM", "YELLOW", "ZOL_VEBEGADOL", "WOLT",
]


# one chain published under several ids -> the id whose Stores file names the branches
CHAIN_ALIASES = {"7290058288090": "7290058266241", "7290058288526": "7290058266241"}


def canon_chain(chain_id):
    """The chain id to store under; None for a blank / all-zero id (junk files such as
    PriceFull0000000000000-029-... on citymarket-shops.co.il)."""
    c = (str(chain_id).strip() if chain_id is not None else "")
    if not c or set(c) == {"0"}:
        return None
    return CHAIN_ALIASES.get(c, c)


def chain_name(chain_id, fallback=None):
    info = CHAINS.get(str(chain_id))
    return info["name"] if info else (fallback or str(chain_id))


def is_kosher_focus(chain_id):
    return bool(CHAINS.get(str(chain_id), {}).get("kosher_focus"))


# Partial map of CBS locality codes (סמל יישוב) used by Shufersal/Carrefour in the
# <City> field. Extend it with the full official list via `--cities file.csv`
# (data.gov.il "רשימת יישובים", columns: סמל_ישוב, שם_ישוב).
CITY_CODES = {
    "3000": "ירושלים", "5000": "תל אביב - יפו", "4000": "חיפה", "6100": "בני ברק",
    "70": "אשדוד", "7100": "אשקלון", "8300": "ראשון לציון", "7900": "פתח תקווה",
    "7400": "נתניה", "6600": "חולון", "6200": "בת ים", "8600": "רמת גן",
    "9000": "באר שבע", "2610": "בית שמש", "3780": "ביתר עילית", "3797": "מודיעין עילית",
    "1200": "מודיעין-מכבים-רעות", "8700": "רעננה", "6900": "כפר סבא", "6400": "הרצליה",
    "8400": "רחובות", "7000": "לוד", "8500": "רמלה", "2640": "ראש העין", "2600": "אילת",
    "6500": "חדרה", "2530": "באר יעקב", "1304": "שוהם", "7800": "פרדס חנה-כרכור",
    "1263": "כפר ורדים", "2560": "ערד", "9200": "בית שאן", "3616": "מעלה אדומים",
    "1139": "כרמיאל", "7700": "עפולה", "8000": "צפת", "6700": "טבריה", "2660": "יבנה",
    "2100": "טירת כרמל", "7200": "נס ציונה", "9100": "נהריה", "1309": "אלעד",
}


def _load_extra_city_codes():
    """The full official locality list (CBS code -> name), when the server has downloaded it.

    SMARTCART_CITY_CODES = path of a JSON file {code: name} (server/run_daily.sh fetches it from
    data.gov.il once a month). Codes above win over it: they were checked by hand.
    """
    import json
    import os
    path = os.environ.get("SMARTCART_CITY_CODES")
    if not path or not os.path.exists(path):
        return
    try:
        with open(path, encoding="utf-8") as fh:
            extra = json.load(fh)
    except (OSError, ValueError):
        return
    for code, name in extra.items():
        code = str(code).strip().lstrip("0") or "0"
        name = " ".join(str(name or "").split())
        if code.isdigit() and name and code not in CITY_CODES:
            CITY_CODES[code] = name


_load_extra_city_codes()

# Chains whose Stores file has no usable city (City="0"). Filled by hand from the
# branch name and address in the official file (Yochananof, checked 1.12.2026).
# Branches whose town could not be told from the file are left out.
STORE_CITIES = {
    "7290058266241": {  # סיטי מרקט: branches whose Stores record has city 0 / "unknown" (19.12.2026)
        "2": "תל אביב - יפו", "18": "תל אביב - יפו", "56": "תל אביב - יפו", "57": "כפר סבא",
        "58": "בת ים", "59": "קריית גת", "71": "מודיעין-מכבים-רעות", "78": "מודיעין-מכבים-רעות",
        "11": "ראשון לציון", "13": "ראשון לציון", "14": "ראשון לציון",
    },
    "7290803800003": {  # יוחננוף
        "5": "אשדוד", "7": "קריית עקרון", "9": "נתיבות", "55": "נתיבות",
        "12": "רמלה", "13": "חיפה", "15": "אור יהודה", "19": "אור יהודה",
        "16": "גן יבנה", "17": "מודיעין-מכבים-רעות", "18": "מודיעין-מכבים-רעות",
        "20": "ירושלים", "21": "פתח תקווה", "22": "חדרה", "36": "חדרה",
        "23": "טבריה", "38": "טבריה", "24": "כפר סבא", "25": "נס ציונה",
        "26": "רמת השרון", "27": "תל אביב - יפו", "32": "תל אביב - יפו",
        "35": "תל אביב - יפו", "54": "תל אביב - יפו", "28": "ראשון לציון",
        "29": "בת ים", "30": "נתניה", "50": "נתניה", "150": "נתניה",
        "31": "רחובות", "34": "אשקלון", "41": "אשקלון", "37": "עפולה",
        "39": "קריית שמונה", "40": "באר שבע", "46": "מעלה אדומים",
        "146": "מעלה אדומים", "48": "אשדות יעקב", "51": "שדרות",
        "52": "גדרה", "152": "גדרה", "53": "רעננה", "59": "אור עקיבא",
        "60": "בית שאן", "73": "חולון",
    },
}


def store_city(chain_id, store_id, city=None):
    """Return the store's city, falling back to STORE_CITIES when the file has none."""
    c = (city or "").strip()
    if c and not c.isdigit() and c.lower() != "unknown":
        return city
    # rows ingested before their code was added to CITY_CODES still hold the bare code
    if c.isdigit() and c.lstrip("0") in CITY_CODES:
        return CITY_CODES[c.lstrip("0")]
    return STORE_CITIES.get(str(chain_id), {}).get(str(store_id).lstrip("0") or "0", city)
