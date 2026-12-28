"""Jim's Telegram bot. The ONLY place where Gate 3 is decided, and only by clicks from Jim's own Telegram account.

Buttons:  ✅ Goedkeuren -> approval is stored, video + shorts get a publish time on the next fixed slot.
          ❌ Afkeuren   -> stays private; Jim can send one line explaining why (stored as a learning).
Commands: /kantoor (dashboard as picture + file)  /status  /kosten  /stop (emergency stop for all paid work)  /start (resume)  /help
"""
import datetime as dt
import json
import time

from ops.integrations import telegram, tiktok_stats, youtube
from ops.workflows import config, costs, db, pinned

HELP = ("Feedback of een idee? Typ het gewoon als bericht.\n\n🌍 StrangeRoria (elke ochtend 9:00 cijfers, zondag maakdag, melding als een video online staat):\n"
        "/cijfers – de cijfers van nu\n/livetiktok – TikTok-weergaven live maken (alleen meelezen)\n/koppelbuffer <sleutel> – Buffer koppelen (cijfers en planning)\n\n🐉 Emberfall (op pauze sinds 27 dec):\n"
        "/emberfall aan – weer verder; /emberfall uit – pauze; /emberfall – stand en wat nog ingepland staat\n"
        "/emberfall <nr> – een deel nu (opnieuw) maken; je krijgt het hier met ✅ Goedkeuren / ❌ Afkeuren\n"
        "/test_emberfall_dry [nr] – gratis proefrun: script + kostenberekening, zonder beelden of stem "
        "(/test_emberfall_dry <nr> nieuw = script opnieuw laten schrijven)\n"
        "/proef_beweging [nr] – proef: één deel waarin álle scènes bewegen (± €3-5, niets wordt geüpload)\n"
        "/proef_werelden [stijlen] – proefbeelden voor de nieuwe serie met rare werelden, bv. /proef_werelden D E (± €0,07 per stijl)\n"
        "/proef_wereldshort – proefshort wereld 1 deel 1 in stijl R (± €1,30, niets wordt geüpload)\n"
        "/karakter <naam> – stuur een foto met dit bijschrift als vast referentieplaatje "
        "(rook, cinder, aldric, tomas, warden, elowen)\n"
        "/koppelemberfall – Emberfall-kanaal koppelen\n"
        "/outliers – nu zoeken welke fantasy-shorts ontploffen (gebeurt ook elke zondag 10:00; ± €0,02)\n\n"
        "📎 Clip Drop Daily (gestopt sinds 27 dec): /clipdrop aan – weer aan; /clipdrop uit – stoppen\n"
        "/campagne, /bron, /volg, /regels, /cta, /clips, /campagnestop, /plaatsalles – zoals voorheen\n"
        "/herknip – wachtende clips opnieuw knippen in de nieuwe stijl (max 20 s, inzoom, eigen reactiezin)\n"
        "/plaktekst [nr] – de TikTok-tekst los, makkelijk te kopiëren (zonder nr: clips van de laatste 2 dagen)\n"
        "/vulbeeld <link> – gameplay voor het gesplitste scherm (clip boven, gameplay onder); /vulbeeld wis = weg\n\n"
        "🏗️ Bouwpakket: /sitescan – verouderde websites van bouwbedrijven rond Eindhoven zoeken (gratis; "
        "of /sitescan <site> <site> voor je eigen lijst)\n\n"
        "Algemeen:\n/kantoor – dashboard\n/status – wat staat er klaar\n/kosten – kosten deze budgetmaand (vanaf de 21e)\n"
        "/nu – volgende stap direct starten (niet wachten op het halfuur)\n"
        "/update_server – nu meteen de nieuwste versie installeren (na jouw Bevestigen)\n"
        "/autoupdate aan|uit – automatisch bijwerken elke 10 minuten (staat aan)\n"
        "/tegoed <saldo> – Claude API-saldo doorgeven na opwaarderen\n/falsaldo <sleutel> – fal.ai-saldo op het dashboard\n"
        "/agenda – checklist bekijken; /agenda <punt> – toevoegen; /afgerond <nr> – afvinken\n\n"
        "/stop – noodstop: alle betaalde stappen stoppen direct\n/start – weer verder na een noodstop\n\n"
        "Emberfall op TikTok: als een deel live gaat, krijg je de video hier met de tekst om zelf te plaatsen.\nMade or Broke, de TikTok-koppeling en Instagram staan uit (16 dec).")
OLD_HELP = ("Feedback of een idee? Typ het gewoon als bericht; het team leest mee.\n\nCommando's:\n/kantoor – kijk in het AI-kantoor (dashboard)\n/status – wat staat er klaar\n/kosten – kosten deze budgetmaand (vanaf de 21e)\n"
        "/thumbs – thumbnail-opties van de wachtende video opnieuw tonen\n"
        "/overmaken – wachtende video opnieuw maken met nieuwe stem en muziek\n"
        "/nu – volgende productiestap direct starten (niet wachten op het halfuur)\n"
        "/pauze – Made or Broke op pauze (geen nieuwe video's); /hervat – weer starten\n"
        "/emberfall <nr> – Emberfall-deel maken (komt terug met 🚀 om in te plannen)\n"
        "/koppelemberfall en /koppeltiktok emberfall – Emberfall-kanaal en -TikTok koppelen\n"
        "/nieuweshorts – wachtende video opnieuw monteren met de shorts in de nieuwe stijl\n"
        "/opnieuw – mislukte video opnieuw proberen vanaf waar hij stopte\n"
        "/inkomsten <bedrag> – YouTube-inkomsten van deze maand doorgeven\n"
        "/lessen – wat elke medewerker geleerd heeft (trainingsronde, elke week)\n"
        "/agenda – checklist bekijken; /agenda <punt> – toevoegen; /afgerond <nr> – afvinken\n"
        "\nClip-afdeling (apart clipkanaal):\n/campagne <campagnelink> <video-link> <$ per 1000> – nieuwe campagne\n"
        "/bron <nr> <link> [vanaf u:mm:ss] – extra video voor een campagne (vanaf = alleen dat stuk gebruiken)\n/volg <nr> <kanaal> – bot pakt zelf de nieuwste stream als de clips op zijn (bv. /volg 4 twitch.tv/lacy)\n/regels <nr> <tekst> – regels van de campagne (hashtags e.d.)\n/cta <nr> <tekst> – oproep in beeld aan het eind van elke clip (meerdere: zet | ertussen)\n/clips – stand van de clips\n"
        "/campagnestop <nr> – campagne stoppen\n/koppelclips – clipkanaal koppelen\n/clipstijl – banner, beschrijving en logo voor het clipkanaal\n/koppelinsta <token> – Instagram-clipaccount koppelen\n/insta – laatste clip opnieuw naar Instagram\n/weergaven tiktok <aantal> instagram <aantal> – totaal weergaven doorgeven voor het dashboard\n/tiktok – waar is de laatste clip op TikTok? (/tiktok alles = alle clips van de laatste 3 dagen nalopen en zo nodig opnieuw sturen)\n/tiktokapp <key> <secret> en /koppeltiktok – TikTok koppelen\n/plaatsalles – alle wachtende clips in één keer plaatsen\n/clipbeeld vol|breed – clips vullen het scherm of tonen het hele beeld\n/ytcookies – stuur cookies.txt met dit bijschrift als YouTube de server blokkeert\n/clipsdoor – doorgaan na de test\n/falsaldo <sleutel> – fal.ai-saldo op het dashboard (alleen-lezen sleutel)\n/tegoed <saldo> – Claude API-saldo doorgeven na opwaarderen (dan zie je hoelang het nog meegaat)\n\n"
        "/stop – noodstop: alle betaalde stappen stoppen direct\n/start – weer verder na een noodstop")  # Made or Broke + clipping era (kept for when they are switched back on)

