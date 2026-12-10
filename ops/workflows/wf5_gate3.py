"""Workflow 5 — Gate 3 package for Jim.
Uploads the main video and the shorts to YouTube as PRIVATE, then sends Jim one Telegram message with
the thumbnail, the overview image, the shorts, the AI deliberation summary, the package cost and two buttons.
Nothing becomes visible to the public here: only Jim's click in the bot (ops/bot.py) does that."""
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

    main_id = youtube.upload_private(final / "main.mp4", title, description, tags, final / "thumb_1.jpg")
    short_ids = []
    for i, spec in enumerate(script.get("shorts", [])[:3], 1):
        f = final / f"short_{i}.mp4"
        if f.exists():
            short_ids.append(youtube.upload_private(f, f"{spec.get('hook', title)[:90]} #shorts",
                                                    f"Full story: {title}\n\n#shorts", tags))
    (final / "youtube.json").write_text(json.dumps({"main": main_id, "shorts": short_ids, "title": title}, indent=1))
    db.set_status(video_id, "awaiting_gate3", youtube_id=main_id, title=title)

    delib = json.loads((folder / "deliberation.json").read_text()) if (folder / "deliberation.json").exists() else []
    rounds = len(delib)
    critic = (delib[-1]["critic"] if delib else {}) or {}
    text = (f"🎬 Klaar voor jouw beoordeling (Gate 3)\n\n"
            f"Titel: {title}\n"
            f"Video (privé): https://youtu.be/{main_id}\n"
            + "".join(f"Short {i}: https://youtube.com/shorts/{s}\n" for i, s in enumerate(short_ids, 1)) +
            f"\nAI-overleg: script na {rounds} ronde(s) goedgekeurd door fact-checker en critic."
            f"{(' Critic: ' + str(critic.get('summary', ''))[:300]) if critic.get('summary') else ''}\n"
            f"Kosten dit pakket: €{costs.package_eur(video_id):.2f} (grens €{config.PACKAGE_CAP_EUR:.2f}). "
            f"Deze maand totaal: €{costs.month_total_eur():.2f} van €{config.MONTHLY_HARD_STOP_EUR:.0f}.\n\n"
            f"Bekijk de video en shorts. Goedkeuren = inplannen op het volgende vaste moment. "
            f"Afkeuren = blijft privé.")
    send_thumbnail_choice(video_id)
    if (final / "overview.jpg").exists():
        telegram.send_photo(final / "overview.jpg", "Alle beelden in de video")
    telegram.send(text, buttons=[[("✅ Goedkeuren", f"g3:ok:{video_id}"), ("❌ Afkeuren", f"g3:no:{video_id}")]])
    db.event("general-manager", "Gate 3-pakket naar Jim gestuurd", video_id)


def send_thumbnail_choice(video_id: str) -> None:
    """Sends the 3 thumbnail options with a button per option. Option 1 is on YouTube until Jim picks another."""
    final = config.DATA / video_id / "final"
    if not (final / "thumb_3.jpg").exists():
        from .wf4_render import make_thumbnails
        make_thumbnails(video_id)
    opts = [i for i in range(1, 4) if (final / f"thumb_{i}.jpg").exists()]
    for i in opts:
        telegram.send_photo(final / f"thumb_{i}.jpg", f"Thumbnail optie {i}")
    telegram.send("Welke thumbnail wil je? (optie 1 staat er nu op)",
                  buttons=[[(f"Kies {i}", f"th:{i}:{video_id}") for i in opts]])
