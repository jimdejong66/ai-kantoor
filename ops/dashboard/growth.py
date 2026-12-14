"""Groeicijfers voor het dashboard: weergaven per dag en de weg naar het YouTube Partnerprogramma (YPP).
- Made or Broke en het clipkanaal: views per dag uit YouTube Analytics (gratis; loopt ~2 dagen achter).
- De grafiek toont het TOTAAL tot en met elke dag (opgeteld), per plek. Het eindpunt is precies het getal uit
  het blok Weergaven. Instagram en TikTok geven geen dagcijfers: we bewaren elke dag de totaalstand
  (data/views_daily.json); YouTube vult aan met Analytics (loopt ~2 dagen achter).
- YPP: abonnees en kijkuren van lange video's (shorts tellen niet mee) + het tempo van de laatste 28 dagen.
API-cijfers één keer per uur (data/growth_cache.json); de grafiek zelf wordt bij elke verversing opnieuw berekend."""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CACHE_SECONDS = 60 * 60
CACHE_VERSION = 3  # ophogen als de berekening verandert, dan telt de oude cache niet meer
DAYS = 28
# YPP-eisen (blog.youtube): volledig 1.000 abonnees + 4.000 uur, vanaf 1 feb 2027 8.000 uur; lage instap 500 + 3.000 uur
YPP_LOW = {"subs": 500, "hours": 3000}
YPP_FULL_SUBS = 1000
YPP_NEW_RULE = dt.date(2027, 2, 1)


def _data() -> Path:
    return Path(os.environ.get("AI_KANTOOR_DATA", ROOT / "data"))


def full_hours(today: dt.date) -> int:
    return 8000 if today >= YPP_NEW_RULE else 4000


def snapshot(rows: list[dict], today: dt.date) -> dict[str, dict[str, int]]:
    """Bewaar per dag de laatst bekende totaalstand per plek; geeft de hele geschiedenis terug."""
    f = _data() / "views_daily.json"
    try:
        hist = json.loads(f.read_text())
    except (OSError, ValueError):
        hist = {}
    day = hist.setdefault(today.isoformat(), {})
    for r in rows:
        if r.get("views") is not None and not r.get("stale_at"):
            day[f"{r['name']}|{r['where']}"] = int(r["views"])
    hist = {d: v for d, v in sorted(hist.items())[-60:]}
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(hist))
    except OSError as e:
        print(f"Dagstand weergaven niet bewaard: {e}", file=sys.stderr)
    return hist


def cumulative(daily: dict | None, hist: dict, keys: tuple, now_total: int | None, dates: list[str]) -> list[int | None]:
    """Totaal tot en met elke dag. Per dag de hoogste van: YouTube Analytics opgeteld (loopt ~2 dagen achter)
    en de bewaarde dagstand. Dagen zonder cijfer houden de stand van de dag ervoor. Het laatste punt is precies
    het getal uit het blok ernaast, zodat grafiek en tellers altijd hetzelfde zeggen."""
    out, run, acc, seen = [], 0, None, False
    for d in dates:
        if daily and daily.get(d) is not None:
            run += daily[d]
            seen = seen or daily[d] > 0
        snaps = [hist.get(d, {}).get(k) for k in keys]
        snap = sum(v for v in snaps if v is not None) if any(v is not None for v in snaps) else None
        cands = [v for v in ((run if seen else None), snap, acc) if v is not None]
        acc = max(cands) if cands else None
        out.append(acc)
    if now_total is not None:
        out = [None if v is None else min(v, now_total) for v in out]
        out[-1] = now_total
    first = next((i for i, v in enumerate(out) if v), None)
    if first:  # lijn laten beginnen bij 0 op de dag vóór de eerste weergaven (alle accounts zijn nieuw)
        out[first - 1] = out[first - 1] or 0
    return out


def eta(have: float, need: float, per_day: float, today: dt.date) -> str | None:
    if have >= need:
        return "gehaald"
    if per_day <= 0:
        return None
    days = (need - have) / per_day
    return (today + dt.timedelta(days=round(days))).isoformat() if days < 3650 else None


# Lijn in de grafiek -> rijen uit het blok Weergaven (views.py) die erbij horen
LINES = (("Made or Broke", ("Made or Broke|YouTube · video's", "Made or Broke|YouTube · shorts")),
         ("Clips YouTube", ("Clipping|YouTube",)),
         ("Instagram", ("Clipping|Instagram",)),
         ("TikTok", ("Clipping|TikTok",)))
MIN_DAYS = 7


