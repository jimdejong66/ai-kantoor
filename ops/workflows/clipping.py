"""Clipping branch (test from 12 Dec 2026): clips from paid campaigns (Whop Content Rewards) on a separate channel.

Flow per run (`python -m ops.run clips`, every 20 minutes, shares the production lock):
  1. count views of posted clips (max every hour) and write lessons for the clip-scout
  2. after the 14-day test: one evaluation for Jim, then pause until /clipsdoor
  3. offer Jim at most CLIPS_PER_DAY clips per day: render the next chosen moment, send it with 🚀 / ❌ buttons
  4. no chosen moments left: take the next source, download, transcribe (free) and let Claude choose moments
Only Jim's 🚀 click (ops/bot.py) puts a clip online. Submitting the link on Whop stays manual (no API).
"""
import datetime as dt
from zoneinfo import ZoneInfo
import json
import random
import re
import shutil
import subprocess
from pathlib import Path

from ops.integrations import clipsource, telegram
from ops.workflows import config, context, costs, db, llm

FOLDER = "clips"
STATE = "clip_state.json"
AGENT = {"scout": "clip-scout", "subs": "clip-subtitler", "editor": "clip-editor", "counter": "clip-counter"}


# ---------- small helpers ----------
def ensure_schema() -> None:
    """Columns added after the first release (CREATE TABLE IF NOT EXISTS does not add them to an existing table)."""
    db.init()
    with db.connect() as con:
        cols = [r[1] for r in con.execute("PRAGMA table_info(clip_campaigns)")]
        if "rules" not in cols:
            con.execute("ALTER TABLE clip_campaigns ADD COLUMN rules TEXT")
        if "cta" not in cols:
            con.execute("ALTER TABLE clip_campaigns ADD COLUMN cta TEXT")
        item_cols = [r[1] for r in con.execute("PRAGMA table_info(clip_items)")]
        for col in ("mentions", "ig_url", "tt_publish_id", "tags", "extras"):
            if col not in item_cols:
                con.execute(f"ALTER TABLE clip_items ADD COLUMN {col} TEXT")
        src_cols = [r[1] for r in con.execute("PRAGMA table_info(clip_sources)")]
        if "follow" not in cols:
            con.execute("ALTER TABLE clip_campaigns ADD COLUMN follow TEXT")
        if "from_s" not in src_cols:
            con.execute("ALTER TABLE clip_sources ADD COLUMN from_s REAL")
        if "tt_views" not in item_cols:
            con.execute("ALTER TABLE clip_items ADD COLUMN tt_views INTEGER DEFAULT 0")



def split_rules(rules: str) -> tuple[list[str], list[str]]:
    """@-handles before a 'Cast:' part go on every clip; handles after it are a pool the scout picks from per clip."""
    parts = re.split(r"(?i)\bcast\s*:", rules or "", maxsplit=1)
    head, cast = parts[0], (parts[1] if len(parts) > 1 else "")
    find = lambda t: list(dict.fromkeys(re.findall(r"(?<![\w@])@[\w.]*\w", t)))
    return find(head), find(cast)


FROM_RE = re.compile(r"(?i)\b(?:vanaf|from)\s+((?:\d{1,2}:)?\d{1,2}:\d{2})\b")


def parse_from(text: str) -> tuple[str, float | None]:
    """'vanaf 2:46:29' (or 'from 2:46:29') in a /campagne or /bron message: only that part of the source counts
    for the campaign. Returns the text without it, and the start in seconds (None when not given)."""
    m = FROM_RE.search(text or "")
    if not m:
        return text, None
    secs = 0.0
    for part in m.group(1).split(":"):
        secs = secs * 60 + int(part)
    return text[:m.start()] + " " + text[m.end():], secs


def hms(secs: float) -> str:
    s = int(secs)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}"


def cta_for(cta: str, item_id: int) -> str:
    """'/cta' may hold several calls-to-action separated by |; clips rotate through them."""
    options = [c.strip() for c in (cta or "").split("|") if c.strip()]
    return options[item_id % len(options)] if options else ""


def _q(sql: str, args=()) -> list:
    with db.connect() as con:
        return con.execute(sql, args).fetchall()


def _x(sql: str, args=()) -> int:
    with db.connect() as con:
        return con.execute(sql, args).lastrowid


def _state() -> dict:
    f = config.DATA / STATE
    try:
        return json.loads(f.read_text())
    except (OSError, ValueError):
        return {}


def _save_state(**kw) -> None:
    s = _state()
    s.update(kw)
    (config.DATA / STATE).write_text(json.dumps(s))


def eur_from_views(views: int, cpm_usd: float) -> float:
    """Expected payout in euro: views / 1000 x rate, minus the platform fee (Whop ~10%)."""
    return views / 1000 * cpm_usd * (1 - config.CLIP_PLATFORM_FEE) * config.USD_TO_EUR


def nl_int(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def nl_eur(x: float) -> str:
    return f"€{x:.2f}".replace(".", ",")


def _utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


# ---------- Jim's commands (called by the bot) ----------
def add_campaign(text: str) -> str:
    """'/campagne <whop-link> <source-link> [more source links] [vanaf h:mm:ss] [$ per 1000] [name]'."""
    text, from_s = parse_from(text)
    urls = re.findall(r"https?://\S+", text)
    rest = re.sub(r"https?://\S+", " ", text)
    m = re.search(r"\$?\s*(\d+(?:[.,]\d+)?)\s*\$?", rest)
    cpm = float(m.group(1).replace(",", ".")) if m else config.CLIP_DEFAULT_CPM_USD
    if m:
        rest = rest.replace(m.group(0), " ")
    # Since 8 Oct 2026 Content Rewards runs on its own site (contentrewards.com); older campaigns live on whop.com.
    whop = next((u for u in urls if "contentrewards.com" in u or "whop.com" in u), "")
    sources = [u for u in urls if u != whop]
    channels = [u for u in sources if is_channel(u)]  # Jim 20 Dec: a channel link alone is enough (bot follows it)
    sources = [u for u in sources if u not in channels]
    if not sources and not channels:
        return ("Stuur de campagne zo (alles in één bericht):\n/campagne <campagnelink> <link naar de video> <$ per 1000 views>\n"
                "Voorbeeld: /campagne https://contentrewards.com/... https://drive.google.com/... 1,25")
    if not 0 < cpm <= 20:
        return "Het bedrag per 1000 views lijkt niet te kloppen (verwacht iets tussen $0,10 en $20)."
    name = " ".join(rest.split())[:60]
    if not name:
        slug = [p for p in whop.rstrip("/").split("/") if p and "whop.com" not in p and not p.startswith("http")]
        name = slug[-1].replace("-", " ")[:60] if slug else f"Campagne {len(_q('SELECT id FROM clip_campaigns')) + 1}"
    ensure_schema()
    cid = _x("INSERT INTO clip_campaigns(name, whop_url, cpm_usd) VALUES (?,?,?)", (name, whop, cpm))
    for u in sources:
        _x("INSERT INTO clip_sources(campaign_id, url, from_s) VALUES (?,?,?)", (cid, u, from_s))
    if channels:
        _x("UPDATE clip_campaigns SET follow = ? WHERE id = ?", (channels[0], cid))
        _save_state(follow_checked="")  # look for the newest stream in the next round, not after an hour
    db.event(AGENT["scout"], f"nieuwe campagne '{name}' (${cpm:.2f}/1000 views, {len(sources)} bron(nen))")
    warn = "" if whop else "\n⚠️ Ik zag geen campagnelink (contentrewards.com of whop.com); stuur die later met /campagnelink " + str(cid) + " <link>."
    channel = "" if not config.mock("youtube_clips") or config.FORCE_MOCK else \
        "\n⚠️ Het clipkanaal is nog niet gekoppeld; stuur /koppelclips. Clips maken kan al wel."
    low = "" if cpm >= config.CLIP_GOOD_CPM_USD else (
        f"\n💡 Deze campagne betaalt minder dan ${config.CLIP_GOOD_CPM_USD:.2f} per 1000 views. Hij doet gewoon mee, maar "
        "campagnes die beter betalen gaan voor. Tip: kies liever podcasts of streamers vanaf $1 per 1000 views.")
    part = f" Alleen het stuk vanaf {hms(from_s)} wordt gebruikt." if from_s else ""
    if channels and not sources:
        return (f"✂️ Campagne {cid} '{name}' staat erin (${cpm:.2f} per 1000 views) en volgt {channels[0]}. "
                f"De bot pakt zelf de nieuwste afgelopen stream (vanaf {hms(FOLLOW_FROM_S)}) zodra de clips op zijn; "
                f"de eerste clips komen binnen een paar uur.{warn}{channel}{low}")
    return (f"✂️ Campagne {cid} '{name}' staat erin (${cpm:.2f} per 1000 views, {len(sources)} video('s)).{part} "
            f"Het team kiest de beste momenten; je krijgt de eerste clips binnen ± 1 uur.{warn}{channel}{low}")


def is_channel(url: str) -> bool:
    """A streamer's channel page (kick.com/name, twitch.tv/name, youtube.com/@name), not one video."""
    m = re.match(r"https?://(?:www\.|m\.)?(kick\.com|twitch\.tv)/([^/?#]+)/?(?:videos/?)?(?:[?#].*)?$", url, re.I)
    if m:
        return m.group(2).lower() not in ("videos", "video", "clip", "clips", "directory", "browse", "categories")
    return bool(re.match(r"https?://(?:www\.)?youtube\.com/(@[^/?#]+|c/[^/?#]+|channel/[^/?#]+)/?(?:streams|videos)?/?$",
                         url, re.I))


def add_source(text: str) -> str:
    """'/bron <campaign-nr> <link> [vanaf h:mm:ss]'."""
    text, from_s = parse_from(text)
    m = re.match(r"\s*(\d+)\s+(https?://\S+)", text)
    if not m:
        return "Gebruik: /bron <campagnenummer> <link naar de video>. Nummers zie je met /clips."
    cid, url = int(m.group(1)), m.group(2)
    if not _q("SELECT id FROM clip_campaigns WHERE id = ?", (cid,)):
        return f"Campagne {cid} bestaat niet. Bekijk de nummers met /clips."
    ensure_schema()
    _x("INSERT INTO clip_sources(campaign_id, url, from_s) VALUES (?,?,?)", (cid, url, from_s))
    return f"➕ Video toegevoegd aan campagne {cid}." + (f" Alleen het stuk vanaf {hms(from_s)} wordt gebruikt." if from_s else "")


FOLLOW_FROM_S = 3600  # skip the first hour of a followed stream (warming up, waiting screen); see /volg


def set_follow(text: str) -> str:
    """'/volg <campaign-nr> <channel>' (e.g. twitch.tv/lacy): when the clips of a campaign run out, the bot takes the
    newest finished stream of that channel itself. '/volg <nr> uit' stops it."""
    ensure_schema()
    m = re.match(r"\s*(\d+)\s+(\S+)", text or "")
    if not m:
        return "Gebruik: /volg <campagnenummer> <kanaal>, bijvoorbeeld /volg 4 twitch.tv/lacy. Nummers zie je met /clips."
    cid, chan = int(m.group(1)), m.group(2)
    if not _q("SELECT id FROM clip_campaigns WHERE id = ?", (cid,)):
        return f"Campagne {cid} bestaat niet. Bekijk de nummers met /clips."
    if chan.lower() in ("uit", "stop", "off"):
        _x("UPDATE clip_campaigns SET follow = NULL WHERE id = ?", (cid,))
        return f"⏹️ Campagne {cid}: de bot pakt niet meer zelf nieuwe streams."
    if not re.search(r"(twitch\.tv|youtube\.com|kick\.com)/", chan):
        return "Stuur een kanaal van Twitch, YouTube of Kick, bijvoorbeeld twitch.tv/lacy."
    _x("UPDATE clip_campaigns SET follow = ? WHERE id = ?", (chan, cid))
    return (f"👀 Campagne {cid} volgt nu {chan}. Zijn de clips op, dan pakt de bot zelf de nieuwste afgelopen stream "
            f"(vanaf {hms(FOLLOW_FROM_S)}). Stoppen: /volg {cid} uit")


def follow_new_source() -> bool:
    """Clips are out: queue the newest finished stream of a followed channel. True when a new source was queued.
    Looks at most once an hour (each look reads the channel page)."""
    hour_ago = (_utcnow() - dt.timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S")
    if (_state().get("follow_checked") or "") > hour_ago:
        return False
    _save_state(follow_checked=_now())
    # the campaign whose last stream is oldest goes first, so two followed streamers take turns (Jim 20 Dec)
    for c in _q("SELECT c.id, c.name, c.follow FROM clip_campaigns c WHERE c.active = 1 AND c.follow IS NOT NULL "
                "AND c.follow != '' ORDER BY (SELECT MAX(s.id) FROM clip_sources s WHERE s.campaign_id = c.id) ASC, "
                "c.cpm_usd DESC, c.id DESC"):
        try:
            found = clipsource.latest_finished(c["follow"])
        except Exception as e:
            db.event(AGENT["scout"], f"nieuwste stream van {c['follow']} niet gevonden: {str(e)[:100]}")
            continue
        if not found:
            continue
        url, duration = found
        if _q("SELECT 1 FROM clip_sources WHERE campaign_id = ? AND url = ?", (c["id"], url)):
            continue  # already used; wait for a newer stream
        start = FOLLOW_FROM_S if duration >= FOLLOW_FROM_S + 30 * 60 else 0
        _x("INSERT INTO clip_sources(campaign_id, url, from_s) VALUES (?,?,?)", (c["id"], url, start or None))
        db.event(AGENT["scout"], f"nieuwe stream gevonden voor '{c['name']}': {url}")
        telegram.send(f"👀 Nieuwe stream voor '{c['name']}' gevonden en in de rij gezet. Over 1 à 2 uur komen er clips.")
        return True
    return False


FILLER_MAX_S = 20 * 60  # a filler video is cut to 20 minutes: plenty of different stretches, little disk


def filler_status() -> str:
    from ops.media_engine import clip as clipper
    n = len(clipper.filler_files())
    return ((f"🎮 {n} vulbeeld-video('s) klaar voor het gesplitste scherm. " if n else
             "🎮 Nog geen eigen vulbeeld: het gesplitste scherm gebruikt nu een gratis animatie. ") +
            "Toevoegen: /vulbeeld <link naar gameplay zonder copyright>. Alles wissen: /vulbeeld wis")


def add_filler(text: str) -> str:
    """'/vulbeeld <link>': gameplay for the bottom half of split-screen clips (sound dropped, max 20 min, 720p).
    '/vulbeeld wis' removes them all (then the free animation is used)."""
    from ops.media_engine import clip as clipper
    arg = (text or "").strip()
    if arg.lower() in ("wis", "leeg", "uit"):
        for f in clipper.filler_files():
            f.unlink(missing_ok=True)
        return "🧹 Vulbeeld gewist; het gesplitste scherm gebruikt weer de gratis animatie."
    m = re.search(r"https?://\S+", arg)
    if not m:
        return filler_status()
    clipper.FILLER_DIR.mkdir(parents=True, exist_ok=True)
    n = len(clipper.filler_files()) + 1
    tmp = config.DATA / FOLDER / f"filler_dl_{n}"
    try:
        src = clipsource.download(m.group(0), tmp)
        out = clipper.FILLER_DIR / f"filler_{n:02d}.mp4"
        subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src), "-t", str(FILLER_MAX_S),
                        "-an", "-vf", "scale=-2:720,fps=30", "-c:v", "libx264", "-preset", "veryfast", "-crf", "26",
                        str(out)], check=True, timeout=3600)
    except Exception as e:
        return f"⚠️ Vulbeeld lukte niet: {str(e)[:200]}"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return f"🎮 Vulbeeld {n} toegevoegd (zonder geluid, max 20 min). " + filler_status()


