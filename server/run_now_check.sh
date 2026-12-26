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
  [ -n "$old" ] || [ "$1" != run-now.txt ]   # first check after setup: just remember run-now
}

# progress report for the kashrut steps (read from the cloud via server-probe.yml)
{ date '+%F %T'
  echo "== running:"; ps -eo pid,etime,args | grep -E 'kashrut|run_daily|smartcart_parser' | grep -v grep
  echo "== kashrut.log:"; tail -25 $DATA/logs/kashrut.log 2>/dev/null
  echo "== daily.log (kashrut lines):"; grep -E 'kashrut|step failed' $DATA/logs/daily.log 2>/dev/null | tail -10
  for f in $DATA/kashrut/*debug*.txt; do [ -f "$f" ] && { echo "== $f ($(stat -c %y "$f"))"; tail -c 15000 "$f"; }; done
  ls -la $DATA/kashrut 2>/dev/null
} > $DATA/web/kashrut-status.txt 2>&1

# WhatsApp bot: keep it running (does nothing until its settings exist)
/bin/bash /opt/smartcart/server/bot_run.sh >> $DATA/logs/bot-run.log 2>&1

# server/probe-now.txt changes -> look for more kashrut sources now (a few minutes, runs beside
# anything else; the probe script is taken straight from GitHub so it needs no code update)
if changed probe-now.txt; then
  curl -fsS --max-time 30 "$RAW/kashrut_probe.py" -o $DATA/kashrut/probe.py \
    && timeout 10m $DATA/venv/bin/python $DATA/kashrut/probe.py $DATA/kashrut $DATA/web > /dev/null 2>&1
  cp $DATA/kashrut/kashrut-probe-debug.txt $DATA/web/ 2>/dev/null
fi

# second price run every afternoon (from 15:00 Israel time), added 19.12.2026: some chains put
# out their first files of the day only after the 06:30 run (Osher Ad at 07:00-08:00, so its
# prices stayed on 8.12 for 11 days), and many chains publish fresher prices during the day.
# Runs once a day; skips kashrut (that is done after the morning run).
late_due(){
  [ "$(TZ=Asia/Jerusalem date +%H)" -ge 15 ] || return 1
  local today; today=$(TZ=Asia/Jerusalem date +%F)
  [ "$(cat $DATA/late-run.seen 2>/dev/null)" = "$today" ] && return 1
  echo "$today" > $DATA/late-run.seen
}

if changed run-now.txt; then
  /bin/bash /opt/smartcart/server/run_daily.sh
elif late_due; then
  SC_LATE=1 /bin/bash /opt/smartcart/server/run_daily.sh
else
  # kashrut only; waits for its turn if the daily job is running (its change stays unread until then)
  exec 9>$DATA/run.lock; flock -n 9 || exit 0
  exec 8>$DATA/kashrut.lock; flock -n 8 || exit 0
  changed kashrut-now.txt || exit 0
  git -C /opt/smartcart fetch -q --depth 1 origin main && git -C /opt/smartcart reset -q --hard FETCH_HEAD
  /bin/bash /opt/smartcart/server/kashrut_all.sh >> $DATA/logs/kashrut.log 2>&1
fi
