"""Command line: python -m smartcart_parser <command> ...

  ingest   <files or folders...>   parse transparency files into SQLite
  fetch    [--chains ...]          download today's files with il-supermarket-scraper, then ingest
  online   [--store ...]           pull kosher online stores (Mehadrin Online, ...) into SQLite
  export   --out data.json         write the normalized JSON for the prototype / Google Sheet
  export-web --out data/web       compact per-city JSON for the SmartCart web page
  compare  <barcode> [...]         print cheapest offers per chain for the given barcodes
"""
import argparse
import json
import time
from datetime import datetime
import csv
import glob
import os
import sys

from . import db as dbm
from . import selfpoint
from . import cerberus_web
from .chains import ALL_SCRAPERS, DEFAULT_SCRAPERS
from .parsers import parse_file

EXTS = (".xml", ".gz", ".zip")


def _iter_paths(inputs):
    for item in inputs:
        if os.path.isdir(item):
            for root, _dirs, files in os.walk(item):
                for f in sorted(files):
                    if f.lower().endswith(EXTS) or "." not in f:
                        yield os.path.join(root, f)
        else:
            for p in glob.glob(item) or [item]:
                yield p


def _load_city_csv(path):
    if not path:
        return None
    out = {}
    with open(path, encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            code = (row.get("סמל_ישוב") or row.get("city_code") or "").strip()
            name = (row.get("שם_ישוב") or row.get("city_name") or "").strip()
            if code and name:
                out[code.lstrip("0") or "0"] = name
    return out


def _order(path):
    """Stores first, then prices, then promos (promos reference prices)."""
    n = os.path.basename(path).lower()
    return (0 if n.startswith("store") else 1 if n.startswith("price") else 2, n)


def cmd_ingest(args):
    con = dbm.connect(args.db)
    cities = _load_city_csv(args.cities)
    paths = sorted(set(_iter_paths(args.inputs)), key=_order)
    totals = {}
    for path in paths:
        name = os.path.basename(path)
        if not args.force and dbm.already_loaded(con, name):
            continue
        try:
            kind, info, rows = parse_file(path, city_codes=cities)
            if kind == "stores":
                n = dbm.load_stores(con, rows)
            elif kind in ("pricefull", "price"):
                n = dbm.load_prices(con, rows, file_name=name, replace_store=(kind == "pricefull"))
            else:
                n = dbm.load_promos(con, rows, file_name=name, replace_store=(kind == "promofull"))
            dbm.mark_file(con, name, kind, info.get("chain_id"), info.get("store_id"), n)
            con.commit()
            totals[kind] = totals.get(kind, 0) + n
            print(f"OK   {name}: {n} {kind} rows")
        except Exception as exc:  # keep going: one broken file must not stop the run
            con.rollback()
            print(f"FAIL {name}: {exc}", file=sys.stderr)
    print("summary:", totals or "nothing new")
    return 0


def cmd_fetch(args):
    try:
        from il_supermarket_scarper import ScarpingTask
        from il_supermarket_scarper.scrappers_factory import ScraperFactory
        try:
            from il_supermarket_scarper.utils import FileTypesFilters
        except ImportError:
            from il_supermarket_scarper.utils.file_types import FileTypesFilters
    except ImportError:
        print("il-supermarket-scraper is not installed: pip install il-supermarket-scraper", file=sys.stderr)
        return 2
    if args.keep_days is not None:
        # make room first: the files of earlier runs are already in the DB (the disk was 88% full
        # on 10.12.2026 and every chain makes today's download much bigger)
        _cleanup_dumps(args.dumps, args.keep_days)
    names = args.chains or DEFAULT_SCRAPERS
    if names == ["all"]:
        # every chain the scraper knows (its own list, so new chains come in by themselves)
        try:
            names = [m.name for m in ScraperFactory]
        except TypeError:
            names = []
        names = list(dict.fromkeys(names + ALL_SCRAPERS))
        print(f"fetch: all chains ({len(names)})")
    # Cerberus chains (Rami Levy, Yochananof, Osher Ad...) come from the web portal:
    # the scraper's FTP-TLS login is rejected by the server since Dec 2026.
    web_names = [n for n in names if n in cerberus_web.ACCOUNTS and not args.cerberus_ftp]
    names = [n for n in names if n not in web_names]
    for n in web_names:
        try:
            cerberus_web.fetch_chain(n, args.dumps, limit=args.limit)
        except Exception as exc:
            print(f"FAIL {n} (Cerberus web portal): {exc}", file=sys.stderr)
    if names:
        missing = [n for n in names if not hasattr(ScraperFactory, n)]
        if missing:
            print(f"skip (this scraper version doesn't know them): {' '.join(missing)}", file=sys.stderr)
        scrapers = [getattr(ScraperFactory, n) for n in names if n not in missing]
        types = [FileTypesFilters.STORE_FILE, FileTypesFilters.PRICE_FULL_FILE, FileTypesFilters.PROMO_FULL_FILE]
        task = ScarpingTask(
            enabled_scrapers=[s.name for s in scrapers],
            files_types=[t.name for t in types],
            multiprocessing=args.processes,
            output_configuration={"output_mode": "disk", "base_storage_path": args.dumps},
        )
        # Only today's files: several portals list months of history and the scraper
        # would otherwise download all of it (13 GB on the first run, 1 Dec 2026).
        when = None if args.all_dates else datetime.now()
        task.start(limit=args.limit, when_date=when)
        task.join()
    args.inputs = [args.dumps]
    rc = cmd_ingest(args)
    if args.keep_days is not None and rc == 0:
        _cleanup_dumps(args.dumps, args.keep_days)
    return rc


def _cleanup_dumps(folder, keep_days):
    """Delete downloaded files older than keep_days (already ingested into the DB)."""
    cutoff = time.time() - keep_days * 86400
    freed = removed = 0
    for root, _dirs, files in os.walk(folder):
        for f in files:
            path = os.path.join(root, f)
            try:
                if os.path.getmtime(path) < cutoff:
                    freed += os.path.getsize(path)
                    os.remove(path)
                    removed += 1
            except OSError:
                pass
    print(f"cleanup: removed {removed} dump files older than {keep_days} days, freed {freed / 1e9:.1f} GB")


def cmd_online_snapshot(args):
    store = selfpoint.STORES[args.store]
    cache = args.cache or os.path.join(os.path.dirname(os.path.abspath(args.out)), f"{args.store}-barcodes.json")
    try:
        snap = selfpoint.snapshot(store, selfpoint.urllib_fetcher(), cache_path=cache, delay=args.delay,
                                  max_details=args.max_details)
    except selfpoint.Blocked as exc:
        print(f"BLOCKED {store['name']}: {exc}. Yesterday's file stays.", file=sys.stderr)
        return 3
    if snap["count"] < 100:
        print(f"only {snap['count']} products: not saved", file=sys.stderr)
        return 4
    tmp = args.out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(snap, fh, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, args.out)
    print(f"OK   {store['name']}: {snap['count']} products, {snap['with_barcode']} with barcode -> {args.out}")
    return 0


def cmd_online_load(args):
    con = dbm.connect(args.db)
    rc = 0
    for path in args.files:
        if not os.path.exists(path):
            print(f"skip {path}: no file")
            continue
        with open(path, encoding="utf-8") as fh:
            snap = json.load(fh)
        age = (datetime.now() - datetime.fromisoformat(snap["generated_at"])).total_seconds() / 86400
        if age > args.max_age_days:
            print(f"skip {path}: {age:.1f} days old")
            continue
        store = selfpoint.STORES[snap["store"]]
        n = selfpoint.load_into_db(con, store, snap["products"], dbm, replace=True)
        con.commit()
        print(f"OK   {store['name']}: {n} products from {os.path.basename(path)} ({snap['generated_at']})")
    return rc


def cmd_online(args):
    con = dbm.connect(args.db)
    keys = args.store or ["mehadrin_online"]
    barcodes = list(args.barcodes or [])
    if args.barcodes_from_db:
        barcodes += [r[0] for r in con.execute("SELECT barcode FROM products WHERE barcode IS NOT NULL")]
    if args.barcodes_file:
        with open(args.barcodes_file, encoding="utf-8") as fh:
            barcodes += [ln.strip() for ln in fh if ln.strip().isdigit()]
    if args.popular:
        # products carried by the most chains: the ones a shopping list is likely to hold
        barcodes += [r[0] for r in con.execute(
            """SELECT product_key FROM prices WHERE product_key NOT LIKE '%:%' AND chain_id NOT LIKE 'selfpoint:%'
               GROUP BY product_key ORDER BY COUNT(DISTINCT chain_id) DESC, COUNT(*) DESC LIMIT ?""",
            (args.popular,))]
    barcodes = list(dict.fromkeys(barcodes))
    for key in keys:
        store = selfpoint.STORES[key]
        close = None
        fetch = selfpoint.urllib_fetcher()
        if args.playwright:
            fetch, close = selfpoint.playwright_fetcher(store["domain"], headless=not args.show_browser)
        try:
            if barcodes:
                n = 0
                for i in range(0, len(barcodes), 400):   # commit as we go, so a block keeps what was found
                    found = selfpoint.lookup_barcodes(store, barcodes[i:i + 400], fetch, delay=args.delay)
                    n += selfpoint.load_into_db(con, store, found.values(), dbm, replace=False)
                    con.commit()
                    print(f"     {min(i + 400, len(barcodes))}/{len(barcodes)} barcodes checked, {n} found", flush=True)
            else:
                products = selfpoint.iter_catalog(store, fetch, delay=args.delay, limit=args.limit)
                n = selfpoint.load_into_db(con, store, products, dbm, replace=True)
            con.commit()
            print(f"OK   {store['name']}: {n} products")
        except selfpoint.Blocked as exc:
            con.rollback()
            print(f"BLOCKED {store['name']}: {exc}. Try --playwright from an Israeli IP, slower --delay.",
                  file=sys.stderr)
        finally:
            if close:
                close()
    return 0


def cmd_export(args):
    con = dbm.connect(args.db)
    data = dbm.export_json(con, args.out, barcodes=args.barcodes)
    print(f"wrote {args.out}: {len(data['products'])} products, {len(data['offers'])} offers, "
          f"{len(data['stores'])} stores")
    return 0


def cmd_export_web(args):
    from .webexport import export_web
    con = dbm.connect(args.db)
    idx = export_web(con, args.out, cities=args.cities, min_chains=args.min_chains,
                     branches=not args.no_branches)
    print(f"wrote {args.out}: {len(idx['cities'])} city files, {idx.get('branches', 0)} branch files")
    return 0


def cmd_compare(args):
    con = dbm.connect(args.db)
    for bc in args.barcodes:
        rows = con.execute(
            """SELECT chain_name, store_name, city, item_name, price, promo_unit_price, sale_price, in_stock,
                      MIN(COALESCE(promo_unit_price, sale_price, price), price) AS best
               FROM v_offers WHERE product_key=? GROUP BY chain_id, store_id ORDER BY best LIMIT ?""",
            (bc, args.top)).fetchall()
        print(f"\n{bc}:")
        if not rows:
            print("  no offers")
        for r in rows:
            stock = "" if r["in_stock"] is None else ("  במלאי" if r["in_stock"] else "  חסר במלאי")
            promo = f"  (מבצע {r['promo_unit_price']:.2f})" if r["promo_unit_price"] else ""
            sale = f"  (מחיר אתר {r['sale_price']:.2f})" if r["sale_price"] else ""
            print(f"  {r['best']:7.2f}  {r['chain_name']} / {r['store_name'] or ''} {r['city'] or ''}"
                  f"  [{r['item_name']}] {promo}{sale}{stock}")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="smartcart_parser", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default="data/smartcart.db", help="SQLite file (default data/smartcart.db)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("ingest")
    p.add_argument("inputs", nargs="+")
    p.add_argument("--cities", help="CSV of CBS locality codes (סמל_ישוב,שם_ישוב)")
    p.add_argument("--force", action="store_true", help="reload files already ingested")
    p.set_defaults(func=cmd_ingest)

    p = sub.add_parser("fetch")
    p.add_argument("--chains", nargs="*", help="scraper names, e.g. SHUFERSAL RAMI_LEVY, or: all")
    p.add_argument("--dumps", default="dumps")
    p.add_argument("--limit", type=int)
    p.add_argument("--processes", type=int, default=3)
    p.add_argument("--cities")
    p.add_argument("--force", action="store_true")
    p.add_argument("--cerberus-ftp", action="store_true",
                   help="use the scraper's FTP for Rami Levy/Yochananof/Osher Ad instead of the web portal")
    p.add_argument("--all-dates", action="store_true", help="download every file the portals list, not only today's")
    p.add_argument("--keep-days", type=float, default=None,
                   help="before downloading and after a successful ingest, delete dump files older "
                        "than N days (0.5 = 12 hours)")
    p.set_defaults(func=cmd_fetch)

    p = sub.add_parser("online")
    p.add_argument("--store", nargs="*", choices=sorted(selfpoint.STORES))
    p.add_argument("--barcodes", nargs="*", help="look up only these barcodes")
    p.add_argument("--barcodes-from-db", action="store_true", help="look up every barcode already in the DB")
    p.add_argument("--barcodes-file", help="text file, one barcode per line")
    p.add_argument("--popular", type=int, help="look up the N products carried by the most chains")
    p.add_argument("--limit", type=int, help="max products for a catalog pull")
    p.add_argument("--delay", type=float, default=1.0, help="seconds between requests (be polite)")
    p.add_argument("--playwright", action="store_true", help="fetch through a real browser session")
    p.add_argument("--show-browser", action="store_true")
    p.set_defaults(func=cmd_online)

    p = sub.add_parser("online-snapshot", help="pull a Self Point store's whole catalog (with barcodes) "
                       "into one JSON file; run from a home connection (cloud IPs are blocked)")
    p.add_argument("--store", default="mehadrin_online", choices=sorted(selfpoint.STORES))
    p.add_argument("--out", required=True)
    p.add_argument("--cache", help="barcode cache file (default: next to --out)")
    p.add_argument("--delay", type=float, default=1.0)
    p.add_argument("--max-details", type=int, help="at most N new barcode lookups this run")
    p.set_defaults(func=cmd_online_snapshot)

    p = sub.add_parser("online-load", help="load snapshot files made by online-snapshot into the DB")
    p.add_argument("files", nargs="+")
    p.add_argument("--max-age-days", type=float, default=3, help="skip older snapshots")
    p.set_defaults(func=cmd_online_load)

    p = sub.add_parser("export")
    p.add_argument("--out", default="data/smartcart.json")
    p.add_argument("--barcodes", nargs="*")
    p.set_defaults(func=cmd_export)

    p = sub.add_parser("export-web", help="compact per-city JSON for the web prototype")
    p.add_argument("--out", default="data/web")
    p.add_argument("--cities", nargs="*", help="only these cities (default: every city with --min-chains chains)")
    p.add_argument("--min-chains", type=int, default=3)
    p.add_argument("--no-branches", action="store_true",
                   help="skip the per-branch files (branches/<chain>-<store>.json)")
    p.set_defaults(func=cmd_export_web)

    p = sub.add_parser("compare")
    p.add_argument("barcodes", nargs="+")
    p.add_argument("--top", type=int, default=10)
    p.set_defaults(func=cmd_compare)

    args = ap.parse_args(argv)
    os.makedirs(os.path.dirname(os.path.abspath(args.db)), exist_ok=True)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
