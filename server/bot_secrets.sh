#!/bin/bash
# Enter the WhatsApp bot's secret settings on the price server. Avi runs it himself from
# Oracle Cloud Shell (the keys are typed here only, never sent to GitHub or to Claude):
#   ssh -t -i ~/.ssh/smartcart ubuntu@151.145.91.32 'curl -fsSL https://raw.githubusercontent.com/a0527182632-byte/expert-potato/main/server/bot_secrets.sh -o /tmp/bs.sh && sudo bash /tmp/bs.sh'
# Enter on an empty answer keeps the value saved before. Run it again any time to change one.
set -e
B=/var/lib/smartcart/bot
CFG=$B/bot_config.json
mkdir -p $B
[ -f $CFG ] || echo '{}' > $CFG

ask(){ # $1 key, $2 question (Hebrew), $3 = secret (hidden typing)
  local v
  if [ -n "$3" ]; then read -r -s -p "$2: " v; echo; else read -r -p "$2: " v; fi
  [ -z "$v" ] && return 0
  python3 - "$CFG" "$1" "$v" <<'PY'
import json, sys
p, k, v = sys.argv[1:]
d = json.load(open(p))
d[k] = [x.strip() for x in v.split(",") if x.strip()] if k == "allowed_numbers" else v
json.dump(d, open(p, "w"), ensure_ascii=False, indent=1)
PY
}

echo "=== הגדרות בוט הוואטסאפ של SmartCart (Enter = להשאיר כמו שהיה) ==="
ask anthropic_api_key "מפתח Claude API (מתחיל ב-sk-ant-)" secret
ask access_token     "Meta: Access token" secret
ask app_secret       "Meta: App secret" secret
ask phone_number_id  "Meta: Phone number ID"
ask allowed_numbers  "מספרי הטלפון שמותר להם לדבר עם הבוט, מופרדים בפסיק"
ask ngrok_domain     "ngrok: הדומיין הקבוע (למשל xxx.ngrok-free.dev)"
read -r -s -p "ngrok: Authtoken: " NG; echo
[ -n "$NG" ] && printf 'version: "3"\nagent:\n  authtoken: %s\n' "$NG" > $B/ngrok.yml

read -r -p "להדביק מפתח Firebase (קובץ JSON של service account) לחיבור לאפליקציה? (y/N): " FB
if [ "$FB" = y ]; then
  echo "הדבק את כל תוכן הקובץ, ואז Enter ו-Ctrl+D:"
  cat > $B/firebase-key.json
  python3 - "$CFG" <<'PY'
import json, sys
p = sys.argv[1]; d = json.load(open(p))
d["firebase_key_file"] = "/var/lib/smartcart/bot/firebase-key.json"
json.dump(d, open(p, "w"), ensure_ascii=False, indent=1)
PY
fi

# verify token for the Meta webhook: made once, shown so it can be typed into Meta
python3 - "$CFG" <<'PY'
import json, secrets, sys
p = sys.argv[1]; d = json.load(open(p))
d.setdefault("verify_token", "sc-" + secrets.token_hex(8))
d.setdefault("ai_model", "claude-haiku-5-5")
d.setdefault("ai_effort", "low")
d.setdefault("default_city", "ירושלים")
json.dump(d, open(p, "w"), ensure_ascii=False, indent=1)
print("\nVerify token (להקליד ב-Meta, Webhook):", d["verify_token"])
PY
chown -R smartcart:smartcart $B
chmod 700 $B; chmod 600 $CFG $B/ngrok.yml $B/firebase-key.json 2>/dev/null || true
echo "נשמר. הבוט יעלה תוך 10 דקות. מצב: http://151.145.91.32:8080/bot-status.txt"
