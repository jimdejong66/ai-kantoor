"""Cost logging and the two hard limits: €7.10 per video package and €90 per budget month (21st to 20th, incl. VAT)."""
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


def in_budget_month() -> tuple[str, tuple]:
    """SQL-voorwaarde voor 'deze budgetmaand' (21e t/m 20e, zie config.budget_period)."""
    p = config.budget_period()
    return "at >= ? AND at < ?", (p["start"], p["end"])


def month_variable_eur() -> float:
    where, args = in_budget_month()
    with db.connect() as con:
        row = con.execute(f"SELECT COALESCE(SUM(cost_eur_incl_vat),0) FROM costs WHERE {where}", args).fetchone()
    return float(row[0])


def buffer_eur(rows: list[dict] | None = None, now=None) -> dict:
    """Buffer (Jim, 16 dec): wat er onder de €90-stop overbleef in afgelopen budgetmaanden, opgeteld
    (een maand boven €90 haalt er weer af).
    Telt vanaf de budgetmaand van de eerste kostenregel; de lopende maand telt nog niet mee.
    rows: kostenregels met 'at' en 'cost_eur_incl_vat' (het dashboard geeft ze mee); anders uit de database."""
    import datetime as dt
    if rows is None:
        with db.connect() as con:
            rows = [{"at": r[0], "cost_eur_incl_vat": r[1]} for r in con.execute("SELECT at, cost_eur_incl_vat FROM costs")]
    now = now or dt.datetime.now(dt.timezone.utc)
    cur = config.budget_period(now)
    first = min((str(r["at"])[:19].replace("T", " ") for r in rows), default="")
    if not first or first >= cur["start"]:
        return {"eur": 0.0, "months": []}
    fixed = sum(config.FIXED_MONTHLY_EUR.values())
    months, p = [], config.budget_period(dt.datetime.fromisoformat(first).replace(tzinfo=dt.timezone.utc))
    while p["start"] < cur["start"]:
        spent = fixed + sum(r["cost_eur_incl_vat"] for r in rows
                            if p["start"] <= str(r["at"])[:19].replace("T", " ") < p["end"])
        months.append({"first": p["first"].isoformat(), "spent": round(spent, 2),
                       "left": round(config.MONTHLY_HARD_STOP_EUR - spent, 2)})
        p = config.budget_period(dt.datetime.combine(p["last"] + dt.timedelta(days=1), dt.time(12), dt.timezone.utc))
    return {"eur": round(sum(m["left"] for m in months), 2), "months": months}


def hard_stop_eur(buf: float | None = None) -> float:
    """Stop van deze budgetmaand: €90 plus de opgebouwde buffer, nooit boven het maandbudget van €100 (Jim, 16 dec)."""
    buf = buffer_eur()["eur"] if buf is None else buf
    return round(min(config.MONTHLY_BUDGET_EUR, config.MONTHLY_HARD_STOP_EUR + max(0.0, buf)), 2)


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
    where, args = in_budget_month()
    with db.connect() as con:
        row = con.execute(f"SELECT COALESCE(SUM(cost_eur_incl_vat),0) FROM costs WHERE service = ? AND {where}",
                          (service, *args)).fetchone()
    return float(row[0])


def guard(estimate_eur: float, video_id: str | None = None, service: str = "") -> None:
    """Call before every paid request with a conservative estimate."""
    if config.STOP_FLAG.exists():
        raise BudgetStop("Noodstop staat aan (/stop in Telegram).")
    stop = hard_stop_eur()
    if month_total_eur() + estimate_eur > stop:
        raise BudgetStop(f"Maandstop: €{month_total_eur():.2f} + €{estimate_eur:.2f} > €{stop:.2f} (budgetmaand vanaf de 21e).")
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
