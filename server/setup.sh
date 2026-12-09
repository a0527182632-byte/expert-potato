#!/bin/bash
# SmartCart price server (Oracle Cloud, Jerusalem). Paste this whole file into
# "Initialization script" (cloud-init) when creating the instance (Ubuntu 22.04/24.04).
# It installs everything, downloads today's prices once, and then runs every morning.
# No passwords or tokens: GitHub pulls the finished files from this server (port 8080).
set -x
exec > >(tee -a /var/log/smartcart-setup.log) 2>&1
REPO=https://github.com/a0527182632-byte/expert-potato.git
BRANCH=main
APP=/opt/smartcart
DATA=/var/lib/smartcart

timedatectl set-timezone Asia/Jerusalem || ln -sf /usr/share/zoneinfo/Asia/Jerusalem /etc/localtime

# Swap: the small free machine has 1 GB RAM, the export needs more.
if ! swapon --show | grep -q /swapfile; then
  fallocate -l 4G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
  grep -q /swapfile /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get install -y git python3 python3-venv python3-pip curl

id smartcart >/dev/null 2>&1 || useradd -r -m -d $DATA -s /bin/bash smartcart
mkdir -p $DATA/web $DATA/logs
if [ ! -d $APP/.git ]; then
  git clone --depth 1 --filter=blob:none --sparse -b $BRANCH $REPO $APP
  git -C $APP sparse-checkout set server
fi
python3 -m venv $DATA/venv
$DATA/venv/bin/pip install -q --upgrade pip
$DATA/venv/bin/pip install -q -r $APP/server/requirements.txt
chown -R smartcart:smartcart $DATA $APP

# Open port 8080 in the machine's own firewall (Oracle images block everything but SSH).
if command -v iptables >/dev/null; then
  iptables -C INPUT -p tcp --dport 8080 -j ACCEPT 2>/dev/null || iptables -I INPUT 1 -p tcp --dport 8080 -j ACCEPT
  command -v netfilter-persistent >/dev/null && netfilter-persistent save
fi
command -v firewall-cmd >/dev/null && { firewall-cmd --permanent --add-port=8080/tcp; firewall-cmd --reload; }

# Read-only web server for the finished price files (GitHub downloads them from here).
cat > /etc/systemd/system/smartcart-web.service <<UNIT
[Unit]
Description=SmartCart price files
After=network.target
[Service]
User=smartcart
WorkingDirectory=$DATA/web
ExecStart=/usr/bin/python3 -m http.server 8080 --directory $DATA/web
Restart=always
[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable --now smartcart-web

# Every morning at 06:30 (Israel time) + a check every 10 minutes for a "run now" request.
cat > /etc/cron.d/smartcart <<CRON
CRON_TZ=Asia/Jerusalem
30 6 * * * smartcart /bin/bash $APP/server/run_daily.sh
*/10 * * * * smartcart /bin/bash $APP/server/run_now_check.sh
CRON
chmod 644 /etc/cron.d/smartcart

# First run right away.
sudo -u smartcart nohup /bin/bash $APP/server/run_daily.sh >/dev/null 2>&1 &
echo "SmartCart setup done"
