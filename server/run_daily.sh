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
  echo "===== $(date '+%F %T') start${SC_LATE:+ (afternoon run)}"
  echo "code: $(git -C $APP log -1 --format='%h %cd %s' --date=format:'%F %T')"
  $DATA/venv/bin/pip install -q -r $APP/server/requirements.txt
  # once a week (Sunday) take the newest scraper: chains it learns are then fetched by themselves
  # (fetch --chains all uses its list). If the new version doesn't load, go back to the old one.
  if [ "$(date +%u)" = 7 ]; then
    old=$($DATA/venv/bin/pip show il-supermarket-scraper 2>/dev/null | awk '/^Version/{print $2}')
    $DATA/venv/bin/pip install -q -U il-supermarket-scraper
    if ! $DATA/venv/bin/python -c "from il_supermarket_scarper.scrappers_factory import ScraperFactory as F; print('scraper chains:', len(list(F)))"; then
      echo "new scraper broken, back to $old"; [ -n "$old" ] && $DATA/venv/bin/pip install -q "il-supermarket-scraper==$old"
    fi
  fi
  procs=1; [ "$(awk '/MemTotal/{print $2}' /proc/meminfo)" -gt 4000000 ] && procs=3
  # the official list of towns (CBS code -> name), once a month: many chains give the town only as a code
  export SMARTCART_CITY_CODES=$DATA/city_codes.json
  if [ ! -s $SMARTCART_CITY_CODES ] || [ -n "$(find $SMARTCART_CITY_CODES -mtime +30)" ]; then
    curl -fsS --max-time 120 -o $DATA/cbs.tmp \
      "https://data.gov.il/api/3/action/datastore_search?resource_id=5c78e9fa-c2e2-4771-93ff-7f400a12f7ba&limit=5000" \
    && $DATA/venv/bin/python -c "
import json,sys
rows=json.load(open(sys.argv[1],encoding='utf-8'))['result']['records']
out={str(r.get('סמל_ישוב','')).strip():' '.join(str(r.get('שם_ישוב','')).split()) for r in rows}
out={k:v for k,v in out.items() if k.isdigit() and v}
assert len(out)>500, len(out)
json.dump(out,open(sys.argv[2],'w',encoding='utf-8'),ensure_ascii=False)
print('city codes:',len(out))" $DATA/cbs.tmp $SMARTCART_CITY_CODES \
    || echo "city codes: download failed, using the built-in list"
    rm -f $DATA/cbs.tmp
  fi
  # every chain, every branch (10.12.2026). Downloaded files are in the DB once ingested, so keep
  # only this run's (older than 12 hours are deleted before the download): the disk filled up by
  # about 7 GB a day with 3 days kept, and was 88% full on 10.12.2026.
  echo "disk before: $(df -h / | tail -1)"
  $DATA/venv/bin/python -m smartcart_parser fetch --chains all --keep-days 0.5 --processes $procs
  echo "disk after download: $(df -h / | tail -1); $(du -sh $DATA/dumps $DATA/data 2>/dev/null | tr '\n' ' ')"
  # online kosher stores that block cloud servers (Mehadrin Online): pulled on Avi's home computer,
  # uploaded to server/extra/ on GitHub, loaded here if at most 3 days old (19.12.2026)
  ls $APP/server/extra/*.json >/dev/null 2>&1 && $DATA/venv/bin/python -m smartcart_parser online-load $APP/server/extra/*.json
  rm -rf $DATA/web.new
  if $DATA/venv/bin/python -m smartcart_parser export-web --out $DATA/web.new \
     && [ -s $DATA/web.new/index.json ] && [ "$(ls $DATA/web.new/city-*.json | wc -l)" -ge 10 ]; then
    find $DATA/web -maxdepth 1 -name '*.json' -delete
    cp $DATA/web.new/*.json $DATA/web/
    # one file per branch, packed in one archive (GitHub downloads it in one go)
    rm -f $DATA/web/branches.tar.gz
    if [ -s $DATA/web.new/branches/index.json ]; then
      tar -czf $DATA/web/branches.tar.gz -C $DATA/web.new branches \
        && echo "branches: $(ls $DATA/web.new/branches | wc -l) files, $(du -h $DATA/web/branches.tar.gz | cut -f1) packed"
    fi
    # new branches / chains since earlier runs, and branches whose prices are old (web/branches-report.txt)
    $DATA/venv/bin/python $APP/server/branch_report.py $DATA/web.new/branches/index.json $DATA/branches-seen.json \
      > $DATA/web/branches-report.txt 2>&1 && head -n 30 $DATA/web/branches-report.txt
    cp $DATA/kashrut/kashrut.json $DATA/web/ 2>/dev/null   # keep yesterday's kashrut until tonight's is built
    echo "===== $(date '+%F %T') OK, $(ls $DATA/web/city-*.json | wc -l) city files"
    # Tell GitHub right away that new prices are ready (GitHub's own hourly schedule skips runs,
    # e.g. all of 12.12.2026). Needs a token in $DATA/github_token (fine-grained, this repo only,
    # Actions: read and write). Without it, the hourly "Server probe" starts the copy instead.
    if [ -s $DATA/github_token ]; then
      code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 30 -X POST \
        -H "Authorization: Bearer $(tr -d ' \r\n' < $DATA/github_token)" -H "Accept: application/vnd.github+json" \
        https://api.github.com/repos/a0527182632-byte/expert-potato/actions/workflows/pull-prices.yml/dispatches \
        -d '{"ref":"main"}')
      echo "told GitHub to copy the prices: HTTP $code (204 = OK)"
    else
      echo "no $DATA/github_token: the hourly probe will start the copy"
    fi
  else
    echo "===== $(date '+%F %T') FAILED, yesterday's files stay"
  fi
  # the afternoon run (SC_LATE, from run_now_check.sh) only refreshes prices
  [ -n "$SC_LATE" ] && echo "afternoon run: kashrut stays from the morning" || /bin/bash $APP/server/kashrut_all.sh
  df -h / | tail -1; free -m | sed -n 2,3p
} >> $LOG 2>&1
tail -n 400 $LOG > $DATA/web/server-log.txt
