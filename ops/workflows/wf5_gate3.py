"""Workflow 5 — Gate 3 package for Jim.
Uploads only the main video to YouTube as PRIVATE; the shorts go to Jim as Telegram videos and are uploaded to
YouTube only after his approval (saves uploads: new channels have a low daily upload limit, 10 Dec 2026).
Then sends Jim the thumbnails, the overview image, the AI deliberation summary, the package cost and two buttons.
Nothing becomes visible to the public here: only Jim's click in the bot (ops/bot.py) does that.
When YouTube's daily upload limit is hit, the step waits (data/youtube_upload_wait) and is retried later."""
import datetime as dt
import json

from ops.integrations import telegram, youtube

from . import config, costs, db


def run(video_id: str) -> None:
    folder = config.DATA / video_id
    final = folder / "final"
    script = json.loads((folder / "script.json").read_text())
    meta = json.loads((folder / "metadata.json").read_text()) if (folder / "metadata.json").exists() else {}
    title = (meta.get("titles") or [script["title"]])[0]
    chapters = (final / "chapters.txt").read_text() if (final / "chapters.txt").exists() else ""
    description = meta.get("description", "").replace("{chapters}", chapters)
    if "AI" not in description:
        description += "\n\nNarration uses an AI voice. Images are AI-generated illustrations; charts are made from the cited sources."
    tags = meta.get("tags", [])

    done = json.loads((final / "youtube.json").read_text()) if (final / "youtube.json").exists() else {}
    if done.get("main"):  # retry after the message failed: the private upload is already there, don't upload twice
        main_id = done["main"]
    else:
        if upload_wait_active():
            return
        try:
            main_id = youtube.upload_private(final / "main.mp4", title, description, tags, final / "thumb_1.jpg")
        except youtube.UploadLimit:
            set_upload_wait(f"de video '{title}'")
            return
        clear_upload_wait()
    short_ids = []  # uploaded after Jim's approval (bot.approve -> upload_shorts)
    (final / "youtube.json").write_text(json.dumps({"main": main_id, "shorts": short_ids, "title": title,
                                                    "tags": tags}, indent=1))
    db.set_status(video_id, "awaiting_gate3", youtube_id=main_id, title=title)

    delib = json.loads((folder / "deliberation.json").read_text()) if (folder / "deliberation.json").exists() else []
    checks = [r for r in delib if "critic" in r]  # the "trim" step (unsupported lines cut) is no check round
    rounds = len(checks)
    critic = (checks[-1]["critic"] if checks else {}) or {}
    cut = [x for r in delib for x in (r.get("removed") or [])]
    cut_note = (f"\nGeschrapt omdat de bronnen het niet onderbouwen: " + " | ".join(f"\"{c[:120]}\"" for c in cut)) if cut else ""
    text = (f"🎬 Klaar voor jouw beoordeling (Gate 3)\n\n"
            f"Titel: {title}\n"
            f"Video (privé): https://youtu.be/{main_id}\n"
            + "De 3 shorts staan hierboven als filmpje; ze gaan pas na jouw goedkeuring naar YouTube.\n" +
            f"\nAI-overleg: script na {rounds} ronde(s) goedgekeurd door fact-checker en critic."
            f"{(' Critic: ' + str(critic.get('summary', ''))[:300]) if critic.get('summary') else ''}{cut_note}\n"
            f"Kosten dit pakket: €{costs.package_eur(video_id):.2f} (grens €{config.PACKAGE_CAP_EUR:.2f}). "
            f"Deze maand totaal: €{costs.month_total_eur():.2f} van €{config.MONTHLY_HARD_STOP_EUR:.0f}.\n\n"
            + model_test_note(video_id) +
            f"Bekijk de video en shorts. Goedkeuren = inplannen op het volgende vaste moment; 🚀 = binnen ± 1 uur live. "
            f"Afkeuren = blijft privé.")
    send_thumbnail_choice(video_id)
    for i, spec in enumerate(script.get("shorts", [])[:3], 1):
        f = final / f"short_{i}.mp4"
        if f.exists():
            telegram.send_video(f, f"Short {i}: {spec.get('hook', '')}"[:200])
    if (final / "overview.jpg").exists():
        telegram.send_photo(final / "overview.jpg", "Alle beelden in de video")
    telegram.send(text, buttons=[[("✅ Goedkeuren", f"g3:ok:{video_id}"), ("❌ Afkeuren", f"g3:no:{video_id}")],
                                 [("🚀 Goedkeuren en binnen ± 1 uur live", f"g3:today:{video_id}")]])
    (final / "gate3_sent").write_text(dt.datetime.now(dt.timezone.utc).isoformat())
    db.event("general-manager", "Gate 3-pakket naar Jim gestuurd", video_id)


def model_test_note(video_id: str) -> str:
    """For Jim's Fable 5.2 test: how this video compares with the last normal videos (cost, rounds, length)."""
    from . import wf2_script
    model = wf2_script.writer_model(video_id)
    if model == config.MODEL_WRITER:
        return ""

    def stats(vid):
        folder = config.DATA / vid
        try:
            rounds = len(json.loads((folder / "deliberation.json").read_text()))
            words = wf2_script.words(json.loads((folder / "script.json").read_text()))
        except Exception:
            rounds, words = None, None
        return costs.claude_eur(vid), rounds, words

    normal = [v["id"] for v in db.videos() if v["id"] != video_id and wf2_script.writer_model(v["id"]) == config.MODEL_WRITER
              and v["status"] in ("awaiting_gate3", "video_approved", "published", "rejected")][-3:]
    eur, rounds, words = stats(video_id)
    line = (f"🧪 Test: script geschreven met {model} (in plaats van {config.MODEL_WRITER}). "
            f"Claude-kosten deze video €{eur:.2f}, {rounds} overlegronde(s), {words} woorden.")
    if normal:
        s = [stats(v) for v in normal]
        avg = lambda xs: sum(xs) / len(xs) if xs else 0
        r = [x[1] for x in s if x[1]]
        w = [x[2] for x in s if x[2]]
        line += (f" Gemiddeld bij de laatste {len(normal)} gewone video's: €{avg([x[0] for x in s]):.2f}, "
                 f"{avg(r):.1f} ronde(s), {avg(w):.0f} woorden.")
    return line + " Vergelijk vooral hoe het verhaal loopt en of het boeit.\n\n"


