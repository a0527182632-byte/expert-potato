#!/bin/bash
# Daily: update the code, download today's price files, build the per-city files,
# and put them in web/ (served on port 8080) only if the build succeeded.
APP=/opt/smartcart
DATA=/var/lib/smartcart
LOG=$DATA/logs/daily.log
exec 9>$DATA/run.lock
flock -n 9 || { echo "$(date) already running" >> $LOG; exit 0; }
export PYTHONIOENCODING=utf-8 PYTHONPATH=$APP/server
cd $DATA
{
  echo "===== $(date '+%F %T') start"
  git -C $APP pull -q --depth 1 || echo "code update failed, using the old code"
  $DATA/venv/bin/pip install -q -r $APP/server/requirements.txt
  procs=1; [ "$(awk '/MemTotal/{print $2}' /proc/meminfo)" -gt 4000000 ] && procs=3
  $DATA/venv/bin/python -m smartcart_parser fetch --keep-days 3 --processes $procs
  rm -rf $DATA/web.new
  if $DATA/venv/bin/python -m smartcart_parser export-web --out $DATA/web.new \
     && [ -s $DATA/web.new/index.json ] && [ "$(ls $DATA/web.new/city-*.json | wc -l)" -ge 10 ]; then
    find $DATA/web -maxdepth 1 -name '*.json' -delete
    cp $DATA/web.new/*.json $DATA/web/
    echo "===== $(date '+%F %T') OK, $(ls $DATA/web/city-*.json | wc -l) city files"
  else
    echo "===== $(date '+%F %T') FAILED, yesterday's files stay"
  fi
  # kashrut per product from Rami Levy's catalog (slow, never blocks the prices)
  mkdir -p $DATA/kashrut
  timeout 3h $DATA/venv/bin/python $APP/server/kashrut_rl.py $DATA/kashrut || echo "kashrut step failed"
  cp $DATA/kashrut/kashrut-debug.txt $DATA/web/ 2>/dev/null
  [ -s $DATA/kashrut/kashrut-raw.json ] && cp $DATA/kashrut/kashrut-raw.json $DATA/web/
  timeout 150m $DATA/venv/bin/python $APP/server/kashrut_sp.py $DATA/kashrut --minutes 120 || echo "kashrut (Self Point) step failed"
  cp $DATA/kashrut/kashrut-sp-debug.txt $DATA/kashrut/kashrut-sp.json $DATA/web/ 2>/dev/null
  df -h / | tail -1; free -m | sed -n 2,3p
} >> $LOG 2>&1
tail -n 400 $LOG > $DATA/web/server-log.txt
