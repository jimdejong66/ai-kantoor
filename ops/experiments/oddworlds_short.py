"""Proef short for the new "In this world..." series in style R (Jim, 27 Dec 2026; version 2 the same day).

Jim chose AI-made Roblox-looking figures (style R of /proef_werelden). This makes World 1, Part 1 (a town on a giant
turtle) as one 9:16 short and sends it to Telegram. Nothing is uploaded.

The pacing copies Jim's example Reel ("In this World everyone lives on a Plane Part 2", analysed 27 Dec): ~31 s,
19 hard cuts (a new picture every ~1.6 s), one narrator at ~2.7 words per second, ONE big yellow word on screen at a
time, loud steady music under the voice, and a cliffhanger at the end. Version 2: 4 shots really move; the rest are stills with a slow camera move.

Costs (v2): 2 reference pictures once + 16 stills (mostly Kontext, ± €0,04) + 4 animations (Kling 2.5 Turbo, ± €0,22)
+ voice (ElevenLabs subscription) = ± €1,60. ODDWORLDS_MOTION=all makes every shot move (± €4,30). Own cap
€3, plus the general €90 stop. Logged as 'oddworlds: ...'. Files already made are reused, so a rerun only pays for
what is missing.

Run: /proef_wereldshort in Telegram, or python -m ops.experiments.oddworlds_short"""
import os
import shutil
import time
from pathlib import Path

import requests

from ops.experiments import emberfall_pilot as ep
from ops.experiments.oddworlds_style import GEN, STYLES
from ops.integrations import telegram
from ops.media_engine.render import ENC, _ts, duration, ff
from ops.workflows import config, costs, db

OUT = config.DATA / "oddworlds" / "world1-part1-v2"
CAP_EUR = 3.0
SW, SH = 1080, 1920
VOICE = "TX3LPaxmHKxFdv7VOQHJ"  # Liam: young, lively (like the example's narrator)
LOOK = STYLES["R"][1]
MIA = ("Mia, a Roblox girl avatar with brown pigtails, a red hoodie, blue jeans and white sneakers, "
       "classic blocky Roblox body, smiling cartoon face")
TURTLE = ("one gigantic green sea turtle with a dark green patterned shell, on its shell a small Roblox town with "
          "red and blue blocky houses, a white clock tower, roads and round trees")
GAP = 0.12  # breath between lines (the example barely pauses)
MOTION = os.environ.get("ODDWORLDS_MOTION", "some")  # some = 4 moving shots, all = every shot moving (Jim decides)
I2V_MODEL = config.EMBERFALL_FULL_I2V_MODEL        # Kling 2.5 Turbo Standard, cheaper per second than 2.6 Pro
I2V_USD_PER_S = config.EMBERFALL_FULL_I2V_USD_PER_S

# Version 2 (Jim 27 Dec, after the first proef): fixed reference pictures for Mia and the turtle (every shot with them
# is drawn FROM that picture, so they look the same), a camera move in every still, 4 real moving shots, captions
# lower in the safe zone, and a shot list where each shot follows from the one before (day -> night, wide -> close).
# Shot = (picture, reference or None, camera: in/out/left/right/up/anim).
SCRIPT = [
    ("In this world, Mia's whole town lives on the back of one gigantic turtle.",
     [("aerial wide shot of the turtle swimming through a vast blue ocean on a sunny day, the whole town on its back",
       "turtle", "anim"),
      ("lower aerial shot over the turtle shell, the town streets and the clock tower, sunny day", "turtle", "in"),
      ("Mia waving on a sunny street of the town, the edge of the turtle shell and the ocean behind her", "mia", "left")]),
    ("Every day the turtle swims, and every night it sleeps in the warm sea.",
     [("side view of the turtle swimming through big waves on a sunny day, the town on its back", "turtle", "right"),
      ("the turtle floating asleep in calm water at sunset, eyes closed, the town lights turning on", "turtle", "out")]),
    ("But last night, the turtle didn't stop.",
     [("the turtle swimming fast at night under a full moon, waves crashing over the edge of the town", "turtle",
       "anim"),
      ("Mia in pyjamas looking out of her bedroom window at night, worried, dark sea rushing past", "mia", "in")]),
    ("Houses started tilting. Cars rolled down the streets.",
     [("houses of the turtle town tilting sideways at night, roof tiles sliding off, moonlight", None, "anim"),
      ("cars rolling down a steep tilted street of the turtle town at night, street lamps", None, "left")]),
    ("Everyone was screaming for help.",
     [("a crowd of panicking Roblox avatars in pyjamas running across the town square at night, arms up", None, "in")]),
    ("Mia climbed all the way to the turtle's head to find out why.",
     [("Mia climbing up the steep edge of the turtle shell with a rope at night, the town lights below", "mia", "up"),
      ("Mia standing on top of the gigantic turtle head at night, tiny next to its huge eye", "mia", "out")]),
    ("And then she saw it. The turtle was crying.",
     [("extreme close-up of the turtle's huge eye at night, a big tear rolling down, moonlight", "turtle", "in"),
      ("close-up of Mia at night with a shocked face, mouth open, moonlight on her face", "mia", "in")]),
    ("Because something even bigger was chasing it.",
     [("Mia on the turtle head turning around to look back at the dark sea behind, moonlight", "mia", "right"),
      ("wide night shot from behind: the turtle with the town lights, and far behind it a gigantic dark shadow with "
       "two glowing red eyes rising out of the black water", "turtle", "anim")]),
]
REFS = {
    "mia": f"full body character sheet of {MIA}, standing, front view, plain light grey background",
    "turtle": f"{TURTLE}, swimming, side view, plain light blue background",
}


