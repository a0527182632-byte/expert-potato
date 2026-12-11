#!/usr/bin/env bash
# The same server-side signals the control map (site/map) shows, read straight from GitHub,
# plus checks the map can't make. Prints JSON lines: {name, level: ok|warn|bad, text}
# Usage: health.sh [owner/repo]   (needs gh with access to the repo)
R="${1:-a0527182632-byte/expert-potato}"
now=$(date -u +%s)
age_h(){ [ -z "$1" ] || [ "$1" = null ] && { echo 999; return; }; echo $(( (now - $(date -u -d "$1" +%s)) / 3600 )); }
line(){ jq -cn --arg n "$1" --arg l "$2" --arg t "$3" '{name:$n,level:$l,text:$t}'; }
# prices: judged by when the prices were made (index.json generated_at, Israel time), not by when they were pushed,
# so a push that re-sends yesterday's prices still shows as old
g=$(gh api "repos/$R/contents/index.json?ref=data" --jq .content 2>/dev/null | base64 -d 2>/dev/null | python3 -c 'import json,sys;print(json.load(sys.stdin).get("generated_at",""))' 2>/dev/null)
if [ -n "$g" ]; then d=$(date -u -d "TZ=\"Asia/Jerusalem\" $g" +%Y-%m-%dT%H:%M:%SZ 2>/dev/null); fi
[ -n "$d" ] || d=$(gh api "repos/$R/commits/data" --jq '.commit.committer.date' 2>/dev/null)
h=$(age_h "$d")
if [ "$h" -lt 30 ]; then line prices ok "המחירים עודכנו לפני $h שעות"; elif [ "$h" -lt 54 ]; then line prices warn "המחירים לא עודכנו $h שעות (המחשב לא שלח הבוקר?)"; else line prices bad "המחירים ישנים: $h שעות בלי עדכון"; fi
# workflows
for w in deploy.yml:פרסום-האתר build-apk.yml:בניית-האפליקציה; do f=${w%%:*}; n=${w#*:}; n=${n//-/ }
  r=$(gh api "repos/$R/actions/workflows/$f/runs?per_page=5" --jq '[.workflow_runs[]|select(.conclusion!="cancelled")][0]|"\(.conclusion) \(.updated_at) \(.html_url)"' 2>/dev/null)
  set -- $r; if [ "$1" = success ]; then line "$f" ok "$n: הצליח ($(age_h "$2") שעות)"; elif [ -z "$1" ]; then line "$f" warn "$n: אין ריצות"; else line "$f" bad "$n נכשל: $3"; fi; done
# the map's GitHub check (status.yml, every half hour)
c=$(gh api "repos/$R/actions/workflows/status.yml/runs?per_page=1" --jq '.total_count' 2>/dev/null)
s=$(gh api "repos/$R/contents/status.json?ref=gh-pages" --jq '.content' 2>/dev/null | base64 -d 2>/dev/null | jq -r '.at' 2>/dev/null); sh=$(age_h "$s")
if [ "${c:-0}" = 0 ]; then line status.yml bad "בדיקת GitHub של המפה (כל חצי שעה) לא רצה אף פעם; status.json מתעדכן רק בפרסום (לפני $sh שעות)"; elif [ "$sh" -gt 2 ]; then line status.yml warn "status.json של המפה בן $sh שעות"; else line status.yml ok "בדיקת המפה רצה לפני פחות משעתיים"; fi
# open pull requests waiting for Avi
n=$(gh api "repos/$R/pulls?state=open&per_page=100" --jq 'length' 2>/dev/null)
[ "${n:-0}" -gt 3 ] && line prs warn "$n שינויים מחכים לאישור שלך" || line prs ok "${n:-0} שינויים מחכים לאישור"
