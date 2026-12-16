"""Emberfall series (Jim, 16 Dec 2026): same flow as Made or Broke. A finished part comes to Telegram as a card with
the video and its planned time; Jim's 🚀 schedules it on the Emberfall YouTube channel (YouTube puts it live itself)
and at that time the bot sends it to the Emberfall TikTok inbox as a draft (TikTok allows no direct posting for
unaudited apps). ❌ = not like this. State in data/emberfall/series.json; costs are logged by the render engine."""
import datetime as dt
import json
import string
from pathlib import Path
from zoneinfo import ZoneInfo

from ops.integrations import telegram
from ops.workflows import config, db

NL = ZoneInfo("Europe/Amsterdam")
DAYS = [int(d) for d in (__import__("os").environ.get("EMBERFALL_DAYS", "0,2,4")).split(",")]  # Mon, Wed, Fri
STATE = config.DATA / "emberfall" / "series.json"
MANUAL = {1: "2026-12-16T20:30:00Z"}  # Part 1: Jim uploaded it himself on 16 Dec
TAGS = ["emberfall", "dragon", "animation", "animated series", "fantasy", "story", "shorts"]
WEEKDAY = ["ma", "di", "wo", "do", "vr", "za", "zo"]


def load() -> dict:
    try:
        return json.loads(STATE.read_text())
    except (OSError, ValueError):
        return {"parts": {}}


def save(st: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(st, indent=1))


def description(n: int) -> str:
    return (f"Emberfall, Part {n}. In Emberfall, every child is born with an egg. On your 18th birthday it hatches, "
            "and what crawls out decides your whole life. Rook, a tailor's son, just hatched a dragon.\n\n"
            "Follow for the next part. Comment what Rook should do next: we read every comment.\n\n"
            "Original animated series. Story, voices and visuals made with AI tools.\n"
            "#emberfall #dragon #animation #fantasy #shorts")


def tiktok_caption(n: int) -> str:
    from ops.experiments.emberfall_story import episode
    t = episode(n)["yt_title"].replace("#shorts", "").strip()
    return f"Part {n}: {t} 🐉 #emberfall #dragon #animation #fantasy #story #fyp"


def taken(st: dict) -> set[str]:
    return {p.get("publish_at") for p in st["parts"].values() if p.get("publish_at")} | set(MANUAL.values())


def next_slot(st: dict, now: dt.datetime | None = None) -> str:
    """Next free publish day (EMBERFALL_DAYS) at EMBERFALL_HOUR_NL Amsterdam time, at least 30 min ahead. UTC ISO."""
    now = (now or dt.datetime.now(dt.timezone.utc)).astimezone(NL)
    day = now.replace(hour=config.EMBERFALL_HOUR_NL, minute=0, second=0, microsecond=0)
    busy = {t[:10] for t in taken(st)}
    for _ in range(30):
        utc = day.astimezone(dt.timezone.utc)
        iso = utc.strftime("%Y-%m-%dT%H:%M:%SZ")
        if day.weekday() in DAYS and day > now + dt.timedelta(minutes=30) and iso[:10] not in busy:
            return iso
        day += dt.timedelta(days=1)
    raise RuntimeError("geen vrij publicatiemoment gevonden")


def nice(iso: str) -> str:
    t = dt.datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(NL)
    return f"{WEEKDAY[t.weekday()]} {t.day} {['jan', 'feb', 'mrt', 'apr', 'mei', 'jun', 'jul', 'aug', 'sep', 'okt', 'nov', 'dec'][t.month - 1]} {t:%H:%M}"


def offer(n: int, video: Path, cost_eur: float) -> None:
    """Called by the render engine when part n is finished: the approval card (like Gate 3 of Made or Broke)."""
    from ops.experiments.emberfall_story import episode
    st = load()
    part = st["parts"].setdefault(str(n), {})
    if part.get("youtube_id"):
        telegram.send(f"🐉 Part {n} is opnieuw gemaakt, maar staat al ingepland ({nice(part['publish_at'])}). "
                      "Ik heb niets veranderd.")
        return
    slot = next_slot(st)
    part.update({"video": str(video), "status": "waiting", "slot": slot, "cost": round(cost_eur, 2)})
    save(st)
    ep = episode(n)
    links = []
    if config.mock("youtube_emberfall"):
        links.append("YouTube nog niet gekoppeld: stuur eerst /koppelemberfall")
    if config.mock("tiktok_emberfall"):
        links.append("TikTok nog niet gekoppeld: /koppeltiktok emberfall")
    caption = (f"🐉 Emberfall Part {n}: {string.capwords(ep['title'].lower())}\nTitel: {ep['yt_title']}\n"
               f"Gepland: {nice(slot)} op YouTube + TikTok-concept in je inbox.\nKosten: €{cost_eur:.2f}"
               + ("\n⚠️ " + "\n⚠️ ".join(links) if links else ""))
    telegram.send_video(video, caption, buttons=[[("🚀 Inplannen", f"ef:ok:{n}"), ("❌ Niet zo", f"ef:no:{n}")]])
    db.event("editor", f"Emberfall Part {n} klaar, wacht op Jim")


