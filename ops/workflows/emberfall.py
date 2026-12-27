"""Emberfall series (Jim, 16 Dec 2026; v2 17 Dec: the only active series, YouTube Shorts only).

Schedule: Mon, Wed, Fri at 19:00 Amsterdam (EMBERFALL_DAYS). Every tick checks whether the schedule needs a
new part (fewer than EMBERFALL_AHEAD parts planned ahead and nothing waiting for Jim); then the scriptwriter
writes the next part when it has no script yet and the render engine makes it. The finished video comes to Telegram
as a card with its planned time; only Jim's ✅ Goedkeuren uploads it to the Emberfall YouTube channel (scheduled,
YouTube puts it live itself). ❌ = not like this. No TikTok API and no Instagram (Jim, 16 Dec 2026); at publish
time Jim gets the video + caption in Telegram to post on TikTok himself (17 Dec).
Budget: Emberfall's own cap per budget month (EMBERFALL_MONTHLY_CAP_EUR, €25); at the cap production pauses until
the next budget month (21st). State in data/emberfall/series.json; costs are logged by the render engine."""
import datetime as dt
import json
import string
from pathlib import Path
from zoneinfo import ZoneInfo

from ops.integrations import telegram
from ops.workflows import config, db

NL = ZoneInfo("Europe/Amsterdam")
DAYS = [int(d) for d in config.EMBERFALL_DAYS.split(",")]  # Mon, Wed, Fri
STATE = config.DATA / "emberfall" / "series.json"
MANUAL = {1: "2026-12-16T20:30:00Z"}  # Part 1: Jim uploaded it himself on 16 Dec
TAGS = ["emberfall", "dragon", "animation", "animated series", "fantasy", "story", "shorts"]
WEEKDAY = ["ma", "di", "wo", "do", "vr", "za", "zo"]
DAY_EN = ["MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY"]
MAX_TRIES = 2  # a part that fails twice waits for Jim (/emberfall <nr>) instead of costing money every half hour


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
    warn = "\n⚠️ YouTube nog niet gekoppeld: stuur eerst /koppelemberfall" if config.mock("youtube_emberfall") else ""
    caption = (f"🐉 Emberfall Part {n}: {string.capwords(ep['title'].lower())}\nTitel: {ep['yt_title']}\n"
               f"Gepland: {nice(slot)} op YouTube Shorts (pas na jouw ✅).\nKosten: €{cost_eur:.2f}{warn}")
    telegram.send_video(video, caption, buttons=[[("✅ Goedkeuren", f"ef:ok:{n}"), ("❌ Afkeuren", f"ef:no:{n}")]])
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
        return "Het Emberfall-kanaal is nog niet gekoppeld. Stuur /koppelemberfall en tik daarna nog eens op ✅."
    slot = next_slot(st) if part.get("slot", "") <= dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") \
        else part["slot"]
    ep = episode(n)
    vid = youtube.upload_emberfall(Path(part["video"]), ep["yt_title"], description(n), TAGS, slot)
    part.update({"youtube_id": vid, "publish_at": slot, "status": "scheduled"})
    save(st)
    db.event("publisher", f"Emberfall Part {n} ingepland {slot}")
    return f"✅ Part {n} staat ingepland op YouTube Shorts: {nice(slot)}. YouTube zet hem zelf live."


def reject(n: int) -> str:
    st = load()
    part = st["parts"].setdefault(str(n), {})
    part["status"] = "rejected"
    save(st)
    return (f"❌ Part {n} gaat niet online. Het schema wacht tot dit deel goed is (anders klopt het verhaal niet). "
            f"Zeg in de Claude-thread wat er anders moet; daarna maakt /emberfall {n} hem opnieuw (al gemaakte "
            "beelden worden hergebruikt).")


