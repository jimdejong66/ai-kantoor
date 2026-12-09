#!/usr/bin/env bash
# Eenmalige installatie op een verse Hetzner-server (Ubuntu 24.04). Uitvoeren als root:
#   bash setup_server.sh git@github.com:jimdejong66/ai-kantoor.git
set -euo pipefail
REPO="${1:?geef de repository-url mee}"
apt-get update
apt-get install -y python3-venv python3-pip ffmpeg fonts-dejavu git sqlite3 ufw unattended-upgrades
ufw allow OpenSSH && ufw --force enable          # alleen SSH open; de bot belt zelf naar Telegram
id aikantoor >/dev/null 2>&1 || useradd -m -s /bin/bash aikantoor
sudo -u aikantoor git clone "$REPO" /home/aikantoor/ai-kantoor || true
cd /home/aikantoor/ai-kantoor
sudo -u aikantoor python3 -m venv .venv
sudo -u aikantoor .venv/bin/pip install -q -r requirements.txt
sudo -u aikantoor mkdir -p secrets data
[ -f .env ] || sudo -u aikantoor cp .env.example .env
chmod 600 .env
sudo -u aikantoor .venv/bin/python -m ops.run init
cp deploy/systemd/*.service deploy/systemd/*.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now ai-kantoor-bot.service ai-kantoor-tick.timer ai-kantoor-report.timer
echo "Klaar. Vul nu /home/aikantoor/ai-kantoor/.env in en zet secrets/youtube_token.json neer (zie docs/RUNBOOK.md)."
