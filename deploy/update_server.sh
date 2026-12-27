#!/usr/bin/env bash
# Server update from GitHub main (only if the tests pass). Two triggers (Jim, 17 Dec 2026):
#   - automatic: ai-kantoor-update.timer every 10 minutes, unless Jim sent /autoupdate uit (data/autoupdate_off);
#   - on request: /update_server + Bevestigen writes data/update_requested; ai-kantoor-update.path starts this script.
# It never swaps code while a production step runs, tests the new version in a separate copy (mock mode, no costs),
# and only then updates, installs new packages/requirements/systemd units, restarts the bot and tells Jim.
set -uo pipefail
APP=/home/aikantoor/ai-kantoor
U="sudo -u aikantoor"
REQ="$APP/data/update_requested"
cd "$APP" || exit 0
notify() { $U env -C "$APP" "$APP/.venv/bin/python" -c "import sys; from ops.integrations import telegram; telegram.send(sys.argv[1])" "$1" || true; }

# --- make sure both triggers are installed: the 10-minute timer (automatic) and the request watcher (/update_server) ---
if [ ! -f /etc/systemd/system/ai-kantoor-update.path ] || ! systemctl is-enabled --quiet ai-kantoor-update.timer 2>/dev/null; then
  cp deploy/systemd/ai-kantoor-update.path deploy/systemd/ai-kantoor-update.service deploy/systemd/ai-kantoor-update.timer /etc/systemd/system/
  systemctl daemon-reload
  systemctl enable --now ai-kantoor-update.path ai-kantoor-update.timer >/dev/null 2>&1
fi

# --- automatic (every 10 min, unless Jim sent /autoupdate uit) or on request (/update_server + Bevestigen) ---
MANUAL=0
if [ -f "$REQ" ]; then
  MANUAL=1
  rm -f "$REQ"   # removed first, so the path unit does not start this script again
elif [ -f "$APP/data/autoupdate_off" ]; then
  exit 0
fi
say() { [ $MANUAL = 1 ] && notify "$1"; }

$U git fetch -q origin main || { say "⚠️ Bijwerken lukte niet: GitHub was niet bereikbaar. Probeer /update_server later nog eens."; exit 0; }
LOCAL=$($U git rev-parse HEAD)
REMOTE=$($U git rev-parse origin/main)
if [ "$LOCAL" = "$REMOTE" ]; then
  say "✅ De server draait al de nieuwste versie. Er is niets veranderd."
  exit 0
fi
# A strange-worlds proef runs as a child of the bot, so restarting the bot would kill it (Jim 27 Dec):
# data/oddworlds/running.json exists while one runs (younger than 60 min = really running).
proef() { [ -n "$(find data/oddworlds/running.json -mmin -60 2>/dev/null)" ]; }
busy() { systemctl is-active --quiet ai-kantoor-tick.service || systemctl is-active --quiet ai-kantoor-clips.service \
         || { [ -f data/tick.lock ] && ! flock -n data/tick.lock true; } || proef; }
if [ $MANUAL = 0 ]; then
  busy && exit 0   # automatic: just try again in 10 minutes
else
  for _ in $(seq 1 90); do busy || break; sleep 60; done   # on request: wait (max 90 min) while a step runs
  if busy; then
    notify "⏳ Er werd al 90 minuten iets gemaakt; ik heb NIET bijgewerkt. Stuur /update_server straks nog eens."
    exit 0
  fi
fi

T=$(mktemp -d /tmp/aik-update.XXXX); chown aikantoor "$T"
cleanup() { $U git -C "$APP" worktree remove --force "$T/app" >/dev/null 2>&1; rm -rf "$T"; }
trap cleanup EXIT
$U git worktree add -q --detach "$T/app" "$REMOTE" || exit 0
if ! $U env -C "$T/app" MOCK_MODE=1 AI_KANTOOR_DATA="$T/data" "$APP/.venv/bin/python" -m tests.test_core > "$T/test.log" 2>&1; then
  if [ $MANUAL = 1 ] || [ "$(cat data/update_failed 2>/dev/null)" != "$REMOTE" ]; then   # automatic: tell Jim once
    echo "$REMOTE" | $U tee data/update_failed >/dev/null
    notify "⚠️ De nieuwe versie slaagt niet voor de tests. Ik heb hem NIET geïnstalleerd; alles draait door op de oude versie. (Laat Claude het oplossen.)"
  fi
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
rm -f data/update_failed
systemctl restart ai-kantoor-bot
SUBJECT=$($U git log -1 --format=%s "$REMOTE")
notify "🔄 Server $([ $MANUAL = 1 ] && echo bijgewerkt || echo 'automatisch bijgewerkt'): $SUBJECT"
