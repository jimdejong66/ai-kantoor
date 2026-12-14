"""Weergaven-overzicht voor het dashboard, per plek waar video's staan:
- Made or Broke op YouTube: lange video's en shorts apart (ids uit data/<video>/final/youtube.json).
- Clipping op YouTube: live opgehaald; lukt dat niet, dan de stand die de Clip-teller elk uur in clip_items zet.
- Clipping op Instagram: views van de Reels via de Instagram API (insights).
- Clipping op TikTok: views van de geplaatste video's via scope video.list (Jim zet die eenmalig aan en koppelt opnieuw).
- Instagram: Jim geeft het totaal zelf door met /weergaven instagram <aantal> als de API minder ziet (kan ook voor TikTok).
Alles gratis; 15 minuten bewaard in data/views_cache.json zodat de dashboard-timer de API's niet steeds aanroept.
Mislukt een bron, dan staat er eerlijk waarom, en blijft het dashboard gewoon werken."""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CACHE_SECONDS = 15 * 60  # zelfde ritme als de dashboard-timer


def _data() -> Path:
    return Path(os.environ.get("AI_KANTOOR_DATA", ROOT / "data"))


def _mob_ids() -> tuple[list[str], list[str]]:
    mains, shorts = [], []
    for f in sorted(_data().glob("*/final/youtube.json")):
        try:
            ids = json.loads(f.read_text())
        except (OSError, ValueError):
            continue
        if ids.get("main"):
            mains.append(ids["main"])
        shorts += [s for s in ids.get("shorts", []) if s]
    return mains, shorts


def _row(name: str, where: str, views=None, items=None, unit="video's", note: str = "") -> dict:
    return {"name": name, "where": where, "views": views, "items": items, "unit": unit, "note": note}


def _short_err(e: Exception) -> str:
    t = str(e)
    if t == "nog niet gekoppeld":
        return t
    if "permission" in t.lower() or "insights" in t.lower() or "(#10)" in t or "(#200)" in t:
        return "nog geen leesrecht op statistieken"
    return "nu niet op te halen"


def collect(db_path: Path) -> list[dict]:
    rows = []
    mains, shorts = _mob_ids()
    try:
        from ops.integrations import youtube
        from ops.workflows import config
        if config.mock("youtube"):
            raise RuntimeError("nog niet gekoppeld")
        counts = youtube.channel_views(mains + shorts) if (mains or shorts) else {}
        rows.append(_row("Made or Broke", "YouTube · video's", sum(counts.get(i, 0) for i in mains), len(mains)))
        rows.append(_row("Made or Broke", "YouTube · shorts", sum(counts.get(i, 0) for i in shorts), len(shorts), "shorts"))
    except Exception as e:
        print(f"YouTube-views niet opgehaald: {e}", file=sys.stderr)
        rows.append(_row("Made or Broke", "YouTube · video's", None, len(mains), note=_short_err(e)))
        rows.append(_row("Made or Broke", "YouTube · shorts", None, len(shorts), "shorts", note=_short_err(e)))

    try:
        con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        n, v = con.execute("SELECT COUNT(*), COALESCE(SUM(views), 0) FROM clip_items WHERE youtube_id IS NOT NULL").fetchone()
        try:
            ig_n = con.execute("SELECT COUNT(*) FROM clip_items WHERE ig_url IS NOT NULL AND ig_url != ''").fetchone()[0]
            tt_n = con.execute("SELECT COUNT(*) FROM clip_items WHERE tt_publish_id IS NOT NULL AND tt_publish_id != ''").fetchone()[0]
        except sqlite3.Error:
            ig_n = tt_n = 0
        con.close()
    except sqlite3.Error:
        n = v = ig_n = tt_n = 0
    note = ""
    try:  # liever de actuele stand dan de telling van de Clip-teller (die telt elk uur)
        from ops.integrations import youtube
        con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        clip_ids = [r[0] for r in con.execute("SELECT youtube_id FROM clip_items WHERE youtube_id IS NOT NULL")]
        con.close()
        live = youtube.clip_views(clip_ids) if clip_ids else {}
        if live:
            v = sum(live.values())
    except Exception as e:
        print(f"Clip-views niet live opgehaald: {type(e).__name__}: {e}", file=sys.stderr)
        note = f"stand van de Clip-teller · live mislukt: {type(e).__name__}: {str(e)[:80]}"
    rows.append(_row("Clipping", "YouTube", v, n, "clips", note if n else ""))

    try:
        from ops.integrations import instagram
        from ops.workflows import config
        if config.mock("instagram"):
            rows.append(_row("Clipping", "Instagram", None, ig_n, "clips", "nog niet gekoppeld"))
        else:
            ig = instagram.reel_views()
            rows.append(_row("Clipping", "Instagram", ig.get("views", 0), ig.get("reels", ig_n), "reels"))
    except Exception as e:
        print(f"Instagram-views niet opgehaald: {e}", file=sys.stderr)
        rows.append(_row("Clipping", "Instagram", None, ig_n, "clips", _short_err(e)))

    try:
        from ops.integrations import tiktok
        from ops.workflows import config
        if config.mock("tiktok"):
            raise RuntimeError("nog niet gekoppeld")
        tt = tiktok.video_views()
        rows.append(_row("Clipping", "TikTok", tt["views"], tt["videos"], "video's"))
    except PermissionError:
        rows.append(_row("Clipping", "TikTok", None, tt_n, "concepten",
                         "mag nog niet meelezen: zet 'video.list' aan bij je TikTok-app en stuur /koppeltiktok"))
    except Exception as e:
        print(f"TikTok-views niet opgehaald: {e}", file=sys.stderr)
        rows.append(_row("Clipping", "TikTok", None, tt_n, "concepten", _short_err(e)))
    return rows


