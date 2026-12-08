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
elif changed kashrut-now.txt; then
  exec 8>$DATA/kashrut.lock; flock -n 8 || exit 0
  git -C /opt/smartcart pull -q --depth 1
  mkdir -p $DATA/kashrut
  timeout 3h $DATA/venv/bin/python /opt/smartcart/server/kashrut_rl.py $DATA/kashrut >> $DATA/logs/kashrut.log 2>&1
  cp $DATA/kashrut/kashrut-debug.txt $DATA/web/ 2>/dev/null
  [ -s $DATA/kashrut/kashrut-raw.json ] && cp $DATA/kashrut/kashrut-raw.json $DATA/web/
  timeout 150m $DATA/venv/bin/python /opt/smartcart/server/kashrut_sp.py $DATA/kashrut --minutes 120 >> $DATA/logs/kashrut.log 2>&1
  cp $DATA/kashrut/kashrut-sp-debug.txt $DATA/kashrut/kashrut-sp.json $DATA/web/ 2>/dev/null
fi
