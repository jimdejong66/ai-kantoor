"""Tegoed in de wallets die Jim zelf handmatig bijkoopt (geen abonnementen), automatisch:
- fal.ai: saldo via hun API (GET https://api.fal.ai/v1/account/billing?expand=credits, gratis),
  met een aparte alleen-lezen sleutel (Telegram /falsaldo <sleutel>, bewaard in secrets/fal_billing_key)
  of anders de gewone FAL_KEY (die mag het saldo vaak niet lezen); een uur bewaard in data/credits_cache.json.
- Claude API: Anthropic geeft het saldo niet via de API (geen openbaar endpoint, dec 2026),
  dus het dashboard toont het verbruik deze maand. Alleen standaard-Python."""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
try:
    from ops.workflows.config import FAL_KEY, USD_TO_EUR, ELEVENLABS_API_KEY
except Exception:  # dashboard blijft werken zonder de pijplijn
    FAL_KEY, USD_TO_EUR = os.environ.get("FAL_KEY", ""), 0.86
    ELEVENLABS_API_KEY = os.environ.get("ELEVENLABS_API_KEY", "")
CACHE_SECONDS = 3600
BILLING_KEY_FILE = Path(os.environ.get("FAL_BILLING_KEY_FILE", ROOT / "secrets" / "fal_billing_key"))


def _billing_key() -> str:
    try:
        return BILLING_KEY_FILE.read_text().strip() or FAL_KEY
    except OSError:
        return FAL_KEY


def set_billing_key(text: str) -> str:
    """Telegram /falsaldo <sleutel>: store a read-only fal.ai key and try it right away."""
    key = text.strip()
    if not key or " " in key:
        return ("Gebruik: /falsaldo <sleutel>. Maak de sleutel op https://fal.ai/dashboard/keys "
                "met het type Read only (of Billing).")
    BILLING_KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
    BILLING_KEY_FILE.write_text(key)
    BILLING_KEY_FILE.chmod(0o600)
    _cache().unlink(missing_ok=True)
    bal = fal_balance()
    if bal is None:
        return ("🔑 Sleutel opgeslagen, maar fal.ai gaf nog geen saldo. Controleer of de sleutel het type "
                "Read only of Billing heeft en stuur hem opnieuw.")
    return f"✅ fal.ai-saldo: ${bal:.2f}. Het dashboard toont het voortaan (elk uur bijgewerkt)."


def _cache() -> Path:
    return Path(os.environ.get("AI_KANTOOR_DATA", ROOT / "data")) / "credits_cache.json"


def fal_balance() -> float | None:
    p = _cache()
    try:
        c = json.loads(p.read_text())
        if time.time() - c["at"] < CACHE_SECONDS:
            return c["fal"]
    except (OSError, ValueError, KeyError):
        c = None
    key = _billing_key()
    if not key:
        return c["fal"] if c else None
    try:
        req = urllib.request.Request("https://api.fal.ai/v1/account/billing?expand=credits",
                                     headers={"Authorization": f"Key {key}"})
        with urllib.request.urlopen(req, timeout=8) as r:
            bal = float(json.load(r)["credits"]["current_balance"])
    except Exception as e:  # sleutel zonder billing-recht of geen netwerk: laatste bekende waarde
        print(f"fal.ai-saldo niet opgehaald: {e}", file=sys.stderr)
        return c["fal"] if c else None
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"at": time.time(), "fal": bal}))
    return bal


def elevenlabs_left() -> tuple[int, int] | None:
    """Credits left this month on ElevenLabs (GET /v1/user/subscription, free), cached for an hour."""
    p = _cache().with_name("elevenlabs_cache.json")
    try:
        c = json.loads(p.read_text())
        if time.time() - c["at"] < CACHE_SECONDS:
            return c["left"], c["of"]
    except (OSError, ValueError, KeyError):
        c = None
    if not ELEVENLABS_API_KEY:
        return None
    try:
        req = urllib.request.Request("https://api.elevenlabs.io/v1/user/subscription",
                                     headers={"xi-api-key": ELEVENLABS_API_KEY})
        with urllib.request.urlopen(req, timeout=8) as r:
            sub = json.load(r)
        of = int(sub["character_limit"])
        left = max(0, of - int(sub["character_count"]))
    except Exception as e:  # sleutel zonder user_read-recht of geen netwerk
        print(f"ElevenLabs-credits niet opgehaald: {e}", file=sys.stderr)
        return (c["left"], c["of"]) if c else None
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"at": time.time(), "left": left, "of": of}))
    return left, of


def load(costs: list[dict], month_total: float = 0, stop: float = 0) -> list[dict]:
    try:  # budgetmaand (21e t/m 20e), net als de rest van het dashboard
        from ops.workflows.config import budget_period
        period = budget_period()
    except Exception:
        m = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m")
        period = {"start": f"{m}-01 00:00:00", "end": "9999"}
    out = []
    bal = fal_balance()
    out.append({"name": "fal.ai beelden", "left": None if bal is None else round(bal, 2), "unit": "$",
                "note": "saldo, elk uur automatisch opgehaald" if bal is not None else "saldo niet op te halen · stuur /falsaldo <alleen-lezen sleutel>"})
    el = elevenlabs_left()
    if el is not None:
        out.append({"name": "ElevenLabs stem", "left": el[0], "of": el[1], "unit": "credits",
                    "note": f"over van {el[1]:,} deze maand · elk uur bijgewerkt".replace(",", ".")})
    try:
        from ops.workflows import apicredit
        st = apicredit.status(costs)
    except Exception as e:
        print(f"Claude-tegoed niet berekend: {e}", file=sys.stderr)
        st = None
    if st and st["usd"] is not None:
        out.append({"name": "Claude API", "left": st["usd"], "of": st.get("of"), "unit": "$", "days": st["days"],
                    "note": apicredit.summary(st)})
        return out
    used = sum(c["cost_eur_incl_vat"] for c in costs
               if c.get("service") == "anthropic"
               and period["start"] <= str(c.get("at", ""))[:19].replace("T", " ") < period["end"])
    out.append({"name": "Claude API", "left": round(used / USD_TO_EUR, 2), "unit": "$", "used": True,
                "note": "verbruikt deze budgetmaand (vanaf de 21e) · stuur /tegoed <saldo> in Telegram, dan zie je hoelang het nog meegaat"})
    return out
