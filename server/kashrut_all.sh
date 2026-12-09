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
timeout 30m $PY $S/kashrut_rl.py $K || echo "rami levy step failed"
build
timeout 150m $PY $S/kashrut_sp.py $K --minutes 120 || echo "self point step failed"
build
SH_MIN=${SH_MIN:-300}   # Shufersal: up to 5 hours a run (one page every ~3 s; prices are already published by then)
timeout $((SH_MIN+10))m $PY $S/kashrut_shufersal.py $K $DATA/web --minutes $SH_MIN || echo "shufersal step failed"
build
echo "--- kashrut done $(date '+%F %T')"
