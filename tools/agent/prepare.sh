#!/usr/bin/env bash
# Builds a local copy of the published site, the way GitHub Pages serves it: site/ + today's prices
# (data branch), split like deploy.yml does. Usage: prepare.sh <repo dir> <out dir> [git ref of the site, default HEAD]
set -euo pipefail
REPO=$(cd "$1" && pwd); OUT="$2"; REF="${3:-HEAD}"
rm -rf "$OUT"; mkdir -p "$OUT/data"
git -C "$REPO" archive "$REF" site | tar -x -C "$OUT" --strip-components=1
git -C "$REPO" fetch -q --depth 1 origin data
git -C "$REPO" archive FETCH_HEAD | tar -x -C "$OUT/data"
if git -C "$REPO" cat-file -e "$REF:.github/scripts/split_prices.py" 2>/dev/null; then
  git -C "$REPO" show "$REF:.github/scripts/split_prices.py" > "$OUT/.split.py"
  python3 -I "$OUT/.split.py" "$OUT/data" | tail -1
fi
echo "site ready in $OUT"
