#!/bin/bash
# Runs the daily job now when server/run-now.txt on GitHub (main) changes.
DATA=/var/lib/smartcart
URL=https://raw.githubusercontent.com/a0527182632-byte/expert-potato/main/server/run-now.txt
new=$(curl -fsS --max-time 20 "$URL") || exit 0
old=$(cat $DATA/run-now.seen 2>/dev/null)
[ "$new" = "$old" ] && exit 0
echo "$new" > $DATA/run-now.seen
[ -z "$old" ] && exit 0   # first check after setup: just remember it
/bin/bash /opt/smartcart/server/run_daily.sh
