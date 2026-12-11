#!/bin/sh
# Starts the demo-data site on a free port, runs smoke.js against it, stops the server.
# Usage: sh design/tools/run_smoke.sh     exit code = smoke.js exit code. Needs python3, node and playwright.
D=$(cd "$(dirname "$0")" && pwd); PORT=${PORT:-8799}; WWW=/tmp/sc-www-smoke
PORT=$PORT sh "$D/serve.sh" "$D/../../site" "$WWW" >/tmp/sc-smoke-serve.log 2>&1 &
PID=$!; trap 'kill $PID 2>/dev/null; pkill -f "http.server $PORT" 2>/dev/null' EXIT
i=0; until python3 -c "import urllib.request;urllib.request.urlopen('http://localhost:$PORT/index.html')" 2>/dev/null; do i=$((i+1)); [ $i -gt 30 ] && { echo "server did not start"; exit 1; }; sleep 0.5; done
node "$D/smoke.js" "http://localhost:$PORT"