def set_whop_link(text: str) -> str:
    m = re.match(r"\s*(\d+)\s+(https?://\S+)", text)
    if not m:
        return "Gebruik: /campagnelink <campagnenummer> <Whop-link>"
    _x("UPDATE clip_campaigns SET whop_url = ? WHERE id = ?", (m.group(2), int(m.group(1))))
    return "🔗 Whop-link opgeslagen."


def stop_campaign(text: str) -> str:
    try:
        cid = int(text.strip())
    except ValueError:
        return "Gebruik: /campagnestop <campagnenummer> (zie /clips)"
    _x("UPDATE clip_campaigns SET active = 0 WHERE id = ?", (cid,))
    _x("UPDATE clip_items SET status = 'skipped' WHERE campaign_id = ? AND status = 'planned'", (cid,))
    return f"⏹️ Campagne {cid} gestopt; er worden geen nieuwe clips meer van gemaakt."


def set_rules(text: str) -> str:
    """'/regels <nr> <text>': the campaign's own rules (hashtags, mentions, length). Used when choosing and posting."""
    m = re.match(r"\s*(\d+)\s+(.+)", text, re.S)
    if not m:
        return "Gebruik: /regels <campagnenummer> <de regels van de campagne, bijv. 'Gebruik #tjr en noem @TJRTrades'>"
    ensure_schema()
    if not _q("SELECT id FROM clip_campaigns WHERE id = ?", (int(m.group(1)),)):
        return f"Campagne {m.group(1)} bestaat niet. Bekijk de nummers met /clips."
    _x("UPDATE clip_campaigns SET rules = ? WHERE id = ?", (m.group(2).strip()[:1500], int(m.group(1))))
    return "📋 Regels opgeslagen. Het team houdt er rekening mee bij het kiezen, de titels en de beschrijving."


def set_cta(text: str) -> str:
    """'/cta <nr> <text>': call-to-action shown on screen at the end of every clip and in the description."""
    m = re.match(r"\s*(\d+)\s+(.+)", text, re.S)
    if not m:
        return ("Gebruik: /cta <campagnenummer> <korte oproep>. Meerdere oproepen? Zet er | tussen, dan wisselen de clips af.\n"
                "Bijv. /cta 1 Watch Streamhouse LA on CWETV | Download CWETV to watch the full episode")
    ensure_schema()
    if not _q("SELECT id FROM clip_campaigns WHERE id = ?", (int(m.group(1)),)):
        return f"Campagne {m.group(1)} bestaat niet. Bekijk de nummers met /clips."
    options = [" ".join(c.split())[:80] for c in m.group(2).split("|") if c.strip()][:8]
    _x("UPDATE clip_campaigns SET cta = ? WHERE id = ?", (" | ".join(options), int(m.group(1))))
    if len(options) > 1:
        return f"📣 {len(options)} oproepen opgeslagen. De clips wisselen ze af, in beeld aan het eind en in de beschrijving."
    return "📣 Oproep opgeslagen. Hij staat in beeld aan het eind van elke nieuwe clip en in de beschrijving."


def frame_mode() -> str:
    """'fill' (default since 14 Dec: picture fills the screen) or 'fit' (whole picture on a blurred copy)."""
    return _state().get("frame") or config.CLIP_FRAME


def set_frame(text: str) -> str:
    """'/clipbeeld vol|breed'."""
    w = text.strip().lower()
    if w in ("vol", "fill"):
        _save_state(frame="fill")
        return "🖼️ Nieuwe clips vullen het hele scherm (ingezoomd op het midden)."
    if w in ("breed", "fit", "wazig"):
        _save_state(frame="fit")
        return "🖼️ Nieuwe clips tonen het hele beeld, met een wazige achtergrond erachter (handig bij 3+ mensen naast elkaar)."
    now = "vol scherm" if frame_mode() == "fill" else "breed (wazige achtergrond)"
    return f"Nu: {now}.\nGebruik: /clipbeeld vol of /clipbeeld breed"


def save_youtube_cookies(raw: bytes) -> str:
    """'/ytcookies' with a cookies.txt file: lets the server download from YouTube (it is blocked as a data centre).
    Sources that failed on that block get another turn."""
    text = raw.decode("utf-8", "replace")
    if "youtube.com" not in text or "\t" not in text:
        return ("Dit lijkt geen cookies.txt van YouTube. Exporteer op youtube.com met 'Get cookies.txt LOCALLY' "
                "(Export) en stuur dat bestand met als bijschrift /ytcookies.")
    f = Path(config.YOUTUBE_COOKIES_FILE)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text)
    f.chmod(0o600)
    ensure_schema()
    n = _q("SELECT COUNT(*) FROM clip_sources WHERE status = 'failed' AND (error LIKE '%YouTube blokkeert%' OR error LIKE '%reloaded%')")[0][0]
    _x("UPDATE clip_sources SET status = 'queued', error = NULL WHERE status = 'failed' AND (error LIKE '%YouTube blokkeert%' OR error LIKE '%reloaded%')")
    return ("🍪 YouTube-cookies opgeslagen (alleen op de server). " +
            (f"{n} geblokkeerde video('s) gaan opnieuw in de rij; binnen 20 min begint het downloaden." if n else
             "Nieuwe YouTube-bronnen gebruiken ze vanaf nu."))


