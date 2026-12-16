"""Emberfall pilot (Jim, 16 Dec 2026): one test episode of the new animated shorts series, NOT part of the pipeline.

Part 1 "THE TAILOR'S EGG" (script from the concept doc), made twice from the same voice-over:
a stylised 3D-cartoon version and a realistic cinematic version, so Jim can choose a style on screen.

Per style: 1 character reference of Rook (FLUX dev), Rook's shots made from that reference (FLUX Kontext, keeps
the face the same), the other shots with FLUX dev, and 1 animated moment (Kling 2.6 Pro, 5 s, the egg hatching).
Voice: narrator (George) + Rook (Liam), ElevenLabs subscription credits. Big titles like @arcadia.rpg.
Every paid call goes through costs.guard/record (video id 'emberfall-pilot'); files already made are reused,
so a second run only pays for what is missing. Started with /emberfall in Telegram; the result goes to Telegram.

Run: python -m ops.experiments.emberfall_pilot [cartoon|realistic|both]"""
import base64
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import requests

from ops.integrations import telegram
from ops.media_engine.render import ENC, FPS, _ts, duration, ff
from ops.workflows import config, costs, db

VID = "emberfall-pilot"
OUT = config.DATA / VID
SW, SH = 1080, 1920
GEN = (720, 1280)  # 0.92 MP = billed as 1 MP on FLUX dev
FONTS = config.ROOT / "assets" / "fonts"
NARRATOR = "JBFqnCBsd6RMkjVDRZzb"  # George: British, warm storyteller
ROOK = "TX3LPaxmHKxFdv7VOQHJ"      # Liam: young
KONTEXT_USD, KLING_USD_PER_S = 0.04, 0.07

WORLD = ("a cold medieval mountain kingdom, slate roofs dusted with snow, stone town square, "
         "heraldic banners, torchlight and grey winter sky")
ROOK_LOOK = ("Rook, an 18-year-old tailor's apprentice, lean, messy dark brown hair, grey-green eyes, "
             "thin scar through his left eyebrow, patched mustard-brown linen tunic, "
             "a leather measuring cord around his neck")
ALDRIC_LOOK = ("Aldric Vane, a young nobleman with slicked-back dark auburn hair and a sharp cold face, black fur-trimmed coat "
               "with a gold ember-shaped clasp, a small slate-blue dragon perched on his shoulder")
WARDEN_LOOK = ("a Bone Warden knight in bone-white plate armour with a ridged skull-like helm and a long grey cloak")
EGG = "a plain dull grey egg the size of a melon, with faint hairline cracks"

STYLES = {
    "cartoon": ("stylised 3D animated feature film still, soft rounded shapes, expressive faces with big eyes, "
                "rich cinematic lighting, warm orange and cold blue palette, highly detailed render"),
    "realistic": ("cinematic photorealistic film still, 35mm anamorphic lens, shallow depth of field, "
                  "moody natural light, gritty medieval fantasy epic, film grain"),
}