def approve(n: int) -> str:
    from ops.experiments.emberfall_story import episode
    from ops.integrations import youtube
    st = load()
    part = st["parts"].get(str(n)) or {}
    if part.get("youtube_id"):
        return f"Part {n} staat al ingepland: {nice(part['publish_at'])}."
    if not part.get("video") or not Path(part["video"]).exists():
        return f"Part {n} is niet gevonden. Maak hem met /emberfall {n}."
    if config.mock("youtube_emberfall") and not config.FORCE_MOCK:
        return "Het Emberfall-kanaal is nog niet gekoppeld. Stuur /koppelemberfall en tik daarna nog eens op 🚀."
    slot = next_slot(st) if part.get("slot", "") <= dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") \
        else part["slot"]
    ep = episode(n)
    vid = youtube.upload_emberfall(Path(part["video"]), ep["yt_title"], description(n), TAGS, slot)
    part.update({"youtube_id": vid, "publish_at": slot, "status": "scheduled", "tiktok": "later"})
    save(st)
    db.event("publisher", f"Emberfall Part {n} ingepland {slot}")
    tt = ("Om dat moment stuur ik hem als concept naar je TikTok-inbox." if not config.mock("tiktok_emberfall")
          else "TikTok is nog niet gekoppeld (/koppeltiktok emberfall); dan plaats je hem daar zelf.")
    return f"🚀 Part {n} staat ingepland op YouTube: {nice(slot)}. {tt}"


def reject(n: int) -> str:
    st = load()
    part = st["parts"].setdefault(str(n), {})
    part["status"] = "rejected"
    save(st)
    return (f"❌ Part {n} gaat niet online. Zeg in de Claude-thread wat er anders moet; daarna maakt /emberfall {n} "
            "hem opnieuw (al gemaakte beelden worden hergebruikt).")


def due(now: dt.datetime | None = None) -> None:
    """Every tick: parts whose YouTube time has come go to the Emberfall TikTok inbox as a draft (once)."""
    from ops.integrations import tiktok
    now_iso = (now or dt.datetime.now(dt.timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")
    st = load()
    changed = False
    for n, part in st["parts"].items():
        if part.get("tiktok") != "later" or part.get("publish_at", "9") > now_iso:
            continue
        if config.mock("tiktok_emberfall") and not config.FORCE_MOCK:
            part["tiktok"] = "zelf"
            telegram.send(f"🐉 Part {n} staat nu live op YouTube. TikTok is niet gekoppeld: plaats hem daar zelf.\n"
                          f"Tekst om te plakken:\n{tiktok_caption(int(n))}")
        else:
            try:
                with tiktok.account("emberfall"):
                    part["tiktok_id"] = tiktok.send_draft(Path(part["video"]))
                part["tiktok"] = "inbox"
                telegram.send(f"🐉 Part {n} is live op YouTube en staat als concept in je TikTok-inbox. "
                              f"Tik op de melding en plak deze tekst:\n{tiktok_caption(int(n))}")
            except Exception as e:
                part["tiktok"] = "zelf"
                telegram.send(f"⚠️ Part {n} kon niet naar TikTok ({str(e)[:150]}). Plaats hem zelf; tekst:\n"
                              f"{tiktok_caption(int(n))}")
        part["status"] = "online"
        changed = True
    if changed:
        save(st)


def overview() -> dict:
    """For the dashboard: per part where it is, and whether the accounts are linked."""
    st = load()
    from ops.experiments.emberfall_story import EPISODES
    now_iso = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = []
    for n, ep in sorted(EPISODES.items()):
        p = st["parts"].get(str(n), {})
        if n in MANUAL:
            state = "online (zelf geplaatst)"
        elif p.get("publish_at"):
            state = "online" if p["publish_at"] <= now_iso else f"ingepland {nice(p['publish_at'])}"
        elif p.get("status") == "waiting":
            state = "wacht op jou (🚀 in Telegram)"
        elif p.get("status") == "rejected":
            state = "afgekeurd, wordt aangepast"
        else:
            state = "script klaar"
        rows.append({"n": n, "title": string.capwords(ep["title"].lower()), "state": state})
    return {"parts": rows, "youtube": not config.mock("youtube_emberfall"), "tiktok": not config.mock("tiktok_emberfall"),
            "days": [WEEKDAY[d] for d in DAYS], "hour": config.EMBERFALL_HOUR_NL}
