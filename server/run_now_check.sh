#!/bin/bash
# Every 10 minutes (cron). Two "run now" switches on GitHub (main):
#  server/run-now.txt changes     -> the whole daily job (prices + kashrut)
#  server/kashrut-now.txt changes -> only the kashrut step
DATA=/var/lib/smartcart
RAW=https://raw.githubusercontent.com/a0527182632-byte/expert-potato/main/server

changed(){ # $1 = file name; true once when the file on GitHub changed
  local new old
  new=$(curl -fsS --max-time 20 "$RAW/$1") || return 1
  old=$(cat $DATA/${1%.txt}.seen 2>/dev/null)
  [ "$new" = "$old" ] && return 1
  echo "$new" > $DATA/${1%.txt}.seen
  [ -n "$old" ] || [ "$1" = kashrut-now.txt ]   # first check after setup: just remember run-now
}

if changed run-now.txt; then
  /bin/bash /opt/smartcart/server/run_daily.sh
else
  # kashrut only; waits for its turn if the daily job is running (its change stays unread until then)
  exec 9>$DATA/run.lock; flock -n 9 || exit 0
  changed kashrut-now.txt || exit 0
  git -C /opt/smartcart pull -q --depth 1
  /bin/bash /opt/smartcart/server/kashrut_all.sh >> $DATA/logs/kashrut.log 2>&1
fi