def waiting_ids() -> list[int]:
    return [r[0] for r in _q("SELECT id FROM clip_items WHERE status = 'awaiting_jim' ORDER BY id")]


def resume() -> str:
    _save_state(paused=False, evaluated=True)
    return "▶️ De clip-afdeling gaat door. Je krijgt weer clips ter beoordeling."


def post(item_id: int) -> str:
    """Jim tapped 🚀: upload publicly on the clip channel, then send the links for Whop."""
    from ops.integrations import youtube
    ensure_schema()
    rows = _q("SELECT i.*, c.name AS campaign, c.whop_url, c.cpm_usd, c.rules, c.cta FROM clip_items i "
              "JOIN clip_campaigns c ON c.id = i.campaign_id WHERE i.id = ?", (item_id,))
    if not rows or rows[0]["status"] != "awaiting_jim":
        return "Deze clip wacht niet (meer) op jou."
    it = rows[0]
    if config.mock("youtube_clips") and not config.FORCE_MOCK:
        return "Het clipkanaal is nog niet gekoppeld. Stuur /koppelclips en druk daarna opnieuw op 🚀."
    title = (it["title"] or it["hook"] or "Clip").strip()
    rule_tags = re.findall(r"#\w+", it["rules"] or "")
    always, _cast = split_rules(it["rules"] or "")
    mentions = list(dict.fromkeys(always + (it["mentions"] or "").split()))
    cta = cta_for(it["cta"], item_id)
    own = ["#" + t for t in (it["tags"] or "").split()]
    tags = list(dict.fromkeys(t.lstrip("#") for t in re.findall(r"#\w+", title) + rule_tags + own)) + ["shorts"]
    desc = (f"{title}\n\n" + (f"{cta}\n" if cta else "") + f"Clip from: {it['campaign']}" + (f" {' '.join(mentions)}" if mentions else "")
            + f"\n{' '.join(dict.fromkeys(rule_tags + own[:3] + ['#shorts']))}")
    try:
        vid, public = youtube.upload_clip_public(Path(it["path"]), title if "#shorts" in title else f"{title} #shorts",
                                                 desc, tags)
    except youtube.UploadLimit:
        return "YouTube laat vandaag geen uploads meer toe op het clipkanaal. Druk morgen opnieuw op 🚀."
    _x("UPDATE clip_items SET status = 'posted', youtube_id = ?, posted_at = ? WHERE id = ?", (vid, _now(), item_id))
    db.event(AGENT["counter"], f"clip geplaatst: {title[:60]}")
    link = f"https://youtube.com/shorts/{vid}"
    if not public:
        return (f"⚠️ Geüpload, maar YouTube heeft de clip op privé gezet: {link}\nDat gebeurt bij Google-projecten die "
                "YouTube nog niet heeft gecontroleerd. Zie docs/CLIPPING.md (stap 'YouTube-controle aanvragen').")
    whop = it["whop_url"] or "(geen campagnelink opgeslagen)"
    return (f"🚀 Staat online: {link}\n\n⏱️ Dien hem binnen 30 minuten in bij de campagne:\n{whop}\n\n"
            "Druk daarna op ✅ Ingediend, dan houdt het dashboard het bij.")


TIKTOK_REACH_TAGS = ["#fyp", "#foryou", "#viral"]
BRAND_TAG = "#ClipAndChill"  # always in the TikTok caption (Jim 16 Dec; new account @clipandchill since 20 Dec)


def social_caption(item_id: int, platform: str = "tiktok") -> str:
    """Caption for TikTok or Instagram: title, call-to-action, @-tags and hashtags.
    The campaign's own hashtags always come first. TikTok: up to 10 hashtags, a mix of specific (the clip-scout's
    tags) and broad (#fyp); Instagram: up to 5, no broad ones. The title itself is plain (no hashtags)."""
    it = _q("SELECT i.title, i.hook, i.mentions, i.tags, c.rules, c.cta FROM clip_items i JOIN clip_campaigns c "
            "ON c.id = i.campaign_id WHERE i.id = ?", (item_id,))[0]
    always, _cast = split_rules(it["rules"] or "")
    mentions = " ".join(dict.fromkeys(always + (it["mentions"] or "").split()))
    rule_tags = re.findall(r"#\w+", it["rules"] or "")
    title = (it["title"] or it["hook"] or "").strip()
    own = re.findall(r"#\w+", title) + ["#" + t for t in (it["tags"] or "").split()]
    title = " ".join(w for w in title.split() if not w.startswith("#"))
    if platform == "instagram":
        tags = list(dict.fromkeys(rule_tags + own))[:max(5, len(rule_tags))]
    else:
        seen, tags = {BRAND_TAG.lower()}, []
        for t in rule_tags + own + TIKTOK_REACH_TAGS:  # #Lacy and #lacy are the same tag
            if t.lower() not in seen:
                seen.add(t.lower())
                tags.append(t)
        tags = tags[:max(9, len(rule_tags))] + [BRAND_TAG]  # 10 in all, our own tag always last
    cta = cta_for(it["cta"], item_id)
    return "\n\n".join(x for x in [title, cta, mentions, " ".join(tags)] if x)


def linked(service: str) -> bool:
    return not config.mock(service) or config.FORCE_MOCK


IG_BLOCK_WORDS = ("access blocked", "blocked user", "restricted", "has been disabled")
IG_PROBE_HOURS = 6


def ig_blocked() -> bool:
    """True while Meta blocks our Instagram app (e.g. 'API access blocked'). Clips then get 'post it yourself'
    on their card instead of an error each time; the clip run checks every few hours whether the block is gone."""
    return bool(_state().get("ig_blocked"))


def _ig_block_error(text: str) -> bool:
    return any(w in text.lower() for w in IG_BLOCK_WORDS)


def _ig_unblock() -> None:
    if ig_blocked():
        _save_state(ig_blocked="")
        telegram.send("📸 Instagram werkt weer: nieuwe clips gaan weer vanzelf naar Instagram.")


def _instagram_lines(item_id: int, path: Path, caption: str) -> list[str]:
    from ops.integrations import instagram
    lines = []
    try:
        res = instagram.post_clip(path, caption, story=config.INSTAGRAM_STORY)
        _ig_unblock()
        _x("UPDATE clip_items SET ig_url = ? WHERE id = ?", (res["reel"], item_id))
        card_set(item_id, ig={"s": "ok", "url": res["reel"], "story": bool(res.get("story"))})
        db.event(AGENT["counter"], "clip op Instagram geplaatst")
        lines.append(f"📸 Instagram Reel: {res['reel']}")
        if config.INSTAGRAM_STORY:
            lines.append("   Story staat erop." if res["story"] else "   ⚠️ Story lukte niet; zet hem zelf even.")
            lines.append("   Link-sticker voor de story (kan niet automatisch): "
                         "https://www.cwenetwork.com/buy?campaign=motionclipping" if "Stream House" in caption or
                         "streamhouse" in caption.lower() else "")
    except Exception as e:
        if _ig_block_error(str(e)):
            if not ig_blocked():
                _save_state(ig_blocked=_now(), ig_probe=_now())
            card_set(item_id, ig={"s": "self"})
            lines.append("📸 Instagram: Meta blokkeert de koppeling nu, plaats deze clip zelf. "
                         "Ik kijk elke paar uur of het weer werkt.")
            return lines
        lines.append(f"⚠️ Instagram lukte niet: {str(e)[:220]}\n   Opnieuw proberen: stuur /insta")
        card_set(item_id, ig={"s": "err", "t": str(e)[:120]})
    return lines


def retry_instagram(text: str = "") -> str:
    """'/insta [nr]': post a clip that is already on YouTube to Instagram again (default: the latest one without a Reel)."""
    ensure_schema()
    if not linked("instagram"):
        return "Instagram is nog niet gekoppeld (/koppelinsta)."
    nr = text.strip().lstrip("#")
    where = "i.id = ?" if nr.isdigit() else "(i.ig_url IS NULL OR i.ig_url = '')"
    rows = _q("SELECT i.id, i.path FROM clip_items i WHERE i.status IN ('posted', 'submitted') AND " + where +
              " ORDER BY i.posted_at DESC LIMIT 1", (int(nr),) if nr.isdigit() else ())
    if not rows:
        return "Geen geplaatste clip gevonden die nog naar Instagram moet."
    path = Path(rows[0]["path"])
    if not path.exists():
        return "Het videobestand van die clip is al opgeruimd; deze kan niet meer naar Instagram."
    return "\n".join(x for x in _instagram_lines(rows[0]["id"], path, social_caption(rows[0]["id"], "instagram")) if x)


def _tiktok_resend(item: int, path: Path) -> str:
    """Upload one clip to TikTok again; returns a one-line outcome and updates the card."""
    from ops.integrations import tiktok
    if not path.exists():
        return f"Clip {item}: videobestand is al opgeruimd, kan niet meer naar TikTok."
    try:
        new_pid = tiktok.send_draft(path)
    except Exception as e:
        card_set(item, tt={"s": "err", "t": str(e)[:120]})
        refresh_card(item)
        return f"⚠️ Clip {item}: {str(e)[:160]}"
    _x("UPDATE clip_items SET tt_publish_id = ? WHERE id = ?", (new_pid, item))
    problem = tiktok.draft_status(new_pid, wait_s=60)
    card_set(item, tt={"s": "wait" if "bezig" in problem else "err", "t": problem[:120]} if problem else {"s": "ok"},
             tt_sent=_now())
    refresh_card(item)
    return f"🎵 Clip {item} opnieuw gestuurd: " + ("staat klaar in je TikTok-meldingen ✅" if not problem else problem[:140])


