"""Claude API-tegoed: hoelang gaat het nog mee?

Anthropic geeft het saldo niet via de API (dec 2026). Daarom geeft Jim na een opwaardering één keer het saldo
door (Telegram: /tegoed 25). Daarna rekenen we zelf verder met onze eigen kostenregistratie (tabel costs):
  over     = doorgegeven saldo - wat de AI-medewerkers sindsdien aan Claude verbruikten
  per dag  = gemiddeld Claude-verbruik van de laatste 7 dagen
  dagen    = over / per dag
Bij 7 dagen of minder: één Telegram-waarschuwing, een regel in het vastgepinde bericht en een rode melding
op het dashboard. Alleen standaard-Python, zodat het dashboard het ook zonder de pijplijn kan gebruiken.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WARN_DAYS = 7
WINDOW_DAYS = 7
BILLING_URL = "https://console.anthropic.com/settings/billing"
try:
    from ops.workflows.config import USD_TO_EUR, VAT
except Exception:  # dashboard zonder pijplijn
    USD_TO_EUR, VAT = 0.86, 1.21


def _data() -> Path:
    return Path(os.environ.get("AI_KANTOOR_DATA", ROOT / "data"))


def _file() -> Path:
    return _data() / "api_credit.json"


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)


def _at(s) -> dt.datetime | None:
    try:
        return dt.datetime.fromisoformat(str(s).replace("T", " ").replace("Z", "")[:19])
    except ValueError:
        return None


def saved() -> dict | None:
    try:
        return json.loads(_file().read_text())
    except (OSError, ValueError):
        return None


def _save(d: dict) -> None:
    _file().parent.mkdir(parents=True, exist_ok=True)
    _file().write_text(json.dumps(d))


def _claude_rows(costs: list[dict]) -> list[tuple[dt.datetime, float]]:
    """Claude-calls herken je aan het model in de omschrijving (llm.ask schrijft 'rol claude-... out=...')."""
    out = []
    for c in costs:
        if "claude-" in str(c.get("units") or ""):
            at = _at(c.get("at"))
            if at:
                out.append((at, float(c.get("cost_eur_incl_vat") or 0) / (USD_TO_EUR * VAT)))
    return out


def _db_costs() -> list[dict]:
    try:
        con = sqlite3.connect(_data() / "state.db")
        con.row_factory = sqlite3.Row
        try:
            return [dict(r) for r in con.execute("SELECT at, units, cost_eur_incl_vat FROM costs WHERE units LIKE '%claude-%'")]
        finally:
            con.close()
    except sqlite3.Error:
        return []


def status(costs: list[dict] | None = None, now: dt.datetime | None = None) -> dict:
    """{'usd': saldo over of None, 'per_day': $ per dag, 'days': dagen over of None, 'empty_on': 'YYYY-MM-DD'}"""
    now = now or _now()
    rows = _claude_rows(_db_costs() if costs is None else costs)
    since = now - dt.timedelta(days=WINDOW_DAYS)
    first = min((a for a, _ in rows), default=now)
    span = max(1.0, min(WINDOW_DAYS, (now - first).total_seconds() / 86400))
    per_day = sum(u for a, u in rows if a >= since) / span
    s = saved()
    out = {"usd": None, "per_day": round(per_day, 2), "days": None, "empty_on": None, "set_at": None}
    if not s:
        return out
    set_at = _at(s.get("at")) or now
    left = max(0.0, float(s["usd"]) - sum(u for a, u in rows if a > set_at))
    out.update(usd=round(left, 2), of=float(s["usd"]), set_at=s.get("at"))
    if per_day > 0:
        days = left / per_day
        out.update(days=round(days, 1), empty_on=(now + dt.timedelta(days=days)).date().isoformat())
    return out


def _nl_date(iso: str | None) -> str:
    if not iso:
        return ""
    d = dt.date.fromisoformat(iso)
    months = ["jan", "feb", "mrt", "apr", "mei", "jun", "jul", "aug", "sep", "okt", "nov", "dec"]
    return f"{d.day} {months[d.month - 1]}"


def summary(st: dict) -> str:
    if st["usd"] is None:
        return f"gemiddeld ${st['per_day']:.2f} per dag · stuur /tegoed <saldo> voor een voorspelling"
    if st["days"] is None:
        return "nog geen verbruik gemeten"
    if st["days"] > 365:
        return f"ruim een jaar genoeg (gemiddeld ${st['per_day']:.2f} per dag)"
    return f"± {st['days']:.0f} dagen over, op rond {_nl_date(st['empty_on'])} (gemiddeld ${st['per_day']:.2f} per dag)"


def low(st: dict) -> bool:
    return st.get("days") is not None and st["days"] <= WARN_DAYS


def set_text(text: str) -> str:
    """Telegram /tegoed <saldo in dollars>; zonder getal: de huidige voorspelling."""
    m = re.search(r"\d+(?:[.,]\d{1,2})?", text or "")
    if not m:
        st = status()
        if st["usd"] is None:
            return ("Stuur je Claude API-saldo zoals het op " + BILLING_URL + " staat, bijvoorbeeld: /tegoed 25\n"
                    f"Nu weet ik alleen het verbruik: gemiddeld ${st['per_day']:.2f} per dag.")
        return f"💳 Claude API-tegoed: nog ± ${st['usd']:.2f}. {summary(st)[0].upper() + summary(st)[1:]}."
    usd = float(m.group(0).replace(",", "."))
    _save({"usd": usd, "at": _now().strftime("%Y-%m-%d %H:%M:%S"), "warned": False})
    st = status()
    return (f"✅ Saldo ${usd:.2f} opgeslagen. {summary(st)[0].upper() + summary(st)[1:]}.\n"
            f"Ik waarschuw je als er nog {WARN_DAYS} dagen over zijn. Na een volgende opwaardering: weer /tegoed <saldo>.")


def check_warn(send=None, now: dt.datetime | None = None) -> bool:
    """Eén waarschuwing per doorgegeven saldo, zodra er nog WARN_DAYS dagen of minder over zijn."""
    s = saved()
    if not s or s.get("warned"):
        return False
    st = status(now=now)
    if not low(st):
        return False
    if send is None:
        from ops.integrations import telegram
        send = telegram.send
    send(f"💳 Je Claude API-tegoed is bijna op: nog ± ${st['usd']:.2f}, {summary(st)}.\n"
         f"Opwaarderen: {BILLING_URL}\nStuur daarna /tegoed <nieuw saldo>.")
    s["warned"] = True
    _save(s)
    return True
