"""Small HTTP server: WhatsApp webhooks + local simulator + list API (standard library only).

Routes
  GET  /                 health check
  GET  /webhook          Meta verification          POST /webhook   Meta messages
  POST /twilio           Twilio messages (TwiML reply)
  GET  /sim              chat simulator page (only from this computer)
  POST /sim/send         {"phone","text"} -> {"reply"}  (only from this computer)
  GET  /api/list?code=X  the shared list as JSON (for the SmartCart app)
"""
import json
import logging
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, urlparse

from . import whatsapp as wa

log = logging.getLogger("smartcart_bot")
HERE = os.path.dirname(os.path.abspath(__file__))
LOCAL = ("127.0.0.1", "::1", "localhost")


def norm_phone(p):
    """'050-123 4567' / '+972501234567' -> '972501234567' (WhatsApp wa_id format)."""
    d = "".join(ch for ch in str(p or "") if ch.isdigit())
    if d.startswith("0") and len(d) == 10:
        d = "972" + d[1:]
    return d


class App:
    def __init__(self, bot, cfg):
        self.bot = bot
        self.cfg = cfg
        self.allowed = {norm_phone(p) for p in cfg.get("allowed_numbers") or [] if p}
        self.seen = {}               # message id -> time, Meta can deliver the same message twice
        self.seen_lock = threading.Lock()

    def allowed_phone(self, phone):
        return not self.allowed or norm_phone(phone) in self.allowed

    def first_time(self, msg_id):
        if not msg_id:
            return True
        with self.seen_lock:
            now = time.time()
            for k in [k for k, t in self.seen.items() if now - t > 3600]:
                del self.seen[k]
            if msg_id in self.seen:
                return False
            self.seen[msg_id] = now
            return True

    def reply_text(self, phone, name, text, image=None):
        if text == "__unsupported__":
            return "כרגע אני מבין הודעות טקסט ותמונות ✍️ כתוב *עזרה* לרשימת הפקודות."
        media_id, caption = wa.split_image(text)
        if media_id or text.startswith(wa.IMAGE_TAG):
            if not getattr(self.bot, "client", None):
                return "📷 קיבלתי תמונה, אבל כרגע אני קורא רק טקסט. כתוב את מספר הברקוד או את שם המוצר."
            try:
                image = wa.meta_media(media_id, self.cfg.get("access_token"))
            except Exception:
                log.exception("photo download failed")
                return "😬 לא הצלחתי להוריד את התמונה. נסה שוב, או כתוב את מספר הברקוד."
            text = caption
        try:
            if image is not None:
                return self.bot.handle(norm_phone(phone), text, name, image=image)
            return self.bot.handle(norm_phone(phone), text, name)
        except Exception:
            log.exception("bot error")
            return "😬 משהו השתבש אצלי. נסה שוב בעוד רגע."


def make_handler(app):
    cfg = app.cfg

    class H(BaseHTTPRequestHandler):
        server_version = "SmartCartBot/1.0"

        def log_message(self, fmt, *args):
            log.info("%s %s", self.address_string(), fmt % args)

        def _send(self, status, body, ctype="text/plain; charset=utf-8"):
            data = body.encode("utf-8") if isinstance(body, str) else body
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            if ctype.startswith("application/json"):
                self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(data)

        def _json(self, status, obj):
            self._send(status, json.dumps(obj, ensure_ascii=False), "application/json; charset=utf-8")

        def _local(self):
            # through a tunnel the request also comes from 127.0.0.1, so also require no forwarding headers
            fwd = self.headers.get("X-Forwarded-For") or self.headers.get("Cf-Connecting-Ip")
            return self.client_address[0] in LOCAL and not fwd

        def _body(self):
            n = int(self.headers.get("Content-Length") or 0)
            return self.rfile.read(min(n, 1_000_000)) if n else b""

        def do_GET(self):
            u = urlparse(self.path)
            q = dict(parse_qsl(u.query))
            if u.path == "/":
                return self._send(200, "SmartCart WhatsApp bot is running")
            if u.path == "/webhook":
                status, body = wa.meta_verify(q, cfg.get("verify_token"))
                return self._send(status, body)
            if u.path == "/sim":
                if not self._local():
                    return self._send(403, "simulator is only available on this computer")
                with open(os.path.join(HERE, "simulator.html"), encoding="utf-8") as fh:
                    return self._send(200, fh.read(), "text/html; charset=utf-8")
            if u.path == "/api/list":
                lst = app.bot.store.list_by_code(q.get("code"))
                if not lst:
                    return self._json(404, {"error": "unknown code"})
                return self._json(200, {"code": lst["code"], "city": lst["city"],
                                        "items": [{k: it[k] for k in ("name", "qty", "unit", "barcode", "product_name")}
                                                  for it in app.bot.store.items(lst["id"])]})
            self._send(404, "not found")

        def do_POST(self):
            u = urlparse(self.path)
            raw = self._body()
            if u.path == "/webhook":
                if not wa.meta_signature_ok(raw, self.headers.get("X-Hub-Signature-256"), cfg.get("app_secret")):
                    return self._send(401, "bad signature")
                try:
                    payload = json.loads(raw.decode("utf-8") or "{}")
                except ValueError:
                    return self._send(400, "bad json")
                self._send(200, "ok")          # answer Meta fast, reply in the background
                for msg_id, phone, name, text in wa.meta_extract(payload):
                    if not app.first_time(msg_id) or not app.allowed_phone(phone):
                        continue
                    threading.Thread(target=self._meta_reply, args=(msg_id, phone, name, text), daemon=True).start()
                return
            if u.path == "/twilio":
                params = dict(parse_qsl(raw.decode("utf-8")))
                url = (cfg.get("public_url") or "").rstrip("/") + "/twilio"
                if not wa.twilio_signature_ok(url, params, self.headers.get("X-Twilio-Signature"),
                                              cfg.get("twilio_auth_token")):
                    return self._send(401, "bad signature")
                msg_id, phone, name, text = wa.twilio_extract(params)
                if not app.allowed_phone(phone):
                    return self._send(200, wa.twiml(""), "text/xml")
                return self._send(200, wa.twiml(app.reply_text(phone, name, text)), "text/xml; charset=utf-8")
            if u.path == "/sim/send":
                if not self._local():
                    return self._send(403, "forbidden")
                req = json.loads(raw.decode("utf-8") or "{}")
                return self._json(200, {"reply": app.reply_text(req.get("phone") or "0500000001",
                                                                 req.get("name"), req.get("text") or "")})
            self._send(404, "not found")

        def _meta_reply(self, msg_id, phone, name, text):
            reply = app.reply_text(phone, name, text)
            if not cfg.get("access_token") or not cfg.get("phone_number_id"):
                log.warning("no access_token/phone_number_id, reply not sent:\n%s", reply)
                return
            wa.meta_mark_read(msg_id, cfg["access_token"], cfg["phone_number_id"])
            try:
                wa.meta_send(phone, reply, cfg["access_token"], cfg["phone_number_id"])
            except Exception as e:
                body = getattr(e, "read", lambda: b"")().decode("utf-8", "replace")
                log.error("send to %s failed: %s %s", phone, e, body)

    return H


def serve(bot, cfg, host="127.0.0.1", port=8787):
    app = App(bot, cfg)
    httpd = ThreadingHTTPServer((host, port), make_handler(app))
    print(f"SmartCart bot listening on http://{host}:{port}")
    print(f"  simulator:  http://localhost:{port}/sim")
    print(f"  Meta webhook path: /webhook   Twilio webhook path: /twilio")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0