def tiktok_check(text: str = "") -> str:
    """'/tiktok [opnieuw|alles] [nr]': where are the clips on TikTok? A clip that failed, or still hangs on
    'uploading' after 15 minutes, is sent again. 'alles' = every clip of the last 3 days that is not in Jim's TikTok yet."""
    from ops.integrations import tiktok
    ensure_schema()
    if not linked("tiktok"):
        return "TikTok is nog niet gekoppeld (/koppeltiktok)."
    words = text.lower().split()
    again, everything = "opnieuw" in words, "alles" in words
    nr = next((w.lstrip("#") for w in words if w.lstrip("#").isdigit()), "")
    since = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=3)).strftime("%Y-%m-%d %H:%M:%S")
    if nr:
        rows = _q("SELECT id, path, tt_publish_id, posted_at FROM clip_items WHERE id = ? AND status IN ('posted', 'submitted')", (int(nr),))
    elif everything:
        rows = _q("SELECT id, path, tt_publish_id, posted_at FROM clip_items WHERE status IN ('posted', 'submitted') "
                  "AND posted_at >= ? ORDER BY posted_at", (since,))
    else:
        rows = _q("SELECT id, path, tt_publish_id, posted_at FROM clip_items WHERE status IN ('posted', 'submitted') "
                  "ORDER BY posted_at DESC LIMIT 1")
    if not rows:
        return "Geen geplaatste clip gevonden."
    stale = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=15)).strftime("%Y-%m-%d %H:%M:%S")
    out = []
    for r in rows:
        item, pid = r["id"], r["tt_publish_id"]
        if pid and not again:
            status, reason = tiktok.status(pid)
            if status in ("SEND_TO_USER_INBOX", "PUBLISH_COMPLETE"):
                card_set(item, tt={"s": "ok"})
                refresh_card(item)
                out.append(f"✅ Clip {item} staat klaar in je TikTok-meldingen.")
                continue
            sent = card(item).get("tt_sent") or r["posted_at"] or ""
            if status.startswith("PROCESSING") and sent > stale:
                out.append(f"⏳ Clip {item}: TikTok is nog bezig{' (' + reason + ')' if reason else ''}. Kijk over 10 minuten nog eens.")
                continue
            out.append(f"Clip {item} hing op {status or 'onbekend'}{' (' + reason + ')' if reason else ''}; ik stuur hem opnieuw.")
        out.append(_tiktok_resend(item, Path(r["path"])))
    out.append("\nIn de TikTok-app: Inbox → Systeemmeldingen → tik op 'je video is klaar'. De plaktekst staat ingeklapt bij elke clip.")
    return "\n".join(out)


def post_social(item_id: int, send=None, on_change=None) -> str:
    """After the YouTube upload: draft in the TikTok app, then Reel + story on Instagram. Empty when neither is linked.
    Every outcome is also written on the clip card; on_change() is called after each step so the card can be redrawn.
    With send (e.g. telegram.send) the TikTok part goes out right away instead of waiting for Instagram."""
    from ops.integrations import tiktok
    rows = _q("SELECT path, whop_url FROM clip_items i JOIN clip_campaigns c ON c.id = i.campaign_id "
              "WHERE i.id = ? AND i.status IN ('posted', 'submitted')", (item_id,))
    if not rows:
        return ""
    if not (linked("instagram") or linked("tiktok")):
        if config.SOCIAL_ENABLED:
            return ""
        # Jim 17 Dec: the TikTok/Meta connection is off; Jim posts the clip himself with this text.
        return ("🎵 TikTok (zelf plaatsen): bewaar de video uit dit bericht, open TikTok → + → kies de video en plak:\n"
                + social_caption(item_id, "tiktok"))
    changed = on_change or (lambda: None)
    path, caption, lines = Path(rows[0]["path"]), social_caption(item_id, "tiktok"), []
    if linked("tiktok"):
        card_set(item_id, tt={"s": "busy"}, tt_sent=_now())
        changed()
        try:
            pid = tiktok.send_draft(path)
            _x("UPDATE clip_items SET tt_publish_id = ? WHERE id = ?", (pid, item_id))
            problem = tiktok.draft_status(pid, wait_s=30 if on_change else 90)
            if problem:
                lines.append(f"⚠️ TikTok: {problem[:200]}")
            card_set(item_id, tt={"s": "wait" if "bezig" in problem else "err", "t": problem[:120]} if problem
                     else {"s": "ok"})
            lines.append("🎵 TikTok: open de TikTok-app → Inbox → meldingen (niet Concepten) en tik op de melding "
                         "'je video is klaar'. Plak deze tekst erbij, zet ook een story met de QR-code, en plaats hem:")
            lines.append(caption)
        except Exception as e:
            lines.append(f"⚠️ TikTok lukte niet: {str(e)[:160]}")
            card_set(item_id, tt={"s": "err", "t": str(e)[:120]})
        changed()
    # Instagram last: it can take minutes (Reel + story processing); the TikTok upload is quick.
    if send and lines and linked("instagram"):
        send("\n".join(x for x in lines if x))
        lines = []
    if linked("instagram") and ig_blocked():
        card_set(item_id, ig={"s": "self"})
        changed()
    elif linked("instagram"):
        card_set(item_id, ig={"s": "busy", "at": _now()})
        changed()
        lines += _instagram_lines(item_id, path, social_caption(item_id, "instagram"))
        changed()
    lines.append(f"\nDien ook deze links in bij de campagne: {rows[0]['whop_url'] or ''}")
    return "\n".join(x for x in lines if x)


# ---------- the clip card: one Telegram message per clip that keeps itself up to date ----------
def _card_file(item_id: int) -> Path:
    return config.DATA / FOLDER / "cards" / f"{item_id}.json"


def card(item_id: int) -> dict:
    try:
        return json.loads(_card_file(item_id).read_text())
    except (OSError, ValueError):
        return {}


def card_set(item_id: int, **kv) -> dict:
    c = {**card(item_id), **kv}
    f = _card_file(item_id)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(c))
    return c


def _nl_time(utc: str, plus_min: int = 0) -> str:
    try:
        from zoneinfo import ZoneInfo
        t = dt.datetime.strptime(utc, "%Y-%m-%d %H:%M:%S").replace(tzinfo=dt.timezone.utc) + dt.timedelta(minutes=plus_min)
        return t.astimezone(ZoneInfo("Europe/Amsterdam")).strftime("%H:%M")
    except Exception:
        return ""


def card_text(item_id: int) -> str:
    """HTML for the clip card. Short on purpose: what happened where, and what Jim still has to do."""
    from ops.integrations.telegram import esc
    rows = _q("SELECT i.*, c.name AS campaign, c.whop_url, c.cpm_usd, c.rules FROM clip_items i "
              "JOIN clip_campaigns c ON c.id = i.campaign_id WHERE i.id = ?", (item_id,))
    if not rows:
        return f"Clip {item_id}"
    it, c = rows[0], card(item_id)
    secs = round((it["end_s"] or 0) - (it["start_s"] or 0))
    head = f"✂️ <b>Clip {item_id}</b> · {esc(it['campaign'])} · {secs} s"
    title = esc((it["title"] or it["hook"] or "").strip())
    st = it["status"]
    if st == "awaiting_jim":
        lines = [head, f"<b>{title}</b>", f"Hook: {esc(it['hook'] or '')}"]
        if it["mentions"]:
            lines.append(f"Getagd: {esc(it['mentions'])}")
        if c.get("note"):
            lines.append(f"⚠️ {esc(c['note'])}")
        lines.append(f"🕖 Beste moment om te plaatsen: {config.CLIP_BEST_TIME} (VK-avond, VS-middag)")
        lines.append(f"Plaatsen op het clipkanaal? (${it['cpm_usd']:.2f} per 1000 views)")
        return _with_paste(lines, item_id)
    if st == "skipped":
        return f"{head}\n<s>{title}</s>\n❌ Overgeslagen"
    if st == "replaced":
        return f"{head}\n<s>{title}</s>\n♻️ Vervangen door de kortere versie{' (clip ' + str(c['new']) + ')' if c.get('new') else ''} hieronder"
    if st in ("planned", "failed"):
        return f"{head}\n<b>{title}</b>\n{esc(c.get('note') or st)}"
    # Posted: a short checklist. ✅ = done, ⬜ = still for Jim, ⏳ = busy, ⚠️ = went wrong (with the fix).
    lines = [head, f"<b>{title}</b>", ""]
    if it["youtube_id"]:
        lines.append(f'✅ <a href="https://youtube.com/shorts/{it["youtube_id"]}">YouTube</a>')
    ig, tt = c.get("ig") or {}, c.get("tt") or {}
    if tt.get("s") == "ok":
        lines.append("⬜ TikTok: tik op de melding in je TikTok-inbox, plak de tekst hieronder, plaatsen")
    elif tt.get("s") in ("busy", "wait"):
        lines.append("⏳ TikTok: wordt verwerkt (ik kijk elke 20 min en werk dit bij)")
    elif tt.get("s") == "err":
        lines.append(f"⚠️ TikTok: {esc(tt.get('t', ''))[:90]} · stuur /tiktok opnieuw {item_id}")
    elif not linked("tiktok"):
        lines.append("⬜ TikTok: video bewaren, zelf uploaden en de tekst hieronder plakken")
    if ig.get("s") == "ok":
        lines.append(f'✅ <a href="{esc(ig["url"])}">Instagram</a>' + (" · story staat erop" if ig.get("story") else ""))
    elif ig.get("s") == "busy":
        lines.append("⏳ Instagram: bezig…")
    elif ig.get("s") == "self":
        lines.append("⬜ Instagram: zelf plaatsen (Meta blokkeert de koppeling even) · video bewaren, tekst plakken")
    elif ig.get("s") == "err":
        lines.append(f"⚠️ Instagram lukte niet ({esc(ig.get('t', ''))[:80]}) · stuur /insta {item_id}")
    link = story_link(it["campaign"], it["rules"])
    if link:
        lines.append(f"⬜ Story's (eis campagne): Instagram met link-sticker {esc(link)} · TikTok met de QR-code")
    if st == "submitted":
        lines.append(f"✅ Ingediend{(' om ' + _nl_time(it['submitted_at'])) if it['submitted_at'] else ''}")
    elif it["whop_url"]:
        by = _nl_time(it["posted_at"], 30) if it["posted_at"] else ""
        lines.append(f'⬜ <a href="{esc(it["whop_url"])}">Indienen bij de campagne</a>{" vóór " + by if by else ""}, '
                     "druk daarna op ✅ Ingediend")
    if c.get("note"):
        lines.append(f"⚠️ {esc(c['note'])}")
    return _with_paste(lines, item_id)


def _with_paste(lines: list[str], item_id: int) -> str:
    """Always add the paste text: Jim posts TikTok and Instagram himself (no API since 17 Dec), so he needs it on
    every card. A video caption holds 1024 visible characters; when it does not fit, /plaktekst <nr> sends it whole."""
    from ops.integrations.telegram import esc
    paste = social_caption(item_id, "tiktok")
    room = 1010 - _visible("\n".join(lines)) - 40
    if len(paste) > room:
        paste = paste[:max(0, room - 25)].rstrip() + f"… (/plaktekst {item_id})"
    lines.append(f"<blockquote expandable>📋 Plaktekst TikTok + Instagram:\n{esc(paste)}</blockquote>")
    return "\n".join(lines)