def due(now: dt.datetime | None = None) -> None:
    """Every tick: parts whose YouTube time has come are marked online (YouTube publishes them itself), and Jim gets
    the video in Telegram with the TikTok text to paste: he posts it himself in the TikTok app (Jim 17 Dec; no
    TikTok API, so no sandbox error, no 5-a-day limit and no stuck drafts)."""
    now_iso = (now or dt.datetime.now(dt.timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")
    st = load()
    changed = False
    for n, part in st["parts"].items():
        if part.get("status") == "scheduled" and part.get("publish_at", "9") <= now_iso:
            part["status"] = "online"
            changed = True
            video = Path(part.get("video") or "")
            if video.is_file():
                telegram.send_video(video, f"🐉 Part {n} staat nu live op YouTube Shorts.\n📱 Voor TikTok: bewaar deze "
                                    "video, open TikTok → + → kies de video en plak deze tekst:\n\n"
                                    f"{tiktok_caption(int(n))}")
    if changed:
        save(st)


def tiktok_caption(n: int) -> str:
    """Text Jim pastes in the TikTok app (he posts Emberfall there himself)."""
    from ops.experiments.emberfall_story import episode, has_script
    t = episode(n)["yt_title"].replace("#shorts", "").strip() if has_script(n) else "Emberfall"
    return f"Part {n}: {t} 🐉 #emberfall #dragon #animation #fantasy #story #fyp"


def next_day_label(n: int) -> str:
    """The weekday of the part after n, for the 'PART n+1 FRIDAY' end title (estimate: next schedule day)."""
    st = load()
    try:
        slot = dt.datetime.fromisoformat(next_slot(st).replace("Z", "+00:00")).astimezone(NL)
        days = sorted(DAYS)
        later = [d for d in days if d > slot.weekday()]
        return DAY_EN[(later or days)[0]]
    except Exception:
        return "SOON"


def next_part(st: dict) -> int:
    done = [int(k) for k, p in st["parts"].items() if p.get("status") in ("waiting", "scheduled", "online")]
    return max(done + list(MANUAL), default=0) + 1


def planned_ahead(st: dict, now_iso: str) -> int:
    return sum(1 for p in st["parts"].values() if p.get("status") == "scheduled" and p.get("publish_at", "") > now_iso)


def produce_next(now: dt.datetime | None = None) -> str:
    """Every tick (in the tick lock): make the next part when the schedule needs one. Returns what happened."""
    if config.STOP_FLAG.exists():
        return "noodstop"
    if not config.emberfall_on():
        return "op pauze"
    now = now or dt.datetime.now(dt.timezone.utc)
    now_iso = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    st = load()
    period = config.budget_period(now)["start"]
    if st.get("budget_paused") == period:
        return "budgetpauze"
    for p in st["parts"].values():  # a part 'making' for 3 hours was cut off (server restart): count it as failed
        if p.get("status") == "making" and p.get("since", "") < (now - dt.timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ"):
            p["status"] = "failed"
            save(st)
    if any(p.get("status") in ("waiting", "rejected", "making") for p in st["parts"].values()):
        return "wacht op Jim"  # one part at a time; a rejected part blocks (the story must stay in order)
    if planned_ahead(st, now_iso) >= config.EMBERFALL_AHEAD:
        return "genoeg ingepland"
    n = next_part(st)
    if st["parts"].get(str(n), {}).get("tries", 0) >= MAX_TRIES:
        return "mislukt, wacht op Jim"
    return make(n)


def make(n: int) -> str:
    """Write (if needed) and render part n, then the approval card goes to Telegram. Stops hard at the budget cap."""
    from ops.experiments import emberfall_pilot, emberfall_writer
    from ops.workflows import costs
    st = load()
    part = st["parts"].setdefault(str(n), {})
    part["tries"] = part.get("tries", 0) + 1
    part["status"] = "making"
    part["since"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    save(st)
    try:
        emberfall_writer.write(n, next_day_label(n))
        emberfall_pilot.select(n)
        emberfall_pilot.run("cartoon")  # ends with offer(): status 'waiting' + card in Telegram
        return f"Part {n} gemaakt"
    except costs.BudgetStop as e:
        st = load()
        st["parts"][str(n)]["status"] = "budget"
        st["parts"][str(n)]["tries"] -= 1  # not the part's fault
        st["budget_paused"] = config.budget_period()["start"]  # one message, then quiet until the 21st
        save(st)
        telegram.send(f"⛔ Emberfall gepauzeerd om binnen budget te blijven: {e}\nPart {n} wordt gemaakt zodra de "
                      "nieuwe budgetmaand begint (de 21e).")
        return "budgetstop"
    except Exception as e:
        st = load()
        p = st["parts"][str(n)]
        p["status"] = "failed"
        save(st)
        last = p["tries"] >= MAX_TRIES
        telegram.send(f"⚠️ Emberfall Part {n} liep vast: {str(e)[:300]}\n"
                      + (f"Ik probeer het niet nog eens vanzelf. Stuur /emberfall {n} als het opgelost is."
                         if last else "Ik probeer het bij de volgende ronde nog één keer (al gemaakte beelden "
                         "worden hergebruikt)."))
        raise


def switch(word: str) -> str:
    """/emberfall aan|uit|(nothing): start, pause or show the series (Jim 27 Dec 2026). Pausing keeps everything."""
    if word == "aan":
        config.EMBERFALL_ON_FLAG.parent.mkdir(parents=True, exist_ok=True)
        config.EMBERFALL_ON_FLAG.touch()
        return "▶️ Emberfall loopt weer: het volgende deel wordt vanzelf gemaakt en komt hier met ✅ / ❌."
    if word == "uit":
        config.EMBERFALL_ON_FLAG.unlink(missing_ok=True)
    if config.emberfall_on():
        head = "🐉 Emberfall staat AAN. Op pauze zetten: /emberfall uit."
    else:
        head = ("⏸️ Emberfall staat op pauze: er worden geen nieuwe delen gemaakt. Alles blijft bewaard. "
                "Weer verder: /emberfall aan.")
    now_iso = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    ahead = [(n, p) for n, p in load()["parts"].items()
             if p.get("status") == "scheduled" and p.get("publish_at", "") > now_iso]
    if not ahead:
        return head + "\n\nEr staat niets meer ingepland op YouTube."
    return (head + "\n\nNog ingepland op YouTube (gaat vanzelf live):\n"
            + "\n".join(f"• Part {n}, {nice(p['publish_at'])}: https://studio.youtube.com/video/{p['youtube_id']}/edit"
                        for n, p in ahead)
            + "\nTegenhouden? Open de link en zet Zichtbaarheid op Privé.")


def overview() -> dict:
    """For the dashboard: per part where it is, and whether the accounts are linked."""
    st = load()
    from ops.experiments.emberfall_story import EPISODES, episode, has_script
    now_iso = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = []
    for n in sorted(set(EPISODES) | {int(k) for k in st["parts"]}):
        ep = episode(n) if has_script(n) else {"title": "(nog geen script)"}
        p = st["parts"].get(str(n), {})
        if n in MANUAL:
            state = "online (zelf geplaatst)"
        elif p.get("publish_at"):
            state = "online" if p["publish_at"] <= now_iso else f"ingepland {nice(p['publish_at'])}"
        elif p.get("status") == "waiting":
            state = "wacht op jou (✅ in Telegram)" if config.emberfall_on() else "klaar, bewaard (pauze)"
        elif p.get("status") == "making":
            state = "wordt gemaakt"
        elif p.get("status") in ("failed", "budget"):
            state = "vastgelopen" if p["status"] == "failed" else "wacht op budget (21e)"
        elif p.get("status") == "rejected":
            state = "afgekeurd, wordt aangepast"
        else:
            state = "script klaar"
        rows.append({"n": n, "title": string.capwords(ep["title"].lower()), "state": state})
    return {"parts": rows, "youtube": not config.mock("youtube_emberfall"), "tiktok": False,
            "paused": not config.emberfall_on(),
            "days": [WEEKDAY[d] for d in DAYS], "hour": config.EMBERFALL_HOUR_NL}
