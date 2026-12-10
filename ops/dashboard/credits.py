"""Tegoed in de wallets die Jim zelf handmatig bijkoopt (geen abonnementen).
- Claude API en fal.ai zijn vooraf betaald; hun saldo is niet op te vragen met de gewone sleutel.
  Jim typt het saldo dat hij op de site ziet via Telegram (/tegoed claude 18,50); daarna trekt het
  dashboard zelf de kosten af die sindsdien gemaakt zijn. Alleen standaard-Python."""
from __future__ import annotations

import datetime as dt
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
try:
    from ops.workflows.config import USD_TO_EUR
except Exception:  # dashboard blijft werken zonder de pijplijn
    USD_TO_EUR = 0.86

PREPAID = {  # sleutel in de kostentabel: (naam, munt, waar je het saldo ziet)
    "anthropic": ("Claude API", "$", "https://platform.claude.com/settings/billing"),
    "fal": ("fal.ai beelden", "$", "https://fal.ai/dashboard/billing"),
}
ALIASES = {"claude": "anthropic", "anthropic": "anthropic", "api": "anthropic",
           "fal": "fal", "falai": "fal", "fal.ai": "fal", "beelden": "fal"}


def _store() -> Path:
    return Path(os.environ.get("AI_KANTOOR_DATA", ROOT / "data")) / "credits.json"


def _read() -> dict:
    try:
        return json.loads(_store().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def set_balance(text: str) -> str:
    """'/tegoed claude 18,50' of '/tegoed fal 10'. Zonder bedrag: overzicht."""
    parts = text.replace("$", "").replace("€", "").split()
    if len(parts) < 2:
        return listing()
    service = ALIASES.get(parts[0].lower())
    try:
        amount = float(parts[1].replace(",", "."))
    except ValueError:
        service = None
    if not service:
        return "Gebruik: /tegoed claude 18,50 of /tegoed fal 10 (het saldo dat je op hun site ziet, in dollars)."
    data = _read()
    data[service] = {"amount": round(amount, 2), "at": _now()}
    p = _store()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=1), encoding="utf-8")
    name, cur, _ = PREPAID[service]
    return f"💳 Saldo {name} opgeslagen: {cur}{amount:.2f}. Het dashboard trekt vanaf nu de kosten er zelf af."


def load(costs: list[dict], month_total: float, stop: float) -> list[dict]:
    out = []  # alleen wallets die Jim zelf bijkoopt; abonnementen niet (Jims keuze, 10 dec)
    saved = _read()
    for service, (name, cur, url) in PREPAID.items():
        s = saved.get(service)
        if not s:
            out.append({"name": name, "left": None, "unit": cur, "note": f"onbekend · stuur /tegoed {'claude' if service == 'anthropic' else 'fal'} <saldo>"})
            continue
        spent_eur = sum(c["cost_eur_incl_vat"] for c in costs
                        if c.get("service") == service and str(c.get("at", "")) >= s["at"])
        left = s["amount"] - spent_eur / USD_TO_EUR
        out.append({"name": name, "left": round(left, 2), "unit": cur, "of": s["amount"],
                    "note": f"saldo {cur}{s['amount']:.2f} op {s['at'][8:10]}-{s['at'][5:7]}, min kosten sindsdien"})
    return out


def listing() -> str:
    saved = _read()
    lines = ["💳 Tegoed (vooraf betaald)"]
    for service, (name, cur, url) in PREPAID.items():
        s = saved.get(service)
        lines.append(f"• {name}: " + (f"{cur}{s['amount']:.2f} ingevoerd op {s['at'][:10]}" if s else "nog niet ingevoerd"))
    lines.append("\nNieuw saldo doorgeven: /tegoed claude 18,50 of /tegoed fal 10\nHet actuele saldo zie je op hun site; het dashboard rekent daarna zelf af.")
    return "\n".join(lines)
