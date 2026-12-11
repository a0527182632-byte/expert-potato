#!/bin/bash
# Kashrut per product from the stores' own sites (never blocks the prices).
# Called by run_daily.sh after the prices, and by run_now_check.sh (kashrut-now.txt).
# Result: web/kashrut.json (the app reads it as data/kashrut.json after pull-prices copies it).
DATA=/var/lib/smartcart
PY=$DATA/venv/bin/python
S=/opt/smartcart/server
K=$DATA/kashrut
mkdir -p $K
echo "--- kashrut $(date '+%F %T')"
build(){ $PY $S/kashrut_build.py $K $K/kashrut.json && cp $K/kashrut.json $DATA/web/kashrut.json; cp $K/*debug*.txt $DATA/web/ 2>/dev/null; }
timeout 10m $PY $S/kashrut_probe.py $K $DATA/web || echo "probe step failed"
timeout 30m $PY $S/kashrut_rl.py $K || echo "rami levy step failed"
build
timeout 150m $PY $S/kashrut_sp.py $K --minutes 120 || echo "self point step failed"
build
# Shufersal: keep going until 05:45 Israel time (the next daily run starts 06:30 and needs the lock),
# at least 60 minutes. One page every ~3 s; the prices are already published by then.
# Avi (Dec 10): check kashrut everywhere possible, so use the whole day, not just 5 hours.
SH_MIN=${SH_MIN:-$(( ( $(TZ=Asia/Jerusalem date -d 'tomorrow 05:45' +%s) - $(date +%s) ) / 60 ))}
[ $SH_MIN -gt 1380 ] && SH_MIN=$(( ( $(TZ=Asia/Jerusalem date -d 'today 05:45' +%s) - $(date +%s) ) / 60 ))
[ $SH_MIN -lt 60 ] && SH_MIN=60
# Tiv Taam / Fresh Market (Self Point, lookup by barcode) runs at the same time as Shufersal:
# different sites, each still one page at a time.
timeout $((SH_MIN+10))m $PY $S/kashrut_spb.py $K $DATA/web --minutes $SH_MIN --build "$S/kashrut_build.py" > /dev/null 2>&1 &
SPB=$!
timeout $((SH_MIN+10))m $PY $S/kashrut_shufersal.py $K $DATA/web --minutes $SH_MIN --build "$S/kashrut_build.py" || echo "shufersal step failed"
wait $SPB || echo "tiv taam / fresh market step failed"
build
echo "--- kashrut done $(date '+%F %T')"
