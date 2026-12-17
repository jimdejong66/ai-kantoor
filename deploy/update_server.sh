#!/usr/bin/env bash
# Server update ON REQUEST ONLY (Jim, 16 Dec 2026: no more automatic update every 10 minutes).
# Jim sends /update_server in Telegram and taps "Bevestigen"; the bot writes data/update_requested. The systemd
# path unit ai-kantoor-update.path sees that file and starts this script once, as root. It then:
#   1. waits while a production step is running (never swaps code mid-montage; at most 90 minutes),
#   2. tests the new version in a separate copy (no costs: mock mode),
#   3. only if the tests pass: updates, installs new packages/requirements/systemd units, restarts the bot,
#      and tells Jim in Telegram. A failing version is never installed (Jim gets a message).
# One-time switch-over: the first run of this script (started by the old 10-minute timer) turns that timer and the
# clip timer off and the request watcher on. After that nothing on the server updates by itself.
set -uo pipefail
APP=/home/aikantoor/ai-kantoor
U="sudo -u aikantoor"
REQ="$APP/data/update_requested"
cd "$APP" || exit 0
notify() { $U env -C "$APP" "$APP/.venv/bin/python" -c "import sys; from ops.integrations import telegram; telegram.send(sys.argv[1])" "$1" || true; }

# --- one-time switch-over from the old automatic updater (safe to repeat) ---
if [ ! -f /etc/systemd/system/ai-kantoor-update.path ] || systemctl is-enabled --quiet ai-kantoor-update.timer 2>/dev/null; then
  cp deploy/systemd/ai-kantoor-update.path deploy/systemd/ai-kantoor-update.service /etc/systemd/system/
  for t in ai-kantoor-update.timer ai-kantoor-clips.timer; do
    systemctl disable --now "$t" >/dev/null 2>&1
    rm -f "/etc/systemd/system/$t"
  done
  systemctl stop ai-kantoor-clips.service >/dev/null 2>&1
  systemctl daemon-reload
  systemctl enable --now ai-kantoor-update.path >/dev/null 2>&1
  notify "🔒 Automatisch bijwerken staat nu UIT, en de clip-afdeling is gestopt. De server krijgt alleen nog een nieuwe versie als jij /update_server stuurt en op Bevestigen tikt."
fi

# --- only when Jim asked for it ---
[ -f "$REQ" ] || exit 0
rm -f "$REQ"   # removed first, so the path unit does not start this script again

$U git fetch -q origin main || { notify "⚠️ Bijwerken lukte niet: GitHub was niet bereikbaar. Probeer /update_server later nog eens."; exit 0; }
LOCAL=$($U git rev-parse HEAD)
REMOTE=$($U git rev-parse origin/main)
if [ "$LOCAL" = "$REMOTE" ]; then
  notify "✅ De server draait al de nieuwste versie. Er is niets veranderd."
  exit 0
fi
for _ in $(seq 1 90); do   # wait (max 90 min) while a production step runs
  busy=0
  systemctl is-active --quiet ai-kantoor-tick.service && busy=1
  [ -f data/tick.lock ] && ! flock -n data/tick.lock true && busy=1
  [ $busy = 0 ] && break
  sleep 60
done
if [ $busy = 1 ]; then
  notify "⏳ Er werd al 90 minuten iets gemaakt; ik heb NIET bijgewerkt. Stuur /update_server straks nog eens."
  exit 0
fi

T=$(mktemp -d /tmp/aik-update.XXXX); chown aikantoor "$T"
cleanup() { $U git -C "$APP" worktree remove --force "$T/app" >/dev/null 2>&1; rm -rf "$T"; }
trap cleanup EXIT
$U git worktree add -q --detach "$T/app" "$REMOTE" || exit 0
if ! $U env -C "$T/app" MOCK_MODE=1 AI_KANTOOR_DATA="$T/data" "$APP/.venv/bin/python" -m tests.test_core > "$T/test.log" 2>&1; then
  notify "⚠️ De nieuwe versie slaagt niet voor de tests. Ik heb hem NIET geïnstalleerd; alles draait door op de oude versie. (Laat Claude het oplossen.)"
  exit 0
fi

CHANGED=$($U git diff --name-only "$LOCAL" "$REMOTE")
$U git merge -q --ff-only "$REMOTE" || { $U git reset -q --hard "$REMOTE"; }
if echo "$CHANGED" | grep -q '^deploy/packages.txt'; then
  DEBIAN_FRONTEND=noninteractive apt-get install -y -q $(grep -v '^#' deploy/packages.txt) >/dev/null 2>&1 || true
fi
if echo "$CHANGED" | grep -q '^requirements.txt'; then
  $U .venv/bin/pip install -q -r requirements.txt || true
fi
if echo "$CHANGED" | grep -q '^deploy/systemd/'; then
  cp deploy/systemd/*.service deploy/systemd/*.timer deploy/systemd/*.path /etc/systemd/system/
  systemctl daemon-reload
  for t in deploy/systemd/*.timer deploy/systemd/*.path; do systemctl enable --now "$(basename "$t")" >/dev/null 2>&1; done
fi
systemctl restart ai-kantoor-bot
SUBJECT=$($U git log -1 --format=%s "$REMOTE")
notify "🔄 Server bijgewerkt en herstart: $SUBJECT"