def paste_text(text: str = "") -> str:
    """/plaktekst [nr]: the TikTok text as its own message (easy to copy). Without nr: every clip of the last 2 days."""
    nrs = [int(n) for n in re.findall(r"\d+", text or "")]
    if not nrs:
        nrs = [r[0] for r in _q("SELECT id FROM clip_items WHERE status IN ('awaiting_jim', 'posted', 'submitted') "
                                "AND rendered_at >= datetime('now', '-2 days') ORDER BY id")]
    if not nrs:
        return "Er zijn geen clips van de laatste 2 dagen."
    out = []
    for n in nrs[-6:]:
        if _q("SELECT 1 FROM clip_items WHERE id = ?", (n,)):
            out.append(f"📋 Clip {n}:\n{social_caption(n, 'tiktok')}")
    return "\n\n— — —\n\n".join(out) or "Die clip ken ik niet."


STORY_LINKS = {"stream house": "https://www.cwenetwork.com/buy?campaign=motionclipping"}


def story_link(campaign: str, rules: str = "") -> str:
    """The link a campaign wants in a story with every clip (Stream LA: Instagram link sticker + TikTok QR code).
    Known campaigns by name; otherwise a URL on a /regels line that mentions 'story'."""
    name = (campaign or "").lower()
    for key, url in STORY_LINKS.items():
        if key in name:
            return url
    for line in (rules or "").splitlines():
        if "story" in line.lower():
            m = re.search(r"https?://\S+", line)
            if m:
                return m.group(0)
    return ""


def _visible(html_text: str) -> int:
    import html
    return len(html.unescape(re.sub(r"<[^>]+>", "", html_text)))


def card_buttons(item_id: int):
    st = (_q("SELECT status FROM clip_items WHERE id = ?", (item_id,)) or [[None]])[0][0]
    if st == "awaiting_jim":
        return [[("🚀 Plaatsen", f"cl:ok:{item_id}"), ("❌ Overslaan", f"cl:no:{item_id}")]]
    if st == "posted":
        return [[("✅ Ingediend", f"cl:sub:{item_id}")]]
    return []


def refresh_card(item_id: int) -> bool:
    """Redraw the card in Telegram (an edit: no new message, no beep)."""
    c = card(item_id)
    if not c.get("msg"):
        return False
    return telegram.edit(c["msg"], card_text(item_id), card_buttons(item_id), caption=c.get("media", True))


def check_tiktok_cards() -> None:
    """Each clip run: ask TikTok how the uploads of the last day are doing, and update their cards."""
    from ops.integrations import tiktok
    if not linked("tiktok"):
        return
    since = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")
    for r in _q("SELECT id, tt_publish_id, posted_at FROM clip_items WHERE tt_publish_id IS NOT NULL AND posted_at >= ?", (since,)):
        tt = card(r["id"]).get("tt") or {}
        if tt.get("s") not in ("busy", "wait"):
            continue
        try:
            status, reason = tiktok.status(r["tt_publish_id"])
        except Exception as e:
            print(f"TikTok-status clip {r['id']} niet opgehaald: {e}")
            continue
        if status in ("SEND_TO_USER_INBOX", "PUBLISH_COMPLETE"):
            card_set(r["id"], tt={"s": "ok"})
        elif status == "FAILED":
            card_set(r["id"], tt={"s": "err", "t": f"TikTok kon hem niet verwerken ({reason or 'geen reden'})"})
        elif (card(r["id"]).get("tt_sent") or r["posted_at"]) < (dt.datetime.now(dt.timezone.utc)
                                                                  - dt.timedelta(minutes=30)).strftime("%Y-%m-%d %H:%M:%S"):
            if not card(r["id"]).get("tt_retried"):  # one automatic retry, then it is up to Jim (/tiktok)
                card_set(r["id"], tt_retried=True)
                path = _q("SELECT path FROM clip_items WHERE id = ?", (r["id"],))[0][0]
                db.event(AGENT["counter"], f"TikTok-clip {r['id']} hing op {status} ({reason}); opnieuw gestuurd")
                _tiktok_resend(r["id"], Path(path))
                continue
            card_set(r["id"], tt={"s": "err", "t": f"blijft hangen op {status or 'onbekend'} {reason}".strip()})
        else:
            continue
        refresh_card(r["id"])


