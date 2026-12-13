#!/usr/bin/env bash
# Automatic update (Jim, 11 Dec 2026: "regel alles via Claude Code, niet via mijn Terminal").
# Runs as root every 10 minutes (ai-kantoor-update.timer). When GitHub main has a new version:
#   1. waits while a production step is running (never swaps code mid-montage),
#   2. tests the new version in a separate copy (no costs: mock mode),
#   3. only if the tests pass: updates, installs new packages/requirements/systemd units, restarts the bot,
#      and sends Jim a short Telegram message. A failing version is never installed (Jim gets one message).
set -uo pipefail
APP=/home/aikantoor/ai-kantoor
U="sudo -u aikantoor"
cd "$APP" || exit 0
notify() { $U env -C "$APP" "$APP/.venv/bin/python" -c "import sys; from ops.integrations import telegram; telegram.send(sys.argv[1])" "$1" || true; }

$U git fetch -q origin main || exit 0
LOCAL=$($U git rev-parse HEAD)
REMOTE=$($U git rev-parse origin/main)
[ "$LOCAL" = "$REMOTE" ] && exit 0
systemctl is-active --quiet ai-kantoor-tick.service && exit 0
systemctl is-active --quiet ai-kantoor-clips.service && exit 0
[ -f data/tick.lock ] && ! flock -n data/tick.lock true && exit 0   # a step started via /nu is running

T=$(mktemp -d /tmp/aik-update.XXXX); chown aikantoor "$T"
cleanup() { $U git -C "$APP" worktree remove --force "$T/app" >/dev/null 2>&1; rm -rf "$T"; }
trap cleanup EXIT
$U git worktree add -q --detach "$T/app" "$REMOTE" || exit 0
if ! $U env -C "$T/app" MOCK_MODE=1 AI_KANTOOR_DATA="$T/data" "$APP/.venv/bin/python" -m tests.test_core > "$T/test.log" 2>&1; then
  if [ "$(cat data/update_failed 2>/dev/null)" != "$REMOTE" ]; then
    echo "$REMOTE" | $U tee data/update_failed >/dev/null
    notify "⚠️ Er staat een nieuwe versie klaar, maar de tests slagen niet. Ik heb hem NIET geïnstalleerd; alles draait door op de oude versie. (Claude lost het op.)"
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
  cp deploy/systemd/*.service deploy/systemd/*.timer /etc/systemd/system/
  systemctl daemon-reload
  for t in deploy/systemd/*.timer; do systemctl enable --now "$(basename "$t")" >/dev/null 2>&1; done
fi
# Every install (safe to repeat): keeps /pub/ open without password for Instagram. Not only on change, because
# the update that introduced this step ran with the previous auto_update.sh and so never applied it.
bash deploy/caddy_public.sh || notify "⚠️ De openbare map voor Instagram (/pub/) kon niet worden ingesteld."
rm -f data/update_failed
systemctl restart ai-kantoor-bot
SUBJECT=$($U git log -1 --format=%s "$REMOTE")
notify "🔄 Server automatisch bijgewerkt: $SUBJECT"