# (voice, line, picture, kind) kind: img = FLUX dev, rook = Kontext from Rook's reference, anim = Kling from shot 6
SHOTS = [
    ("n", "In Emberfall, you're born with an egg. On your eighteenth birthday, it decides who you are.",
     f"close-up of {EGG} resting on a wooden tailor's table between needles, thread spools and folded cloth", "img"),
    ("n", "Worms dig. Wolves trade. Dragons rule.",
     f"wide shot of a crowded town square in {WORLD}, rows of 18-year-olds each holding an egg, "
     "nobles in rich furs watching from a high stone balcony", "img"),
    ("r", "I'm Rook. Tailor's son. Everyone already knows what I'll get.",
     f"{ROOK_LOOK}, sitting in a small cluttered tailor workshop, needle and thread in hand, the grey egg on the "
     "bench beside him, he looks up at the camera with a tired half smile", "rook"),
    ("n", "A beetle. A hawk. Another worm. The crowd loves it.",
     "town square, eggs cracking open in young people's hands, a shiny black beetle and a brown hawk emerging, "
     "the crowd laughing and cheering", "img"),
    ("n", "Up there, the nobles wait for their dragons. They always get them.",
     f"{ALDRIC_LOOK}, standing on a high stone balcony above the square, looking down with a smug smirk", "img"),
    ("r", "Then my egg got hot. Too hot.",
     f"{ROOK_LOOK}, standing in the snowy town square, holding the grey egg in both hands as it glows bright orange "
     "from inside through its cracks, his face lit orange, eyes wide with shock", "rook"),
    ("n", "The Wardens don't like surprises.",
     f"{WARDEN_LOOK} stepping forward through the crowd in the town square, gloved hand on the hilt of his sword", "img"),
    ("r", "Oh no. Not here... not in front of everyone!",  # Jim 16 Dec: "no, no, no" sounded robotic
     "the glowing egg cracks open in the young man's hands, bright sparks and embers burst out, "
     "the crowd behind him flinches back, camera slowly pushes in", "anim"),
    ("n", "Rank: Ember.",
     "extreme close-up of a tiny newborn dragon hatchling, charcoal-grey scales with glowing orange ember cracks, "
     "bright amber eyes, sitting in broken eggshell, wisps of smoke", "img"),
    ("n", "And the whole square went silent.",
     f"close-up of {ALDRIC_LOOK}, his face twisted in fury, knuckles white on the balcony railing", "img"),
]
KEYWORDS = {"EGG", "DRAGONS", "RULE", "ROOK", "HOT", "WARDENS", "EMBER", "SILENT", "EMBERFALL", "EVERYONE"}


CAP_EUR = 4.0  # hard limit for this pilot on top of the monthly stop


def spent() -> float:
    """Costs are logged without a video id (a videos row would enter the production pipeline)."""
    with db.connect() as con:
        row = con.execute("SELECT COALESCE(SUM(cost_eur_incl_vat),0) FROM costs WHERE units LIKE 'emberfall:%'").fetchone()
    return float(row[0])


def guard(est: float) -> None:
    costs.guard(est)
    if spent() + est > CAP_EUR:
        raise costs.BudgetStop(f"Emberfall-proefgrens: €{spent():.2f} + €{est:.2f} > €{CAP_EUR:.2f}.")


def log(msg: str) -> None:
    print(time.strftime("%H:%M:%S"), msg, flush=True)


# ---------- paid calls ----------
def _fal_post(model: str, body: dict, timeout: int = 240) -> dict:
    r = requests.post(f"https://fal.run/{model}", headers={"Authorization": f"Key {config.FAL_KEY}"}, json=body,
                      timeout=timeout)
    r.raise_for_status()
    return r.json()


def _mock_image(prompt: str, out: Path) -> None:
    from PIL import Image, ImageDraw
    img = Image.new("RGB", GEN, (40 + hash(prompt) % 80, 50, 80))
    ImageDraw.Draw(img).multiline_text((20, 20), "\n".join(re.findall(".{1,40}", prompt[:400])), fill=(230, 230, 230))
    img.save(out, quality=90)


def image(prompt: str, out: Path, seed: int) -> str | None:
    """FLUX dev. Returns the image URL (needed for Kontext/Kling) or None in mock mode."""
    url_file = out.with_suffix(".url")
    if out.exists():
        return url_file.read_text() if url_file.exists() else None
    est = costs.usd_to_eur_incl_vat(costs.image_cost_usd(*GEN))
    guard(est)
    if config.mock("fal"):
        _mock_image(prompt, out)
        costs.record("fal", 0.0, "emberfall: " + "mock image")
        return None
    body = {"prompt": prompt + ", no text, no watermark, no letters", "image_size": {"width": GEN[0], "height": GEN[1]},
            "num_images": 1, "output_format": "jpeg", "enable_safety_checker": True, "seed": seed}
    url = _fal_post("fal-ai/flux/dev", body)["images"][0]["url"]
    out.write_bytes(requests.get(url, timeout=120).content)
    url_file.write_text(url)
    costs.record("fal", est, "emberfall: " + f"emberfall image {GEN[0]}x{GEN[1]}")
    return url