def send_thumbnail_choice(video_id: str) -> None:
    """Sends the 3 thumbnail options with a button per option. Option 1 is on YouTube until Jim picks another."""
    final = config.DATA / video_id / "final"
    if not (final / "thumb_3.jpg").exists():
        from .wf4_render import make_thumbnails
        make_thumbnails(video_id)
    opts = [i for i in range(1, 4) if (final / f"thumb_{i}.jpg").exists()]
    for i in opts:
        telegram.send_photo(final / f"thumb_{i}.jpg", f"Thumbnail optie {i}")
    telegram.send("Welke thumbnail wil je? (optie 1 staat er nu op)\nNa publicatie: haalt deze in 3 dagen minder dan 5% "
                  "klikken, dan probeert het team de andere opties en houdt de beste. Kies je later zelf, dan wint jouw keuze.",
                  buttons=[[(f"Kies {i}", f"th:{i}:{video_id}") for i in opts]])


# ---------- YouTube daily upload limit ----------
WAIT_FILE = config.DATA / "youtube_upload_wait"
WAIT_HOURS = 8


def upload_wait_active() -> bool:
    if not WAIT_FILE.exists():
        return False
    until = dt.datetime.fromisoformat(WAIT_FILE.read_text().strip())
    return dt.datetime.now(dt.timezone.utc) < until


def set_upload_wait(what: str) -> None:
    until = dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=WAIT_HOURS)
    WAIT_FILE.parent.mkdir(parents=True, exist_ok=True)
    WAIT_FILE.write_text(until.isoformat())
    local = until.astimezone(dt.timezone(dt.timedelta(hours=1))).strftime("%d-%m om %H:%M")
    telegram.send(f"⏳ YouTube laat vandaag geen uploads meer toe (daglimiet voor nieuwe kanalen). Nog te uploaden: {what}. "
                  f"Ik probeer het automatisch opnieuw rond {local} (NL-tijd). Je hoeft niets te doen.")
    db.event("general-manager", f"YouTube-uploadlimiet bereikt; nieuwe poging na {until:%Y-%m-%d %H:%M} UTC")


def clear_upload_wait() -> None:
    WAIT_FILE.unlink(missing_ok=True)


def upload_shorts(video_id: str, slot: dt.datetime) -> int:
    """Uploads the approved shorts, scheduled on the days after the long video. Resumable: shorts already on
    YouTube are skipped. Returns how many shorts still wait (upload limit); the tick retries those later."""
    final = config.DATA / video_id / "final"
    ids = json.loads((final / "youtube.json").read_text())
    script = json.loads((config.DATA / video_id / "script.json").read_text())
    ids.setdefault("shorts", [])
    ids["shorts_slot"] = slot.strftime("%Y-%m-%dT%H:%M:%SZ")
    specs = script.get("shorts", [])[:3]
    left = 0
    for i, spec in enumerate(specs, 1):
        if len(ids["shorts"]) >= i:
            continue
        f = final / f"short_{i}.mp4"
        if not f.exists():
            ids["shorts"].append("")
            continue
        at = slot + dt.timedelta(days=i, hours=-2)
        if at < dt.datetime.now(dt.timezone.utc).replace(tzinfo=None) + dt.timedelta(minutes=30):
            at = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None) + dt.timedelta(hours=1, days=i - 1)
        if upload_wait_active():
            left = len(specs) - i + 1
            break
        try:
            sid = youtube.upload_private(f, f"{spec.get('hook', ids.get('title', ''))[:90]} #shorts",
                                         (f"Full story ▶ https://youtu.be/{ids.get('main', '')}\n{ids.get('title', '')}\n\n"
                                          "#shorts #business #technology #madeorbroke"), ids.get("tags", []),
                                         publish_at=at.strftime("%Y-%m-%dT%H:%M:%SZ"))
        except youtube.UploadLimit:
            set_upload_wait("de goedgekeurde shorts")
            left = len(specs) - i + 1
            break
        ids["shorts"].append(sid)
        (final / "youtube.json").write_text(json.dumps(ids, indent=1))
    (final / "youtube.json").write_text(json.dumps(ids, indent=1))
    if left:
        (final / "shorts_pending").write_text(ids["shorts_slot"])
    else:
        (final / "shorts_pending").unlink(missing_ok=True)
    return left


def retry_pending_shorts() -> None:
    """Called every tick: finishes short uploads that were blocked by the daily limit."""
    if upload_wait_active():
        return
    for p in config.DATA.glob("*/final/shorts_pending"):
        video_id = p.parent.parent.name
        slot = dt.datetime.strptime(p.read_text().strip(), "%Y-%m-%dT%H:%M:%SZ")
        if upload_shorts(video_id, slot) == 0:
            telegram.send(f"✅ De shorts van '{db.video(video_id)['title']}' staan nu ingepland op YouTube.")