MANUAL = "views_manual.json"
# Wat Jim op 14 dec 19:31 (NL) in de apps zag; een latere /weergaven gaat voor.
SEED = {"Clipping|TikTok": {"views": 298, "at": 1797273060}, "Clipping|Instagram": {"views": 158, "at": 1797273060}}
PLACES = {"tiktok": ("Clipping", "TikTok"), "instagram": ("Clipping", "Instagram"), "insta": ("Clipping", "Instagram")}


def set_manual(text: str) -> str:
    """Telegram '/weergaven tiktok 298 instagram 158': totals Jim reads in the apps, for places the API can't read."""
    import re
    pairs = re.findall(r"(tiktok|instagram|insta)\D*?([\d.,]+)", text.lower())
    if not pairs:
        return ("Zo geef je weergaven door: /weergaven tiktok 298 instagram 158\n"
                "(het totaal van alle clips samen, zoals je het in de app ziet)")
    f = _data() / MANUAL
    try:
        man = json.loads(f.read_text())
    except (OSError, ValueError):
        man = {}
    done = []
    for place, num in pairs:
        n = int(re.sub(r"[.,]", "", num))
        name, where = PLACES[place]
        man[f"{name}|{where}"] = {"views": n, "at": time.time()}
        done.append(f"{where} {n:,}".replace(",", "."))
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(man))
    (_data() / "views_cache.json").unlink(missing_ok=True)  # meteen meenemen bij de volgende verversing
    return "👀 Genoteerd: " + ", ".join(done) + ". Staat binnen 15 minuten op het dashboard."


def _apply_manual(rows: list[dict]) -> list[dict]:
    """A number Jim passed on wins when the API can't read it, or reads less (e.g. missing insights rights)."""
    try:
        man = json.loads((_data() / MANUAL).read_text())
    except (OSError, ValueError):
        man = {}
    man = {**SEED, **man}
    for r in rows:
        m = man.get(f"{r['name']}|{r['where']}")
        if m and (r.get("views") is None or r.get("stale_at") or m["views"] > r["views"]):
            import datetime as dt
            try:
                from zoneinfo import ZoneInfo
                tz = ZoneInfo("Europe/Amsterdam")
            except Exception:
                tz = None
            day = dt.datetime.fromtimestamp(m["at"], tz).strftime("%d-%m %H:%M")
            r.update(views=m["views"], note=f"door jou doorgegeven ({day})", manual=True)
            r.pop("stale_at", None)
    return rows


def load(db_path: Path) -> dict:
    res = _load(db_path)
    res["rows"] = _apply_manual([dict(r) for r in res.get("rows", [])])
    return res


def _load(db_path: Path) -> dict:
    """{'rows': [...], 'at': unix-tijd van ophalen}. Lukt een bron niet, dan blijft de laatst bekende stand staan."""
    cache = _data() / "views_cache.json"
    old = {}
    try:
        old = json.loads(cache.read_text())
        if time.time() - old["at"] < CACHE_SECONDS:
            return {"rows": old["rows"], "at": old["at"]}
    except (OSError, ValueError, KeyError):
        pass
    rows = collect(db_path)
    prev = {(r["name"], r["where"]): r for r in old.get("rows", [])}
    for r in rows:
        p = prev.get((r["name"], r["where"]))
        if r["views"] is None and p and p.get("views") is not None:
            r["views"] = p["views"]
            r["stale_at"] = p.get("fresh_at") or old.get("at")
        elif r["views"] is not None:
            r["fresh_at"] = time.time()
    now = time.time()
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({"at": now, "rows": rows}))
    except OSError as e:
        print(f"Weergaven-cache niet bewaard: {e}", file=sys.stderr)
    return {"rows": rows, "at": now}