def spent() -> float:
    where, args = costs.in_budget_month()
    with db.connect() as con:
        row = con.execute("SELECT COALESCE(SUM(cost_eur_incl_vat),0) FROM costs WHERE units LIKE 'oddworlds%' "
                          f"AND {where}", args).fetchone()
    return float(row[0])


_BASE = [0.0]  # oddworlds costs before this run: the €3 cap is per proef, not per month


def guard(est: float) -> None:
    costs.guard(est)
    if spent() - _BASE[0] + est > CAP_EUR:
        raise costs.BudgetStop(f"Grens van de proefshort (€{CAP_EUR:.2f}) bereikt.")


def image(prompt: str, out: Path, seed: int) -> str | None:
    """FLUX dev still in style R. Returns its URL (for the animation) or None in mock mode / when reused."""
    url_file = out.with_suffix(".url")
    if out.exists():
        return url_file.read_text() if url_file.exists() else None
    est = costs.usd_to_eur_incl_vat(costs.image_cost_usd(*GEN))
    guard(est)
    if config.mock("fal"):
        ep._mock_image(prompt, out)
        costs.record("fal", 0.0, "oddworlds: mock image")
        return None
    body = {"prompt": f"{prompt}, {LOOK}, no logos, no text, no letters, no watermark, vertical 9:16 composition",
            "image_size": {"width": GEN[0], "height": GEN[1]}, "num_images": 1, "output_format": "jpeg",
            "enable_safety_checker": True, "seed": seed}
    url = ep._fal_post("fal-ai/flux/dev", body)["images"][0]["url"]
    out.write_bytes(requests.get(url, timeout=120).content)
    url_file.write_text(url)
    costs.record("fal", est, "oddworlds: short image")
    return url


def animate(start_url: str | None, still: Path, prompt: str, out: Path) -> Path:
    """5 s image-to-video with the Emberfall model (Kling 2.6 Pro), logged as oddworlds."""
    if out.exists():
        return out
    est = ep.anim_eur(ep.ANIM_S, I2V_USD_PER_S)
    guard(est)
    if config.mock("fal") or not start_url:
        ff("-loop", "1", "-i", str(still), "-t", str(ep.ANIM_S), "-vf", f"scale={SW}:{SH}", *ENC, "-an", str(out))
        costs.record("fal", 0.0, "oddworlds: mock animation")
        return out
    model = I2V_MODEL
    head = {"Authorization": f"Key {config.FAL_KEY}"}
    body = {"prompt": prompt, ep._image_key(model): start_url, "duration": str(ep.ANIM_S),
            "negative_prompt": "blur, distort, low quality, text, logo, morphing face"}
    if "v2.6" in model:
        body["generate_audio"] = False
    r = requests.post(f"https://queue.fal.run/{model}", headers=head, timeout=60, json=body)
    r.raise_for_status()
    job = r.json()
    costs.record("fal", est, f"oddworlds: animation {ep.ANIM_S}s")
    for _ in range(120):
        time.sleep(10)
        if requests.get(job["status_url"], headers=head, timeout=60).json().get("status") == "COMPLETED":
            break
    else:
        raise RuntimeError("animatie duurde langer dan 20 minuten")
    res = requests.get(job["response_url"], headers=head, timeout=60).json()
    out.write_bytes(requests.get(res["video"]["url"], timeout=300).content)
    return out