def kontext(ref_url: str | None, prompt: str, out: Path, seed: int) -> str | None:
    """FLUX Kontext: the same Rook (face, hair, clothes) in a new scene."""
    url_file = out.with_suffix(".url")
    if out.exists():
        return url_file.read_text() if url_file.exists() else None
    est = costs.usd_to_eur_incl_vat(KONTEXT_USD)
    guard(est)
    if config.mock("fal") or not ref_url:
        _mock_image("KONTEXT " + prompt, out)
        costs.record("fal", 0.0, "emberfall: " + "mock kontext")
        return None
    body = {"prompt": "Keep this exact same young man (same face, hair, scar and clothes). " + prompt +
            ". Vertical composition, no text.", "image_url": ref_url, "aspect_ratio": "9:16",
            "output_format": "jpeg", "seed": seed}
    url = _fal_post("fal-ai/flux-pro/kontext", body)["images"][0]["url"]
    out.write_bytes(requests.get(url, timeout=120).content)
    url_file.write_text(url)
    costs.record("fal", est, "emberfall: " + "emberfall kontext image")
    return url


def animate(start_url: str | None, still: Path, prompt: str, out: Path) -> Path:
    """Kling 2.6 Pro image-to-video, 5 s, no audio (queue API: submit, poll, fetch)."""
    if out.exists():
        return out
    est = costs.usd_to_eur_incl_vat(KLING_USD_PER_S * 5)
    guard(est)
    if config.mock("fal") or not start_url:
        ff("-loop", "1", "-i", str(still), "-t", "5", "-vf", f"scale={SW}:{SH}", *ENC, "-an", str(out))
        costs.record("fal", 0.0, "emberfall: " + "mock animation")
        return out
    model = "fal-ai/kling-video/v2.6/pro/image-to-video"
    head = {"Authorization": f"Key {config.FAL_KEY}"}
    r = requests.post(f"https://queue.fal.run/{model}", headers=head, timeout=60, json={
        "prompt": prompt, "start_image_url": start_url, "duration": "5", "generate_audio": False,
        "negative_prompt": "blur, distort, low quality, text, extra fingers, morphing face"})
    r.raise_for_status()
    job = r.json()
    costs.record("fal", est, "emberfall: " + "emberfall animation 5s (Kling 2.6 Pro)")  # billed once submitted
    for _ in range(120):  # up to 20 minutes
        time.sleep(10)
        s = requests.get(job["status_url"], headers=head, timeout=60).json()
        if s.get("status") == "COMPLETED":
            break
    else:
        raise RuntimeError("animatie duurde langer dan 20 minuten")
    res = requests.get(job["response_url"], headers=head, timeout=60).json()
    out.write_bytes(requests.get(res["video"]["url"], timeout=300).content)
    return out


def speak(text: str, voice: str, out: Path) -> list[dict]:
    """One line with word timings. Rook gets a slightly livelier setting than the narrator."""
    tfile, said = out.with_suffix(".json"), out.with_suffix(".txt")
    if out.exists() and tfile.exists() and (not said.exists() or said.read_text() == text):
        return json.loads(tfile.read_text())
    if config.mock("elevenlabs"):
        from ops.integrations.elevenlabs import _mock_tts
        align = _mock_tts(text, out)
    else:
        settings = dict(config.ELEVENLABS_VOICE_SETTINGS)
        settings.update({"stability": 0.45, "style": 0.3, "speed": 0.95} if voice == NARRATOR else
                        {"stability": 0.35, "style": 0.5, "speed": 1.0})
        r = requests.post(f"https://api.elevenlabs.io/v1/text-to-speech/{voice}/with-timestamps",
                          headers={"xi-api-key": config.ELEVENLABS_API_KEY, "Content-Type": "application/json"},
                          json={"text": text, "model_id": config.ELEVENLABS_MODEL, "voice_settings": settings},
                          timeout=120)
        r.raise_for_status()
        body = r.json()
        out.write_bytes(base64.b64decode(body["audio_base64"]))
        align = body["alignment"]
    costs.record("elevenlabs", 0.0, "emberfall: " + f"{int(len(text) * config.ELEVENLABS_CREDITS_PER_CHAR)} credits "
                 f"({len(text)} chars, subscription)")
    from ops.integrations.elevenlabs import _paragraph_timings
    words = _paragraph_timings([text], align, 0.0)[0]["words"]
    tfile.write_text(json.dumps(words))
    said.write_text(text)
    return words


