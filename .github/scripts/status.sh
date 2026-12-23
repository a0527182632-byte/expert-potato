#!/usr/bin/env bash
# Writes status.json: the real signals the system map (map.html) shows.
# Usage: status.sh <out-file> [deploy]   (needs GH_TOKEN and GITHUB_REPOSITORY)
set -u
OUT="$1"; CTX="${2:-}"
R="$GITHUB_REPOSITORY"
NOW=$(date -u +%Y-%m-%dT%H:%M:%SZ)
api(){ local o; o=$(gh api "$@" 2>/dev/null) && [ -n "$o" ] && echo "$o" || echo null; }

# last finished run of a workflow file (cancelled runs are skipped: they are replaced by a newer one)
run(){ api "repos/$R/actions/workflows/$1/runs?per_page=10" --jq '[.workflow_runs[]|select(.conclusion!="cancelled")][0]|{status,conclusion,at:.updated_at,url:.html_url,event,branch:.head_branch}'; }
PUBLISH=$(run deploy.yml)
APK=$(run build-apk.yml)
STATUSRUN=$(run status.yml)
PULL=$(run pull-prices.yml)
WATCH=$(run server-watch.yml)
PAGES=$(api "repos/$R/actions/runs?per_page=30" --jq '[.workflow_runs[]|select(.name=="pages build and deployment" and .conclusion!="cancelled")][0]|{status,conclusion,at:.updated_at,url:.html_url}')
if [ "$CTX" = deploy ]; then
  PUBLISH=$(jq -n --arg at "$NOW" --arg url "${GITHUB_SERVER_URL:-https://github.com}/$R/actions/runs/${GITHUB_RUN_ID:-0}" '{status:"completed",conclusion:"success",at:$at,url:$url,event:"this run"}')
fi
commit(){ api "repos/$R/commits/$1" --jq '{at:.commit.committer.date,msg:(.commit.message|split("\n")[0]),sha:.sha[0:7]}'; }
DATA=$(commit data)
MAIN=$(commit main)
APKFILE=$(api "repos/$R/commits?path=site/smartcart.apk&per_page=1" --jq '.[0]|{at:.commit.committer.date,msg:(.commit.message|split("\n")[0])}')
PRS=$(api "repos/$R/pulls?state=open&per_page=100" --jq '[.[]|{n:.number,t:.title,at:.updated_at}]')
# open "server did not upload today" alerts (opened by server-watch.yml)
ALERTS=$(api "repos/$R/issues?state=open&labels=server-down&per_page=20" --jq '[.[]|{n:.number,t:.title,at:.created_at}]')

# the Jerusalem price server: does it answer, which prices does it hold, end of its log
# (the map page itself can't read it: the server is plain http and the site is https)
URLF="$(dirname "$0")/../../server/server_url.txt"
CERT="$(dirname "$0")/../../server/server_cert.pem"
scurl(){ local c=(); [ -f "$CERT" ] && c=(--cacert "$CERT"); curl "${c[@]}" "$@"; }   # https: only our own server's certificate
SURL=$( [ -f "$URLF" ] && tr -d ' \r\n' < "$URLF" || echo "")
SERVER=null
if [ -n "$SURL" ]; then
  SIDX=$(scurl -fsS --max-time 20 "$SURL/index.json" 2>/dev/null | jq -c '{gen:.generated_at,cities:(.cities|length)}' 2>/dev/null || echo null)
  SLOG=$(scurl -fsS --max-time 20 "$SURL/server-log.txt" 2>/dev/null | tail -n 400 || true)
  SERVER=$(jq -n --arg at "$NOW" --argjson idx "${SIDX:-null}" --arg log "$SLOG" '
    ($log|split("\n")|map(select(length>0))) as $l |
    {at:$at, ok:($idx!=null or ($log|length)>0), gen:($idx.gen // null), cities:($idx.cities // null),
     runs:([$l[]|select(startswith("===== "))]|.[-4:]), tail:($l|.[-6:])}')
fi

jq -n --arg at "$NOW" --arg ctx "${CTX:-schedule}" \
  --argjson publish "$PUBLISH" --argjson apk "$APK" --argjson pages "$PAGES" --argjson statusrun "$STATUSRUN" \
  --argjson data "$DATA" --argjson main "$MAIN" --argjson apkfile "$APKFILE" --argjson prs "$PRS" \
  --argjson pull "$PULL" --argjson watch "$WATCH" --argjson alerts "$ALERTS" --argjson server "$SERVER" \
  '{v:1,at:$at,by:$ctx,runs:{publish:$publish,apk:$apk,pages:$pages,status:$statusrun,pull:$pull,watch:$watch},
    branches:{data:$data,main:$main},apkfile:$apkfile,prs:$prs,alerts:$alerts,server:$server}' > "$OUT"
cat "$OUT"
