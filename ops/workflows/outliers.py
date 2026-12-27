"""Weekly outlier scan for Emberfall (Jim, 18 Dec 2026).

The free version of the "outlier" method from faceless-YouTube courses: find Shorts in our corner (animated fantasy
and story series) that got far more views than their channel has subscribers, then let Claude turn them into a few
lessons about hooks, titles and cliffhangers. The lessons go to the Emberfall scriptwriter as inspiration; the story
itself stays ours (no copying of names, plots or looks).

Costs: YouTube Data API search is free (100 quota units per search of the 10,000 per day; one scan ≈ 800 units).
One Haiku call ≈ €0.01-0.03, counted toward the Emberfall monthly cap (units 'emberfall-outliers').
Runs by itself once a week (Sunday from 10:00 NL) from the tick, or now with /outliers in Telegram."""
import datetime as dt
import html
import json
from zoneinfo import ZoneInfo

from ops.workflows import config, db, llm

NL = ZoneInfo("Europe/Amsterdam")
FILE = config.DATA / "emberfall" / "outliers.json"
LESSONS = config.DATA / "emberfall" / "inspiration.md"
WEEKDAY, HOUR = 6, 10  # Sunday 10:00 NL: fresh lessons before Monday's part is written
SEARCHES = ["animated fantasy story shorts", "dragon story animation shorts", "animated series part 1 shorts",
            "fantasy animation cliffhanger", "medieval fantasy animated story", "dragon egg story",
            "AI animated story series", "underdog fantasy story animation"]
MIN_VIEWS = 50_000
MIN_RATIO = 5.0  # views at least 5x the channel's subscribers
DAYS = 30  # only videos from the last month: what works NOW
EST_EUR = 0.03


def _token() -> str | None:
    """Any linked channel can search; Emberfall first, then the others."""
    for service, token in (("youtube_emberfall", config.YOUTUBE_EMBERFALL_TOKEN_FILE),
                           ("youtube", config.YOUTUBE_TOKEN_FILE), ("youtube_clips", config.YOUTUBE_CLIPS_TOKEN_FILE)):
        if not config.mock(service):
            return token
    return None


def score(views: int, subs: int) -> float:
    """How far a video beat its channel: views per subscriber (small channels count as 1,000 subscribers,
    so a lucky 3-subscriber channel does not top the list)."""
    return views / max(subs, 1000)


def pick(videos: list[dict], top: int = 12) -> list[dict]:
    """Keep the real outliers, one per channel, best first."""
    best: dict[str, dict] = {}
    for v in videos:
        v["score"] = round(score(v["views"], v["subs"]), 1)
        if v["views"] < MIN_VIEWS or v["score"] < MIN_RATIO:
            continue
        if v["channel_id"] not in best or v["score"] > best[v["channel_id"]]["score"]:
            best[v["channel_id"]] = v
    return sorted(best.values(), key=lambda v: v["score"], reverse=True)[:top]


def search() -> list[dict]:
    """Recent short videos for our search terms, with views, channel subscribers and channel age."""
    token = _token()
    if not token:
        return []
    from googleapiclient.discovery import build
    from ops.integrations.youtube import _creds
    yt = build("youtube", "v3", credentials=_creds(token))
    after = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    ids: dict[str, str] = {}
    for q in SEARCHES:
        res = yt.search().list(part="id", q=q, type="video", videoDuration="short", order="viewCount",
                               publishedAfter=after, maxResults=25, relevanceLanguage="en").execute()
        for it in res.get("items", []):
            ids.setdefault(it["id"]["videoId"], q)
    videos, channels = [], {}
    keys = list(ids)
    for i in range(0, len(keys), 50):
        res = yt.videos().list(part="snippet,statistics", id=",".join(keys[i:i + 50])).execute()
        for r in res.get("items", []):
            s = r["snippet"]
            videos.append({"id": r["id"], "title": s.get("title", ""), "channel": s.get("channelTitle", ""),
                           "channel_id": s.get("channelId", ""), "published": s.get("publishedAt", "")[:10],
                           "views": int(r["statistics"].get("viewCount", 0)), "query": ids[r["id"]],
                           "description": (s.get("description") or "")[:200]})
    chan_ids = sorted({v["channel_id"] for v in videos})
    for i in range(0, len(chan_ids), 50):
        res = yt.channels().list(part="snippet,statistics", id=",".join(chan_ids[i:i + 50])).execute()
        for r in res.get("items", []):
            channels[r["id"]] = (int(r["statistics"].get("subscriberCount", 0) or 0),
                                 r["snippet"].get("publishedAt", "")[:10])
    for v in videos:
        v["subs"], v["channel_started"] = channels.get(v["channel_id"], (0, ""))
    return videos