# ---------- montage ----------
def plan(voice_lens: list[float]) -> list[tuple[float, float]]:
    """(start, length) per shot: the line plus a breath; the animated shot is at least its 5 s; a punch line
    like 'Rank: Ember.' gets room to land."""
    out, t = [], 0.0
    for i, d in enumerate(voice_lens):
        length = d + 0.55
        if SHOTS[i][3] == "anim":
            length = max(length, 5.0)
        if i in (8, 9):
            length = max(length + 1.0, 3.2)
        length = max(length, 2.6)
        out.append((round(t, 2), round(length, 2)))
        t += length
    return out


def _clean(w: str) -> str:
    return re.sub(r"[^\w!?'’.-]", "", w).strip(".").replace("{", "").replace("}", "").upper()


def captions(lines: list[list[dict]], starts: list[float], total: float, out: Path) -> Path:
    """Arcadia-style: big 'PART 1' + yellow episode title at the top, captions 2 words at a time, keywords yellow,
    'RANK: EMBER' slam and 'PART 2 FRIDAY' at the end."""
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {SW}
PlayResY: {SH}
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Part,Anton,150,&H00FFFFFF,&H00FFFFFF,&H00000000,&H96000000,0,0,0,0,100,100,4,0,1,9,5,8,40,40,150,1
Style: Title,Anton,96,&H0000DCFF,&H0000DCFF,&H00000000,&H96000000,0,0,0,0,100,100,3,0,1,8,4,8,40,40,320,1
Style: Cap,Anton,112,&H00FFFFFF,&H00FFFFFF,&H00000000,&H96000000,0,0,0,0,100,100,2,0,1,8,4,2,60,60,560,1
Style: Big,Anton,190,&H0030A0FF,&H0030A0FF,&H00000000,&H96000000,0,0,0,0,100,100,6,0,1,11,6,5,40,40,0,1
Style: End,Anton,120,&H0000DCFF,&H0000DCFF,&H00000000,&H96000000,0,0,0,0,100,100,4,0,1,9,5,5,40,40,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ev = [f"Dialogue: 2,{_ts(0, True)},{_ts(total, True)},Part,,0,0,0,,PART 1",
          f"Dialogue: 2,{_ts(0, True)},{_ts(total, True)},Title,,0,0,0,,THE TAILOR'S EGG"]
    for i, (words, t0) in enumerate(zip(lines, starts)):
        if i == 8:  # 'Rank: Ember.' is the slam title itself
            s = t0 + words[0]["start"]
            ev.append(f"Dialogue: 3,{_ts(s, True)},{_ts(starts[i + 1], True)},Big,,0,0,0,,"
                      r"{\fscx160\fscy160\t(0,180,\fscx100\fscy100)}RANK:\NEMBER")
            continue
        for j in range(0, len(words), 2):
            g = words[j:j + 2]
            s = t0 + g[0]["start"]
            e = t0 + (words[j + 2]["start"] if j + 2 < len(words) else g[-1]["end"] + 0.25)
            txt = " ".join(r"{\c&H0000DCFF&}" + _clean(w["w"]) + r"{\c&HFFFFFF&}" if _clean(w["w"]).strip("!?") in KEYWORDS
                           else _clean(w["w"]) for w in g)
            ev.append(f"Dialogue: 1,{_ts(s, True)},{_ts(e, True)},Cap,,0,0,0,,"
                      r"{\fscx115\fscy115\t(0,90,\fscx100\fscy100)}" + txt)
    ev.append(f"Dialogue: 3,{_ts(total - 1.9, True)},{_ts(total, True)},End,,0,0,0,,"
              r"{\fad(150,0)}PART 2\NFRIDAY")  # Jim 16 Dec: Part 1 goes live today, Part 2 on Friday
    out.write_text(head + "\n".join(ev) + "\n")
    return out


MOVES = ["min(1+0.0009*on,1.18)", "max(1.18-0.0009*on,1)", "1.12", "min(1+0.0012*on,1.22)"]


