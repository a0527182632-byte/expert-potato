#!/bin/bash
# Daily: update the code, download today's price files, build the per-city files,
# and put them in web/ (served on port 8080) only if the build succeeded.
APP=/opt/smartcart
DATA=/var/lib/smartcart
LOG=$DATA/logs/daily.log
# one run at a time (the lock stays held across the restart below: fd 9 is inherited)
if [ -z "$SC_UPDATED" ]; then
  exec 9>$DATA/run.lock
  flock -n 9 || { echo "$(date) already running" >> $LOG; exit 0; }
fi
# update the code, then start again from the new copy of this file (bash reads a script
#    while running it, so it must not change under a running script).
#    A shallow "git pull" refuses new commits ("divergent branches"), so fetch + reset.
if [ -z "$SC_UPDATED" ]; then
  { git -C $APP fetch -q --depth 1 origin main && git -C $APP reset -q --hard FETCH_HEAD; } >> $LOG 2>&1 \
    || echo "$(date '+%F %T') code update failed, using the old code" >> $LOG
  export SC_UPDATED=1; exec /bin/bash $APP/server/run_daily.sh
fi
export PYTHONIOENCODING=utf-8 PYTHONPATH=$APP/server
cd $DATA
{
  echo "===== $(date '+%F %T') start"
  echo "code: $(git -C $APP log -1 --format='%h %cd %s' --date=format:'%F %T')"
  $DATA/venv/bin/pip install -q -r $APP/server/requirements.txt
  procs=1; [ "$(awk '/MemTotal/{print $2}' /proc/meminfo)" -gt 4000000 ] && procs=3
  $DATA/venv/bin/python -m smartcart_parser fetch --keep-days 3 --processes $procs
  rm -rf $DATA/web.new
  if $DATA/venv/bin/python -m smartcart_parser export-web --out $DATA/web.new \
     && [ -s $DATA/web.new/index.json ] && [ "$(ls $DATA/web.new/city-*.json | wc -l)" -ge 10 ]; then
    find $DATA/web -maxdepth 1 -name '*.json' -delete
    cp $DATA/web.new/*.json $DATA/web/
    cp $DATA/kashrut/kashrut.json $DATA/web/ 2>/dev/null   # keep yesterday's kashrut until tonight's is built
    echo "===== $(date '+%F %T') OK, $(ls $DATA/web/city-*.json | wc -l) city files"
  else
    echo "===== $(date '+%F %T') FAILED, yesterday's files stay"
  fi
  /bin/bash $APP/server/kashrut_all.sh
  df -h / | tail -1; free -m | sed -n 2,3p
} >> $LOG 2>&1
tail -n 400 $LOG > $DATA/web/server-log.txt
