#!/bin/bash
# Kashrut per product from the stores' own sites (never blocks the prices).
# Called by run_daily.sh after the prices, and by run_now_check.sh (kashrut-now.txt).
DATA=/var/lib/smartcart
PY=$DATA/venv/bin/python
S=/opt/smartcart/server
K=$DATA/kashrut
mkdir -p $K
echo "--- kashrut $(date '+%F %T')"
timeout 10m $PY $S/kashrut_shufersal.py $K || echo "shufersal step failed"
cp $K/kashrut-shufersal-debug.txt $DATA/web/ 2>/dev/null
timeout 3h $PY $S/kashrut_rl.py $K || echo "rami levy step failed"
cp $K/kashrut-debug.txt $DATA/web/ 2>/dev/null
[ -s $K/kashrut-raw.json ] && cp $K/kashrut-raw.json $DATA/web/
timeout 150m $PY $S/kashrut_sp.py $K --minutes 120 || echo "self point step failed"
cp $K/kashrut-sp-debug.txt $K/kashrut-sp.json $DATA/web/ 2>/dev/null
echo "--- kashrut done $(date '+%F %T')"
