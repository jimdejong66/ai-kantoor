"""Style test for the new "In this world..." series (Jim, 25-27 Dec 2026).

Jim chose a new series of short stories about strange worlds (plan: https://claude.ai/artifact/FqQWzkYoZqQoCAsYAxFfNt).
Own "toy diorama" look, no Roblox characters, logos or lettering. Before anything is built, Jim picks a style from
6 stills: 3 style variants x 2 shots of world 1 (everyone lives on a giant turtle): a wide world shot and a close shot
of a character. FLUX dev on fal.ai, ± €0,03 per still, logged as 'oddworlds: ...' and checked against the general €90
stop. Stills already made are reused, so a second run is free. Nothing is uploaded.

Run: /proef_werelden in Telegram, or python -m ops.experiments.oddworlds_style"""
from pathlib import Path

import requests

from ops.integrations import telegram
from ops.workflows import config, costs

OUT = config.DATA / "oddworlds" / "style-test"
GEN = (720, 1280)
CAP_EUR = 1.5  # hard limit for this test as a whole

STYLES = {
    "A": ("Speelgoeddiorama", "miniature toy diorama, tilt-shift photo, simple blocky low-poly shapes, soft pastel "
          "colours, smooth plastic and painted wood, bright sunny daylight, clean and cheerful"),
    "B": ("Klei", "claymation style, handmade plasticine models, chunky rounded block shapes, visible fingerprints, "
          "warm studio lighting, saturated cheerful colours"),
    "C": ("Blokkenwereld", "stylised 3D game render, chunky low-poly block world, bright saturated colours, "
          "crisp shadows, big blue sky with puffy clouds, playful adventure mood"),
    # Round 2 (Jim 27 Dec: "it's not Roblox"): as close as possible to a blocky sandbox-game look, without copying
    # Roblox itself (no Roblox name in prompts, no Roblox face, logo or lettering).
    "D": ("Blokkengame", "screenshot from a simple 3D sandbox video game, untextured smooth plastic materials, basic "
          "primitive shapes, flat colours, glass-blue blocky skyscrapers, big round puffy white clouds made of "
          "spheres, plain bright daylight, slightly dated game graphics, low-poly"),
    "E": ("Blokkengame close", "screenshot from a simple 3D sandbox video game, blocky toy figures with a rectangular "
          "torso, rectangular arms and legs and a rounded square head with a painted cartoon face, untextured smooth "
          "plastic materials, flat colours, plain game lighting, low-poly"),
    # Round 3 (Jim 27 Dec, chose real Roblox-looking figures made by AI): like his example Reel. No Roblox logo in
    # the picture; the channel name stays without "Roblox".
    "R": ("Roblox-poppetjes", "Roblox game screenshot, Roblox Studio render, classic blocky Roblox avatars, smooth "
          "plastic untextured parts, glass-blue blocky skyscrapers, big round puffy clouds, plain bright daylight"),
}
FIGURE = {  # the close shot's figure per style (default: the wooden peg doll in SHOTS)
    "R": ("close-up of a blocky Roblox avatar in an orange uniform and a blue cap with a surprised cartoon face, "
          "standing at the edge of a giant turtle shell, the ocean far below, the town behind"),
}
SHOTS = {
    "wereld": ("aerial wide shot of a whole small town with houses, roads and trees built on the shell of one gigantic "
               "turtle swimming through a vast blue ocean, tiny cars and people, the turtle head visible at the front"),
    "figuur": ("close-up of a simple wooden peg-doll person with a round head, dot eyes and a worried expression, "
               "standing at the edge of a giant turtle shell, the ocean far below, the town behind"),
}
NEG = (", original characters, no Roblox, no Minecraft, no logos, no brand, no text, no letters, no watermark, "
       "vertical 9:16 composition")


def spent() -> float:
    where, args = costs.in_budget_month()
    from ops.workflows import db
    with db.connect() as con:
        row = con.execute("SELECT COALESCE(SUM(cost_eur_incl_vat),0) FROM costs WHERE units LIKE 'oddworlds%' "
                          f"AND {where}", args).fetchone()
    return float(row[0])


def still(style: str, shot: str, seed: int) -> Path:
    out = OUT / f"{style}-{shot}.jpg"
    if out.exists():
        return out
    est = costs.usd_to_eur_incl_vat(costs.image_cost_usd(*GEN))
    costs.guard(est)
    if spent() + est > CAP_EUR:
        raise costs.BudgetStop(f"Grens van deze stijlproef (€{CAP_EUR:.2f}) bereikt.")
    desc = FIGURE.get(style, SHOTS[shot]) if shot == "figuur" else SHOTS[shot]
    neg = NEG.replace("no Roblox, ", "") if style == "R" else NEG
    prompt = f"{desc}, {STYLES[style][1]}{neg}"
    if config.mock("fal"):
        from PIL import Image
        Image.new("RGB", GEN, (90, 140, 200)).save(out, quality=90)
        costs.record("fal", 0.0, "oddworlds: mock image")
        return out
    body = {"prompt": prompt, "image_size": {"width": GEN[0], "height": GEN[1]}, "num_images": 1,
            "output_format": "jpeg", "enable_safety_checker": True, "seed": seed}
    r = requests.post("https://fal.run/fal-ai/flux/dev", headers={"Authorization": f"Key {config.FAL_KEY}"},
                      json=body, timeout=240)
    r.raise_for_status()
    url = r.json()["images"][0]["url"]
    out.write_bytes(requests.get(url, timeout=120).content)
    costs.record("fal", est, f"oddworlds: style test {style}-{shot}")
    return out


def running(on: bool) -> None:
    """Marker for the dashboard: the 3D office shows the studio as busy while this exists (Jim 27 Dec)."""
    import datetime as dt
    import json
    f = config.DATA / "oddworlds" / "running.json"
    if on:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"task": "Maakt proefbeelden rare werelden", "since": dt.datetime.now(dt.timezone.utc).isoformat()}))
    else:
        f.unlink(missing_ok=True)


def main(only: list[str] | None = None) -> None:
    """only = the styles to make and send (/proef_werelden D E); without it all styles."""
    OUT.mkdir(parents=True, exist_ok=True)
    chosen = [s for s in STYLES if not only or s in only]
    running(True)
    try:
        for i, style in enumerate(STYLES):
            if style not in chosen:
                continue
            for j, shot in enumerate(SHOTS):
                path = still(style, shot, seed=7100 + i * 10 + j)
                telegram.send_photo(path, f"Stijl {style} – {STYLES[style][0]} ({shot})")
    except costs.BudgetStop as e:
        telegram.send(f"⛔ Stijlproef gestopt: {e}")
        return
    except Exception as e:  # noqa: BLE001 - report any failure to Jim instead of failing silently
        telegram.send(f"⚠️ Stijlproef mislukt: {type(e).__name__}: {str(e)[:200]}")
        raise
    finally:
        running(False)
    telegram.send(f"Dit zijn de {2 * len(chosen)} proefbeelden (kosten deze proef: €{spent():.2f}). Welke stijl kies je: {', '.join(chosen)}? "
                  "Typ het gewoon als bericht of zeg het in de Claude-thread.")


if __name__ == "__main__":
    import sys
    main([a.upper() for a in sys.argv[1:]] or None)
