#!/usr/bin/env bash
# Eenmalig: het dashboard als beveiligde webpagina op de server zetten (gratis).
# Als root, vanaf de Mac in één keer:
#   ssh -t root@SERVER "cd /home/aikantoor/ai-kantoor && sudo -u aikantoor git pull -q && bash deploy/setup_dashboard.sh"
# Doet: Caddy (webserver met automatische HTTPS) installeren, wachtwoord instellen, poort 80/443 openen,
# en elke 15 minuten het dashboard verversen. Opnieuw draaien = nieuw wachtwoord instellen.
set -euo pipefail
APP=/home/aikantoor/ai-kantoor
WEB=/var/www/kantoor
IP=${1:-$(hostname -I | tr ' ' '\n' | grep -E '^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$' | grep -vE '^(10|127|172\.(1[6-9]|2[0-9]|3[01])|192\.168)\.' | head -1 || true)}
[ -n "$IP" ] || { echo "Kon het publieke IP-adres niet vinden. Geef het mee: bash deploy/setup_dashboard.sh 1.2.3.4"; exit 1; }
HOST="${IP//./-}.sslip.io"   # gratis webadres dat naar dit IP wijst; nodig voor het HTTPS-certificaat

command -v caddy >/dev/null || { apt-get update -q && DEBIAN_FRONTEND=noninteractive apt-get install -y -q caddy; }

echo
echo "Kies een wachtwoord voor je dashboard (gebruikersnaam wordt: jim)."
while true; do
  read -rsp "Wachtwoord: " PW1; echo
  read -rsp "Nog een keer: " PW2; echo
  [ "$PW1" = "$PW2" ] && [ ${#PW1} -ge 8 ] && break
  echo "Niet gelijk of korter dan 8 tekens. Probeer opnieuw."
done
HASH=$(caddy hash-password --plaintext "$PW1")
unset PW1 PW2

install -d -o aikantoor -g aikantoor -m 755 "$WEB"
cat > /etc/caddy/Caddyfile <<CADDY
# Gemaakt door deploy/setup_dashboard.sh
$HOST {
	basicauth {
		jim $HASH
	}
	root * $WEB
	file_server
	header Cache-Control "no-store"
	header X-Robots-Tag "noindex"
}
CADDY
caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile >/dev/null

ufw allow 80/tcp >/dev/null && ufw allow 443/tcp >/dev/null
cp "$APP"/deploy/systemd/ai-kantoor-dashboard.service "$APP"/deploy/systemd/ai-kantoor-dashboard.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now ai-kantoor-dashboard.timer >/dev/null
systemctl start ai-kantoor-dashboard.service
systemctl enable caddy >/dev/null && systemctl restart caddy

echo
echo "KLAAR. Je dashboard: https://$HOST"
echo "Gebruikersnaam: jim — wachtwoord: wat je net koos. Het ververst elke 15 minuten."
echo "(De eerste keer kan het een minuut duren voordat het beveiligingscertificaat er is.)"