def _new_channel(started: str, days: int = 90) -> bool:
    try:
        return (dt.date.today() - dt.date.fromisoformat(started)).days <= days
    except ValueError:
        return False


def lessons(top: list[dict]) -> str:
    """Claude (Haiku) turns the outlier titles into short lessons for our scriptwriter."""
    from ops.experiments.emberfall_pilot import guard  # Emberfall monthly cap + general budget stop
    guard(EST_EUR)
    rows = "\n".join(f"- \"{v['title']}\" ({v['views']:,} views, channel {v['subs']:,} subs"
                     f"{', new channel' if _new_channel(v['channel_started']) else ''})" for v in top)
    text = ("Below are YouTube Shorts from the last 30 days in the animated fantasy / story-series corner that got far "
            "more views than their channel has subscribers (outliers).\n\n" + rows + "\n\n"
            "We make EMBERFALL, our own animated fantasy series (a tailor's son, Rook, and his dragon Cinder; underdog "
            "story, cliffhanger every part). Give 5 short, concrete lessons for our NEXT parts: hook patterns in the "
            "first 3 seconds, title patterns, cliffhanger patterns, themes or emotions that seem to pull viewers. "
            "Patterns only: never copy names, plots, characters, looks or exact titles. Each lesson max 25 words, "
            "plain English. Answer with a JSON array of 5 strings.")
    out = llm.ask_json("emberfall-outliers", "emberfall", text, model=config.MODEL_CHECKER, estimate_eur=EST_EUR,
                       max_tokens=2000)
    items = [str(x).strip() for x in (out if isinstance(out, list) else out.get("lessons", []))][:5]
    return "\n".join(f"- {x}" for x in items if x)


def inspiration() -> str:
    """The latest lessons for the scriptwriter prompt ('' when there are none yet)."""
    return LESSONS.read_text().strip() if LESSONS.exists() else ""


def run() -> str:
    """One scan: search, pick outliers, write lessons, return the Telegram message (HTML)."""
    found = search()
    if not found and not _token():
        return "🔎 Outlier-zoeker: er is geen YouTube-kanaal gekoppeld, dus ik kan nog niet zoeken."
    top = pick(found)
    week = dt.datetime.now(NL).strftime("%G-W%V")
    FILE.parent.mkdir(parents=True, exist_ok=True)
    FILE.write_text(json.dumps({"week": week, "scanned": len(found), "top": top}, indent=1, ensure_ascii=False))
    if not top:
        db.event("researcher", f"outliers {week}: {len(found)} bekeken, geen uitschieters")
        return (f"🔎 Outliers deze week: {len(found)} recente shorts bekeken, maar geen enkele haalde 5x zoveel views "
                "als abonnees. Het script blijft gewoon zoals het was.")
    text = lessons(top)
    if text:
        LESSONS.write_text(f"Week {week}, based on {len(top)} outlier Shorts:\n{text}\n")
    db.event("researcher", f"outliers {week}: {len(top)} uitschieters, lessen bijgewerkt")
    lines = [f"🔎 <b>Outliers deze week</b> ({len(found)} recente shorts bekeken, {len(top)} uitschieters)\n"]
    for v in top[:5]:
        new = " 🆕" if _new_channel(v["channel_started"]) else ""
        lines.append(f"• <a href=\"https://youtube.com/shorts/{v['id']}\">{html.escape(v['title'][:70])}</a>\n"
                     f"  {v['views']:,} views, kanaal {v['subs']:,} abonnees ({v['score']}x){new}")
    if text:
        lines.append("\n<b>Wat de scriptschrijver hiervan meeneemt</b> (alleen patronen, nooit kopiëren):\n"
                     + html.escape(text))
    lines.append("\n🆕 = kanaal jonger dan 3 maanden. Volgende scan: zondag 10:00.")
    return "\n".join(lines)


def weekly(now: dt.datetime | None = None) -> bool:
    """Called every tick: runs once per week, on Sunday from 10:00 NL. Returns True when it ran."""
    if not config.emberfall_on():
        return False  # the lessons are only for the Emberfall scriptwriter; /outliers still works
    now = (now or dt.datetime.now(NL)).astimezone(NL)
    if now.weekday() != WEEKDAY or now.hour < HOUR:
        return False
    flag = config.DATA / "emberfall" / f"outliers_{now.strftime('%G-W%V')}"
    if flag.exists():
        return False
    flag.parent.mkdir(parents=True, exist_ok=True)
    flag.write_text("1")  # before the scan: a failing scan must not retry (and pay) every half hour
    from ops.integrations import telegram
    telegram.send(run(), html=True, silent=True)
    return True
