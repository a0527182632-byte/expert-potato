"""SmartCart WhatsApp bot – command line.

  python -m smartcart_bot sim                 chat with the bot in this terminal
  python -m smartcart_bot serve               webhook server + browser simulator (http://localhost:8787/sim)
  python -m smartcart_bot say "תוסיף חלב"     send one message, print the reply

Settings come from data/bot_config.json (see bot_config.example.json), and can be
overridden by environment variables SMARTCART_<KEY> (e.g. SMARTCART_ACCESS_TOKEN).
Prices come from data/web (made each morning by `smartcart_parser export-web`);
if that folder does not exist, the bot uses a small demo city so it can be tried.
"""
import argparse
import json
import logging
import os
import sys

from .bot import APP_URL, Bot
from .prices import PriceData
from .store import ListStore

HERE = os.path.dirname(os.path.abspath(__file__))
KEYS = ("verify_token", "app_secret", "access_token", "phone_number_id", "twilio_auth_token",
        "public_url", "allowed_numbers", "default_city", "app_url", "port", "host",
        "anthropic_api_key", "ai_model", "ai_effort", "firebase_key_file", "firebase_project")


def load_config(path):
    cfg = {}
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            cfg = json.load(fh)
    for k in KEYS:
        v = os.environ.get("SMARTCART_" + k.upper())
        if v:
            cfg[k] = v.split(",") if k == "allowed_numbers" else v
    return cfg


def build(args, cfg):
    web_dir = args.web_dir
    demo = False
    if not os.path.exists(os.path.join(web_dir, "index.json")):
        web_dir, demo = os.path.join(HERE, "demo_web"), True
    prices = PriceData(web_dir)
    default_city = cfg.get("default_city") or ("ירושלים (דמו)" if demo else None)
    os.makedirs(os.path.dirname(os.path.abspath(args.lists_db)), exist_ok=True)
    store = ListStore(args.lists_db, default_city=default_city)
    bot = Bot(store, prices, app_url=cfg.get("app_url", APP_URL))
    if demo:
        print(f"⚠️  {args.web_dir} not found – using DEMO prices (not real).", file=sys.stderr)
    key = cfg.get("anthropic_api_key") or os.environ.get("ANTHROPIC_API_KEY")
    if not key or getattr(args, "no_ai", False):
        print("note: no anthropic_api_key – the bot understands fixed commands only (no AI).", file=sys.stderr)
        return bot
    import anthropic
    from .agent import Agent
    fs = None
    if cfg.get("firebase_key_file"):
        try:
            from .applink import Firestore
            fs = Firestore(cfg["firebase_key_file"], cfg.get("firebase_project"))
        except Exception as e:
            print(f"note: app link is off ({e})", file=sys.stderr)
    return Agent(bot, anthropic.Anthropic(api_key=key), model=cfg.get("ai_model"),
                 effort=cfg.get("ai_effort") or "low", fs=fs)


def cmd_sim(args, cfg):
    bot = build(args, cfg)
    print("SmartCart – סימולטור. כתוב הודעה (exit ליציאה). '/phone 0502222222' מחליף שולח.\n")
    phone = args.phone
    print(bot.handle(phone, "עזרה"), "\n")
    while True:
        try:
            line = input(f"[{phone}] > ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if line in ("exit", "quit", "יציאה"):
            return 0
        if line.startswith("/phone "):
            phone = line.split(None, 1)[1]
            continue
        if line:
            print("\n" + bot.handle(phone, line) + "\n")


def cmd_say(args, cfg):
    bot = build(args, cfg)
    for msg in args.text:
        print(f"> {msg}\n{bot.handle(args.phone, msg)}\n")
    return 0


def cmd_serve(args, cfg):
    from .server import serve
    bot = build(args, cfg)
    missing = [k for k in ("verify_token", "app_secret", "access_token", "phone_number_id") if not cfg.get(k)]
    if missing:
        print("note: Meta Cloud API not fully configured (missing: " + ", ".join(missing) +
              "). The simulator works; real WhatsApp messages will not be answered yet.")
    if not cfg.get("allowed_numbers"):
        print("note: allowed_numbers is empty – anyone who finds the number can use the bot.")
    return serve(bot, cfg, host=args.host or cfg.get("host") or "127.0.0.1", port=int(args.port or cfg.get("port") or 8787))


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="smartcart_bot", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default="data/bot_config.json")
    ap.add_argument("--web-dir", default="data/web", help="per-city price JSON (export-web output)")
    ap.add_argument("--lists-db", default="data/bot_lists.db", help="SQLite file for the shared lists")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("sim")
    p.add_argument("--phone", default="0501111111")
    p = sub.add_parser("say")
    p.add_argument("text", nargs="+")
    p.add_argument("--phone", default="0501111111")
    ap.add_argument("--no-ai", action="store_true", help="fixed commands only, even with an API key")
    p = sub.add_parser("serve")
    p.add_argument("--host")
    p.add_argument("--port", type=int)
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = load_config(args.config)
    return {"sim": cmd_sim, "say": cmd_say, "serve": cmd_serve}[args.cmd](args, cfg)
