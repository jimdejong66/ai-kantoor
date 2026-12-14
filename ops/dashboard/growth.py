"""Groeicijfers voor het dashboard: weergaven per dag en de weg naar het YouTube Partnerprogramma (YPP).
- Made or Broke en het clipkanaal: views per dag uit YouTube Analytics (gratis; loopt ~2 dagen achter).
- Instagram: de API geeft geen dagcijfers, dus we bewaren elke dag de totaalstand (data/views_daily.json)
  en tekenen het verschil met de dag ervoor. Die lijn begint dus pas op de dag dat dit draait.
- YPP: abonnees en kijkuren van lange video's (shorts tellen niet mee) + het tempo van de laatste 28 dagen.
Eén keer per uur opgehaald (data/growth_cache.json); mislukt iets, dan blijft de laatste stand staan."""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CACHE_SECONDS = 60 * 60
CACHE_VERSION = 2  # ophogen als de berekening verandert, dan telt de oude cache niet meer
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


def deltas(hist: dict, key: str, dates: list[str], from_zero: bool = False) -> list[int | None]:
    """Weergaven per dag = totaal van die dag min totaal van de dag ervoor (None als er geen meting is).
    from_zero: nieuw account zonder eerdere meting -> de eerste meting telt helemaal mee op die dag."""
    out, prev = [], (0 if from_zero else None)
    for d in sorted(hist):
        if d < dates[0]:
            prev = hist[d].get(key, prev)
    for d in dates:
        cur = hist.get(d, {}).get(key)
        out.append(None if cur is None or prev is None else max(0, cur - prev))
        if cur is not None:
            prev = cur
    return out


def eta(have: float, need: float, per_day: float, today: dt.date) -> str | None:
    if have >= need:
        return "gehaald"
    if per_day <= 0:
        return None
    days = (need - have) / per_day
    return (today + dt.timedelta(days=round(days))).isoformat() if days < 3650 else None


def collect(view_rows: list[dict], today: dt.date) -> dict:
    dates = [(today - dt.timedelta(days=DAYS - 1 - i)).isoformat() for i in range(DAYS)]
    series, notes, ypp = [], [], None
    from ops.workflows import config
    from ops.integrations import youtube
    for name, token, mock in (("Made or Broke", None, "youtube"), ("Clips YouTube", config.YOUTUBE_CLIPS_TOKEN_FILE, "youtube_clips")):
        if config.mock(mock):
            notes.append(f"{name}: nog niet gekoppeld")
            continue
        try:
            per_day = youtube.daily_views(DAYS, token)
            series.append({"name": name, "values": [per_day.get(d) for d in dates], "lag": True})
        except Exception as e:
            print(f"Views per dag {name} niet opgehaald: {e}", file=sys.stderr)
            notes.append(f"{name}: nu niet op te halen ({type(e).__name__})")
    hist = snapshot(view_rows, today)
    # YouTube Analytics loopt ~2 dagen achter; voor de clips (pas sinds 13 dec online) vullen we de
    # laatste dagen aan met het verschil in totaalstand, zodat de lijn niet op 0 blijft hangen.
    clip_live = deltas(hist, "Clipping|YouTube", dates, from_zero=True)
    if any(v is not None for v in clip_live):
        clip = next((s for s in series if s["name"] == "Clips YouTube"), None)
        if clip is None:
            clip = {"name": "Clips YouTube", "values": [None] * len(dates), "lag": True}
            series.append(clip)
        clip["values"] = [a if a else (b if b is not None else a) for a, b in zip(clip["values"], clip_live)]
    for where in ("Instagram", "TikTok"):
        vals = deltas(hist, f"Clipping|{where}", dates, from_zero=True)
        if any(r["where"] == where and r.get("views") is not None for r in view_rows):
            series.append({"name": where, "values": vals, "lag": False})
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
    return {"dates": dates, "series": series, "ypp": ypp, "notes": notes}


def max_eta(xs: list[str | None]) -> str | None:
    """Je bent er pas als álle eisen gehaald zijn: de laatste datum telt; één eis zonder tempo = onbekend."""
    if any(x is None for x in xs):
        return None
    dates = [x for x in xs if x != "gehaald"]
    return max(dates) if dates else "gehaald"


def load(view_rows: list[dict]) -> dict:
    cache = _data() / "growth_cache.json"
    old = {}
    try:
        old = json.loads(cache.read_text())
        if time.time() - old["at"] < CACHE_SECONDS and old.get("v") == CACHE_VERSION:
            return old
    except (OSError, ValueError, KeyError):
        pass
    try:
        from zoneinfo import ZoneInfo
        today = dt.datetime.now(ZoneInfo("Europe/Amsterdam")).date()
    except Exception:
        today = dt.date.today()
    new = collect(view_rows, today)
    if new["ypp"] is None and old.get("ypp"):
        new["ypp"] = {**old["ypp"], "stale_at": old.get("at")}
    have = {s["name"] for s in new["series"]}
    for s in old.get("series", []):  # bron tijdelijk stuk: laatste stand houden
        if s["name"] not in have and s["name"] not in ("Instagram", "TikTok"):
            by_date = dict(zip(old.get("dates", []), s["values"]))
            new["series"].append({**s, "values": [by_date.get(d) for d in new["dates"]], "stale_at": old.get("at")})
    new["at"], new["v"] = time.time(), CACHE_VERSION
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(new))
    except OSError as e:
        print(f"Groei-cache niet bewaard: {e}", file=sys.stderr)
    return new
