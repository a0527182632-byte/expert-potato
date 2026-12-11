"""Download from the Cerberus web portal (url.publishedprices.co.il).

Rami Levy, Yochananof and Osher Ad (and other chains) publish through Cerberus.
Since Dec 2026 its FTP-TLS login answers "504 Command not implemented for that
parameter", so the FTP path in il-supermarket-scraper downloads nothing. The
web portal still works with the same public, password-less accounts that the
chains publish for the law (e.g. user "RamiLevi", empty password).

Flow:
  GET  /login                -> csrftoken in <meta name="csrftoken">
  POST /login/user           -> session cookie
  GET  /file                 -> fresh csrftoken
  POST /file/json/dir        -> JSON list of files (aaData)
  GET  /file/d/<name>        -> the file

Only the standard library is used. Run from an Israeli IP.
"""
import http.cookiejar
import json
import os
import re
import time
import urllib.parse
import urllib.request
from datetime import datetime

from .parsers import file_info

BASE = "https://url.publishedprices.co.il"
USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")

# public accounts published by the chains for the law. A value is a user name (no password) or a
# list of (user, password) pairs tried in order (the same accounts il-supermarket-scraper uses for
# FTP). Every Cerberus chain must be here: their FTP path downloads nothing since Dec 2026.
ACCOUNTS = {
    "RAMI_LEVY": "RamiLevi",
    "YOHANANOF": "yohananof",
    "OSHER_AD": "osherad",
    "TIV_TAAM": "TivTaam",
    "KESHET": "Keshet",
    "SUPER_YUDA": [("SuperYuda", ""), ("yuda_ho", "Yud@147")],
    # added 10.12.2026 with `fetch --chains all`
    "DOR_ALON": "doralon",
    "STOP_MARKET": "Stop_Market",
    "POLIZER": "politzer",
    "FRESH_MARKET_AND_SUPER_DOSH": "freshmarket",
    "YELLOW": [("Paz_bo", "paz468")],
    "SALACH_DABACH": [("SalachD", "12345")],
}


def _logins(scraper_name):
    acc = ACCOUNTS[scraper_name]
    return [(acc, "")] if isinstance(acc, str) else list(acc)

_CSRF_RE = re.compile(r'name="csrftoken"\s+content="([^"]+)"')


class CerberusError(RuntimeError):
    pass


class Session:
    def __init__(self, username, password="", timeout=60):
        self.username = username
        self.password = password
        self.timeout = timeout
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.opener.addheaders = [("User-Agent", USER_AGENT)]
        self.csrf = None

    def _get(self, path):
        with self.opener.open(BASE + path, timeout=self.timeout) as r:
            return r.read()

    def _post(self, path, data):
        body = urllib.parse.urlencode(data).encode()
        req = urllib.request.Request(BASE + path, data=body, headers={
            "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
            "X-Requested-With": "XMLHttpRequest",
        })
        with self.opener.open(req, timeout=self.timeout) as r:
            return r.read()

    def _csrf_from(self, html):
        m = _CSRF_RE.search(html.decode("utf-8", "replace"))
        if not m:
            raise CerberusError("csrftoken not found (portal layout changed or IP blocked)")
        return m.group(1)

    def login(self):
        self.csrf = self._csrf_from(self._get("/login"))
        self._post("/login/user", {"r": "", "username": self.username, "password": self.password,
                                   "Submit": "Sign in", "csrftoken": self.csrf})
        page = self._get("/file")
        if b"/login" in page[:2000] and b"csrftoken" in page and b"file/json" not in page:
            raise CerberusError(f"login failed for {self.username}")
        self.csrf = self._csrf_from(page)

    def list_files(self, search=""):
        data = {
            "sEcho": "1", "iColumns": "5", "sColumns": ",,,,", "iDisplayStart": "0",
            "iDisplayLength": "100000", "sSearch": search, "bRegex": "false",
            "iSortingCols": "0", "cd": "/", "csrftoken": self.csrf,
        }
        for i in range(5):
            data[f"mDataProp_{i}"] = str(i)
        raw = self._post("/file/json/dir", data)
        try:
            payload = json.loads(raw)
        except ValueError:
            raise CerberusError("file list is not JSON (session expired?)")
        return [row.get("fname") or row.get("name") for row in payload.get("aaData", []) if isinstance(row, dict)]

    def download(self, name, dest_dir):
        os.makedirs(dest_dir, exist_ok=True)
        path = os.path.join(dest_dir, name)
        if os.path.exists(path) and os.path.getsize(path) > 0:
            return path
        data = self._get("/file/d/" + urllib.parse.quote(name))
        with open(path, "wb") as fh:
            fh.write(data)
        return path


def pick_latest(names, day=None):
    """Keep today's Stores/PriceFull/PromoFull, latest file per (kind, store)."""
    day = day or datetime.now().strftime("%Y%m%d")
    best = {}
    for n in names:
        if not n:
            continue
        info = file_info(n)
        kind = info.get("kind")
        if kind not in ("pricefull", "promofull", "stores") or not (info.get("file_ts") or "").startswith(day):
            continue
        key = (kind, info.get("store_id"))
        if key not in best or n > best[key]:
            best[key] = n
    return sorted(best.values())


def fetch_chain(scraper_name, dumps_dir, day=None, delay=0.3, limit=None, log=print):
    err = None
    for username, password in _logins(scraper_name):
        s = Session(username, password)
        try:
            s.login()
            break
        except CerberusError as exc:
            err = exc
    else:
        raise err
    names = s.list_files()
    wanted = pick_latest(names, day)
    if limit:
        wanted = wanted[:limit]
    log(f"{scraper_name}: {len(names)} files listed, {len(wanted)} to download for today")
    out = []
    dest = os.path.join(dumps_dir, scraper_name)
    for n in wanted:
        try:
            out.append(s.download(n, dest))
        except Exception as exc:  # keep going
            log(f"  FAIL download {n}: {exc}")
        time.sleep(delay)
    return out
