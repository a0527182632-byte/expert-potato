"""WhatsApp transports: Meta Cloud API (recommended) and Twilio.

Meta WhatsApp Cloud API
  GET  /webhook   verification: echoes hub.challenge when hub.verify_token matches
  POST /webhook   incoming messages (JSON). Signed with X-Hub-Signature-256
                  (HMAC-SHA256 of the raw body with the app secret).
  Replies are sent with POST https://graph.facebook.com/<ver>/<phone_number_id>/messages

Twilio
  POST /twilio    form-encoded (From=whatsapp:+972..., Body=...). Signed with
                  X-Twilio-Signature (HMAC-SHA1 of URL + sorted params, base64).
                  The reply goes back in the HTTP response as TwiML.
"""
import base64
import hashlib
import hmac
import json
import logging
import urllib.request
from xml.sax.saxutils import escape

log = logging.getLogger("smartcart_bot")

GRAPH_VERSION = "v23.0"


# ---------------- Meta Cloud API ----------------
def meta_verify(query, verify_token):
    """Handle the GET verification. Returns (status, body)."""
    if query.get("hub.mode") == "subscribe" and verify_token and query.get("hub.verify_token") == verify_token:
        return 200, query.get("hub.challenge", "")
    return 403, "forbidden"


def meta_signature_ok(raw_body, header, app_secret):
    if not app_secret:
        return True        # not configured (local testing only)
    if not header or not header.startswith("sha256="):
        return False
    want = hmac.new(app_secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(want, header[7:])


def meta_extract(payload):
    """Incoming text messages from a webhook payload: [(msg_id, phone, name, text)]."""
    out = []
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            names = {c.get("wa_id"): (c.get("profile") or {}).get("name") for c in value.get("contacts", [])}
            for m in value.get("messages", []):
                text = None
                if m.get("type") == "text":
                    text = (m.get("text") or {}).get("body")
                elif m.get("type") == "button":
                    text = (m.get("button") or {}).get("text")
                elif m.get("type") == "interactive":
                    it = m.get("interactive") or {}
                    text = (it.get("button_reply") or it.get("list_reply") or {}).get("title")
                elif m.get("type") == "image":           # photo of a barcode / product / list
                    img = m.get("image") or {}
                    text = IMAGE_TAG + (img.get("id") or "") + "\n" + (img.get("caption") or "")
                if text is None:
                    text = "__unsupported__"
                out.append((m.get("id"), m.get("from"), names.get(m.get("from")), text))
    return out


IMAGE_TAG = "__image__:"


def split_image(text):
    """'__image__:<media id>\n<caption>' -> (media_id, caption); other text -> (None, text)."""
    if not (text or "").startswith(IMAGE_TAG):
        return None, text
    head, _, caption = text[len(IMAGE_TAG):].partition("\n")
    return head or None, caption


def meta_media(media_id, token, timeout=30, max_bytes=5_000_000):
    """Download a photo the user sent: (bytes, mime)."""
    hdr = {"Authorization": f"Bearer {token}"}
    req = urllib.request.Request(f"https://graph.facebook.com/{GRAPH_VERSION}/{media_id}", headers=hdr)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        info = json.loads(r.read().decode())
    with urllib.request.urlopen(urllib.request.Request(info["url"], headers=hdr), timeout=timeout) as r:
        data = r.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError("photo too big")
    return data, (info.get("mime_type") or "image/jpeg").split(";")[0]


def meta_send(to, body, token, phone_number_id, timeout=20):
    url = f"https://graph.facebook.com/{GRAPH_VERSION}/{phone_number_id}/messages"
    data = json.dumps({"messaging_product": "whatsapp", "recipient_type": "individual", "to": to,
                       "type": "text", "text": {"preview_url": True, "body": body[:4096]}}).encode()
    req = urllib.request.Request(url, data=data, method="POST",
                                 headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode() or "{}")


def meta_mark_read(msg_id, token, phone_number_id, timeout=10):
    url = f"https://graph.facebook.com/{GRAPH_VERSION}/{phone_number_id}/messages"
    data = json.dumps({"messaging_product": "whatsapp", "status": "read", "message_id": msg_id}).encode()
    req = urllib.request.Request(url, data=data, method="POST",
                                 headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=timeout).read()
    except Exception as e:  # cosmetic only
        log.debug("mark read failed: %s", e)


# ---------------- Twilio ----------------
def twilio_signature_ok(url, params, header, auth_token):
    if not auth_token:
        return True
    s = url + "".join(k + params[k] for k in sorted(params))
    want = base64.b64encode(hmac.new(auth_token.encode(), s.encode(), hashlib.sha1).digest()).decode()
    return bool(header) and hmac.compare_digest(want, header)


def twilio_extract(params):
    phone = (params.get("From") or "").replace("whatsapp:", "").lstrip("+")
    return params.get("MessageSid"), phone, params.get("ProfileName"), params.get("Body") or ""


def twiml(text):
    return f'<?xml version="1.0" encoding="UTF-8"?><Response><Message>{escape(text[:1600])}</Message></Response>'
