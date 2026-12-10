"""One-time reminders for business milestones (Jim, 10 Dec 2026).
Shopify: Jim wants a nudge once the channel earns enough to open a Shopify shop.
YouTube revenue needs an extra permission we don't have, so Jim types the monthly amount himself:
/inkomsten 125  (from YouTube Studio > Inkomsten). The weekly report also says when YPP is reached."""
import json

from ops.integrations import telegram
from . import config, costs

STATE = config.DATA / "milestones.json"
# Monthly revenue that covers the running costs (~€60) + Shopify plan and apps (~€80) + a small ad budget (~€200).
SHOPIFY_TRIGGER_EUR = float(__import__("os").environ.get("SHOPIFY_TRIGGER_EUR", "350"))


def _state() -> dict:
    return json.loads(STATE.read_text()) if STATE.exists() else {}


def _save(s: dict) -> None:
    config.DATA.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(s, indent=1))


def record_revenue(amount_eur: float) -> str:
    s = _state()
    s["last_revenue_eur"] = amount_eur
    _save(s)
    msg = f"💶 Genoteerd: €{amount_eur:.2f} inkomsten deze maand (kosten: €{costs.month_total_eur():.2f})."
    nudge = check(dry=True)
    if nudge:
        s["shopify_sent"] = True  # shown in this reply; don't send it again
        _save(s)
    return msg + ("\n\n" + nudge if nudge else "")


def check(dry: bool = False) -> str:
    """Returns (and sends once) the Shopify nudge when revenue covers costs + Shopify + ad budget."""
    s = _state()
    rev = s.get("last_revenue_eur", 0)
    if rev < SHOPIFY_TRIGGER_EUR or s.get("shopify_sent"):
        return ""
    text = (f"🛍️ Mijlpaal: het kanaal verdient €{rev:.0f} per maand, genoeg voor een Shopify-winkel "
            f"(kosten ~€60 + Shopify ~€80 + advertenties ~€200). Zullen we het plan uitwerken? Zeg het in het Claude-project.")
    if not dry:
        s["shopify_sent"] = True
        _save(s)
        telegram.send(text)
    return text


def ypp_note(stats: dict) -> str:
    """Once: the channel can earn money (YouTube Partner Program thresholds)."""
    s = _state()
    hours, subs = stats.get("watch_hours_365d", 0) or 0, stats.get("subscribers_total", 0) or 0
    if s.get("ypp_sent") or not (subs >= 1000 and hours >= 4000):
        return ""
    s["ypp_sent"] = True
    _save(s)
    return ("🎉 1.000 abonnees en 4.000 kijkuren gehaald: je kunt nu inkomsten aanvragen in YouTube Studio > Inkomsten. "
            "Stuur daarna elke maand /inkomsten <bedrag>, dan houd ik bij wanneer Shopify kan.")
