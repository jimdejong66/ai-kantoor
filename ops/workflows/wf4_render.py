"""Workflow 4 — Render: 16:9 main video, 3 shorts (9:16), 3 thumbnail options, subtitle file, contact sheet.
Output: data/<id>/final/, status rendered."""
import json

from ops.media_engine import render, visuals

from . import config, db, style


def make_thumbnails(video_id: str) -> list:
    """Always 3 options (different text and image), so Jim can pick one in Telegram. Free: made with code."""
    folder = config.DATA / video_id
    final = folder / "final"
    script = json.loads((folder / "script.json").read_text())
    kinds = json.loads((folder / "visuals.json").read_text())
    stills = [folder / "visuals" / f"scene_{s['n']:03d}.jpg" for s in script["scenes"]]
    meta = json.loads((folder / "metadata.json").read_text()) if (folder / "metadata.json").exists() else {}
    texts = []
    for t in (meta.get("thumbnail_texts") or []) + (meta.get("titles") or []) + [script["title"]]:
        if t and t not in texts:
            texts.append(t)
    images = [p for p, k in zip(stills, kinds) if k == "image" and p.exists()] or [p for p in stills if p.exists()]
    out = []
    for i in range(1, 4):
        text = texts[(i - 1) % len(texts)]
        img = images[((i - 1) * max(1, len(images) // 3)) % len(images)]
        visuals.thumbnail(img, text, final / f"thumb_{i}.jpg")
        out.append(final / f"thumb_{i}.jpg")
    return out


def run(video_id: str) -> None:
    folder = config.DATA / video_id
    final = folder / "final"
    final.mkdir(exist_ok=True)
    script = json.loads((folder / "script.json").read_text())
    timings = json.loads((folder / "timings.json").read_text())
    kinds = json.loads((folder / "visuals.json").read_text())
    stills = [folder / "visuals" / f"scene_{s['n']:03d}.jpg" for s in script["scenes"]]
    # A different background track per video (free tracks from the YouTube Audio Library in assets/music).
    tracks = sorted((config.ROOT / "assets" / "music").glob("*.mp3"))
    music = tracks[sum(map(ord, video_id)) % len(tracks)] if tracks else None

    look = style.get(video_id)
    verdict = str(script.get("verdict", "")).upper()
    main = render.main_video(folder, stills, kinds, timings, folder / "voice.mp3", final / "main.mp4", music,
                             style=look, verdict=verdict)
    render.srt(timings, final / "main.srt")
    db.event("editor", f"hoofdvideo klaar ({render.duration(main) / 60:.1f} min, stijl {look})", video_id)

    with db.connect() as con:
        con.execute("DELETE FROM clips WHERE video_id = ?", (video_id,))
    for i, spec in enumerate(script.get("shorts", [])[:3], 1):
        # Shorts follow the video's style (robot / cartoon). Cartoon shorts reuse the video's cartoon images.
        a, b = int(spec["from_scene"]) - 1, int(spec["to_scene"]) - 1
        cartoon = [p for p, k in zip(stills[max(0, a):b + 1], kinds[max(0, a):b + 1]) if k == "image" and p.exists()]
        # Since 14 Dec (Jim): clip style by default (SHORT_STYLE=clip); otherwise the video's own short style.
        own = "story" if look == "cartoon" and cartoon else "v2"
        clip = render.short(main, timings, spec, final / f"short_{i}.mp4", stills=stills, kinds=kinds,
                            style="clip" if config.SHORT_STYLE == "clip" else own, story_images=cartoon or None)
        with db.connect() as con:
            con.execute("INSERT INTO clips(video_id, start_s, end_s, hook, platform_status) VALUES (?,?,?,?,?)",
                        (video_id, timings[int(spec["from_scene"]) - 1]["start"],
                         timings[int(spec["from_scene"]) - 1]["start"] + render.duration(clip),
                         spec.get("hook", ""), json.dumps({"file": clip.name})))

    make_thumbnails(video_id)
    render.contact_sheet(stills, final / "overview.jpg")

    # Chapters for the description, from the scene timings.
    chapters, seen = [], set()
    for s, t in zip(script["scenes"], timings):
        ch = s.get("chapter")
        if ch and ch not in seen:
            seen.add(ch)
            m, sec = divmod(int(0 if not chapters else t["start"]), 60)
            chapters.append(f"{m}:{sec:02d} {ch}")
    (final / "chapters.txt").write_text("\n".join(chapters))
    db.set_status(video_id, "rendered")