def still_shot(img: Path, seconds: float, i: int, out: Path) -> Path:
    n = max(1, round(seconds * FPS))
    z = MOVES[i % len(MOVES)]
    x = "(iw-iw/zoom)*on/%d" % n if z == "1.12" else "iw/2-(iw/zoom/2)"
    vf = (f"scale={SW}:{SH}:force_original_aspect_ratio=increase,crop={SW}:{SH},scale={SW * 3 // 2}:{SH * 3 // 2},"
          f"zoompan=z='{z}':x='{x}':y='ih/2-(ih/zoom/2)':d={n}:s={SW}x{SH}:fps={FPS},setsar=1")
    ff("-loop", "1", "-i", str(img), "-vf", vf, "-frames:v", str(n), *ENC, "-an", str(out))
    return out


def clip_shot(video: Path, seconds: float, out: Path) -> Path:
    vf = (f"scale={SW}:{SH}:force_original_aspect_ratio=increase,crop={SW}:{SH},fps={FPS},"
          f"tpad=stop_mode=clone:stop_duration={max(0.0, seconds - 4.9):.2f},setsar=1")
    ff("-i", str(video), "-vf", vf, "-t", f"{seconds:.2f}", *ENC, "-an", str(out))
    return out


def music_file() -> Path | None:
    files = sorted((config.ROOT / "assets" / "music").glob("*.mp3"))
    pref = [f for f in files if re.search(r"epic|cinematic|dark|tension|drama", f.name, re.I)]
    return (pref or files or [None])[0]


def mix_audio(voices: list[Path], starts: list[float], total: float, out: Path) -> Path:
    args, parts = [], []
    for i, (v, s) in enumerate(zip(voices, starts)):
        args += ["-i", str(v)]
        ms = int((s + 0.2) * 1000)
        parts.append(f"[{i}:a]aresample=44100,adelay={ms}|{ms}[v{i}]")
    n = len(voices)
    mix = "".join(f"[v{i}]" for i in range(n))
    graph = ";".join(parts) + f";{mix}amix=inputs={n}:normalize=0[vo]"
    m = music_file()
    if m:
        args += ["-stream_loop", "-1", "-i", str(m)]
        graph += (f";[{n}:a]aresample=44100,volume=0.12,afade=t=out:st={total - 2:.2f}:d=2[mu];"
                  "[vo][mu]amix=inputs=2:normalize=0[a]")
    else:
        graph += ";[vo]anull[a]"
    ff(*args, "-filter_complex", graph, "-map", "[a]", "-t", f"{total:.2f}", "-ac", "2", "-c:a", "aac", "-b:a", "160k",
       str(out))
    return out


def build_style(style: str, styles_run: list[str], voices: list[Path], lines: list[list[dict]], timing: list[tuple[float, float]]) -> Path:
    look = STYLES[style]
    d = OUT / style
    d.mkdir(parents=True, exist_ok=True)
    seed = 7100 if style == "cartoon" else 7200
    ref_url = image(f"{look}, character portrait of {ROOK_LOOK}, standing in a doorway of {WORLD}, "
                    "waist-up, looking at the camera", d / "ref_rook.jpg", seed)
    imgs, urls = [], {}
    for i, (_, _, pic, kind) in enumerate(SHOTS):
        p = d / f"shot_{i + 1:02d}.jpg"
        if kind == "rook":
            urls[i] = kontext(ref_url, f"{look}. {pic}", p, seed + i)
        elif kind == "img":
            urls[i] = image(f"{look}, {pic}", p, seed + i)
        imgs.append(p)
    anim = animate(urls.get(5), imgs[5], SHOTS[7][2] + f". {look}", d / "anim_08.mp4")
    imgs[7] = imgs[5]
    log(f"{style}: beelden klaar, montage")
    parts = []
    for i, (start, length) in enumerate(timing):
        part = d / f"part_{i:02d}.mp4"
        clip_shot(anim, length, part) if SHOTS[i][3] == "anim" else still_shot(imgs[i], length, i, part)
        parts.append(part)
    (d / "parts.txt").write_text("".join(f"file '{p.name}'\n" for p in parts))
    ff("-f", "concat", "-safe", "0", "-i", "parts.txt", "-c", "copy", "silent.mp4", cwd=d)
    total = sum(t[1] for t in timing)
    ass = captions(lines, [t[0] for t in timing], total, d / "captions.ass")
    audio = OUT / "audio.m4a"
    if style == styles_run[0]:  # remix every run (free): a changed line must reach both versions
        mix_audio(voices, [t[0] for t in timing], total, audio)
    final = OUT / f"emberfall_part1_{style}.mp4"
    ff("-i", str(d / "silent.mp4"), "-i", str(audio), "-vf", f"ass={ass.name}:fontsdir={FONTS}",
       "-map", "0:v", "-map", "1:a", *ENC, "-c:a", "copy", "-shortest", str(final), cwd=d)
    return final


