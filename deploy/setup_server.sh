#!/usr/bin/env bash
# Eenmalige installatie op een verse Hetzner-server (Ubuntu 24.04). Als root uitvoeren VANUIT de gekloonde map:
#   bash /home/aikantoor/ai-kantoor/deploy/setup_server.sh
# Verwacht: repository staat in /home/aikantoor/ai-kantoor (zie docs/RUNBOOK.md, stap "Server").
set -euo pipefail
APP=/home/aikantoor/ai-kantoor
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y python3-venv python3-pip ffmpeg fonts-dejavu fonts-inter fonts-liberation git sqlite3 ufw unattended-upgrades
ufw allow OpenSSH && ufw --force enable          # alleen SSH open; de bot belt zelf naar Telegram
id aikantoor >/dev/null 2>&1 || useradd -m -s /bin/bash aikantoor
# GitHub deploy key (alleen-lezen) ook voor de gebruiker aikantoor, zodat 'git pull' werkt voor updates
if [ -f /root/.ssh/github ]; then
  install -d -m 700 -o aikantoor -g aikantoor /home/aikantoor/.ssh
  install -m 600 -o aikantoor -g aikantoor /root/.ssh/github /home/aikantoor/.ssh/github
  printf 'Host github.com\n  IdentityFile ~/.ssh/github\n  StrictHostKeyChecking accept-new\n' > /home/aikantoor/.ssh/config
  chown aikantoor:aikantoor /home/aikantoor/.ssh/config && chmod 600 /home/aikantoor/.ssh/config
fi
chown aikantoor:aikantoor /home/aikantoor && chown -R aikantoor:aikantoor "$APP"
cd "$APP"
sudo -u aikantoor python3 -m venv .venv
sudo -u aikantoor .venv/bin/pip install -q -r requirements.txt
sudo -u aikantoor mkdir -p secrets data
[ -f .env ] || sudo -u aikantoor cp .env.example .env
chmod 600 .env
sudo -u aikantoor .venv/bin/python -m ops.run init
sudo -u aikantoor env MOCK_MODE=1 AI_KANTOOR_DATA=/tmp/aik-test .venv/bin/python -m tests.test_core
cp deploy/systemd/*.service deploy/systemd/*.timer deploy/systemd/*.path /etc/systemd/system/
systemctl daemon-reload
systemctl enable ai-kantoor-bot.service ai-kantoor-tick.timer ai-kantoor-report.timer ai-kantoor-topup.timer ai-kantoor-morning.timer ai-kantoor-posted.timer ai-kantoor-update.timer ai-kantoor-update.path
echo
echo "KLAAR. Volgende stap: sleutels invullen met:  nano $APP/.env"
