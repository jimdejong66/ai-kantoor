"""Every morning at 09:00 (Jim, 27 Dec 2026): StrangeRoria's numbers in Telegram, and on Sunday the reminder to make
the videos for the coming week. Free: no AI, only reads Buffer and YouTube's public channel numbers."""
import datetime as dt
import json
import re
from pathlib import Path
from zoneinfo import ZoneInfo

from ops.integrations import buffer, telegram
from . import config

NL = ZoneInfo("Europe/Amsterdam")
PLATFORMS = {"youtube": "▶️ YouTube", "tiktok": "🎵 TikTok", "instagram": "📸 Instagram"}
DAYS = "ma di wo do vr za zo".split()
MONTHS = "jan feb mrt apr mei jun jul aug sep okt nov dec".split()
KEEP_DAYS = 60
SHOW_VIDEOS = 5


def _file() -> Path:
    return config.DATA / "strangeroria_daily.json"


def _history() -> dict:
    try:
        return json.loads(_file().read_text())
    except (OSError, ValueError):
        return {}


def _nl(iso: str) -> dt.datetime:
    return dt.datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(NL)


def _num(n: float) -> str:
    return f"{int(n):,}".replace(",", ".")


def _plus(now: float, before: float | None) -> str:
    if before is None:
        return ""
    d = int(now - before)
    return f" ({'+' if d >= 0 else '-'}{_num(abs(d))})"


def _views(post: dict) -> int:
    return int(post["metrics"].get("views") or 0)


def _count(posts: list[dict]) -> str:
    """Buffer needs up to a day for the first numbers of a new post; that is not the same as 0 views."""
    return _num(sum(map(_views, posts))) if any(p["metrics"] for p in posts) else "nog geen cijfers"


def group(posts: list[dict]) -> list[list[dict]]:
    """The same video on several channels = one group: the captions start with the same words."""
    out: dict[str, list[dict]] = {}
    for p in posts:
        words = re.sub(r"\W+", " ", p["text"].split("#")[0].lower()).strip()[:60]
        out.setdefault(words or p["id"], []).append(p)
    return list(out.values())


def _name(post: dict) -> str:
    text = " ".join(post["text"].split("#")[0].split())
    return text if len(text) <= 45 else text[:45].rsplit(" ", 1)[0] + "…"


def _when(when: dt.datetime, today: dt.date) -> str:
    days = (when.date() - today).days
    day = {0: "vandaag", 1: "morgen"}.get(days, f"{DAYS[when.weekday()]} {when.day} {MONTHS[when.month - 1]}")
    return f"{day} {when:%H:%M}"


def _youtube(what):
    """Public YouTube numbers, so any YouTube login that is already on the server can read them. None = not available."""
    from ops.integrations import youtube
    for token in (config.YOUTUBE_TOKEN_FILE, config.YOUTUBE_EMBERFALL_TOKEN_FILE, config.YOUTUBE_CLIPS_TOKEN_FILE):
        if config.FORCE_MOCK or not Path(token).exists():
            continue
        try:
            return what(youtube, token)
        except Exception as e:
            print("YouTube-cijfers niet opgehaald:", str(e)[:150])
    return None


def subscribers() -> int | None:
    return _youtube(lambda yt, token: yt.subscribers_of(config.STRANGERORIA_HANDLE, token))


def live_views(ids: list[str]) -> dict[str, dict]:
    return _youtube(lambda yt, token: yt.public_views(ids, token)) or {}


def live_tiktok() -> dict[str, dict]:
    """Empty until Jim linked TikTok with /livetiktok, or when TikTok does not answer (then Buffer's numbers stay)."""
    from ops.integrations import tiktok_stats
    if config.FORCE_MOCK or not tiktok_stats.linked():
        return {}
    try:
        return tiktok_stats.videos()
    except Exception as e:
        print("TikTok-cijfers niet opgehaald:", str(e)[:150])
        return {}


