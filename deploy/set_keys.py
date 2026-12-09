"""Vraagt de sleutels één voor één en zet ze in .env. Wat je typt/plakt is onzichtbaar (veiligheid).
Gebruik op de server:  python3 /home/aikantoor/ai-kantoor/deploy/set_keys.py
Lege invoer = bestaande waarde laten staan."""
import getpass
import os
import shutil
from pathlib import Path

ENV = Path(__file__).resolve().parents[1] / ".env"
ASK = [
    ("ANTHROPIC_API_KEY", "Anthropic-sleutel (begint met sk-ant-)", True),
    ("FAL_KEY", "fal.ai-sleutel (begint met fal_sk_ of bevat een dubbele punt)", True),
    ("ELEVENLABS_API_KEY", "ElevenLabs-sleutel", True),
    ("TELEGRAM_BOT_TOKEN", "Telegram-token van BotFather (cijfers:letters)", True),
    ("TELEGRAM_OWNER_CHAT_ID", "Jouw Telegram-id (alleen cijfers)", False),
]

if not ENV.exists():
    shutil.copy(ENV.parent / ".env.example", ENV)
lines = ENV.read_text().splitlines()
values = {l.split("=", 1)[0]: l.split("=", 1)[1] for l in lines if "=" in l and not l.startswith("#")}
print("\nPlak elke sleutel met Cmd+V en druk op Enter. Je ziet niets verschijnen; dat is normaal.\n")
for key, label, secret in ASK:
    have = " (staat er al; Enter = laten staan)" if values.get(key) else ""
    v = (getpass.getpass if secret else input)(f"{label}{have}: ").strip()
    if v:
        values[key] = v
        print(f"   ✓ opgeslagen ({len(v)} tekens)")
out = []
for l in lines:
    k = l.split("=", 1)[0] if "=" in l and not l.startswith("#") else None
    out.append(f"{k}={values[k]}" if k else l)
for k, _, _ in ASK:
    if not any(l.startswith(k + "=") for l in out):
        out.append(f"{k}={values.get(k, '')}")
ENV.write_text("\n".join(out) + "\n")
os.chmod(ENV, 0o600)
shutil.chown(ENV, "aikantoor", "aikantoor") if os.geteuid() == 0 else None
missing = [k for k, _, _ in ASK if not values.get(k)]
print("\nKLAAR met sleutels." + (f" Nog leeg: {', '.join(missing)}" if missing else " Alles ingevuld."))