# Commands of switched-off branches (Jim, 16 Dec 2026): answered with one line, nothing runs, nothing costs money.
MOB_COMMANDS = ("/thumbs", "/overmaken", "/pauze", "/hervat", "/nieuweshorts", "/opnieuw", "/inkomsten", "/lessen")
CLIP_COMMANDS = ("/campagne", "/cta", "/regels", "/volg", "/bron", "/plaatsalles", "/clipbeeld", "/clipsdoor",
                 "/clipstijl", "/clips", "/koppelclips", "/weergaven", "/ytcookies", "/herknip", "/plaktekst",
                 "/vulbeeld")
SOCIAL_COMMANDS = ("/insta", "/koppelinsta", "/tiktokapp", "/koppeltiktok", "/tiktok")


def switched_off(text: str) -> str | None:
    """One line for a command of a branch that is switched off, else None."""
    cmd = text.split()[0].split("@")[0].lower() if text.startswith("/") else ""
    if not config.MOB_ENABLED and cmd in MOB_COMMANDS:
        return "⏹️ Made or Broke staat uit (sinds 16 dec). Dit commando doet niets meer."
    if not config.clipping_on() and cmd in CLIP_COMMANDS:
        return "⏹️ Clip Drop Daily staat uit. Weer aanzetten: /clipdrop aan."
    if not config.SOCIAL_ENABLED and cmd in SOCIAL_COMMANDS:
        return "⏹️ TikTok en Instagram staan uit (sinds 16 dec gaat Emberfall alleen naar YouTube Shorts)."
    return None


PENDING_NOTE = config.DATA / "pending_note.json"


def next_slot(after: dt.datetime) -> dt.datetime:
    """Next free long-form slot (PUBLISH_DAYS at PUBLISH_HOUR_UTC), skipping slots already taken."""
    with db.connect() as con:
        taken = {r[0] for r in con.execute("SELECT publish_at FROM videos WHERE publish_at IS NOT NULL")}
    day = after.replace(hour=config.PUBLISH_HOUR_UTC, minute=0, second=0, microsecond=0)
    for _ in range(60):
        if day > after + dt.timedelta(hours=2) and day.weekday() in config.PUBLISH_DAYS \
                and day.strftime("%Y-%m-%dT%H:%M:%SZ") not in taken:
            return day
        day += dt.timedelta(days=1)
    return after + dt.timedelta(days=1)


def today_slot(now: dt.datetime) -> dt.datetime:
    """'Vandaag live' (Jim, 11 Dec 2026): the next full hour at least 45 minutes from now."""
    slot = (now + dt.timedelta(minutes=45)).replace(minute=0, second=0, microsecond=0) + dt.timedelta(hours=1)
    return slot


def approve(video_id: str, today: bool = False) -> str:
    v = db.video(video_id)
    if not v or v["status"] != "awaiting_gate3":
        return "Deze video wacht niet (meer) op goedkeuring."
    db.record_jim_approval(video_id, "approved")
    db.set_status(video_id, "video_approved")
    now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    slot = today_slot(now) if today else next_slot(now)
    at = slot.strftime("%Y-%m-%dT%H:%M:%SZ")
    ids = json.loads((config.DATA / video_id / "final" / "youtube.json").read_text())
    youtube.set_public(ids["main"], at)
    for i, sid in enumerate(ids.get("shorts", []), 1):  # older packages: shorts were already on YouTube
        if sid:
            youtube.set_public(sid, (slot + dt.timedelta(days=i, hours=-2)).strftime("%Y-%m-%dT%H:%M:%SZ"))
    from ops.workflows import wf5_gate3
    left = wf5_gate3.upload_shorts(video_id, slot) if not ids.get("shorts") else 0
    db.set_status(video_id, "published", publish_at=at)
    db.event("general-manager", f"Jim keurde goed; ingepland op {at}", video_id)
    err = youtube.add_to_series_playlist(ids["main"])
    if err:
        db.event("general-manager", f"afspeellijst niet bijgewerkt: {err}", video_id)
    from zoneinfo import ZoneInfo
    local = slot.replace(tzinfo=dt.timezone.utc).astimezone(ZoneInfo("Europe/Amsterdam")).strftime("%d-%m om %H:%M")
    extra = " De shorts volgen zodra YouTube weer uploads toelaat." if left else ""
    return f"✅ Goedgekeurd. Video gaat live op {local} (NL-tijd); shorts de dagen erna.{extra}"


def reject(video_id: str) -> str:
    v = db.video(video_id)
    if not v or v["status"] != "awaiting_gate3":
        return "Deze video wacht niet (meer) op goedkeuring."
    db.record_jim_approval(video_id, "rejected")
    db.set_status(video_id, "rejected")
    PENDING_NOTE.write_text(json.dumps({"video_id": video_id, "at": time.time()}))
    db.event("general-manager", "Jim keurde af; video blijft privé", video_id)
    return "❌ Afgekeurd, de video blijft privé. Wil je in één zin zeggen waarom? Dan leert het team ervan."


