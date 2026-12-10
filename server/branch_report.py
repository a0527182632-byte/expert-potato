"""Daily report on the branch files (server/run_daily.sh writes it to web/branches-report.txt).

  python branch_report.py <branches/index.json> <seen.json>

Lists branches and chains that appear for the first time (seen.json keeps every branch ever seen,
with its first and last day), branches seen before that are missing today, and branches whose
price file is more than 3 days old.
"""
import json
import os
import sys
from datetime import date, timedelta


def main(index_path, seen_path):
    idx = json.load(open(index_path, encoding="utf-8"))
    cols = idx["cols"]
    today = date.today().isoformat()
    seen = json.load(open(seen_path, encoding="utf-8")) if os.path.exists(seen_path) else {}
    first_run = not seen
    known_chains = {v["chain"] for v in seen.values()}
    now = {}
    for row in idx["branches"]:
        b = dict(zip(cols, row))
        now[f"{b['chain']}:{b['store']}"] = b
    new = [k for k in now if k not in seen]
    gone = [k for k, v in seen.items() if k not in now and v.get("last") != today]
    old_day = (date.today() - timedelta(days=3)).isoformat()
    stale = [k for k, b in now.items() if (b.get("date") or "")[:10] < old_day]
    for k, b in now.items():
        v = seen.setdefault(k, {"first": today, "chain": b["chain"]})
        v.update(last=today, chain_name=b["chain_name"], name=b["name"], city=b["city"])
    chains = sorted({now[k]["chain_name"] for k in now})
    print(f"{today}: {len(now)} branches with prices, {len(chains)} chains"
          f" ({len(seen)} branches seen since the start)")
    if not first_run:
        new_chains = sorted({now[k]["chain_name"] for k in new if now[k]["chain"] not in known_chains})
        if new_chains:
            print("NEW CHAINS: " + ", ".join(new_chains))
        print(f"new branches: {len(new)}")
        for k in new:
            b = now[k]
            print(f"  + {b['chain_name']} {b['store']} {b['name']} {b['city'] or ''}")
    print(f"missing today (kept with their last prices if still in the database): {len(gone)}")
    for k in gone[:200]:
        v = seen[k]
        print(f"  - {v.get('chain_name')} {k.split(':', 1)[1]} {v.get('name')} (last {v.get('last')})")
    print(f"price file older than 3 days: {len(stale)}")
    for k in stale[:200]:
        b = now[k]
        print(f"  ! {b['chain_name']} {b['store']} {b['name']} ({b.get('date')})")
    nop = idx.get("no_prices", [])
    print(f"branches in the Stores files with no price file: {len(nop)}")
    for c in nop[:200]:
        print(f"  ? {c[1]} {c[2]} {c[3]} {c[4] or ''}")
    tmp = seen_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(seen, fh, ensure_ascii=False)
    os.replace(tmp, seen_path)


if __name__ == "__main__":
    main(*sys.argv[1:3])
