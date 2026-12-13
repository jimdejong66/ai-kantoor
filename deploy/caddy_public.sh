#!/usr/bin/env bash
# Opens one folder of the dashboard web page WITHOUT password: https://<server>/pub/
# Needed because Instagram fetches clip videos from a public address, and TikTok sends the sign-in back to it.
# Without this, Instagram gets HTTP 401 and refuses the clip.
# Files there have random names and are deleted right after Instagram has them. Run by auto_update.sh (root)
# when this file changes; safe to run again (does nothing when already done).
set -euo pipefail
CF=/etc/caddy/Caddyfile
WEB=/var/www/kantoor
[ -f "$CF" ] || exit 0                       # dashboard web page not installed (deploy/setup_dashboard.sh)
install -d -o aikantoor -g aikantoor -m 755 "$WEB/pub"
[ -f "$WEB/pub/tiktok-callback" ] || echo "Klaar. Kopieer het adres uit de adresbalk en plak het in Telegram." > "$WEB/pub/tiktok-callback"
# Public terms and privacy pages for the TikTok/Meta developer apps
install -o aikantoor -g aikantoor -m 644 /home/aikantoor/ai-kantoor/assets/brand_clips/terms.html "$WEB/pub/terms.html"
install -o aikantoor -g aikantoor -m 644 /home/aikantoor/ai-kantoor/assets/brand_clips/privacy.html "$WEB/pub/privacy.html"
grep -q '@private' "$CF" && exit 0
cp "$CF" "$CF.bak"
sed -i 's/^\tbasicauth {/\t@private not path \/pub\/*\n\tbasicauth @private {/' "$CF"
if caddy validate --config "$CF" --adapter caddyfile >/dev/null 2>&1; then
  systemctl reload caddy
else
  cp "$CF.bak" "$CF"; echo "Caddyfile ongeldig; oude versie teruggezet" >&2; exit 1
fi
