"""Link a WhatsApp number to a SmartCart app account (Firestore, Firebase project of the app).

How a user links:
  1. In the app: account button -> "חיבור לוואטסאפ". The app writes a 6-digit code
     to its own document users/{uid} (fields waLink, waLinkAt) and shows it.
  2. In WhatsApp the user sends the bot: "חבר 123456".
  3. The bot finds the document with that code (codes live 15 minutes), remembers
     phone -> uid in its SQLite file and deletes the code from the document.
From then on the bot reads and writes users/{uid}.state, the same JSON the app syncs.

Needs a Firebase service account key file on the server (config "firebase_key_file"),
never in git. Without it, linking is off and the bot keeps its own lists.
"""
import json
import logging
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

from .lists import dumps

log = logging.getLogger("smartcart_bot")
SCOPE = "https://www.googleapis.com/auth/datastore"
CODE_TTL = 15 * 60


class Firestore:
    def __init__(self, key_file, project_id=None, opener=None):
        from google.oauth2 import service_account        # pip install google-auth requests
        self.creds = service_account.Credentials.from_service_account_file(key_file, scopes=[SCOPE])
        self.project = project_id or self.creds.project_id
        self.base = (f"https://firestore.googleapis.com/v1/projects/{self.project}"
                     f"/databases/(default)/documents")
        self.lock = threading.Lock()
        self.opener = opener or urllib.request.urlopen

    def _token(self):
        with self.lock:
            if not self.creds.valid:
                import google.auth.transport.requests
                self.creds.refresh(google.auth.transport.requests.Request())
            return self.creds.token

    def _call(self, method, url, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method,
                                     headers={"Authorization": "Bearer " + self._token(),
                                              "Content-Type": "application/json"})
        with self.opener(req, timeout=20) as r:
            return json.loads(r.read().decode() or "{}")

    # ---- the app's state -------------------------------------------------
    def get_state(self, uid):
        try:
            doc = self._call("GET", f"{self.base}/users/{uid}")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            raise
        s = (doc.get("fields") or {}).get("state", {}).get("stringValue")
        return json.loads(s) if s else None

    def save_state(self, uid, state):
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        q = urllib.parse.urlencode([("updateMask.fieldPaths", f) for f in ("state", "from", "updated")])
        self._call("PATCH", f"{self.base}/users/{uid}?{q}", {"fields": {
            "state": {"stringValue": dumps(state)},
            "from": {"stringValue": "whatsapp"},
            "updated": {"timestampValue": now}}})

    # ---- linking -------------------------------------------------------------
    def uid_for_code(self, code):
        """The account that is showing this link code right now, or None."""
        res = self._call("POST", f"{self.base}:runQuery", {"structuredQuery": {
            "from": [{"collectionId": "users"}],
            "where": {"fieldFilter": {"field": {"fieldPath": "waLink"}, "op": "EQUAL",
                                      "value": {"stringValue": code}}},
            "limit": 1}})
        for row in res:
            doc = row.get("document")
            if not doc:
                continue
            f = doc.get("fields") or {}
            at = f.get("waLinkAt", {}).get("timestampValue")
            if at:
                t = datetime.fromisoformat(at.replace("Z", "+00:00")).timestamp()
                if time.time() - t > CODE_TTL:
                    return None
            uid = doc["name"].rsplit("/", 1)[-1]
            q = urllib.parse.urlencode([("updateMask.fieldPaths", "waLink"), ("updateMask.fieldPaths", "waLinkAt")])
            self._call("PATCH", f"{self.base}/users/{uid}?{q}", {"fields": {}})   # code used: delete it
            return uid
        return None
