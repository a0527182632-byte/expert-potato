#!/bin/bash
# WhatsApp bot on the price server. Called every 10 minutes by run_now_check.sh (user smartcart).
#  - does nothing until the settings file exists (written by bot_secrets.sh)
#  - keeps its own copy of the code in $B/code, so updating it never touches /opt/smartcart
#    (scripts there may be running); server/bot-now.txt changing on GitHub = update + restart
#  - keeps the bot (port 8787, this machine only) and the ngrok tunnel (public https) running
#  - writes a status line, without messages or numbers, to web/bot-status.txt
main(){
  DATA=/var/lib/smartcart
  B=$DATA/bot
  REPO=https://github.com/a0527182632-byte/expert-potato.git
  RAW=https://raw.githubusercontent.com/a0527182632-byte/expert-potato/main/server
  mkdir -p $B/logs
  [ -f $B/bot_config.json ] || { echo "$(date '+%F %T') waiting for settings (bot_secrets.sh)" > $DATA/web/bot-status.txt; return 0; }

  local new old restart=
  new=$(curl -fsS --max-time 20 "$RAW/bot-now.txt" || echo keep)
  old=$(cat $B/bot-now.seen 2>/dev/null)
  if [ ! -d $B/code/.git ]; then
    git clone -q --depth 1 --filter=blob:none --sparse -b main $REPO $B/code && git -C $B/code sparse-checkout set server
    restart=1
  elif [ "$new" != keep ] && [ "$new" != "$old" ]; then
    git -C $B/code fetch -q --depth 1 origin main && git -C $B/code reset -q --hard FETCH_HEAD
    restart=1
  fi
  if [ -n "$restart" ]; then
    $DATA/venv/bin/pip install -q -r $B/code/server/requirements.txt >> $B/logs/pip.log 2>&1
    [ "$new" != keep ] && echo "$new" > $B/bot-now.seen
  fi

  if [ -n "$restart" ] || ! pgrep -u "$(id -u)" -f "smartcart_bot .*serve" >/dev/null; then
    pkill -u "$(id -u)" -f "smartcart_bot .*serve"; sleep 1
    ( cd $B/code/server && PYTHONIOENCODING=utf-8 nohup $DATA/venv/bin/python -m smartcart_bot \
        --config $B/bot_config.json --web-dir $DATA/web --lists-db $B/lists.db \
        serve --host 127.0.0.1 --port 8787 >> $B/logs/bot.log 2>&1 & )
    echo "$(date '+%F %T') bot started" >> $B/logs/run.log
  fi

  # public https address for the WhatsApp webhook (free static ngrok domain)
  local domain
  domain=$(python3 -c "import json;print(json.load(open('$B/bot_config.json')).get('ngrok_domain',''))" 2>/dev/null)
  if [ -n "$domain" ] && [ -f $B/ngrok.yml ]; then
    if [ ! -x $B/ngrok ]; then
      local arch=amd64; [ "$(uname -m)" = aarch64 ] && arch=arm64
      curl -fsSL "https://bin.equinox.io/c/bNyj1mQVY4c/ngrok-v3-stable-linux-$arch.tgz" | tar -xz -C $B ngrok
    fi
    if ! pgrep -u "$(id -u)" -x ngrok >/dev/null; then
      ( nohup $B/ngrok http 8787 --url="$domain" --config $B/ngrok.yml --log stdout >> $B/logs/ngrok.log 2>&1 & )
      echo "$(date '+%F %T') ngrok started" >> $B/logs/run.log
    fi
  fi

  sleep 3
  { echo "$(date '+%F %T')"
    echo "bot: $(pgrep -u "$(id -u)" -f 'smartcart_bot .*serve' >/dev/null && echo running || echo DOWN)"
    echo "local check: $(curl -fsS --max-time 5 http://127.0.0.1:8787/ || echo no answer)"
    echo "tunnel: $(pgrep -u "$(id -u)" -x ngrok >/dev/null && echo "running https://$domain/webhook" || echo off)"
    echo "code: $(git -C $B/code log -1 --format='%h %cd' --date=format:'%F %T' 2>/dev/null)"
    echo "ai: $(grep -q '"anthropic_api_key": *"sk-' $B/bot_config.json && echo on || echo off)  app link: $([ -f $B/firebase-key.json ] && echo on || echo off)"
    echo "errors in the bot log so far: $(grep -c ' ERROR ' $B/logs/bot.log 2>/dev/null)"
  } > $DATA/web/bot-status.txt
}
main "$@"
exit 0