def save_note(text: str) -> str | None:
    if not PENDING_NOTE.exists():
        return None
    info = json.loads(PENDING_NOTE.read_text())
    PENDING_NOTE.unlink()
    if time.time() - info["at"] > 3600:
        return None
    with db.connect() as con:
        con.execute("UPDATE approvals SET note = ? WHERE id = (SELECT MAX(id) FROM approvals WHERE video_id = ?)",
                    (text, info["video_id"]))
    entry = (f"\n## {dt.date.today().isoformat()} — Gate 3 rejected: {info['video_id']}\n"
             f"- Source: Jim (Telegram)\n- Observation: {text}\n- Proposal: team to discuss in next Gate 2 round\n"
             f"- Confidence: confirmed by Jim\n- Status: proposed\n")
    with open(config.LIVE_LEARNINGS, "a") as f:
        f.write(entry)
    return "Dank je, opgeslagen als les voor het team."


def save_feedback(text: str) -> str:
    """Any free text from Jim (or /feedback ...) becomes feedback the team reads at every research, script and
    deliberation step."""
    config.DATA.mkdir(parents=True, exist_ok=True)
    with open(config.LIVE_LEARNINGS, "a") as f:
        f.write(f"\n## {dt.date.today().isoformat()} — Feedback from Jim (Telegram)\n- {text.strip()}\n")
    db.event("general-manager", f"feedback van Jim: {text.strip()[:80]}")
    return "📝 Dank je! Je feedback is doorgegeven aan het team; ze nemen het mee bij de volgende video's."


def status_text() -> str:
    rows = db.videos()
    if not rows:
        return "Nog geen video's."
    lines = [f"• {r['title'][:50]} – {r['status']}" + (f" ({r['publish_at']})" if r["publish_at"] else "")
             for r in rows[-10:]]
    stop = "\n⛔ Noodstop staat AAN." if config.STOP_FLAG.exists() else ""
    return "Laatste video's:\n" + "\n".join(lines) + stop


def costs_text() -> str:
    where, args = costs.in_budget_month()
    with db.connect() as con:
        per = con.execute(f"SELECT service, ROUND(SUM(cost_eur_incl_vat),2) FROM costs WHERE {where} GROUP BY service",
                          args).fetchall()
    p = config.budget_period()
    fixed = "\n".join(f"• {k}: €{v:.2f} (vast)" for k, v in config.FIXED_MONTHLY_EUR.items())
    var = "\n".join(f"• {s}: €{c:.2f}" for s, c in per) or "• nog niets"
    return (f"Kosten deze budgetmaand ({p['first'].day}-{p['first'].month} t/m {p['last'].day}-{p['last'].month}, incl. btw)\n{fixed}\n{var}\n"
            f"Totaal: €{costs.month_total_eur():.2f} van max €{costs.hard_stop_eur():.2f}"
            f" (€{config.MONTHLY_HARD_STOP_EUR:.0f} + buffer €{costs.buffer_eur()['eur']:.2f}, nooit boven €{config.MONTHLY_BUDGET_EUR:.0f})")


def send_office() -> None:
    """Builds the dashboard and sends it: a picture for the phone plus the full page for the Mac."""
    from ops.dashboard import build as dashboard
    data = dashboard.build([], config.DB_PATH)
    for a in data["activity"]:
        a["at"] = dashboard.norm_time(a["at"])
    html = dashboard.render(data, config.DATA / "dashboard" / "index.html")
    png = config.DATA / "dashboard" / "kantoor.png"
    text = dashboard.summary(data)
    static = config.DATA / "dashboard" / "kantoor.html"
    if dashboard.screenshot(html, png, static=static):
        telegram.send_photo(png, text)
        html = static  # zonder JavaScript: toont ook goed in het voorbeeldvenster van Telegram
    else:
        telegram.send(text)
    telegram.send_document(html, "Volledig dashboard: open dit bestand op je Mac (in Safari kun je eroverheen bewegen).")


def link_clips_start() -> str:
    """Link the separate clip channel from the phone (no Terminal)."""
    from ops.integrations import youtube
    try:
        url = youtube.clips_auth_url()
    except Exception as e:
        return f"Koppelen kan nu niet starten: {str(e)[:200]}"
    return ("🔗 Clipkanaal koppelen:\n1. Open deze link en log in met het Google-account van het clipkanaal.\n"
            "2. Kies het CLIPKANAAL (niet Made or Broke) en geef toestemming.\n"
            "3. Je komt op een pagina die niet laadt (localhost). Dat is goed: kopieer het hele adres uit de "
            "adresbalk en plak het hier als bericht.\n\n" + url)


def clips_branding() -> str:
    """Banner, description and keywords on the clip channel; the logo goes to Jim (YouTube has no API for it)."""
    from ops.integrations import youtube_branding
    if config.mock("youtube_clips") and not config.FORCE_MOCK:
        return "Het clipkanaal is nog niet gekoppeld. Stuur eerst /koppelclips."
    try:
        youtube_branding.apply_clips()
    except Exception as e:
        return f"Huisstijl zetten lukte niet: {str(e)[:200]}"
    telegram.send_document(youtube_branding.BRAND_CLIPS / "logo.png",
                           "Logo voor Clip Drop Daily. Zet dit zelf als profielfoto: YouTube Studio → Aanpassen → Branding → Foto.")
    return "🎨 Banner, beschrijving en trefwoorden staan op het clipkanaal. Het logo heb ik hierboven gestuurd."


def link_instagram(text: str) -> str:
    from ops.integrations import instagram
    token = text.strip()
    if len(token.split()[0] if token else "") < 30:
        return ("Gebruik: /koppelinsta <token>. De token maak je in het Meta-ontwikkelaarsdashboard: "
                "Instagram → API-instellingen → 'Token genereren' bij het clipaccount. Zie docs/CLIPPING.md.")
    try:
        name = instagram.link(token)
    except Exception as e:
        return f"Instagram koppelen lukte niet: {str(e)[:200]}"
    db.event("clip-counter", f"Instagram gekoppeld: @{name}")
    return (f"✅ Instagram @{name} is gekoppeld. Clips die je met 🚀 goedkeurt komen er ook als Reel en story op.\n"
            "Verwijder je bericht met de token gerust uit de chat.")


