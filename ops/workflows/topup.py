"""Monthly reminder (the 21st) for Jim to top up the prepaid credits he controls himself.
Only reminds; it never buys anything. Jim decided: no automatic top-ups, ever."""
from ops.integrations import telegram
from . import config, costs, db

PREPAID = [
    # (service in the costs table, name, where to top up, currency of the top-up)
    ("anthropic", "Anthropic (Claude API)", "https://platform.claude.com/settings/billing", "$"),
    ("fal", "fal.ai (AI-beelden)", "https://fal.ai/dashboard/billing", "$"),
]
EUR_PER_USD = 0.95  # rough; only for the suggestion


def text() -> str:
    lines = ["💳 Herinnering: tegoed bijstorten (21e van de maand)\n",
             "Dit doe jij zelf; het systeem koopt nooit iets automatisch.\n"]
    with db.connect() as con:
        for service, name, url, cur in PREPAID:
            used = con.execute("SELECT COALESCE(SUM(cost_eur_incl_vat),0) FROM costs WHERE service = ? "
                               "AND at >= datetime('now','-30 days')", (service,)).fetchone()[0]
            # Suggestion: last 30 days of use + 25% buffer, at least $10, rounded up to 5.
            usd = max(10, -(-used / EUR_PER_USD * 1.25 // 5) * 5)
            lines.append(f"• {name}: laatste 30 dagen €{used:.2f} verbruikt. Advies: {cur}{usd:.0f} bijstorten.\n  {url}")
    lines.append("\nVaste abonnementen (Claude Pro, ElevenLabs, Hetzner) lopen vanzelf; daar hoef je niets voor te doen.")
    lines.append(f"Nieuwe budgetmaand vanaf vandaag. Stop deze maand: €{costs.hard_stop_eur():.2f} (€{config.MONTHLY_HARD_STOP_EUR:.0f} + buffer, max €{config.MONTHLY_BUDGET_EUR:.0f}); daarboven stopt het kantoor vanzelf.")
    return "\n".join(lines)


def run() -> str:
    db.init()
    msg = text()
    telegram.send(msg)
    return msg
