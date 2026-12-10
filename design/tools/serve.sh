#!/bin/sh
# Serves a copy of site/ (or another folder given as $1) with demo prices on http://localhost:${PORT:-8765}
# Usage: sh design/tools/serve.sh [site_dir] [www_dir]
set -e
SITE=$(cd "${1:-$(dirname "$0")/../../site}" && pwd); WWW=${2:-/tmp/sc-www}; PORT=${PORT:-8765}
rm -rf "$WWW"; mkdir -p "$WWW"
for f in "$SITE"/*; do ln -s "$f" "$WWW/"; done
rm -f "$WWW/data"; python3 "$(dirname "$0")/make_demo_data.py" "$WWW" >/dev/null
cd "$WWW" && exec python3 -m http.server "$PORT"