def live_tiktok_start() -> str:
    """/livetiktok: read StrangeRoria's views straight from TikTok (read only, Jim 28 Dec)."""
    if not tiktok_stats.app_ready():
        return "De TikTok-app staat nog niet op de server. Zeg het tegen Claude, dan zoeken we het samen uit."
    return ("🎵 TikTok live maken (alleen meelezen, de bot kan niets plaatsen):\n"
            "1. Open de link hieronder en log in met strangeroria.\n2. Geef toestemming.\n"
            "3. Je komt op een lege pagina. Kopieer het hele adres uit de adresbalk en plak het hier.\n\n"
            + tiktok_stats.auth_url())


def live_tiktok_finish(pasted: str) -> str:
    try:
        name = tiktok_stats.finish(pasted)
    except Exception as e:
        return f"⚠️ TikTok koppelen lukte niet: {str(e)[:200]}\nProbeer het opnieuw met /livetiktok."
    return f"✅ TikTok '{name}' is gekoppeld. Stuur /cijfers voor de live stand."


def link_tiktok_start() -> str:
    from ops.integrations import tiktok
    from pathlib import Path
    if not Path(config.TIKTOK_APP_FILE).exists():
        return "Stuur eerst /tiktokapp <client key> <client secret> (uit je TikTok-ontwikkelaarsapp)."
    return ("🔗 TikTok koppelen:\n1. Open deze link en log in met het TikTok-clipaccount.\n2. Geef toestemming.\n"
            "3. Je komt op een lege pagina. Kopieer het hele adres uit de adresbalk en plak het hier.\n\n" + tiktok.auth_url())


def link_tiktok_finish(pasted: str) -> str:
    from ops.integrations import tiktok
    try:
        name = tiktok.auth_finish(pasted)
    except Exception as e:
        return f"TikTok koppelen lukte niet: {str(e)[:200]}\nProbeer opnieuw met /koppeltiktok."
    db.event("clip-counter", f"TikTok gekoppeld: {name}")
    what = "Emberfall-delen" if "emberfall" in name.lower() else "Goedgekeurde clips"
    return f"✅ TikTok '{name}' is gekoppeld. {what} komen als concept in je TikTok-app."


def link_clips_finish(pasted: str) -> str:
    from ops.integrations import youtube
    try:
        name = youtube.clips_auth_finish(pasted)
    except Exception as e:
        return f"Koppelen lukte niet: {str(e)[:200]}\nProbeer opnieuw met /koppelclips."
    db.event("clip-counter", f"clipkanaal gekoppeld: {name}")
    return f"✅ Clipkanaal '{name}' is gekoppeld. Clips die je met 🚀 goedkeurt komen daarop."


def post_clip(item: int) -> bool:
    """Jim's 🚀 for one clip: YouTube, then TikTok draft and Instagram; the clip card shows the outcome."""
    from ops.workflows import clipping
    clipping.card_set(item, note="")
    msg = clipping.post(item)
    if not msg.startswith("🚀"):
        clipping.card_set(item, note=msg[:200])
        if not clipping.refresh_card(item):
            telegram.send(msg)
        return False
    on_card = clipping.refresh_card(item)
    extra = clipping.post_social(item, on_change=lambda: clipping.refresh_card(item))
    if not on_card:  # no card to edit (e.g. test or very old message): send the old way
        telegram.send(msg, buttons=[[("✅ Ingediend", f"cl:sub:{item}")]])
        if extra:
            telegram.send(extra)
    return True


def post_all_clips() -> str:
    """'🚀 Alles plaatsen' (pinned message) or /plaatsalles: every clip that waits for Jim, one after the other."""
    from ops.workflows import clipping
    ids = clipping.waiting_ids()
    if not ids:
        return "Er wachten geen clips op jou."
    ok = sum(1 for i in ids if post_clip(i))
    pinned.refresh()
    if ok == len(ids):
        return f"🚀 {ok} clips geplaatst. Bij elke clip staat de plaktekst voor TikTok en de link om in te dienen."
    return f"🚀 {ok} van {len(ids)} clips geplaatst; bij de andere staat op het kaartje wat er misging."


CHARACTER_NAMES = ("rook", "cinder", "aldric", "tomas", "warden", "elowen")


def _background(arg: str, part: int) -> None:
    """Emberfall work takes minutes: run it next to the bot (its messages come back by themselves)."""
    import subprocess
    import sys
    log = open(config.DATA / "emberfall-pilot.log", "a")
    subprocess.Popen([sys.executable, "-m", "ops.experiments.emberfall_pilot", arg, str(part)], cwd=config.ROOT,
                     start_new_session=True, stdout=log, stderr=log)


def start_dry_run(rest: str) -> str:
    """/test_emberfall_dry [nr] [nieuw]: script + cost estimate, no fal.ai and no ElevenLabs."""
    from ops.experiments.emberfall_story import has_script
    from ops.workflows import emberfall
    words = rest.lower().split()
    part = next((int(w) for w in words if w.isdigit()), 0) or emberfall.next_part(emberfall.load())
    new = "nieuw" in words
    _background("dry-new" if new else "dry", part)
    if new or not has_script(part):
        return (f"🧪 Proefrun Part {part}: Claude schrijft het script (± €0,05-0,15, verder niets betaald). "
                "Over ± 1-2 minuten krijg je het script en de kostenberekening.")
    return f"🧪 Proefrun Part {part}: het script bestaat al. Je krijgt het zo met de kostenberekening (gratis)."


def start_motion_proef(rest: str) -> str:
    """/proef_beweging [nr]: one part with every shot moving (Jim 19 Dec), as a proef next to the normal version."""
    from ops.experiments import emberfall_motion
    from ops.experiments.emberfall_story import has_script
    part = next((int(w) for w in rest.split() if w.isdigit()), 0) or emberfall_motion.default_part()
    if not has_script(part):
        return (f"Part {part} heeft nog geen script. Stuur eerst /test_emberfall_dry {part} (gratis) of kies een deel "
                "dat al gemaakt is, bijvoorbeeld /proef_beweging 2.")
    est = emberfall_motion.estimate(part)
    _background("motion", part)
    return (f"🧪 Proef volledig bewegend: Part {part}. Elke scène wordt echte video (± €{est:.2f}, harde grens "
            f"€{config.EMBERFALL_PROEF_CAP_EUR:.0f}). Duurt ± 20-60 min. Je krijgt hem hier; er wordt niets geüpload.")