def api_data(today: dt.date) -> dict:
    """Alles wat een API-aanroep kost (YouTube Analytics per dag + YPP): één keer per uur."""
    daily, notes, ypp = {}, [], None
    from ops.workflows import config
    from ops.integrations import youtube
    for name, token, mock in (("Made or Broke", None, "youtube"), ("Clips YouTube", config.YOUTUBE_CLIPS_TOKEN_FILE, "youtube_clips")):
        if config.mock(mock):
            continue
        try:
            daily[name] = youtube.daily_views(DAYS, token)
        except Exception as e:
            print(f"Views per dag {name} niet opgehaald: {e}", file=sys.stderr)
            notes.append(f"{name}: dagcijfers nu niet op te halen ({type(e).__name__})")
    if not config.mock("youtube"):
        try:
            s = youtube.ypp_stats()
            need_h = full_hours(today)
            ypp = {**s, "low": YPP_LOW, "full": {"subs": YPP_FULL_SUBS, "hours": 8000, "hours_now": need_h},
                   "rule_date": YPP_NEW_RULE.isoformat(),
                   "eta_low": max_eta([eta(s["subs"], YPP_LOW["subs"], s["subs_28d"] / 28, today),
                                       eta(s["hours"], YPP_LOW["hours"], s["hours_28d"] / 28, today)]),
                   "eta_full": max_eta([eta(s["subs"], YPP_FULL_SUBS, s["subs_28d"] / 28, today),
                                        eta(s["hours"], 8000, s["hours_28d"] / 28, today)])}
        except Exception as e:
            print(f"YPP-stand niet opgehaald: {e}", file=sys.stderr)
            notes.append(f"Partnerprogramma: nu niet op te halen ({type(e).__name__})")
    return {"daily": daily, "ypp": ypp, "notes": notes}


def collect(view_rows: list[dict], today: dt.date, api: dict) -> dict:
    """Grafiek = totaal weergaven per plek, opgeteld per dag. Elke dashboardverversing opnieuw berekend uit
    dezelfde cijfers als het blok ernaast (geen eigen, oudere cache), dus het eindpunt klopt altijd."""
    dates = [(today - dt.timedelta(days=DAYS - 1 - i)).isoformat() for i in range(DAYS)]
    hist = snapshot(view_rows, today)
    now = {f"{r['name']}|{r['where']}": r.get("views") for r in view_rows}
    series = []
    for name, keys in LINES:
        have = [now.get(k) for k in keys if now.get(k) is not None]
        total = sum(have) if have else None
        daily = api.get("daily", {}).get(name)
        if total is None and not daily and not any(k in hist.get(d, {}) for d in dates for k in keys):
            continue
        vals = cumulative(daily, hist, keys, total, dates)
        if any(v is not None for v in vals):
            series.append({"name": name, "values": vals})
    first = min((next(i for i, v in enumerate(se["values"]) if v is not None) for se in series), default=0)
    start = max(0, min(first, DAYS - MIN_DAYS))  # niet 28 lege dagen tonen voor een kanaal van een paar dagen oud
    dates = dates[start:]
    for se in series:
        se["values"] = se["values"][start:]
    week = 0
    for se in series:
        v = se["values"]
        before = v[-8] if len(v) >= 8 else None
        week += (v[-1] or 0) - (before or 0)
    return {"dates": dates, "series": series, "ypp": api.get("ypp"), "notes": api.get("notes", []), "last7": week}


def max_eta(xs: list[str | None]) -> str | None:
    """Je bent er pas als álle eisen gehaald zijn: de laatste datum telt; één eis zonder tempo = onbekend."""
    if any(x is None for x in xs):
        return None
    dates = [x for x in xs if x != "gehaald"]
    return max(dates) if dates else "gehaald"


def load(view_rows: list[dict]) -> dict:
    cache = _data() / "growth_cache.json"
    try:
        from zoneinfo import ZoneInfo
        today = dt.datetime.now(ZoneInfo("Europe/Amsterdam")).date()
    except Exception:
        today = dt.date.today()
    old = {}
    try:
        old = json.loads(cache.read_text())
    except (OSError, ValueError):
        pass
    if old.get("v") == CACHE_VERSION and time.time() - old.get("at", 0) < CACHE_SECONDS:
        api = old["api"]
    else:
        api = api_data(today)
        prev = old.get("api", {}) if old.get("v") == CACHE_VERSION else {}
        if api["ypp"] is None and prev.get("ypp"):  # bron tijdelijk stuk: laatste stand houden
            api["ypp"] = {**prev["ypp"], "stale_at": prev["ypp"].get("stale_at") or old.get("at")}
        for name, d in prev.get("daily", {}).items():
            api["daily"].setdefault(name, d)
        try:
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps({"v": CACHE_VERSION, "at": time.time(), "api": api}))
        except OSError as e:
            print(f"Groei-cache niet bewaard: {e}", file=sys.stderr)
    return collect(view_rows, today, api)
