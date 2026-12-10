"""Tegoed in de wallets die Jim zelf handmatig bijkoopt (geen abonnementen), automatisch:
- fal.ai: saldo via hun API (GET https://api.fal.ai/v1/account/billing?expand=credits, gratis),
  met de bestaande FAL_KEY; een uur bewaard in data/credits_cache.json.
- Claude API: Anthropic geeft het saldo niet via de API (geen openbaar endpoint, dec 2026),
  dus het dashboard toont het verbruik deze maand. Alleen standaard-Python."""
from __future__ import annotations

import datetime as dt
import json
import os
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
try:
    from ops.workflows.config import FAL_KEY, USD_TO_EUR
except Exception:  # dashboard blijft werken zonder de pijplijn
    FAL_KEY, USD_TO_EUR = os.environ.get("FAL_KEY", ""), 0.86
CACHE_SECONDS = 3600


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
    if not FAL_KEY:
        return c["fal"] if c else None
    try:
        req = urllib.request.Request("https://api.fal.ai/v1/account/billing?expand=credits",
                                     headers={"Authorization": f"Key {FAL_KEY}"})
        with urllib.request.urlopen(req, timeout=8) as r:
            bal = float(json.load(r)["credits"]["current_balance"])
    except Exception as e:  # sleutel zonder billing-recht of geen netwerk: laatste bekende waarde
        print(f"fal.ai-saldo niet opgehaald: {e}")
        return c["fal"] if c else None
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"at": time.time(), "fal": bal}))
    return bal


def load(costs: list[dict], month_total: float = 0, stop: float = 0) -> list[dict]:
    month = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m")
    out = []
    bal = fal_balance()
    out.append({"name": "fal.ai beelden", "left": None if bal is None else round(bal, 2), "unit": "$",
                "note": "saldo, elk uur automatisch opgehaald" if bal is not None else "saldo nu niet op te halen"})
    used = sum(c["cost_eur_incl_vat"] for c in costs
               if c.get("service") == "anthropic" and str(c.get("at", "")).startswith(month))
    out.append({"name": "Claude API", "left": round(used / USD_TO_EUR, 2), "unit": "$", "used": True,
                "note": "verbruikt deze maand · saldo geeft Anthropic niet door"})
    return out