def save_character(msg: dict) -> str:
    """/karakter <naam> with a photo: Jim's fixed reference picture for that character (data/characters/)."""
    words = (msg.get("caption") or "").split()
    name = words[1].lower() if len(words) > 1 else ""
    if name not in CHARACTER_NAMES:
        return "Welk personage is dit? Zet in het bijschrift: /karakter <naam>. Namen: " + ", ".join(CHARACTER_NAMES) + "."
    file_id = (msg["photo"][-1]["file_id"] if msg.get("photo") else msg["document"]["file_id"])
    folder = config.DATA / "characters"
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob(f"{name}.*"):
        old.unlink()
    ext = ".png" if (msg.get("document") or {}).get("mime_type") == "image/png" else ".jpg"
    telegram.download_file(file_id, folder / f"{name}{ext}")
    db.event("editor", f"referentieplaatje {name} ontvangen")
    return (f"✅ Referentieplaatje voor {name} opgeslagen. Vanaf het volgende deel gebruikt Emberfall dit plaatje "
            "voor elke scène met dit personage. (Al gemaakte beelden blijven zoals ze zijn.)")


def clipdrop_switch(rest: str) -> str:
    """/clipdrop aan|uit: Clip Drop Daily on or off (off by default since 27 Dec). Clips go to YouTube after 🚀;
    TikTok and Instagram stay off (SOCIAL_ENABLED), so Jim posts those himself with the text from the card."""
    word = rest.strip().lower()
    if word == "aan":
        config.CLIPPING_ON_FLAG.parent.mkdir(parents=True, exist_ok=True)
        config.CLIPPING_ON_FLAG.touch()
        return ("▶️ Clip Drop Daily staat aan. Elke 20 minuten kijkt de server of er clips gemaakt kunnen worden "
                "(max €5 per maand). Clips gaan na jouw 🚀 naar YouTube; TikTok en Instagram plaats je zelf."
                + ("" if config.CLIPPING_ENABLED else "\n⚠️ Let op: CLIPPING_ENABLED=0 in .env houdt hem toch uit."))
    if word == "uit":
        config.CLIPPING_ON_FLAG.unlink(missing_ok=True)
        return "⏹️ Clip Drop Daily staat uit. /clipdrop aan om hem weer aan te zetten."
    return (f"Clip Drop Daily staat nu {'AAN' if config.clipping_on() else 'UIT'}. "
            "Stuur /clipdrop aan of /clipdrop uit.")


def autoupdate_switch(rest: str) -> str:
    """/autoupdate aan|uit (Jim, 17 Dec: on). Off = only /update_server + Bevestigen installs a new version."""
    word = rest.strip().lower()
    if word == "uit":
        config.AUTOUPDATE_OFF_FLAG.parent.mkdir(parents=True, exist_ok=True)
        config.AUTOUPDATE_OFF_FLAG.touch()
        return "⏸️ Automatisch bijwerken staat UIT. Een nieuwe versie komt er alleen op met /update_server."
    if word == "aan":
        config.AUTOUPDATE_OFF_FLAG.unlink(missing_ok=True)
        return ("▶️ Automatisch bijwerken staat AAN: elke 10 minuten kijkt de server of er een nieuwe versie is "
                "en installeert die als de tests slagen.")
    return (f"Automatisch bijwerken staat {'UIT' if config.AUTOUPDATE_OFF_FLAG.exists() else 'AAN'}. "
            "Stuur /autoupdate aan of /autoupdate uit.")


def update_question() -> str:
    """/update_server: what is new on GitHub (main) compared with what runs here."""
    import subprocess
    try:
        subprocess.run(["git", "fetch", "-q", "origin", "main"], cwd=config.ROOT, timeout=60, check=True)
        log = subprocess.run(["git", "log", "--format=• %s", "HEAD..origin/main"], cwd=config.ROOT, timeout=30,
                             capture_output=True, text=True, check=True).stdout.strip()
    except Exception as e:
        return (f"Ik kon GitHub nu niet bekijken ({str(e)[:120]}). Wil je toch een update proberen? "
                "Tik op Bevestigen.")
    if not log:
        return "De server draait al de nieuwste versie. Bijwerken is niet nodig (Bevestigen kan wel, dan gebeurt er niets)."
    lines = log.splitlines()
    more = f"\n… en nog {len(lines) - 8} wijziging(en)" if len(lines) > 8 else ""
    return ("🔄 Nieuwe versie op GitHub:\n" + "\n".join(lines[:8]) + more +
            "\n\nInstalleren? De server test de nieuwe versie eerst; slaagt de test niet, dan blijft alles zoals het "
            "is. Een deel dat nu gemaakt wordt, maakt hij eerst af.")


def confirm_update() -> str:
    """Jim tapped Bevestigen: drop the request file; the server's update service (root) sees it and updates once."""
    config.UPDATE_REQUEST_FLAG.parent.mkdir(parents=True, exist_ok=True)
    config.UPDATE_REQUEST_FLAG.write_text(dt.datetime.now(dt.timezone.utc).isoformat())
    return ("⏳ Update aangevraagd. De server test de nieuwe versie en installeert hem binnen een paar minuten "
            "(wacht als er net iets gemaakt wordt). Je krijgt bericht als het klaar is.")


