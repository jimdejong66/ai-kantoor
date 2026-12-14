"""Cost logging and the two hard limits: €7.10 per video package and €90 per calendar month (incl. VAT)."""
import math

from . import config, db


class BudgetStop(Exception):
    """Raised before a paid call that would cross a limit. The workflow pauses and Jim is told."""


def usd_to_eur_incl_vat(usd: float) -> float:
    return usd * config.USD_TO_EUR * config.VAT


def record(service: str, cost_eur_incl_vat: float, units: str = "", video_id: str | None = None) -> None:
    with db.connect() as con:
        con.execute("INSERT INTO costs(video_id, service, units, cost_eur_incl_vat) VALUES (?,?,?,?)",
                    (video_id, service, units, round(cost_eur_incl_vat, 5)))


def month_variable_eur() -> float:
    with db.connect() as con:
        row = con.execute("SELECT COALESCE(SUM(cost_eur_incl_vat),0) FROM costs "
                          "WHERE strftime('%Y-%m', at) = strftime('%Y-%m', 'now')").fetchone()
    return float(row[0])


def month_total_eur() -> float:
    return month_variable_eur() + sum(config.FIXED_MONTHLY_EUR.values())


def package_eur(video_id: str) -> float:
    with db.connect() as con:
        row = con.execute("SELECT COALESCE(SUM(cost_eur_incl_vat),0) FROM costs WHERE video_id = ?", (video_id,)).fetchone()
    return float(row[0])


def claude_eur(video_id: str) -> float:
    """What the Claude API cost for one video (research, script, critic, checks)."""
    with db.connect() as con:
        row = con.execute("SELECT COALESCE(SUM(cost_eur_incl_vat),0) FROM costs WHERE video_id = ? AND service = 'anthropic'",
                          (video_id,)).fetchone()
    return float(row[0])


def month_service_eur(service: str) -> float:
    with db.connect() as con:
        row = con.execute("SELECT COALESCE(SUM(cost_eur_incl_vat),0) FROM costs WHERE service = ? "
                          "AND strftime('%Y-%m', at) = strftime('%Y-%m', 'now')", (service,)).fetchone()
    return float(row[0])


def guard(estimate_eur: float, video_id: str | None = None, service: str = "") -> None:
    """Call before every paid request with a conservative estimate."""
    if config.STOP_FLAG.exists():
        raise BudgetStop("Noodstop staat aan (/stop in Telegram).")
    if month_total_eur() + estimate_eur > config.MONTHLY_HARD_STOP_EUR:
        raise BudgetStop(f"Maandstop: €{month_total_eur():.2f} + €{estimate_eur:.2f} > €{config.MONTHLY_HARD_STOP_EUR:.0f}.")
    if video_id and package_eur(video_id) + estimate_eur > config.PACKAGE_CAP_EUR:
        raise BudgetStop(f"Pakketgrens video {video_id}: €{package_eur(video_id):.2f} + €{estimate_eur:.2f} > €{config.PACKAGE_CAP_EUR:.2f}.")
    if service == "clipping" and month_service_eur("clipping") + estimate_eur > config.CLIP_MONTHLY_CAP_EUR:
        raise BudgetStop(f"Clip-limiet: €{month_service_eur('clipping'):.2f} + €{estimate_eur:.2f} > "
                         f"€{config.CLIP_MONTHLY_CAP_EUR:.2f} per maand.")


def llm_cost_usd(model: str, usage) -> float:
    pin, pout, pcw, pcr = config.PRICES.get(model, config.PRICES[config.MODEL_WRITER])
    get = lambda name: getattr(usage, name, 0) or 0
    return (get("input_tokens") * pin + get("output_tokens") * pout
            + get("cache_creation_input_tokens") * pcw + get("cache_read_input_tokens") * pcr) / 1e6


def image_cost_usd(width: int, height: int) -> float:
    return math.ceil(width * height / 1e6) * config.FAL_USD_PER_MP


def elevenlabs_credits_this_month() -> int:
    with db.connect() as con:
        rows = con.execute("SELECT units FROM costs WHERE service = 'elevenlabs' "
                           "AND strftime('%Y-%m', at) = strftime('%Y-%m', 'now')").fetchall()
    return sum(int(r[0].split()[0]) for r in rows if r[0])