def use_live(posts: list[dict]) -> None:
    """Buffer refreshes only about once a day, so its numbers can be a day old (Jim, 28 Dec: "die cijfers kloppen
    niet"). YouTube, and TikTok once linked, give the numbers of this moment."""
    def ids(service, pattern):
        found = ((re.search(pattern, p.get("externalLink") or ""), p) for p in posts if p["channelService"] == service)
        return {m[1]: p for m, p in found if m}
    youtube, tiktok = ids("youtube", r"(?:shorts/|v=|youtu\.be/)([\w-]{11})"), ids("tiktok", r"/video/(\d+)")
    for mine, numbers in ((youtube, live_views(list(youtube)) if youtube else {}), (tiktok, live_tiktok() if tiktok else {})):
        for vid, st in numbers.items():
            if vid in mine:
                mine[vid]["metrics"] = {**mine[vid]["metrics"], "views": st["views"], "reactions": st["likes"]}
                mine[vid]["live"] = True


def _as_of(posts: list[dict], now: dt.datetime) -> str:
    """From what moment the numbers of this channel are."""
    if all(p.get("live") for p in posts):
        return f"live {now:%H:%M}"
    times = [_nl(p["metricsUpdatedAt"]) for p in posts if p.get("metricsUpdatedAt") and not p.get("live")]
    if not times:
        return "stand onbekend"
    t = max(times)
    return "stand " + (f"gisteren {t:%H:%M}" if (now.date() - t.date()).days == 1 else _when(t, now.date()))


def text(now: dt.datetime | None = None, save: bool = False) -> str:
    """save=True only for the 09:00 message: 'since yesterday' is always measured from morning to morning."""
    now = (now or dt.datetime.now(NL)).astimezone(NL)
    today = now.date()
    history = _history()
    earlier = [d for d in history if d < today.isoformat()]
    before = history[max(earlier)] if earlier else None
    lines = [f"☀️ StrangeRoria, {DAYS[today.weekday()]} {today.day} {MONTHS[today.month - 1]}", ""]

    sent, planned, failed, problem = [], [], [], ""
    if not buffer.linked():
        problem = f"Buffer is nog niet gekoppeld. Maak een sleutel op {buffer.KEYS_URL} en stuur /koppelbuffer <sleutel>"
    else:
        try:
            sent = [p for p in buffer.posts("sent") if (p["sentAt"] or p["dueAt"] or "") >= config.STRANGERORIA_START]
            planned = [p for p in buffer.posts("scheduled") if p["dueAt"]]
            failed = [p for p in buffer.posts("error") if (p["dueAt"] or "") >= config.STRANGERORIA_START]
        except buffer.BufferError as e:
            problem = str(e)
    for p in sent:  # Buffer counted before the video was online: that 0 means "not known yet"
        if (p.get("metricsUpdatedAt") or "9") < (p["sentAt"] or ""):
            p["metrics"] = {}
    use_live(sent)
    # A failed post that Jim placed himself afterwards is solved.
    failed = [p for p in failed if not any(
        s["channelService"] == p["channelService"] and len(group([p, s])) == 1 for s in sent)]
    subs = subscribers()

    old_views = (before or {}).get("views")
    if sent:
        def total(posts):  # since yesterday: a post that is new counts from 0
            return _plus(sum(map(_views, posts)),
                         None if old_views is None else sum(old_views.get(p["id"], 0) for p in posts))
        lines.append(f"👀 {_num(sum(map(_views, sent)))} weergaven{total(sent)}")
        for service, label in PLATFORMS.items():
            mine = [p for p in sent if p["channelService"] == service]
            if mine and not any(p["metrics"] for p in mine):
                lines.append(f"{label}: nog geen cijfers")
            elif mine:
                likes = sum(p["metrics"].get("reactions") or 0 for p in mine)
                lines.append(f"{label}: {_num(sum(map(_views, mine)))}{total(mine)}, {_num(likes)} likes · {_as_of(mine, now)}")
    if subs is not None:
        lines.append(f"👥 YouTube-abonnees: {_num(subs)}{_plus(subs, (before or {}).get('subs'))}")
    if before and (sent or subs is not None):
        last = dt.date.fromisoformat(max(earlier))
        since = "gisterochtend" if (today - last).days == 1 else f"{DAYS[last.weekday()]} {last.day} {MONTHS[last.month - 1]}"
        lines.append(f"(tussen haakjes: erbij sinds {since})")
    if sent:
        videos = sorted(group(sent), key=lambda g: max(p["sentAt"] or p["dueAt"] for p in g), reverse=True)
        lines += ["", "🎞️ Per video (nieuwste eerst)"]
        lines += [f"• {_name(g[0])} {_count(g)}" for g in videos[:SHOW_VIDEOS]]
        if len(videos) > 1:
            best = max(videos, key=lambda g: sum(map(_views, g)))
            lines.append(f"🏆 Beste tot nu toe: {_name(best[0])} {_num(sum(map(_views, best)))}")
    if problem:
        lines.append(f"⚠️ {problem}")
    for g in group(failed):
        where = ", ".join(PLATFORMS.get(p["channelService"], p["channelService"]).split()[-1] for p in g)
        lines.append(f"❗ Niet geplaatst op {where}: {_name(g[0])}. Kijk op https://publish.buffer.com")

    if buffer.linked() and not problem:
        slots = sorted((min(_nl(p["dueAt"]) for p in g), _name(g[0])) for g in group(planned))
        slots = [s for s in slots if s[0] >= now]
        lines += ["", f"📅 Volgende video: {_when(slots[0][0], today)}, {slots[0][1]}" if slots
                  else "📅 Er staat geen video meer ingepland."]
    else:
        slots = None
    if today.weekday() == 6:
        goal = config.STRANGERORIA_PER_WEEK
        lines += ["", "🎬 Zondag is maakdag: maak vandaag de video's voor komende week."]
        if slots is not None:
            ready = sum(1 for s in slots if 1 <= (s[0].date() - today).days <= 7)
            lines.append(f"Voor maandag t/m zondag staan er {ready} van de {goal} klaar"
                         + (f", dus nog {goal - ready} te maken." if ready < goal else ". Je bent al klaar! 🎉"))

    if save:
        entry = {}
        if sent:
            entry["views"] = {p["id"]: _views(p) for p in sent}
        if subs is not None:
            entry["subs"] = subs
        if entry:  # nothing fetched: keep comparing with the last good morning
            history[today.isoformat()] = entry
            _file().write_text(json.dumps({d: history[d] for d in sorted(history)[-KEEP_DAYS:]}))
    return "\n".join(lines)