def handle(update: dict) -> None:
    if not telegram.is_owner(update):
        return  # strangers get no answer at all
    if "callback_query" in update:
        q = update["callback_query"]
        kind, decision, video_id = (q.get("data", "") + "::").split(":")[:3]
        if kind == "up":  # /update_server: only Jim's ✅ Bevestigen asks the server to update itself
            telegram.answer_callback(q["id"], "Oké")
            telegram.send(confirm_update() if decision == "ok" else "Geen update. Alles blijft zoals het is.")
            return
        if kind == "cf":  # 🔄 under StrangeRoria's numbers
            from ops.workflows import morning
            telegram.answer_callback(q["id"], "Cijfers ophalen…")
            morning.refresh((q.get("message") or {}).get("message_id"))
            return
        off = ((kind in ("th", "g3") and not config.MOB_ENABLED) or (kind == "cl" and not config.clipping_on()))
        if off:
            telegram.answer_callback(q["id"], "Dit onderdeel staat uit.")
            return
        if kind == "th":
            from ops.integrations import youtube
            v = db.video(video_id)
            path = config.DATA / video_id / "final" / f"thumb_{decision}.jpg"
            err = youtube.set_thumbnail(v["youtube_id"], path) if v and v["youtube_id"] and path.exists() else "video niet gevonden"
            if not err:
                from ops.workflows import thumb_test
                thumb_test.record_jim_choice(video_id, int(decision))
            msg = (f"🖼️ Thumbnail {decision} staat nu op de video." if not err else
                   f"Thumbnail kon niet gezet worden: {err}\nTip: eigen thumbnails werken pas na telefoonverificatie: https://www.youtube.com/verify")
            telegram.answer_callback(q["id"], msg[:190])
            telegram.send(msg)
            return
        if kind == "cl":
            from ops.workflows import clipping
            item = int(video_id or 0)
            m = q.get("message") or {}
            if m.get("message_id") and decision != "all":  # the message with the button becomes this clip's card
                clipping.card_set(item, msg=m["message_id"], media=bool(m.get("video") or m.get("photo")))
            if decision == "ok":
                telegram.answer_callback(q["id"], "Bezig met plaatsen…")
                post_clip(item)
            elif decision == "all":
                telegram.answer_callback(q["id"], "Bezig met alles plaatsen…")
                telegram.send(post_all_clips())
            else:
                msg = clipping.skip(item) if decision == "no" else clipping.submitted(item) if decision == "sub" else "?"
                telegram.answer_callback(q["id"], msg[:190])
                if not clipping.refresh_card(item):
                    telegram.send(msg)
            pinned.refresh()
            return
        if kind == "ef":
            from ops.workflows import emberfall
            n = int(video_id or 0)
            telegram.answer_callback(q["id"], "Bezig…")
            try:
                msg = emberfall.approve(n) if decision == "ok" else emberfall.reject(n)
            except Exception as e:
                msg = f"⚠️ Inplannen lukte niet: {str(e)[:200]}. Tik later nog eens op ✅."
            telegram.send(msg)
            return
        if kind == "g3":
            msg = (approve(video_id) if decision == "ok" else approve(video_id, today=True) if decision == "today"
                   else reject(video_id) if decision == "no" else "?")
            telegram.answer_callback(q["id"], msg[:190])
            telegram.send(msg)
        return
    msg = update.get("message") or {}
    if msg.get("photo") and (msg.get("caption") or "").strip().lower().startswith("/karakter"):
        telegram.send(save_character(msg))
        return
    doc = msg.get("document")
    if doc and (doc.get("mime_type") or "").startswith("image/") \
            and (msg.get("caption") or "").strip().lower().startswith("/karakter"):
        telegram.send(save_character(msg))
        return
    if doc and not config.clipping_on() and ("cookies" in ((msg.get("caption") or "") + (doc.get("file_name") or "")).lower()):
        telegram.send("⏹️ De clip-afdeling staat uit; cookies zijn niet meer nodig.")
        return
    if doc and "ytcookies" in ((update["message"].get("caption") or "") + (doc.get("file_name") or "")).lower() \
            or doc and (doc.get("file_name") or "").lower().endswith("cookies.txt"):
        from ops.workflows import clipping
        tmp = config.DATA / "ytcookies_upload.txt"
        try:
            telegram.download_file(doc["file_id"], tmp)
            telegram.send(clipping.save_youtube_cookies(tmp.read_bytes()))
        finally:
            tmp.unlink(missing_ok=True)
        return
    text = (update.get("message", {}).get("text") or "").strip()
    off = switched_off(text)
    if off:
        telegram.send(off)
    elif text.startswith("/update_server"):
        telegram.send(update_question(), buttons=[[("✅ Bevestigen", "up:ok:"), ("Annuleren", "up:no:")]])
    elif text.startswith("/test_emberfall_dry"):
        telegram.send(start_dry_run(text[len("/test_emberfall_dry"):]))
    elif text.startswith("/proef_beweging"):
        telegram.send(start_motion_proef(text[len("/proef_beweging"):]))
    elif text.startswith("/proef_wereldshort"):
        import subprocess
        import sys
        log = open(config.DATA / "oddworlds-short.log", "a")
        subprocess.Popen([sys.executable, "-m", "ops.experiments.oddworlds_short"], cwd=config.ROOT,
                         start_new_session=True, stdout=log, stderr=log)
        telegram.send("🌍 Ik maak de proefshort van wereld 1, deel 1 in stijl R (± €1,30, grens €3). "
                      "Duurt ± 10-20 minuten. Er wordt niets geüpload.")
    elif text.startswith("/proef_werelden"):
        import subprocess
        import sys
        log = open(config.DATA / "oddworlds-style.log", "a")
        styles = [w.upper() for w in text.split()[1:] if len(w) == 1 and w.isalpha()]
        subprocess.Popen([sys.executable, "-m", "ops.experiments.oddworlds_style", *styles], cwd=config.ROOT,
                         start_new_session=True, stdout=log, stderr=log)
        n = 2 * len(styles) if styles else 10
        telegram.send(f"🌍 Ik maak {n} proefbeelden voor de nieuwe serie (al gemaakte beelden zijn gratis). "
                      "Over ± 2 minuten staan ze hier.")
    elif text.startswith("/outliers"):
        import subprocess
        import sys
        subprocess.Popen([sys.executable, "-m", "ops.run", "outliers"], cwd=config.ROOT, start_new_session=True)
        telegram.send("🔎 Ik zoek welke fantasy- en verhaalshorts nu ontploffen. Over ± 1 minuut krijg je de lijst.")
    elif text.startswith("/sitescan"):
        import subprocess
        import sys
        urls = [u for u in text.split()[1:] if "." in u][:50]
        subprocess.Popen([sys.executable, "-m", "ops.run", "sitescan", *urls], cwd=config.ROOT, start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        telegram.send("🏗️ Ik bekijk " + (f"{len(urls)} site(s)" if urls else "de websites van bouwbedrijven rond Eindhoven")
                      + ". Dat duurt " + ("± 1 minuut" if urls else "± 10-20 minuten") + "; je krijgt de lijst hier. "
                      "Er wordt niemand gemaild.")
    elif text.startswith("/autoupdate"):
        telegram.send(autoupdate_switch(text[len("/autoupdate"):]))
    elif text.startswith("/clipdrop"):
        telegram.send(clipdrop_switch(text[len("/clipdrop"):]))
    elif text.startswith("/karakter"):
        telegram.send("Stuur een foto (of afbeeldingsbestand) met als bijschrift /karakter <naam>, bijvoorbeeld "
                      "/karakter cinder. Namen: " + ", ".join(CHARACTER_NAMES) + ".")
    elif text.startswith("/stop"):
        config.STOP_FLAG.parent.mkdir(parents=True, exist_ok=True)
        config.STOP_FLAG.touch()
        telegram.send("⛔ Noodstop aan. Er worden geen betaalde stappen meer gezet. /start om verder te gaan.")
    elif text.startswith("/start"):
        config.STOP_FLAG.unlink(missing_ok=True)
        telegram.send("▶️ Het team werkt weer.\n\n" + HELP)
    elif text.startswith("/nu"):
        import subprocess
        import sys
        subprocess.Popen([sys.executable, "-m", "ops.run", "tick"], cwd=config.ROOT, start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        telegram.send("▶️ Ik zet nu direct de volgende stap (niet wachten op de ronde van elk half uur). "
                      "Montage duurt ± 30-45 min; je krijgt bericht zodra er iets voor je klaarstaat.")
    elif text.startswith("/pauze"):
        config.MOB_ACTIVE_FLAG.unlink(missing_ok=True)
        telegram.send("⏸️ Made or Broke staat op pauze: het team begint geen nieuwe video's. Wat al in productie is "
                      "of ingepland staat, gaat gewoon door. /hervat om weer te starten.")
    elif text.startswith("/hervat"):
        config.MOB_ACTIVE_FLAG.parent.mkdir(parents=True, exist_ok=True)
        config.MOB_ACTIVE_FLAG.touch()
        telegram.send("▶️ Made or Broke loopt weer: het team maakt nieuwe video's.")
    elif text.startswith("/emberfall"):
        from ops.workflows import emberfall
        words = text.lower().split()[1:]
        if not words or words[0] in ("aan", "uit"):
            telegram.send(emberfall.switch(words[0] if words else ""))
            return
        if not config.emberfall_on():
            telegram.send("⏸️ Emberfall staat op pauze, dus ik maak dit deel niet. Weer verder: /emberfall aan.")
            return
        part = next((int(w) for w in words if w.isdigit()), 0) or emberfall.next_part(emberfall.load())
        if part in emberfall.MANUAL:
            telegram.send(f"Part {part} staat al online. Kies een later deel, bijvoorbeeld /emberfall {part + 1}.")
            return
        if (emberfall.load()["parts"].get(str(part)) or {}).get("youtube_id"):
            telegram.send(f"Part {part} staat al ingepland op YouTube; ik maak hem niet opnieuw.")
            return
        _background("cartoon", part)
        telegram.send(f"🐉 Emberfall Part {part} wordt gemaakt. Duurt ± 15-40 min; al gemaakte beelden worden "
                      "hergebruikt. Je krijgt hem hier met ✅ Goedkeuren / ❌ Afkeuren.")
    elif text.startswith("/nieuweshorts"):
        from ops.run import remake
        telegram.send(remake(keep_voice=True))
    elif text.startswith("/overmaken"):
        from ops.run import remake
        telegram.send(remake())
    elif text.startswith("/opnieuw"):
        from ops.run import retry
        telegram.send(retry())
    elif text.startswith("/thumbs"):
        from ops.workflows.wf5_gate3 import send_thumbnail_choice
        waiting = db.videos("awaiting_gate3")
        if not waiting:
            telegram.send("Er wacht geen video op jouw beoordeling.")
        for v in waiting:
            send_thumbnail_choice(v["id"])
    elif text.startswith("/campagnelink"):
        from ops.workflows import clipping
        telegram.send(clipping.set_whop_link(text[len("/campagnelink"):]))
    elif text.startswith("/campagnestop"):
        from ops.workflows import clipping
        telegram.send(clipping.stop_campaign(text[len("/campagnestop"):]))
    elif text.startswith("/campagne"):
        from ops.workflows import clipping
        telegram.send(clipping.add_campaign(text[len("/campagne"):]))
    elif text.startswith("/cta"):
        from ops.workflows import clipping
        telegram.send(clipping.set_cta(text[len("/cta"):]))
    elif text.startswith("/regels"):
        from ops.workflows import clipping
        telegram.send(clipping.set_rules(text[len("/regels"):]))
    elif text.startswith("/volg"):
        from ops.workflows import clipping
        telegram.send(clipping.set_follow(text[len("/volg"):]))
    elif text.startswith("/bron"):
        from ops.workflows import clipping
        telegram.send(clipping.add_source(text[len("/bron"):]))
    elif text.startswith("/herknip"):
        import subprocess
        import sys
        subprocess.Popen([sys.executable, "-m", "ops.run", "restyle"], cwd=config.ROOT, start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        telegram.send("♻️ Ik knip de wachtende clips opnieuw: max 20 s, inzoom op de grap en een eigen reactiezin. "
                      "Over een paar minuten krijg je de nieuwe versies; de oude kaartjes krijgen een streep.")
    elif text.startswith("/vulbeeld"):
        from ops.workflows import clipping
        arg = text[len("/vulbeeld"):].strip()
        if arg.startswith("http"):
            import subprocess
            import sys
            subprocess.Popen([sys.executable, "-m", "ops.run", "filler", arg.split()[0]], cwd=config.ROOT,
                             start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            telegram.send("🎮 Ik haal het vulbeeld op (zonder geluid, max 20 min). Dat duurt een paar minuten; je krijgt bericht.")
        else:
            telegram.send(clipping.add_filler(arg))
    elif text.startswith("/plaatsalles"):
        telegram.send(post_all_clips())
    elif text.startswith("/clipbeeld"):
        from ops.workflows import clipping
        telegram.send(clipping.set_frame(text[len("/clipbeeld"):]))
    elif text.startswith("/clipsdoor"):
        from ops.workflows import clipping
        telegram.send(clipping.resume())
    elif text.startswith("/clipstijl"):
        telegram.send(clips_branding())
    elif text.startswith("/plaktekst"):
        from ops.workflows import clipping
        for part in clipping.paste_text(text[len("/plaktekst"):]).split("\n\n— — —\n\n"):
            telegram.send(part)
    elif text.startswith("/clips"):
        from ops.workflows import clipping
        telegram.send(clipping.status_text())
    elif text.startswith("/tegoed"):
        from ops.workflows import apicredit
        telegram.send(apicredit.set_text(text[len("/tegoed"):]))
        pinned.refresh()
    elif text.startswith("/falsaldo"):
        from ops.dashboard import credits
        telegram.send(credits.set_billing_key(text[len("/falsaldo"):]))
    elif text.startswith("/insta") and not text.startswith("/instagram"):
        from ops.workflows import clipping
        telegram.send("📸 Bezig, dit duurt 1 à 2 minuten…")
        telegram.send(clipping.retry_instagram(text[len("/insta"):]))
    elif text.startswith("/koppelinsta"):
        telegram.send(link_instagram(text[len("/koppelinsta"):]))
    elif text.startswith("/tiktokapp"):
        from ops.integrations import tiktok
        telegram.send(tiktok.set_app(text[len("/tiktokapp"):]))
    elif text.startswith("/koppelemberfall"):
        from ops.integrations import youtube
        try:
            url = youtube.emberfall_auth_url()
            telegram.send("🔗 Emberfall-kanaal koppelen:\n1. Open deze link en log in met het kantooraccount.\n"
                          "2. Kies het kanaal EMBERFALL (niet Made or Broke of het clipkanaal) en geef toestemming.\n"
                          "3. Je komt op een pagina die niet laadt (localhost). Dat is goed: kopieer het hele adres "
                          "uit de adresbalk en plak het hier als bericht.\n\n" + url)
        except Exception as e:
            telegram.send(f"Koppelen kan nu niet starten: {str(e)[:200]}")
    elif text.startswith("http://localhost") and (config.DATA / "emberfall_oauth.json").exists():
        from ops.integrations import youtube
        try:
            name = youtube.emberfall_auth_finish(text)
            db.event("publisher", f"Emberfall-kanaal gekoppeld: {name}")
            telegram.send(f"✅ Kanaal '{name}' is gekoppeld. Delen die je met 🚀 inplant, komen daarop.")
        except Exception as e:
            telegram.send(f"Koppelen lukte niet: {str(e)[:200]}\nProbeer opnieuw met /koppelemberfall.")
    elif text.startswith("/koppeltiktok") and "emberfall" in text.lower():
        from ops.integrations import tiktok
        from pathlib import Path
        if not Path(config.TIKTOK_APP_FILE).exists():
            telegram.send("Stuur eerst /tiktokapp <client key> <client secret> (uit je TikTok-ontwikkelaarsapp).")
        else:
            with tiktok.account("emberfall"):
                url = tiktok.auth_url()
            telegram.send("🔗 TikTok Emberfall koppelen:\n1. Open deze link en log in met het EMBERFALL-TikTok-account "
                          "(niet het clipaccount).\n2. Geef toestemming.\n3. Je komt op een lege pagina. Kopieer het "
                          "hele adres uit de adresbalk en plak het hier.\n\nLukt inloggen niet ('client_key'-fout)? "
                          "Voeg dan eerst het Emberfall-account toe als testgebruiker in je TikTok-ontwikkelaarsapp "
                          "(Sandbox → Target users).\n\n" + url)
    elif text.startswith("/koppeltiktok"):
        telegram.send(link_tiktok_start())
    elif "/tiktok-callback" in text and (config.DATA / "tiktok_oauth.json").exists() and not tiktok_stats.waiting():
        telegram.send(link_tiktok_finish(text))
    elif text.startswith("/tiktok") and "/tiktok-callback" not in text:
        from ops.workflows import clipping
        telegram.send("🎵 Even kijken bij TikTok…")
        telegram.send(clipping.tiktok_check(text[len("/tiktok"):]))
    elif text.startswith("/weergaven"):
        from ops.dashboard import views
        telegram.send(views.set_manual(text[len("/weergaven"):]))
    elif text.startswith("/koppelclips"):
        telegram.send(link_clips_start())
    elif text.startswith("http://localhost") and (config.DATA / "clips_oauth.json").exists():
        telegram.send(link_clips_finish(text))
    elif text.startswith("/kantoor"):
        send_office()
    elif text.startswith("/status"):
        telegram.send(status_text())
    elif text.startswith("/kosten"):
        telegram.send(costs_text())
    elif text.startswith("/inkomsten"):
        from ops.workflows import milestones
        try:
            amount = float(text.split(maxsplit=1)[1].replace("€", "").replace(",", "."))
            telegram.send(milestones.record_revenue(amount))
        except (IndexError, ValueError):
            telegram.send("Typ het bedrag van deze maand uit YouTube Studio > Inkomsten, bijvoorbeeld: /inkomsten 125")
    elif text.startswith("/cijfers"):
        from ops.workflows import morning
        morning.send_now()
    elif text.startswith("/livetiktok"):
        telegram.send(live_tiktok_start())
    elif "/tiktok-callback" in text and tiktok_stats.waiting():
        telegram.send(live_tiktok_finish(text))
    elif text.startswith("/koppelbuffer"):
        from ops.workflows import morning
        rest = text[len("/koppelbuffer"):].strip()
        if rest and msg.get("message_id"):  # the key must not stay in the chat
            telegram.delete(msg["message_id"])
        answer = morning.link(rest)
        telegram.send(answer)
        if answer.startswith("✅"):
            morning.send_now()
    elif text.startswith("/agenda"):
        from ops.dashboard import agenda
        telegram.send(agenda.add(text[len("/agenda"):]))
    elif text.startswith("/afgerond"):
        from ops.dashboard import agenda
        telegram.send(agenda.done(text[len("/afgerond"):].strip()))
    elif text.startswith("/lessen"):
        from ops.workflows import training
        telegram.send(training.lessons_text())
    elif text.startswith("/feedback"):
        rest = text[len("/feedback"):].strip()
        telegram.send(save_feedback(rest) if rest else "Typ je feedback gewoon als bericht, of: /feedback <je tekst>")
    elif text.startswith("/"):
        telegram.send(HELP)
    elif text:
        telegram.send(save_note(text) or save_feedback(text))


def main() -> None:
    db.init()
    offset = 0
    print("Bot draait. Stoppen met Ctrl+C.")
    while True:
        try:
            for u in telegram.updates(offset):
                offset = u["update_id"] + 1
                handle(u)
        except Exception as e:  # keep running; systemd restarts on crashes anyway
            print("bot-fout:", e)
            time.sleep(10)
        if config.mock("telegram"):
            time.sleep(5)


if __name__ == "__main__":
    main()