def kontext(ref_url: str | None, prompt: str, out: Path, seed: int) -> str | None:
    """FLUX Kontext: the same Mia / the same turtle (from the reference picture) in a new scene."""
    url_file = out.with_suffix(".url")
    if out.exists():
        return url_file.read_text() if url_file.exists() else None
    est = costs.usd_to_eur_incl_vat(ep.KONTEXT_USD)
    guard(est)
    if config.mock("fal") or not ref_url:
        ep._mock_image("KONTEXT " + prompt, out)
        costs.record("fal", 0.0, "oddworlds: mock kontext")
        return None
    body = {"prompt": "Keep this exact same character, colours, shapes and 3D style. " + prompt + f". {LOOK}. "
            "Vertical composition, no text, no logos.", "image_url": ref_url, "aspect_ratio": "9:16",
            "output_format": "jpeg", "seed": seed}
    url = ep._fal_post("fal-ai/flux-pro/kontext", body)["images"][0]["url"]
    out.write_bytes(requests.get(url, timeout=120).content)
    url_file.write_text(url)
    costs.record("fal", est, "oddworlds: short kontext image")
    return url


def ref_url(name: str) -> str | None:
    """Reference picture made once and reused for every later short and part."""
    p = config.DATA / "oddworlds" / "refs" / f"{name}.jpg"
    p.parent.mkdir(parents=True, exist_ok=True)
    url = image(REFS[name], p, seed=7400 + len(name))
    return ep.data_uri(p) or url


