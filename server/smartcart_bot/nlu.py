"""Hebrew command parsing for the WhatsApp bot (rule based, no external services).

parse(text) -> Intent(kind, items=[...], arg=...)

kinds: help, show, add, remove, clear, cheapest, price, city, share, join, thanks, unknown
items: list of Item(name, qty, unit) for add/remove

Examples
  "תוסיף 2 חלב, לחם אחיד ועגבניות"   -> add [חלב x2, לחם אחיד, עגבניות]
  "תוריד את החלב"                     -> remove [חלב]
  "קניתי ביצים"                       -> remove [ביצים]
  "1.5 קילו עגבניות"                  -> add [עגבניות 1.5 kg]
  "איפה הכי משתלם?"                   -> cheapest
  "כמה עולה במבה"                     -> price "במבה"
  "עיר בני ברק"                       -> city "בני ברק"
"""
import re
from dataclasses import dataclass, field

ADD_VERBS = ("תוסיף", "תוסיפי", "תוסיפו", "הוסף", "הוסיפי", "להוסיף", "תכניס", "תכניסי", "הכנס", "תרשום",
             "תרשמי", "רשום", "תשים", "צריך", "צריכים", "צריכה", "חסר", "חסרים", "חסרה", "תקנה", "תקני",
             "לקנות", "קנה", "הוספה", "add", "+")
REMOVE_VERBS = ("תוריד", "תורידי", "תורידו", "הורד", "להוריד", "תמחק", "תמחקי", "מחק", "למחוק", "הסר",
                "תסיר", "תסירי", "להסיר", "קניתי", "קנינו", "קנתה", "יש", "כבר", "בטל", "תבטל", "remove", "-")
SHOW_WORDS = ("רשימה", "הרשימה", "תראה", "תראי", "הצג", "תציג", "list", "מה ברשימה", "מה צריך",
              "מה צריך לקנות", "מה חסר", "הראה", "תראה רשימה", "הצג רשימה", "רשימת קניות", "show")
CLEAR_PHRASES = ("נקה", "תנקה", "נקה רשימה", "תנקה את הרשימה", "מחק הכל", "תמחק הכל", "מחק את הכל",
                 "תמחק את הכל", "רוקן", "תרוקן", "רוקן רשימה", "התחל מחדש", "clear", "סיימתי", "סיימנו")
CHEAP_WORDS = ("הכי זול", "הכי משתלם", "איפה לקנות", "השוואה", "השוואת מחירים", "סיכום מחירים",
               "סיכום", "מחירים", "משתלם", "זול", "איפה כדאי", "באיזה סופר", "באיזו רשת", "cheapest", "compare")
PRICE_PREFIXES = ("כמה עולה", "כמה עולים", "כמה עולות", "מחיר של", "מחיר", "price")
HELP_WORDS = ("עזרה", "help", "?", "תפריט", "פקודות", "מה אתה יודע", "מה אפשר", "היי", "שלום", "הי",
              "hi", "hello", "start", "התחל", "בוקר טוב", "ערב טוב")
THANKS_WORDS = ("תודה", "תודה רבה", "תודה!", "אוקי", "אוקיי", "סבבה", "מעולה", "יופי", "👍", "ok", "thanks")

NUM_WORDS = {"אחד": 1, "אחת": 1, "שני": 2, "שתי": 2, "שניים": 2, "שתיים": 2, "שנים": 2, "זוג": 2,
             "שלוש": 3, "שלושה": 3, "ארבע": 4, "ארבעה": 4, "חמש": 5, "חמישה": 5, "שש": 6, "שישה": 6,
             "שבע": 7, "שבעה": 7, "שמונה": 8, "תשע": 9, "תשעה": 9, "עשר": 10, "עשרה": 10, "חצי": 0.5}
KG_WORDS = ("קילו", "ק\"ג", "קג", "kg", "קילוגרם")
UNIT_FILLERS = ("יחידות", "יחידה", "יח'", "יח", "חבילות", "חבילה", "בקבוקים", "בקבוק", "קופסאות",
                "קופסה", "שקיות", "שקית", "מגש", "מגשים", "x", "X", "×")
# Words that really start with ו, so "ו" in front of them is not "and"
VAV_WORDS = ("וופל", "ופלים", "ויטמין", "וניל", "ורד", "ואפל", "וודקה", "ויסקי", "ופל", "וויפס")


@dataclass
class Item:
    name: str
    qty: float = 1
    unit: str = None   # None = units, "kg"


@dataclass
class Intent:
    kind: str
    items: list = field(default_factory=list)
    arg: str = None


def clean(text):
    t = (text or "").replace("״", '"').replace("׳", "'").replace("\u200f", "").replace("\u200e", "")
    t = re.sub(r"[ \t]+", " ", t).strip()
    return t


def _bare(text):
    return re.sub(r"[!?.…,\s]+$", "", text).strip()


