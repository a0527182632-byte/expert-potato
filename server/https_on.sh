#!/bin/bash
# Turns on https on the price server. Run once as root, from Oracle Cloud Shell:
#   ssh -i ~/.ssh/smartcart ubuntu@151.145.91.32 'curl -fsSL https://raw.githubusercontent.com/a0527182632-byte/expert-potato/main/server/https_on.sh | sudo bash'
# Safe to run again: the key and certificate are made only once. If the new web server does not
# answer, the old one is put back. The private key never leaves the server.
set -euo pipefail
main(){
  IP=${SC_IP:-151.145.91.32}; PORT=${SC_PORT:-8080}
  APP=/opt/smartcart; DATA=/var/lib/smartcart; TLS=/etc/smartcart-tls; UNIT=/etc/systemd/system/smartcart-web.service
  RAW=${SC_RAW:-https://raw.githubusercontent.com/a0527182632-byte/expert-potato/main/server}

  mkdir -p $TLS
  if [ ! -s $TLS/key.pem ] || [ ! -s $TLS/cert.pem ]; then
    ( umask 077
      openssl req -x509 -newkey rsa:3072 -sha256 -nodes -days 3650 -subj "/CN=smartcart-price-server" \
        -addext "subjectAltName=IP:$IP" -addext "basicConstraints=critical,CA:FALSE" \
        -keyout $TLS/key.pem -out $TLS/cert.pem 2>/dev/null )
  fi
  # the program is kept beside the key, owned by root: the daily job cannot change it
  curl -fsS --max-time 30 $RAW/web_server.py -o $TLS/web_server.py
  chown -R root:smartcart $TLS; chmod 750 $TLS; chmod 640 $TLS/key.pem; chmod 644 $TLS/cert.pem $TLS/web_server.py

  [ -f $UNIT.http ] || cp $UNIT $UNIT.http
  cat > $UNIT <<UNITEND
[Unit]
Description=SmartCart price files (https + http)
After=network.target
[Service]
User=smartcart
WorkingDirectory=/
ExecStart=/usr/bin/python3 $TLS/web_server.py $DATA/web $PORT $TLS/cert.pem $TLS/key.pem
Restart=always
NoNewPrivileges=true
[Install]
WantedBy=multi-user.target
UNITEND
  systemctl daemon-reload; systemctl restart smartcart-web

  ok=
  for _ in 1 2 3 4 5 6 7 8 9 10; do
    sleep 1
    if curl -fsS --max-time 10 --cacert $TLS/cert.pem --connect-to "$IP:$PORT:127.0.0.1:$PORT" "https://$IP:$PORT/index.json" -o /dev/null 2>/dev/null \
       && curl -fsS --max-time 10 "http://127.0.0.1:$PORT/index.json" -o /dev/null 2>/dev/null; then ok=1; break; fi
  done
  if [ -z "$ok" ]; then
    cp $UNIT.http $UNIT; systemctl daemon-reload; systemctl restart smartcart-web
    echo "FAILED - https did not start, the old server is back"; exit 1
  fi
  echo
  echo "OK - https is on"
  echo "CODE: $(openssl x509 -in $TLS/cert.pem -noout -fingerprint -sha256 | cut -d= -f2 | tr -d ':')"
}
main   # the whole file is read before anything runs