def camera(img: Path, seconds: float, move: str, out: Path) -> Path:
    """A still with a slow camera move (zoom in/out or pan), so nothing stands still."""
    from ops.media_engine.render import FPS
    n = max(2, round(seconds * FPS))
    z = 1.12
    step = (z - 1) / n
    expr = {
        "in": (f"min(1+{step:.5f}*on,{z})", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"),
        "out": (f"max({z}-{step:.5f}*on,1)", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"),
        "left": (str(z), f"(iw-iw/zoom)*(1-on/{n})", "ih/2-(ih/zoom/2)"),
        "right": (str(z), f"(iw-iw/zoom)*on/{n}", "ih/2-(ih/zoom/2)"),
        "up": (str(z), "iw/2-(iw/zoom/2)", f"(ih-ih/zoom)*(1-on/{n})"),
    }[move if move in ("in", "out", "left", "right", "up") else "in"]
    vf = (f"scale={SW * 2}:{SH * 2}:force_original_aspect_ratio=increase,crop={SW * 2}:{SH * 2},"
          f"zoompan=z='{expr[0]}':x='{expr[1]}':y='{expr[2]}':d={n}:s={SW}x{SH}:fps={FPS},setsar=1")
    ff("-i", str(img), "-vf", vf, "-frames:v", str(n), *ENC, "-an", str(out))
    return out


def speak(text: str, out: Path) -> list[dict]:
    """Narrator line with word timings (reuses Emberfall's ElevenLabs call; subscription credits, logged at €0)."""
    words = ep.speak(text, VOICE, out)
    return words


def captions(lines: list[list[dict]], starts: list[float], total: float, out: Path) -> Path:
    """One big yellow word at a time with a small pop, like the example. Placed low (bottom edge ±560 px up, right
    margin 160 px for the buttons) so it never covers faces, and stays inside the TikTok/Reels/Shorts safe zone.
    'PART 2?' at the end, in the middle."""
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {SW}
PlayResY: {SH}
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Word,Anton,130,&H0000FFFF,&H0000FFFF,&H00000000,&H96000000,0,0,0,0,100,100,2,0,1,10,5,2,80,160,560,1
Style: End,Anton,170,&H0000FFFF,&H0000FFFF,&H00000000,&H96000000,0,0,0,0,100,100,4,0,1,11,6,5,40,40,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ev = []
    for words, t0 in zip(lines, starts):
        for j, w in enumerate(words):
            s = t0 + w["start"]
            e = t0 + (words[j + 1]["start"] if j + 1 < len(words) else w["end"] + GAP)
            word = ep._clean(w["w"])
            if word:
                ev.append(f"Dialogue: 1,{_ts(s, True)},{_ts(e, True)},Word,,0,0,0,,"
                          r"{\fscx125\fscy125\t(0,80,\fscx100\fscy100)}" + word)
    ev.append(f"Dialogue: 2,{_ts(total - 1.4, True)},{_ts(total, True)},End,,0,0,0,,"
              r"{\fscx150\fscy150\t(0,150,\fscx100\fscy100)}PART 2?")
    out.write_text(head + "\n".join(ev) + "\n")
    return out


def concat(parts: list[Path], out: Path) -> Path:
    """Hard cuts, like the example."""
    lst = out.with_suffix(".txt")
    lst.write_text("".join(f"file '{p.name}'\n" for p in parts))
    ff("-f", "concat", "-safe", "0", "-i", lst.name, "-c", "copy", out.name, cwd=out.parent)
    return out


def build() -> tuple[Path, float]:
    OUT.mkdir(parents=True, exist_ok=True)
    before = spent()
    _BASE[0] = before
    voices, lines, starts, t = [], [], [], 0.0
    for i, (text, _) in enumerate(SCRIPT):
        v = OUT / f"line_{i + 1:02d}.mp3"
        lines.append(speak(text, v))
        voices.append(v)
        starts.append(round(t, 2))
        t += duration(v) + GAP
    total = t + 1.4  # room for "PART 2?"
    refs = {name: ref_url(name) for name in REFS}
    parts, k = [], 0
    for i, (text, shots) in enumerate(SCRIPT):
        end = starts[i + 1] if i + 1 < len(SCRIPT) else total
        each = (end - starts[i]) / len(shots)
        for pic, ref, move in shots:
            k += 1
            still = OUT / f"shot_{k:02d}.jpg"
            url = kontext(refs[ref], pic, still, 7300 + k) if ref else image(pic, still, seed=7300 + k)
            part = OUT / f"part_{k:02d}.mp4"
            if move == "anim" or MOTION == "all":
                anim = animate(url or ep.data_uri(still), still, f"{pic}, smooth cinematic camera move, lively motion",
                               OUT / f"anim_{k:02d}.mp4")
                ep.clip_shot(anim, each, part)
            else:
                camera(still, each, move, part)
            parts.append(part)
    silent = concat(parts, OUT / "silent.mp4")
    ass = captions(lines, starts, total, OUT / "captions.ass")
    audio = ep.mix_audio(voices, starts, total, OUT / "audio.m4a")
    final = OUT / "world1_part1.mp4"
    ff("-i", silent.name, "-i", audio.name, "-vf", f"ass={ass.name}:fontsdir={ep.FONTS}",
       "-map", "0:v", "-map", "1:a", *ENC, "-c:a", "aac", "-shortest", final.name, cwd=OUT)
    return final, spent() - before


def running(on: bool) -> None:
    """Marker for the dashboard: the 3D office shows the studio as busy while this exists (Jim 27 Dec)."""
    import datetime as dt
    import json
    f = config.DATA / "oddworlds" / "running.json"
    if on:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"task": "Maakt proefshort rare werelden", "since": dt.datetime.now(dt.timezone.utc).isoformat()}))
    else:
        f.unlink(missing_ok=True)


def main() -> None:
    db.init()
    running(True)
    try:
        final, paid = build()
    except costs.BudgetStop as e:
        telegram.send(f"⛔ Proefshort gestopt: {e}")
        return
    except Exception as e:  # noqa: BLE001 - tell Jim instead of failing silently
        telegram.send(f"⚠️ Proefshort mislukt: {type(e).__name__}: {str(e)[:200]}")
        raise
    finally:
        running(False)
    copy = config.DATA / "oddworlds" / "world1_part1.mp4"
    shutil.copy(final, copy)
    telegram.send_video(copy, f"🌍 Proefshort wereld 1, deel 1 (stijl R), {duration(copy):.0f} s, kosten €{paid:.2f}. "
                              "Niets geüpload. Laat in de Claude-thread weten wat beter moet.")


if __name__ == "__main__":
    main()