def parse(text):
    t = clean(text)
    low = _bare(t).lower()
    if not low:
        return Intent("help")
    if low in HELP_WORDS or t.strip() == "?":
        return Intent("help")
    if low in THANKS_WORDS:
        return Intent("thanks")
    if low in SHOW_WORDS or low.startswith(("תראה לי את הרשימה", "תראה לי רשימה", "מה יש ברשימה")):
        return Intent("show")
    if low in CLEAR_PHRASES:
        return Intent("clear")
    if low in ("שתף", "תשתף", "שיתוף", "share", "קוד", "קוד שיתוף"):
        return Intent("share")
    m = re.match(r"^(?:הצטרף|הצטרפי|להצטרף|join)\s*(?:ל|לרשימה)?\s*([A-Za-z0-9]{4,8})$", low, re.I)
    if m:
        return Intent("join", arg=m.group(1).upper())
    m = re.match(r"^(?:עיר|העיר|city|אני גר ב|אני גרה ב|אנחנו גרים ב|אני ב|תחליף עיר ל|שנה עיר ל)[\s:\-]*(.+)$", low)
    if m:
        return Intent("city", arg=m.group(1).strip())
    for p in PRICE_PREFIXES:
        if low.startswith(p + " "):
            what = _strip_article(low[len(p):].strip(" :-"))
            if what:
                return Intent("price", arg=what)
    if any(w in low for w in CHEAP_WORDS) and not _starts_with_verb(low, ADD_VERBS + REMOVE_VERBS):
        return Intent("cheapest")

    first, rest = _split_verb(t)
    if first in REMOVE_VERBS:
        if first in ("יש", "כבר") and not rest:
            return Intent("unknown")
        rest = re.sub(r"^(?:לי|לנו|כבר|את|מהרשימה)\s+", "", rest)
        rest = re.sub(r"\s*(?:מהרשימה|מהרשימה שלי)$", "", rest)
        items = split_items(rest)
        return Intent("remove", items=items) if items else Intent("unknown")
    if first in ADD_VERBS:
        rest = re.sub(r"^(?:לי|לנו|גם|את|לרשימה)\s+", "", rest)
        rest = re.sub(r"\s*(?:לרשימה|לרשימה שלי)$", "", rest)
        items = split_items(rest)
        return Intent("add", items=items) if items else Intent("unknown")
    if t.startswith("-"):
        items = split_items(t[1:])
        return Intent("remove", items=items) if items else Intent("unknown")
    # Bare text ("חלב, ביצים") = add. Long sentences are probably something else.
    items = split_items(t)
    if items and all(len(i.name.split()) <= 4 for i in items):
        return Intent("add", items=items)
    return Intent("unknown")


def _starts_with_verb(low, verbs):
    return low.split(" ", 1)[0] in verbs


def _split_verb(t):
    if t[:1] in "+-" and len(t) > 1:
        return t[0], t[1:].strip()
    parts = t.split(" ", 1)
    return parts[0], (parts[1].strip() if len(parts) > 1 else "")


def _strip_article(name):
    words = name.split()
    if words and words[0] == "את":
        words = words[1:]
    if words and len(words[0]) > 3 and words[0].startswith("ה") and words[0] not in ("הדס",):
        words[0] = words[0][1:]
    return " ".join(words)


def split_items(text):
    """'2 חלב, לחם אחיד ועגבניות' -> [Item(חלב,2), Item(לחם אחיד), Item(עגבניות)]"""
    text = clean(text)
    chunks = re.split(r"\s*(?:,|،|;|\n|\s+וגם\s+|\s+גם\s+)\s*", text)
    out = []
    for chunk in chunks:
        for part in _split_vav(chunk):
            it = _parse_item(part)
            if it:
                out.append(it)
    return out


def _split_vav(chunk):
    """Split 'לחם ועגבניות' on a word that starts with the conjunction ו."""
    words = chunk.split()
    groups, cur = [], []
    for i, w in enumerate(words):
        if (i > 0 and len(w) > 2 and w.startswith("ו") and not w.startswith(VAV_WORDS)
                and not w.startswith("וו") and cur):
            groups.append(cur)
            cur = [w[1:]]
        else:
            cur.append(w)
    if cur:
        groups.append(cur)
    return [" ".join(g) for g in groups]


def _num(tok):
    tok = tok.replace(",", ".")
    try:
        v = float(tok)
        return v if 0 < v < 1000 else None
    except ValueError:
        return NUM_WORDS.get(tok)


def _parse_item(part):
    part = _bare(part.strip(" -–:*•"))
    if not part:
        return None
    m = re.match(r"^(\d+(?:[.,]\d+)?)\s*([xX×])?\s*(.+)$", part)   # "2 חלב", "3x במבה", "2חלב"
    words = part.split()
    qty, unit = 1, None
    if m:
        qty, rest = float(m.group(1).replace(",", ".")), m.group(3).split()
    elif words and _num(words[0]) is not None and len(words) > 1:
        qty, rest = _num(words[0]), words[1:]
    else:
        rest = words
        tail = re.match(r"^(.+?)\s*[xX×]?\s*(\d+(?:[.,]\d+)?)$", part)   # "חלב 2", "חלב x2"
        if tail and not re.search(r"\d\s*%$", part) and not re.search(r"(?:ליטר|גרם|גר|מל|מ\"ל|%)$", part):
            qty, rest = float(tail.group(2).replace(",", ".")), tail.group(1).split()
            if rest and rest[-1] in KG_WORDS:
                rest, unit = rest[:-1], "kg"
    if rest and rest[0] in KG_WORDS:
        unit, rest = "kg", rest[1:]
    elif rest and rest[0] in ("גרם", "גר", "גר'") and qty >= 50:
        unit, qty, rest = "kg", qty / 1000, rest[1:]
    if rest and rest[0] in UNIT_FILLERS:
        rest = rest[1:]
    if rest and rest[0] == "של":
        rest = rest[1:]
    name = _strip_article(" ".join(rest)).strip()
    if not name or name in ("את", "גם", "ו"):
        return None
    if qty == int(qty):
        qty = int(qty)
    return Item(name=name, qty=qty, unit=unit)
