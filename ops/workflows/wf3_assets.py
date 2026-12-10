"""Workflow 3 — Assets: voice-over with word timings, AI images (max MAX_AI_IMAGES), code-made charts and maps.
Input: data/<id>/script.json (status script_final). Output: voice.mp3, timings.json, visuals/, status assets_done."""
import json

from ops.integrations import elevenlabs, fal
from ops.media_engine import visuals

from . import config, costs, db, style


def run(video_id: str) -> None:
    folder = config.DATA / video_id
    script = json.loads((folder / "script.json").read_text())
    scenes = script["scenes"]

    # Budget check up front: all images this video will need, so we never stop halfway through.
    n_ai = sum(1 for s in scenes if s["visual"].get("type") in ("image", "map"))
    n_ai = min(n_ai, config.MAX_AI_IMAGES)
    w, h = config.IMAGE_GEN_SIZE
    costs.guard(n_ai * costs.usd_to_eur_incl_vat(costs.image_cost_usd(w, h)), video_id)

    voice, timings = elevenlabs.synthesize([s["narration"] for s in scenes], folder, video_id)
    (folder / "timings.json").write_text(json.dumps(timings, indent=1))
    db.event("visual-director", f"stem klaar ({len(timings)} scènes)", video_id)

    out = folder / "visuals"
    look = style.get(video_id)  # robot or cartoon; alternates per video
    out.mkdir(exist_ok=True)
    kinds, used_ai, last_image = [], 0, None
    for s in scenes:
        n, v = s["n"], s["visual"]
        target = out / f"scene_{n:03d}.jpg"
        kind = v.get("type", "chart")
        if target.exists():  # resume after a crash without paying twice
            kinds.append(kind)
            last_image = target if kind != "chart" else last_image
            continue
        if kind in ("image", "map") and used_ai < config.MAX_AI_IMAGES:
            raw = out / f"raw_{n:03d}.jpg"
            prompt = v.get("prompt", s["narration"][:200])
            if kind == "map":
                prompt = f"stylised illustrated map, muted colours, documentary style, {prompt}, no text, no labels"
            elif look == "cartoon":
                prompt = style.CARTOON_PROMPT + prompt
            fal.generate(prompt, raw, video_id, seed=n)
            used_ai += 1
            visuals.upscale(raw, target)
            if kind == "map" and v.get("labels"):
                visuals.map_overlay(target, v["labels"], target)
            last_image = target
        elif kind in ("image", "map"):
            # Over the image limit: a text card with the key line instead of repeating a picture.
            kind = "chart"
            visuals.card(s["narration"].split(".")[0][:140], "", target)
        else:
            visuals.chart(v.get("chart") or {"kind": "card", "title": s["narration"][:120]}, target)
        kinds.append(kind)
    (folder / "visuals.json").write_text(json.dumps(kinds))
    db.event("visual-director", f"{used_ai} AI-beelden + {len(scenes) - used_ai} kaarten/grafieken", video_id)
    db.set_status(video_id, "assets_done")