def recover_missing() -> None:
    """Each clip run: a clip of the last day that is on YouTube but never reached TikTok or Instagram (e.g. the bot
    restarted halfway) is sent there after all. While Meta blocks Instagram, check every few hours if it works again."""
    since = (_utcnow() - dt.timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")
    stale = (_utcnow() - dt.timedelta(minutes=30)).strftime("%Y-%m-%d %H:%M:%S")
    rows = _q("SELECT id, path, posted_at, tt_publish_id, ig_url FROM clip_items WHERE status IN ('posted', 'submitted') "
              "AND youtube_id IS NOT NULL AND posted_at >= ? AND posted_at < ? ORDER BY posted_at", (since, stale))
    if linked("tiktok"):
        for r in rows:
            c = card(r["id"])
            if r["tt_publish_id"] or (c.get("tt_sent") or "") > stale or c.get("tt_recovered"):
                continue
            card_set(r["id"], tt_recovered=True)  # once; after that /tiktok opnieuw is up to Jim
            db.event(AGENT["counter"], f"clip {r['id']} stond niet op TikTok; alsnog gestuurd")
            _tiktok_resend(r["id"], Path(r["path"]))
    if not linked("instagram"):
        return
    if ig_blocked():
        if (_state().get("ig_probe") or "") > (_utcnow() - dt.timedelta(hours=IG_PROBE_HOURS)).strftime("%Y-%m-%d %H:%M:%S"):
            return
        _save_state(ig_probe=_now())
        from ops.integrations import instagram
        try:
            instagram.ping()
        except Exception as e:
            if _ig_block_error(str(e)):
                return
        _ig_unblock()
    for r in rows:  # Instagram is slow (minutes per Reel): one per run
        ig = card(r["id"]).get("ig") or {}
        if r["ig_url"] or ig.get("s") in ("ok", "self", "err") or ig.get("recovered") or (ig.get("at") or "") > stale:
            continue
        if not Path(r["path"]).exists():
            continue
        card_set(r["id"], ig={"s": "busy", "at": _now(), "recovered": True})
        db.event(AGENT["counter"], f"clip {r['id']} stond niet op Instagram; alsnog geplaatst")
        _instagram_lines(r["id"], Path(r["path"]), social_caption(r["id"], "instagram"))
        refresh_card(r["id"])
        break


def skip(item_id: int) -> str:
    _x("UPDATE clip_items SET status = 'skipped' WHERE id = ? AND status = 'awaiting_jim'", (item_id,))
    return "❌ Overgeslagen. Binnen 20 minuten krijg je een andere clip (max 3 vervangers per dag)."


def submitted(item_id: int) -> str:
    _x("UPDATE clip_items SET status = 'submitted', submitted_at = ? WHERE id = ? AND status = 'posted'",
       (_now(), item_id))
    return "✅ Genoteerd als ingediend."


# ---------- the run ----------
def run() -> None:
    ensure_schema()
    if config.STOP_FLAG.exists():
        return
    update_views()
    if linked("instagram") and not config.FORCE_MOCK:
        try:
            from ops.integrations import instagram
            instagram.refresh()  # 60-day tokens; renewed weekly
        except Exception as e:
            db.event(AGENT["counter"], f"Instagram-sleutel verversen mislukt: {str(e)[:100]}")
    try:
        check_tiktok_cards()
    except Exception as e:
        print("TikTok-kaartjes bijwerken mislukt:", e)
    try:
        restore_lost_restyles()
    except Exception as e:
        print("Herknip-herstel mislukt:", e)
    try:
        recover_missing()
    except Exception as e:
        print("Gemiste plaatsingen herstellen mislukt:", e)
    if test_over_check():
        return
    if _state().get("paused"):
        return
    try:
        offer_clips()
    except costs.BudgetStop as e:
        telegram.send(f"⛔ Clip-afdeling gepauzeerd om binnen budget te blijven: {e}")
        db.event(AGENT["scout"], f"budgetstop: {e}")
    finally:
        from ops.workflows import pinned
        pinned.refresh()


def offered_today() -> int:
    """Clips Jim got today from campaigns that still run (clips of a stopped campaign leave room for new ones).
    A clip Jim rejected (❌) does not count either, so a stand-in follows; at most CLIP_MAX_REPLACEMENTS a day,
    so a day full of ❌ cannot run up the costs."""
    kept, skipped = _q("SELECT COALESCE(SUM(i.status NOT IN ('skipped', 'replaced')), 0), COALESCE(SUM(i.status = 'skipped'), 0) "
                       "FROM clip_items i JOIN clip_campaigns c ON c.id = i.campaign_id "
                       "WHERE date(i.rendered_at) = date('now') AND c.active = 1 "
                       "AND COALESCE(i.extras, '') NOT LIKE '%restyled_from%'")[0]  # /herknip versions are no new clips
    return kept + max(0, skipped - config.CLIP_MAX_REPLACEMENTS)


def awaiting() -> int:
    """Clips of running campaigns that wait for Jim (an old clip of a stopped campaign does not block new ones)."""
    return _q("SELECT COUNT(*) FROM clip_items i JOIN clip_campaigns c ON c.id = i.campaign_id "
              "WHERE i.status = 'awaiting_jim' AND c.active = 1")[0][0]


def offer_clips() -> None:
    while offered_today() < config.CLIPS_PER_DAY and awaiting() < config.CLIPS_PER_DAY:
        item = next_planned()
        if not item:
            if not prepare_next_source():
                if follow_new_source():
                    continue
                tell_out_of_material()
                return
            continue
        if is_duplicate(item):
            _x("UPDATE clip_items SET status = 'skipped' WHERE id = ?", (item["id"],))
            db.event(AGENT["editor"], f"dubbele clip overgeslagen: {(item['hook'] or '')[:60]}")
            continue
        render_and_send(item)


def tell_out_of_material() -> None:
    """All moments of every source are used and no new video is queued: say so once a day instead of staying silent."""
    today = _utcnow().strftime("%Y-%m-%d")
    if _state().get("empty_told") == today:
        return
    camps = _q("SELECT id, name FROM clip_campaigns WHERE active = 1 ORDER BY id DESC")
    if not camps:
        return
    _save_state(empty_told=today)
    nr, name = camps[0]["id"], camps[0]["name"]
    telegram.send(f"🎞️ De clips uit de video van '{name}' zijn op. Stuur een nieuwe aflevering, dan maakt het team "
                  f"nieuwe clips:\n/bron {nr} <link naar de video>\nOf laat de bot dat zelf doen: /volg {nr} twitch.tv/<kanaal>")
    db.event(AGENT["scout"], "geen nieuwe bronvideo meer; Jim gevraagd om een nieuwe link")


def next_planned():
    rows = _q("SELECT i.* FROM clip_items i JOIN clip_campaigns c ON c.id = i.campaign_id "
              "WHERE i.status = 'planned' AND c.active = 1 ORDER BY c.cpm_usd DESC, i.source_id DESC, i.score DESC, i.id LIMIT 1")
    return rows[0] if rows else None


def prepare_next_source() -> bool:
    """Download, transcribe and pick moments for the next queued source. False when there is nothing to do."""
    ensure_schema()
    # Sources that failed on the PyAV decoder bug (fixed 13 Dec 2026) get one new try.
    _x("UPDATE clip_sources SET status = 'queued', error = NULL WHERE status = 'failed' AND error LIKE '%metadata_errors%'")
    rows = _q("SELECT s.*, c.name AS campaign, c.rules FROM clip_sources s JOIN clip_campaigns c ON c.id = s.campaign_id "
              "WHERE s.status = 'queued' AND c.active = 1 ORDER BY c.cpm_usd DESC, s.id DESC LIMIT 1")
    for done in _q("SELECT id FROM clip_sources WHERE status = 'picked'"):
        if not _q("SELECT 1 FROM clip_items WHERE source_id = ? AND status = 'planned'", (done["id"],)):
            _x("UPDATE clip_sources SET status = 'done', updated_at = datetime('now') WHERE id = ?", (done["id"],))
    cleanup()
    if not rows:
        return False
    src = rows[0]
    folder = config.DATA / FOLDER / f"source_{src['id']}"
    try:
        db.event(AGENT["editor"], f"bronvideo ophalen ({src['campaign']})")
        video = clipsource.download(src["url"], folder, from_s=src["from_s"] or 0)
        db.event(AGENT["subs"], "uitschrijven wat er gezegd wordt")
        words = clipsource.transcribe(video, folder, progress=lambda done, total: db.event(
            AGENT["subs"], f"uitschrijven: {done} van {total} min klaar"))
        db.event(AGENT["subs"], f"ondertitels klaar ({len(words)} woorden); momenten kiezen")
        moments = pick(words, src["campaign"], src["rules"] or "")
    except costs.BudgetStop:
        raise
    except Exception as e:
        reason = str(e) if isinstance(e, clipsource.SourceError) else f"{type(e).__name__}: {str(e)[:160]}"
        _x("UPDATE clip_sources SET status = 'failed', error = ?, updated_at = datetime('now') WHERE id = ?",
           (reason[:300], src["id"]))
        db.event(AGENT["editor"], f"bron mislukt: {reason[:120]}")
        telegram.send(f"⚠️ Van de video voor '{src['campaign']}' kon ik geen clips maken: {reason}.")
        return True  # try the next source
    _always, cast = split_rules(src["rules"] or "")
    for m in moments:
        tagged = " ".join(h for h in m.get("mentions", []) if h.lower() in {c.lower() for c in cast})
        extras = json.dumps({"emphasis": m.get("emphasis", []), "labels": m.get("labels", []),
                             "punch": m.get("punch"), "reaction": m.get("reaction", "")})
        _x("INSERT INTO clip_items(source_id, campaign_id, start_s, end_s, hook, title, why, score, mentions, tags, extras) "
           "VALUES (?,?,?,?,?,?,?,?,?,?,?)", (src["id"], src["campaign_id"], m["start"], m["end"], m["hook"], m["title"],
                                              m.get("why", ""), m.get("score", 5), tagged, " ".join(m.get("tags", [])),
                                              extras))
    _x("UPDATE clip_sources SET status = 'picked', updated_at = datetime('now') WHERE id = ?", (src["id"],))
    db.event(AGENT["scout"], f"{len(moments)} momenten gekozen uit '{src['campaign']}'")
    if not moments:
        telegram.send(f"⚠️ In de video voor '{src['campaign']}' vond het team geen goede clipmomenten.")
    return True


def cleanup() -> None:
    """The server disk is small: source videos go once all their moments are used (or the source failed),
    finished clip files 7 days after Jim decided on them."""
    for s in _q("SELECT id FROM clip_sources WHERE status IN ('done', 'failed')"):
        for f in (config.DATA / FOLDER / f"source_{s['id']}").glob("source.*"):
            f.unlink(missing_ok=True)
    for c in _q("SELECT id, path FROM clip_items WHERE path IS NOT NULL AND status IN ('posted', 'submitted', 'skipped') "
                "AND rendered_at <= datetime('now', '-7 days')"):
        Path(c["path"]).unlink(missing_ok=True)
        Path(c["path"]).with_suffix(".ass").unlink(missing_ok=True)


def pick(words: list[dict], campaign: str, rules: str = "") -> list[dict]:
    """Claude chooses moments; code checks them (length, overlap, inside the transcript) and snaps them to words."""
    text = clipsource.transcript_text(words)[:120000]  # ~90 min of speech; keeps the request small
    answer = llm.ask_json("clip-scout", "clipping", context.prompt(
        "clip_pick", campaign=campaign + (f"\nCampaign rules (follow them): {rules}" if rules else ""), n=config.CLIP_MOMENTS_PER_SOURCE, min_s=int(config.CLIP_MIN_S),
        max_s=int(config.CLIP_MAX_S), transcript=text), model=config.CLIP_PICK_MODEL, max_tokens=7000,
        estimate_eur=0.08, service="clipping")
    if isinstance(answer, dict):
        answer = answer.get("clips") or answer.get("moments") or []
    return clean_moments(answer, words)


CLIP_GAP_S = 120  # two clips from one source are at least 2 minutes apart


def too_close(s1: float, e1: float, s2: float, e2: float) -> bool:
    return s1 < e2 + CLIP_GAP_S and e1 > s2 - CLIP_GAP_S


def _words(text: str) -> set:
    return {w for w in re.findall(r"[a-z0-9']+", (text or "").lower()) if len(w) > 3}


def similar(a: str, b: str) -> bool:
    """Hooks/titles that share most of their meaningful words are the same clip told twice."""
    wa, wb = _words(a), _words(b)
    return bool(wa and wb) and len(wa & wb) / min(len(wa), len(wb)) >= 0.6


def is_duplicate(item) -> bool:
    """A planned clip that is (almost) the same as one from this source Jim already got."""
    done = _q("SELECT start_s, end_s, hook, title FROM clip_items WHERE source_id = ? AND id != ? "
              "AND status NOT IN ('planned', 'failed', 'replaced')", (item["source_id"], item["id"]))
    return any(too_close(item["start_s"], item["end_s"], d["start_s"], d["end_s"]) or
               similar(f"{item['hook']} {item['title']}", f"{d['hook']} {d['title']}") for d in done)


def clean_moments(raw: list, words: list[dict]) -> list[dict]:
    out = []
    last = words[-1]["end"] if words else 0
    for m in raw if isinstance(raw, list) else []:
        try:
            s, e = float(m["start"]), float(m["end"])
        except (KeyError, TypeError, ValueError):
            continue
        s = max([w["start"] for w in words if w["start"] <= s + 0.3] or [s])  # start on a word
        ends = [w["end"] for w in words if w["end"] >= e - 0.3]
        e = min(ends) + 0.25 if ends else min(e, last)
        e = min(e, s + config.CLIP_MAX_S, last + 0.25)
        if e - s < config.CLIP_MIN_S - 2:
            continue
        if any(too_close(s, e, o["start"], o["end"]) for o in out):
            continue  # overlaps or sits right next to an earlier (better) clip: viewers see the same moment twice
        if any(similar(str(m.get("hook", "")) + " " + str(m.get("title", "")), o["hook"] + " " + o["title"]) for o in out):
            continue  # same story told twice
        hook = " ".join(str(m.get("hook", "")).split()[:16])  # tweet-like sentence, on screen the whole clip
        tags = [re.sub(r"\W", "", str(t)).lower() for t in (m.get("tags") or []) if isinstance(t, str)]
        labels = []
        for lb in m.get("labels") or []:
            try:
                at, txt = float(lb["at"]), " ".join(str(lb["text"]).strip(" *").split()[:4])
            except (KeyError, TypeError, ValueError):
                continue
            if txt and s <= at < e - 1:
                labels.append({"at": round(at, 2), "text": txt[:32]})
        try:  # the punchline: the picture zooms in there and our own reaction pops up
            punch = float(m["punch"])
            punch = round(punch, 2) if s + 1 <= punch < e - 0.5 else None
        except (KeyError, TypeError, ValueError):
            punch = None
        reaction = " ".join(str(m.get("reaction") or "").split()[:8])[:60]
        out.append({"start": round(s, 2), "end": round(e, 2), "hook": hook, "punch": punch, "reaction": reaction,
                    "title": str(m.get("title") or hook)[:90], "why": str(m.get("why", ""))[:200],
                    "score": float(m.get("score") or 5),
                    "mentions": ["@" + str(h).lstrip("@") for h in (m.get("mentions") or []) if str(h).strip()][:3],
                    "tags": list(dict.fromkeys(t for t in tags if t))[:8],
                    "emphasis": [str(w)[:20] for w in (m.get("emphasis") or []) if isinstance(w, str)][:6],
                    "labels": labels[:2]})
    return out[:config.CLIP_MOMENTS_PER_SOURCE]


# ---------- looks: each clip gets a variant, the bot learns which one gets more views ----------
LOOKS = {"cap": {"word": "1 geel woord", "phrase": "3 witte woorden"},
         "hook": {"box": "tweet-balk", "big": "grote tekst"},
         "layout": {"full": "vol scherm", "split": "gesplitst scherm"}}  # Jim 20 Dec: test the split screen
LOOK_EXPLORE = 0.3    # 3 in 10 clips try a variant that is not the winner yet
LOOK_MIN_CLIPS = 5    # until each variant has this many measured clips, simply alternate


def _look_of(extras: str | None) -> dict:
    try:
        return json.loads(extras or "{}").get("look") or {}
    except (ValueError, TypeError, AttributeError):
        return {}


def _look_rows() -> list:
    """Clips whose views mean something (on YouTube for at least 2 days), with their look and length."""
    rows = _q("SELECT extras, start_s, end_s, COALESCE(views, 0) + COALESCE(tt_views, 0) AS total FROM clip_items "
              "WHERE youtube_id IS NOT NULL AND posted_at <= datetime('now', '-2 days')")
    return [({**_look_of(r["extras"]), "len": "kort" if (r["end_s"] or 0) - (r["start_s"] or 0) <= 25 else "lang"},
             r["total"]) for r in rows]


def _median(xs: list) -> float:
    xs = sorted(xs)
    if not xs:
        return 0.0
    m = len(xs) // 2
    return float(xs[m]) if len(xs) % 2 else (xs[m - 1] + xs[m]) / 2


def look_stats() -> dict:
    """{'cap': {'word': (n, median views), ...}, 'hook': {...}, 'len': {...}}"""
    rows = _look_rows()
    return {dim: {v: (len([t for lk, t in rows if lk.get(dim) == v]), _median([t for lk, t in rows if lk.get(dim) == v]))
                  for v in variants}
            for dim, variants in {**LOOKS, "len": {"kort": "", "lang": ""}}.items()}


def choose_look(rand=random.random) -> dict:
    """Per look part: alternate until each variant has LOOK_MIN_CLIPS measured clips; then 7 in 10 the variant with
    the higher median views (YouTube + TikTok) and 3 in 10 the least-tried one, so the bot keeps learning."""
    stats, look = look_stats(), {}
    recent = [_look_of(r["extras"]) for r in _q("SELECT extras FROM clip_items WHERE rendered_at >= datetime('now', '-14 days')")]
    for dim, variants in LOOKS.items():
        counts = {v: stats[dim][v][0] for v in variants}
        if min(counts.values()) < LOOK_MIN_CLIPS or rand() < LOOK_EXPLORE:
            given = {v: sum(1 for lk in recent if lk.get(dim) == v) for v in variants}
            pool = [v for v in variants if counts[v] < LOOK_MIN_CLIPS] or list(variants)
            look[dim] = min(pool, key=lambda v: (given[v], v))
        else:
            look[dim] = max(variants, key=lambda v: (stats[dim][v][1], v))
    return look


def look_lines() -> list[str]:
    """For /clips and the lessons: which look gets the most views so far."""
    stats, out = look_stats(), []
    names = {**LOOKS, "len": {"kort": "kort (≤25 s)", "lang": "lang (>25 s)"}}
    for dim, label in (("cap", "Ondertitels"), ("hook", "Hook"), ("layout", "Beeld"), ("len", "Lengte")):
        measured = {v: nm for v, nm in stats[dim].items() if nm[0]}
        if not measured:
            continue
        parts = [f"{names[dim][v]} {nl_int(round(m))} (n={n})" for v, (n, m) in measured.items()]
        best = max(measured, key=lambda v: measured[v][1])
        out.append(f"{label}: " + " · ".join(parts) + (f" → beste: {names[dim][best]}" if len(measured) > 1 else ""))
    return out


def render_and_send(item) -> None:
    from ops.media_engine import clip as clipper
    ensure_schema()
    cta = cta_for(_q("SELECT cta FROM clip_campaigns WHERE id = ?", (item["campaign_id"],))[0][0] or "", item["id"])
    folder = config.DATA / FOLDER / f"source_{item['source_id']}"
    src = [p for p in sorted(folder.glob("source.*")) if p.suffix in (".mp4", ".mkv", ".webm", ".mov")]
    try:
        words = json.loads((folder / "words.json").read_text())
        try:
            extras = json.loads(item["extras"] or "{}")
        except (ValueError, TypeError):
            extras = {}
        if not extras.get("look"):
            extras["look"] = choose_look()
            _x("UPDATE clip_items SET extras = ? WHERE id = ?", (json.dumps(extras), item["id"]))
        out = clipper.render(src[0], item["start_s"], item["end_s"], words, item["hook"] or "",
                             folder / f"clip_{item['id']}.mp4", cta, emphasis=extras.get("emphasis", []),
                             labels=extras.get("labels", []), frame=frame_mode(), look=extras["look"],
                             punch=extras.get("punch"), reaction=extras.get("reaction") or "")
    except Exception as e:
        _x("UPDATE clip_items SET status = 'failed' WHERE id = ?", (item["id"],))
        db.event(AGENT["editor"], f"knippen mislukt: {type(e).__name__}: {str(e)[:100]}")
        return
    _x("UPDATE clip_items SET status = 'awaiting_jim', path = ?, rendered_at = ? WHERE id = ?",
       (str(out), _now(), item["id"]))
    db.event(AGENT["editor"], f"clip klaar: {item['hook'] or item['title']}")
    msg = telegram.send_video(out, card_text(item["id"]), buttons=card_buttons(item["id"]), html=True)
    card_set(item["id"], msg=msg, media=True)


# ---------- /herknip: clips that wait for Jim again in the new style (Jim, 17 Dec: cheapest = adjust, no new pick) ----------
RESTYLE_PROMPT = """These are clips from a stream for a clip channel. For each clip, give:
- "punch": the second (from the list, inside the clip) where the punchline or biggest reaction happens;
- "reaction": our own short reaction, 3-8 words, as a fan in the comments would say it, max one emoji,
  e.g. "he did NOT see that coming 💀". Add a feeling or a joke; do not repeat the hook; never pose as an expert.
Answer as a JSON array: [{"id": 12, "punch": 431.2, "reaction": "..."}]

"""


def restyle_candidates() -> list:
    """Clips that wait for Jim, of a running campaign, made before the new style (no reaction line yet)."""
    rows = _q("SELECT i.* FROM clip_items i JOIN clip_campaigns c ON c.id = i.campaign_id "
              "WHERE i.status = 'awaiting_jim' AND c.active = 1 ORDER BY i.id")
    out = []
    for r in rows:
        folder = config.DATA / FOLDER / f"source_{r['source_id']}"
        has_video = any(p.suffix in (".mp4", ".mkv", ".webm", ".mov") for p in folder.glob("source.*"))
        if has_video and (folder / "words.json").exists() and not _extras(r).get("reaction"):
            out.append(r)
    return out


def _extras(item) -> dict:
    try:
        return json.loads(item["extras"] or "{}")
    except (ValueError, TypeError):
        return {}


def shorter_window(start: float, end: float, words: list[dict]) -> tuple[float, float]:
    """Keep the end (the payoff), cut the start so the clip is at most CLIP_MAX_S, starting on a word."""
    if end - start <= config.CLIP_MAX_S:
        return start, end
    starts = [w["start"] for w in words if end - config.CLIP_MAX_S <= w["start"] < end - config.CLIP_MIN_S]
    return (round(min(starts), 2) if starts else round(end - config.CLIP_MAX_S, 2)), end


def restyle() -> str:
    """Re-cut every waiting clip: max 20 s, zoom on the punchline, our own reaction line. One small Haiku call."""
    items = restyle_candidates()
    if not items:
        return "Er wachten geen clips die nog in de oude stijl zijn."
    plans, text = [], []
    for it in items:
        words = json.loads((config.DATA / FOLDER / f"source_{it['source_id']}" / "words.json").read_text())
        s, e = shorter_window(it["start_s"], it["end_s"], words)
        inside = [w for w in words if s <= w["start"] < e]
        plans.append((it, s, e))
        text.append(f"Clip {it['id']} (hook: {it['hook']}):\n" + " ".join(f"[{w['start']:.1f}] {w['w']}" for w in inside))
    try:
        answer = llm.ask_json("clip-scout", "clipping", RESTYLE_PROMPT + "\n\n".join(text), model=config.CLIP_PICK_MODEL,
                              max_tokens=1500, estimate_eur=0.02, service="clipping")
    except costs.BudgetStop:
        raise
    except Exception as ex:
        db.event(AGENT["scout"], f"reactiezinnen mislukt: {str(ex)[:100]}")
        answer = []
    by_id = {}
    for a in answer if isinstance(answer, list) else []:
        try:
            by_id[int(a["id"])] = a
        except (KeyError, TypeError, ValueError):
            continue
    done, failed = [], []
    for it, s, e in plans:
        a, ex = by_id.get(it["id"], {}), _extras(it)
        try:
            punch = float(a.get("punch"))
            punch = punch if s + 1 <= punch < e - 0.5 else None
        except (TypeError, ValueError):
            punch = None
        ex.update(punch=round(punch if punch is not None else max(s + 1, e - 3.0), 2),
                  reaction=" ".join(str(a.get("reaction") or "").split()[:8])[:60],
                  labels=[lb for lb in ex.get("labels", []) if s <= lb.get("at", -1) < e - 1], restyled_from=it["id"])
        new = _x("INSERT INTO clip_items(source_id, campaign_id, start_s, end_s, hook, title, why, score, mentions, tags, "
                 "extras) VALUES (?,?,?,?,?,?,?,?,?,?,?)", (it["source_id"], it["campaign_id"], s, e, it["hook"], it["title"],
                                                            it["why"], it["score"], it["mentions"], it["tags"], json.dumps(ex)))
        try:
            render_and_send(_q("SELECT * FROM clip_items WHERE id = ?", (new,))[0])
        except Exception as err:  # e.g. Telegram refused the video: the old clip stays
            db.event(AGENT["editor"], f"herknip {it['id']} niet verstuurd: {str(err)[:100]}")
        if _q("SELECT status FROM clip_items WHERE id = ?", (new,))[0][0] != "awaiting_jim" or not card(new).get("msg"):
            _x("UPDATE clip_items SET status = 'failed' WHERE id = ?", (new,))
            failed.append(it["id"])
            continue  # only replace the old clip once the new one is really in Telegram
        _x("UPDATE clip_items SET status = 'replaced' WHERE id = ?", (it["id"],))
        card_set(it["id"], new=new)
        refresh_card(it["id"])
        done.append(new)
    msg = f"♻️ {len(done)} clip(s) opnieuw geknipt in de nieuwe stijl."
    if failed:
        msg += f"\n⚠️ Clip {', '.join(map(str, failed))} lukte niet opnieuw; de oude versie blijft staan."
    return msg


def restore_lost_restyles() -> int:
    """Before 17 Dec evening /herknip marked the old clip 'replaced' before the new one was made. When the new one
    failed, the clip disappeared (Jim: 'clip 21 ontbreekt'). Put such clips back, with their old card and buttons."""
    back = 0
    for r in _q("SELECT id FROM clip_items WHERE status = 'replaced'"):
        new = card(r["id"]).get("new")
        row = _q("SELECT status FROM clip_items WHERE id = ?", (new,)) if new else []
        if not row or row[0][0] == "failed" or not card(new).get("msg"):
            _x("UPDATE clip_items SET status = 'awaiting_jim' WHERE id = ?", (r["id"],))
            if new and row:
                _x("UPDATE clip_items SET status = 'failed' WHERE id = ?", (new,))
            card_set(r["id"], new=None)
            refresh_card(r["id"])
            back += 1
    if back:
        telegram.send(f"↩️ {back} clip(s) die bij /herknip verdwenen waren, staan weer klaar (in de oude stijl).")
    return back


# ---------- counting and learning ----------
def update_views(force: bool = False) -> None:
    from ops.integrations import youtube
    last = _state().get("views_at", "")
    if not force and last and dt.datetime.fromisoformat(last) > dt.datetime.now() - dt.timedelta(hours=1):
        return
    rows = _q("SELECT id, youtube_id FROM clip_items WHERE youtube_id IS NOT NULL")
    if not rows:
        return
    try:
        views = youtube.clip_views([r["youtube_id"] for r in rows])
    except Exception as e:
        db.event(AGENT["counter"], f"views ophalen mislukt: {str(e)[:100]}")
        return
    for r in rows:
        if r["youtube_id"] in views:
            _x("UPDATE clip_items SET views = ?, views_at = ? WHERE id = ?", (views[r["youtube_id"]], _now(), r["id"]))
    _save_state(views_at=dt.datetime.now().isoformat(timespec="seconds"))
    if views:
        db.event(AGENT["counter"], f"YouTube-views clips bijgewerkt: {nl_int(sum(views.values()))}")
    try:
        update_tiktok_views()
    except Exception as e:
        print("TikTok-weergaven per clip niet opgehaald:", e)
    write_lessons()


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def match_tiktok(videos: list[dict], items: list) -> dict:
    """{clip id: TikTok views}. Jim posts the drafts himself, so TikTok's video id is unknown to us: a clip is
    matched on the start of its title in the TikTok caption (the paste text begins with the title)."""
    out = {}
    for it in items:
        key = _norm(" ".join(w for w in (it["title"] or it["hook"] or "").split() if not w.startswith("#")))[:28]
        if len(key) < 8:
            continue
        hits = [v for v in videos if _norm(v.get("title") or v.get("video_description") or "").startswith(key)
                or key in _norm(v.get("video_description") or "")]
        if hits:
            out[it["id"]] = max(int(v.get("view_count") or 0) for v in hits)
    return out


def update_tiktok_views() -> None:
    from ops.integrations import tiktok
    if not linked("tiktok") or config.mock("tiktok"):
        return
    items = _q("SELECT id, title, hook FROM clip_items WHERE status IN ('posted', 'submitted')")
    if not items:
        return
    for cid, n in match_tiktok(tiktok.video_list(), items).items():
        _x("UPDATE clip_items SET tt_views = ? WHERE id = ?", (n, cid))


def write_lessons() -> None:
    """What the clip-scout learns from real numbers (read at the next pick, see context.system_for('clipping')).
    Same shape as a lesson list per staff member, so it can join a shared lessons system later."""
    rows = _q("SELECT hook, title, tags, views, COALESCE(tt_views, 0) AS tt, start_s, end_s, "
              "views + COALESCE(tt_views, 0) AS total FROM clip_items WHERE youtube_id IS NOT NULL "
              "AND posted_at <= datetime('now', '-2 days') ORDER BY total DESC")
    if len(rows) < 4:
        return
    fmt = lambda r: (f"- \"{r['hook']}\" ({round(r['end_s'] - r['start_s'])} s): {r['total']} views "
                     f"(YouTube {r['views']}, TikTok {r['tt']})" + (f", tags: {r['tags']}" if r["tags"] else ""))
    n = min(5, len(rows) // 2)
    text = (f"# Lessons for clip-scout (updated {dt.date.today().isoformat()}, {len(rows)} clips older than 2 days)\n"
            "Views = YouTube Shorts + TikTok. Repeat what the best clips have in common (kind of moment, hook wording, "
            "length, people); avoid what the weakest share.\n"
            "## Best clips\n" + "\n".join(fmt(r) for r in rows[:n]) +
            "\n## Weakest clips\n" + "\n".join(fmt(r) for r in rows[-n:]) + "\n" +
            ("## Looks (median views; the bot picks the look itself)\n" + "\n".join("- " + ln for ln in look_lines())
             + "\n" if look_lines() else ""))
    (config.DATA / "clip_lessons.md").write_text(text)


def test_over_check() -> bool:
    """After CLIP_TEST_DAYS from the first posted clip: one evaluation message, then pause until /clipsdoor."""
    st = _state()
    if st.get("evaluated"):
        return False
    first = _q("SELECT MIN(posted_at) FROM clip_items WHERE posted_at IS NOT NULL")[0][0]
    if not first or dt.datetime.fromisoformat(first) > _utcnow() - dt.timedelta(days=config.CLIP_TEST_DAYS):
        return False
    s = summary()
    telegram.send(f"📊 De clip-test van {config.CLIP_TEST_DAYS} dagen is klaar.\n"
                  f"Clips geplaatst: {s['posted']} · views: {nl_int(s['views'])} · verwachte opbrengst: {nl_eur(s['expected_eur'])}\n"
                  f"Kosten clip-afdeling deze budgetmaand: {nl_eur(s['cost_eur'])}\n\n"
                  "De afdeling pauzeert nu. Typ /clipsdoor om door te gaan, of laat het zo.")
    _save_state(evaluated=True, paused=True)
    db.event(AGENT["counter"], "testperiode klaar; evaluatie naar Jim, afdeling gepauzeerd")
    return True


def summary() -> dict:
    """For /clips and the dashboard."""
    ensure_schema()
    items = [dict(r) for r in _q("SELECT i.*, c.cpm_usd, c.name AS campaign FROM clip_items i "
                                 "JOIN clip_campaigns c ON c.id = i.campaign_id")]
    camps = [dict(r) for r in _q("SELECT * FROM clip_campaigns ORDER BY id")]
    online = [i for i in items if i["status"] in ("posted", "submitted")]
    first = min((i["posted_at"] for i in online if i["posted_at"]), default=None)
    day = (_utcnow() - dt.datetime.fromisoformat(first)).days + 1 if first else 0
    return {
        "campaigns": [{"id": c["id"], "name": c["name"], "cpm": c["cpm_usd"], "active": bool(c["active"]),
                       "clips": sum(1 for i in online if i["campaign_id"] == c["id"]),
                       "views": sum(i["views"] for i in online if i["campaign_id"] == c["id"])} for c in camps],
        "planned": sum(1 for i in items if i["status"] == "planned"),
        "waiting": sum(1 for i in items if i["status"] == "awaiting_jim"),
        "posted": len(online), "submitted": sum(1 for i in online if i["status"] == "submitted"),
        "skipped": sum(1 for i in items if i["status"] == "skipped"),
        "views": sum(i["views"] for i in online),
        "expected_eur": round(sum(eur_from_views(i["views"], i["cpm_usd"]) for i in online), 2),
        "cost_eur": round(costs.month_service_eur("clipping"), 2), "cap_eur": config.CLIP_MONTHLY_CAP_EUR,
        "test_day": min(day, config.CLIP_TEST_DAYS) if day else 0, "test_days": config.CLIP_TEST_DAYS,
        "paused": bool(_state().get("paused")), "channel_linked": not config.mock("youtube_clips"),
        "top": sorted([{"hook": i["hook"], "views": i["views"], "campaign": i["campaign"]} for i in online],
                      key=lambda x: -x["views"])[:5],
    }


SOURCE_LABEL = {"queued": "⏳ in de rij / bezig", "picked": "✂️ momenten gekozen", "done": "✅ klaar",
                "failed": "❌ mislukt"}


def source_lines() -> list[str]:
    """Where each source video stands, plus the clip team's last step (so Jim can see why no clips arrive)."""
    out = []
    for r in _q("SELECT s.id, s.status, s.error, s.updated_at, c.name FROM clip_sources s "
                "JOIN clip_campaigns c ON c.id = s.campaign_id WHERE c.active = 1 ORDER BY s.id DESC LIMIT 4"):
        line = f"🎬 Bron {r['id']} ({r['name']}): {SOURCE_LABEL.get(r['status'], r['status'])}"
        if r["status"] == "failed" and r["error"]:
            line += f" – {r['error'][:140]}"
        out.append(line)
    agents = tuple(AGENT.values())
    last = _q(f"SELECT at, message FROM events WHERE agent IN ({','.join('?' * len(agents))}) "
              "ORDER BY id DESC LIMIT 1", agents)
    if last:
        tries = _q("SELECT COUNT(*) FROM events WHERE message LIKE 'bronvideo ophalen%' AND at >= datetime('now', '-1 day')")[0][0]
        when = dt.datetime.fromisoformat(last[0]["at"]).replace(tzinfo=dt.timezone.utc).astimezone(
            ZoneInfo("Europe/Amsterdam")).strftime("%H:%M")
        out.append(f"🕒 Laatste stap ({when}): {last[0]['message'][:120]}")
        if tries > 2:
            out.append(f"⚠️ De bron is vandaag al {tries} keer opnieuw gestart; mogelijk loopt hij steeds vast.")
    return out


def status_text() -> str:
    s = summary()
    if not s["campaigns"]:
        return ("Nog geen campagnes. Doe mee aan een campagne op Whop en stuur:\n"
                "/campagne <Whop-link> <link naar de video> <$ per 1000 views>")
    lines = [f"{'✅' if c['active'] else '⏹️'} {c['id']}. {c['name']}: {c['clips']} clips, {nl_int(c['views'])} views"
             for c in s["campaigns"]]
    extra = source_lines()
    looks = look_lines()
    if looks:
        extra.append("🎨 Welke look werkt (mediaan views):\n" + "\n".join(looks))
    if s["paused"]:
        extra.append("⏸️ Gepauzeerd na de test; /clipsdoor om door te gaan.")
    if not s["channel_linked"]:
        extra.append("⚠️ Clipkanaal nog niet gekoppeld: /koppelclips")
    return ("✂️ Clip-afdeling\n" + "\n".join(lines) +
            f"\n\nOnline: {s['posted']} (ingediend {s['submitted']}) · wacht op jou: {s['waiting']} · klaar om te knippen: {s['planned']}"
            f"\nViews: {nl_int(s['views'])} · verwachte opbrengst: {nl_eur(s['expected_eur'])}" +
            f"\nKosten deze budgetmaand: {nl_eur(s['cost_eur'])} van €{s['cap_eur']:.0f}" +
            (f"\nTestdag {s['test_day']} van {s['test_days']}" if s["test_day"] else "") +
            ("\n" + "\n".join(extra) if extra else ""))