def comparison(styles: list[str], out: Path) -> Path | None:
    """Same 3 shots side by side: top row cartoon, bottom row realistic."""
    from PIL import Image, ImageDraw, ImageFont
    rows = [s for s in styles if (OUT / s / "shot_03.jpg").exists()]
    if len(rows) < 2:
        return None
    cw, ch, lab = 360, 640, 70
    sheet = Image.new("RGB", (cw * 3, (ch + lab) * len(rows)), (12, 12, 16))
    font = ImageFont.truetype(str(FONTS / "Anton-Regular.ttf"), 48)
    for r, s in enumerate(rows):
        ImageDraw.Draw(sheet).text((20, r * (ch + lab) + 8), s.upper(), font=font, fill=(255, 220, 0))
        for c, n in enumerate((3, 6, 9)):
            im = Image.open(OUT / s / f"shot_{n:02d}.jpg").convert("RGB").resize((cw, ch))
            sheet.paste(im, (c * cw, r * (ch + lab) + lab))
    sheet.save(out, quality=88)
    return out


def run(styles: list[str]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    before = spent()
    voices, lines = [], []
    for i, (who, text, _, _) in enumerate(SHOTS):
        v = OUT / f"line_{i + 1:02d}.mp3"
        lines.append(speak(text, NARRATOR if who == "n" else ROOK, v))
        voices.append(v)
    timing = plan([duration(v) for v in voices])
    log(f"stem klaar, lengte {sum(t[1] for t in timing):.1f} s")
    finals = [build_style(s, styles, voices, lines, timing) for s in styles]
    paid = spent()
    sheet = comparison(styles, OUT / "vergelijking.jpg")
    if sheet:
        telegram.send_photo(sheet, "🐉 Emberfall stijlvoorbeeld: boven cartoon, onder realistisch (zelfde 3 scènes).")
    for f in finals:
        style = "cartoon" if "cartoon" in f.name else "realistisch"
        telegram.send_video(f, f"🐉 Emberfall Part 1, proef ({style}). Nog niet gepubliceerd.")
    telegram.send(f"🐉 Emberfall-proef klaar ({len(finals)} versies, {sum(t[1] for t in timing):.0f} s).\n"
                  f"Kosten deze run: €{paid - before:.2f} (totaal proef €{paid:.2f}, incl. btw). "
                  "Stem viel binnen het ElevenLabs-abonnement.\nZeg in de Claude-thread welke stijl je wilt.")
    log(f"klaar: {', '.join(str(f) for f in finals)} | €{paid:.2f}")


def main() -> None:
    arg = sys.argv[1] if len(sys.argv) > 1 else "both"
    styles = list(STYLES) if arg == "both" else [arg]
    db.init()
    try:
        run(styles)
    except costs.BudgetStop as e:
        telegram.send(f"⛔ Emberfall-proef gestopt door de budgetgrens: {e}")
    except Exception as e:  # tell Jim instead of failing silently
        telegram.send(f"⚠️ Emberfall-proef liep vast: {str(e)[:300]}\n"
                      f"Al betaald: €{spent():.2f}. Opnieuw proberen met /emberfall "
                      "(al gemaakte beelden worden hergebruikt).")
        raise


if __name__ == "__main__":
    main()