def _plain(message: str) -> str:
    """Escaped HTML without folding: the whole message stays visible, and links give no big preview."""
    return telegram.esc(message)


REFRESH = [[("🔄 Ververs", "cf:refresh:0")]]


def run() -> str:
    """The 09:00 message (ai-kantoor-morning.timer)."""
    message = text(save=True)
    telegram.send(_plain(message), REFRESH, html=True)
    return message


def send_now() -> None:
    """/cijfers"""
    telegram.send(_plain(text()), REFRESH, html=True)


def refresh(message_id: int) -> None:
    """The 🔄 button: the same message with the numbers of this moment."""
    telegram.edit(message_id, _plain(text()), REFRESH)


def link(value: str) -> str:
    """/koppelbuffer <sleutel>: store the key and try it right away."""
    value = value.strip()
    if not value or " " in value:
        return (f"Maak een sleutel op {buffer.KEYS_URL} (tabblad Personal Access, + New Key, geldig 1 year) "
                "en stuur hem zo: /koppelbuffer <sleutel>")
    old = buffer.key()
    buffer.save_key(value)
    try:
        buffer.posts("scheduled")
    except buffer.BufferError as e:
        if old:
            buffer.save_key(old)
        else:
            config.BUFFER_KEY_FILE.unlink(missing_ok=True)
        return f"⚠️ Koppelen lukte niet: {e}"
    return ("✅ Buffer is gekoppeld. Je krijgt elke ochtend om 9:00 de cijfers en op zondag de herinnering. "
            "YouTube is live; TikTok en Instagram ververst Buffer ongeveer één keer per dag. "
            "Hieronder alvast de stand van nu.")
