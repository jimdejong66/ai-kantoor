"""Emberfall render engine (Jim, 16 Dec 2026; hybrid version 16-17 Dec). Makes one part of the series as a 9:16 short.

Hybrid image-to-video (Emberfall v2): every shot first gets a still in the fixed cartoon style; only the hook (shot
1), the cliffhanger (last shot) and at most one action shot in the middle become real 5 s video (image-to-video on
fal.ai, Kling 2.6 Pro). The other shots are stills joined with soft cross-fades. Fixed characters (Rook, Cinder,
Aldric...) are drawn from their reference picture every time (assets/characters/ or /karakter in Telegram; without
one, a portrait is made once and reused), so they look the same in every part.
Voice: narrator (George) + Rook (Liam), ElevenLabs subscription credits. Big titles like @arcadia.rpg.
Every paid call goes through guard() (general budget stop + Emberfall cap per budget month) and costs.record with
units 'emberfall: ...'; files already made are reused, so a second run only pays for what is missing.

Run: python -m ops.experiments.emberfall_pilot [cartoon|dry|motion] [part number]   (dry = script + cost estimate, free;
motion = proef with every shot moving, see emberfall_motion.py)"""
import base64
import json
import re
import shutil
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
KONTEXT_USD = 0.04
ANIM_S = 5
XFADE = 0.35  # soft cross-fade between shots (seconds)

from ops.experiments.emberfall_story import CHARACTERS, episode, has_script, shots

EP, SH_, N, PART = {}, [], 1, OUT  # set by select()


def select(n: int) -> None:
    """Work on part n. Part 1 keeps its first folder (data/emberfall-pilot), later parts get partN/."""
    global EP, SH_, N, PART
    EP, SH_, N, PART = episode(n), shots(n), n, (OUT if n == 1 else OUT / f"part{n}")


STYLES = {
    "cartoon": ("stylised 3D animated feature film still, soft rounded shapes, expressive faces with big eyes, "
                "rich cinematic lighting, warm orange and cold blue palette, highly detailed render"),
    "realistic": ("cinematic photorealistic film still, 35mm anamorphic lens, shallow depth of field, "
                  "moody natural light, gritty medieval fantasy epic, film grain"),
}



def spent() -> float:
    """Emberfall costs (fal.ai images/video, Claude scriptwriter) in this budget month (21st to 20th).
    Logged without a video id (a videos row would enter the Made or Broke pipeline)."""
    where, args = costs.in_budget_month()
    with db.connect() as con:
        row = con.execute("SELECT COALESCE(SUM(cost_eur_incl_vat),0) FROM costs WHERE units LIKE 'emberfall%' "
                          f"AND {where}", args).fetchone()
    return float(row[0])


def guard(est: float) -> None:
    """Hard limits before every paid call: the general monthly stop and Emberfall's own cap (€25, Jim 16 Dec)."""
    costs.guard(est)
    cap = config.EMBERFALL_MONTHLY_CAP_EUR
    if spent() + est > cap:
        raise costs.BudgetStop(f"Emberfall-maandgrens: €{spent():.2f} + €{est:.2f} > €{cap:.2f} "
                               "(budgetmaand vanaf de 21e).")


def log(msg: str) -> None:
    print(time.strftime("%H:%M:%S"), msg, flush=True)


def data_uri(path: Path) -> str | None:
    """fal accepts images inline, so a saved picture can be reused without its (expiring) fal link."""
    if not path.exists() or config.mock("fal"):
        return None
    mime = {".png": "image/png", ".webp": "image/webp"}.get(path.suffix.lower(), "image/jpeg")
    return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode()


REF_EXT = (".png", ".jpg", ".jpeg", ".webp")


def uploaded_ref(char: str) -> Path | None:
    """Jim's own reference picture of a fixed character, if there is one."""
    for d in (config.DATA / "characters", config.ROOT / "assets" / "characters"):
        for ext in REF_EXT:
            if (d / f"{char}{ext}").exists():
                return d / f"{char}{ext}"
    return None


def ref_for(char: str, look: str, seed: int) -> Path:
    """The fixed reference picture of a character: Jim's upload, else Rook's portrait from part 1, else a portrait
    made once (FLUX dev, ±€0.03) and kept in data/characters/auto/, so every later part reuses the same face."""
    up = uploaded_ref(char)
    if up:
        return up
    legacy = OUT / "cartoon" / "ref_rook.jpg"
    if char == "rook" and legacy.exists():
        return legacy
    auto = config.DATA / "characters" / "auto" / f"{char}.jpg"
    auto.parent.mkdir(parents=True, exist_ok=True)
    image(f"{look}, character reference portrait of {CHARACTERS[char]}, waist-up, facing the camera, "
          "plain soft background", auto, seed + sum(map(ord, char)))
    return auto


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
    body = {"prompt": "Keep this exact same character (same face, colours, markings, hair and clothes). " + prompt +
            ". Vertical composition, no text.", "image_url": ref_url, "aspect_ratio": "9:16",
            "output_format": "jpeg", "seed": seed}
    url = _fal_post("fal-ai/flux-pro/kontext", body)["images"][0]["url"]
    out.write_bytes(requests.get(url, timeout=120).content)
    url_file.write_text(url)
    costs.record("fal", est, "emberfall: " + "emberfall kontext image")
    return url


def anim_eur(seconds: int = ANIM_S, usd_per_s: float | None = None) -> float:
    return costs.usd_to_eur_incl_vat((usd_per_s or config.EMBERFALL_I2V_USD_PER_S) * seconds)


def _image_key(model: str) -> str:
    """Kling 2.6 and newer take 'start_image_url'; older Kling, Hailuo, Wan and Seedance take 'image_url'."""
    return "start_image_url" if re.search(r"kling-video/(v2\.6|v3|o1|o3)", model) else "image_url"


def animate(start_url: str | None, still: Path, prompt: str, out: Path, model: str | None = None,
            seconds: int = ANIM_S, usd_per_s: float | None = None, label: str = "emberfall animation") -> Path:
    """Image-to-video (default Kling 2.6 Pro), 5 s, no audio (queue API: submit, poll, fetch)."""
    if out.exists():
        return out
    est = anim_eur(seconds, usd_per_s)
    guard(est)
    if config.mock("fal") or not start_url:
        ff("-loop", "1", "-i", str(still), "-t", str(seconds), "-vf", f"scale={SW}:{SH}", *ENC, "-an", str(out))
        costs.record("fal", 0.0, "emberfall: " + "mock animation")
        return out
    model = model or config.EMBERFALL_I2V_MODEL
    head = {"Authorization": f"Key {config.FAL_KEY}"}
    body = {"prompt": prompt, _image_key(model): start_url, "duration": str(seconds),
            "negative_prompt": "blur, distort, low quality, text, extra fingers, morphing face"}
    if "v2.6" in model:
        body["generate_audio"] = False
    r = requests.post(f"https://queue.fal.run/{model}", headers=head, timeout=60, json=body)
    r.raise_for_status()
    job = r.json()
    costs.record("fal", est, "emberfall: " + f"{label} {seconds}s ({model.split('/')[1]})")  # billed once submitted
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
    """(start, length) per shot: the line plus a breath; the punch line and the cliffhanger get room to land."""
    out, t = [], 0.0
    for i, d in enumerate(voice_lens):
        length = d + 0.55
        if i >= len(voice_lens) - 2:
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
    ev = [f"Dialogue: 2,{_ts(0, True)},{_ts(total, True)},Part,,0,0,0,,PART {N}",
          f"Dialogue: 2,{_ts(0, True)},{_ts(total, True)},Title,,0,0,0,,{EP['title']}"]
    for i, (words, t0) in enumerate(zip(lines, starts)):
        if i == EP["slam"][0]:  # the punch line becomes a big slam title
            s = t0 + words[0]["start"]
            ev.append(f"Dialogue: 3,{_ts(s, True)},{_ts(starts[i + 1], True)},Big,,0,0,0,,"
                      r"{\fscx160\fscy160\t(0,180,\fscx100\fscy100)}" + EP["slam"][1])
            continue
        for j in range(0, len(words), 2):
            g = words[j:j + 2]
            s = t0 + g[0]["start"]
            e = t0 + (words[j + 2]["start"] if j + 2 < len(words) else g[-1]["end"] + 0.25)
            txt = " ".join(r"{\c&H0000DCFF&}" + _clean(w["w"]) + r"{\c&HFFFFFF&}" if _clean(w["w"]).strip("!?") in EP["keywords"]
                           else _clean(w["w"]) for w in g)
            ev.append(f"Dialogue: 1,{_ts(s, True)},{_ts(e, True)},Cap,,0,0,0,,"
                      r"{\fscx115\fscy115\t(0,90,\fscx100\fscy100)}" + txt)
    ev.append(f"Dialogue: 3,{_ts(total - 1.9, True)},{_ts(total, True)},End,,0,0,0,,"
              r"{\fad(150,0)}" + EP["next"])
    out.write_text(head + "\n".join(ev) + "\n")
    return out


def still_shot(img: Path, seconds: float, out: Path) -> Path:
    """A still that fills the 9:16 frame (no Ken Burns zoom: Jim 16 Dec, hybrid version)."""
    vf = f"scale={SW}:{SH}:force_original_aspect_ratio=increase,crop={SW}:{SH},fps={FPS},setsar=1"
    ff("-loop", "1", "-i", str(img), "-vf", vf, "-t", f"{seconds:.2f}", *ENC, "-an", str(out))
    return out


def clip_shot(video: Path, seconds: float, out: Path) -> Path:
    """A 5 s animation fitted to the shot: cut when the line is shorter, last frame held when it is longer."""
    vf = (f"scale={SW}:{SH}:force_original_aspect_ratio=increase,crop={SW}:{SH},fps={FPS},"
          f"tpad=stop_mode=clone:stop_duration={max(0.0, seconds - ANIM_S + 0.1):.2f},setsar=1")
    ff("-i", str(video), "-vf", vf, "-t", f"{seconds:.2f}", *ENC, "-an", str(out))
    return out


def crossfade(parts: list[Path], timing: list[tuple[float, float]], out: Path) -> Path:
    """Joins the shots with soft cross-fades. Every part except the last is XFADE longer than its slot, and each fade
    starts exactly at the next shot's start, so pictures and voice lines stay in sync."""
    if len(parts) == 1:
        shutil.copy(parts[0], out)
        return out
    args, graph = [], []
    for i, p in enumerate(parts):
        args += ["-i", str(p)]
        graph.append(f"[{i}:v]settb=AVTB,fps={FPS},format=yuv420p[v{i}]")
    last = "v0"
    for k in range(1, len(parts)):
        graph.append(f"[{last}][v{k}]xfade=transition=fade:duration={XFADE}:offset={timing[k][0]:.3f}[x{k}]")
        last = f"x{k}"
    ff(*args, "-filter_complex", ";".join(graph), "-map", f"[{last}]", *ENC, "-an", str(out))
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
        graph += ";[vo]apad[a]"  # pad with silence to the full length (video is never cut short)
    ff(*args, "-filter_complex", graph, "-map", "[a]", "-t", f"{total:.2f}", "-ac", "2", "-c:a", "aac", "-b:a", "160k",
       str(out))
    return out


def stills(style: str) -> tuple[list[Path], dict[int, str | None]]:
    """A still for every shot (fixed characters from their reference). Files already made are reused for free."""
    look = STYLES[style]
    d = PART / style
    d.mkdir(parents=True, exist_ok=True)
    seed = 7100 if style == "cartoon" else 7200
    refs: dict[str, str | None] = {}
    imgs, urls = [], {}
    for i, sh in enumerate(SH_):
        p = d / f"shot_{i + 1:02d}.jpg"
        if sh["still_from"] is not None:
            imgs.append(None)  # filled below from the other shot's still (no extra cost)
            continue
        if sh["char"]:
            if sh["char"] not in refs:
                ref = ref_for(sh["char"], look, seed)
                refs[sh["char"]] = data_uri(ref) or (ref.with_suffix(".url").read_text()
                                                     if ref.with_suffix(".url").exists() else None)
            urls[i] = kontext(refs[sh["char"]], f"{look}. {sh['picture']}", p, seed + i)
        else:
            urls[i] = image(f"{look}, {sh['picture']}", p, seed + i)
        imgs.append(p)
    for i, sh in enumerate(SH_):
        if sh["still_from"] is not None:
            imgs[i], urls[i] = imgs[sh["still_from"]], urls.get(sh["still_from"])
    return imgs, urls


def build(style: str, voices: list[Path], lines: list[list[dict]], timing: list[tuple[float, float]]) -> Path:
    """Stills for every shot, 5 s video for the hook, the cliffhanger and at most one action shot, then cross-fade
    montage, captions and sound."""
    look = STYLES[style]
    d = PART / style
    imgs, urls = stills(style)
    anims = {}
    for i, sh in enumerate(SH_):
        if sh["animate"]:
            anims[i] = animate(urls.get(i) or data_uri(imgs[i]), imgs[i], f"{sh['motion']}. {look}",
                               d / f"anim_{i + 1:02d}.mp4")
    log(f"{style}: beelden klaar ({len(anims)} bewegend), montage")
    parts = []
    for i, (start, length) in enumerate(timing):
        seconds = length + (XFADE if i < len(timing) - 1 else 0)
        part = d / f"part_{i:02d}.mp4"
        clip_shot(anims[i], seconds, part) if i in anims else still_shot(imgs[i], seconds, part)
        parts.append(part)
    silent = crossfade(parts, timing, d / "silent.mp4")
    total = sum(t[1] for t in timing)
    ass = captions(lines, [t[0] for t in timing], total, d / "captions.ass")
    audio = mix_audio(voices, [t[0] for t in timing], total, PART / "audio.m4a")
    final = PART / f"emberfall_part{N}_{style}.mp4"
    ff("-i", silent.name, "-i", str(audio), "-vf", f"ass={ass.name}:fontsdir={FONTS}",
       "-map", "0:v", "-map", "1:a", *ENC, "-c:a", "copy", "-shortest", str(final), cwd=d)
    return final


# ---------- cost estimate and dry run ----------
def estimate(n: int, script_eur: float = 0.0) -> dict:
    """What part n will cost (EUR incl. VAT), without any paid call. Files already made count as free."""
    select(n)
    d = PART / "cartoon"
    img_eur = costs.usd_to_eur_incl_vat(costs.image_cost_usd(*GEN))
    kon_eur = costs.usd_to_eur_incl_vat(KONTEXT_USD)
    rows = {"stills": 0, "stills_eur": 0.0, "character_stills": 0, "character_stills_eur": 0.0,
            "new_references": [], "references_eur": 0.0, "animations": 0, "animations_eur": 0.0,
            "script_eur": round(script_eur, 2), "voice_chars": sum(len(s["line"]) for s in SH_)}
    for i, sh in enumerate(SH_):
        if sh["still_from"] is None and not (d / f"shot_{i + 1:02d}.jpg").exists():
            key = "character_stills" if sh["char"] else "stills"
            rows[key] += 1
            rows[key + "_eur"] += kon_eur if sh["char"] else img_eur
        if sh["animate"] and not (d / f"anim_{i + 1:02d}.mp4").exists():
            rows["animations"] += 1
            rows["animations_eur"] += anim_eur()
    for char in sorted({s["char"] for s in SH_ if s["char"]}):
        has_auto = (config.DATA / "characters" / "auto" / f"{char}.jpg").exists()
        if not uploaded_ref(char) and not has_auto and not (char == "rook" and (OUT / "cartoon" / "ref_rook.jpg").exists()):
            rows["new_references"].append(char)
            rows["references_eur"] += img_eur
    rows["total_eur"] = round(sum(v for k, v in rows.items() if k.endswith("_eur")), 2)
    return {k: round(v, 2) if isinstance(v, float) else v for k, v in rows.items()}


def dry_run(n: int, rewrite: bool = False) -> str:
    """/test_emberfall_dry: the full script of part n and what it will cost. Calls NO fal.ai and NO ElevenLabs.
    Only when part n has no script yet, Claude writes it (±€0.05-0.15); it is saved and used for the real part."""
    from ops.experiments import emberfall_writer
    from ops.workflows import emberfall
    before = spent()
    if rewrite or not has_script(n):
        emberfall_writer.write(n, emberfall.next_day_label(n), force=rewrite)
    script_eur = spent() - before
    est = estimate(n, script_eur)
    sh = shots(n)
    lines = []
    for i, s in enumerate(sh):
        who = "ROOK" if s["voice"] == "r" else "Verteller"
        tag = " 🎬 bewegend" if s["animate"] else ""
        char = f" [{s['char']}]" if s["char"] else ""
        lines.append(f"{i + 1}. {who}: \"{s['line']}\"{char}{tag}")
    refs = (", ".join(est["new_references"]) + " (eenmalig, of upload een eigen plaatje)") if est["new_references"] else "geen"
    left = config.EMBERFALL_MONTHLY_CAP_EUR - spent()
    return (f"🧪 Emberfall Part {n} – proefrun (gratis: geen fal.ai, geen ElevenLabs)\n"
            f"Titel: {EP['title']}\nYouTube-titel: {EP['yt_title']}\n\n" + "\n".join(lines) +
            f"\n\n💶 Verwachte kosten Part {n}:\n"
            f"• {est['stills']} gewone beelden: €{est['stills_eur']:.2f}\n"
            f"• {est['character_stills']} beelden met vaste personages: €{est['character_stills_eur']:.2f}\n"
            f"• nieuwe referentieportretten: {refs}: €{est['references_eur']:.2f}\n"
            f"• {est['animations']} bewegende scènes van {ANIM_S} s: €{est['animations_eur']:.2f}\n"
            f"• stem ({est['voice_chars']} tekens): binnen het ElevenLabs-abonnement, €0\n"
            f"• script door Claude (deze proefrun): €{est['script_eur']:.2f}\n"
            f"Totaal: ± €{est['total_eur']:.2f} (incl. btw)\n"
            f"Emberfall-budget deze budgetmaand: €{spent():.2f} van €{config.EMBERFALL_MONTHLY_CAP_EUR:.0f} "
            f"gebruikt, nog €{max(0.0, left):.2f}.\n\nGoed zo? Het echte deel wordt vanzelf gemaakt volgens het schema, "
            f"of meteen met /emberfall {n}.")


def run(style: str = "cartoon") -> Path:
    PART.mkdir(parents=True, exist_ok=True)
    before = spent()
    voices, lines = [], []
    for i, sh in enumerate(SH_):
        v = PART / f"line_{i + 1:02d}.mp3"
        lines.append(speak(sh["line"], NARRATOR if sh["voice"] == "n" else ROOK, v))
        voices.append(v)
    timing = plan([duration(v) for v in voices])
    log(f"stem klaar, lengte {sum(t[1] for t in timing):.1f} s")
    final = build(style, voices, lines, timing)
    paid = spent()
    from ops.workflows import emberfall
    emberfall.offer(N, final, paid - before)  # approval card in Telegram: ✅ Goedkeuren = upload to YouTube Shorts
    log(f"klaar: {final} | €{paid - before:.2f}")
    return final


def main() -> None:
    """python -m ops.experiments.emberfall_pilot [cartoon|dry|dry-new|motion] [part number]"""
    arg = sys.argv[1] if len(sys.argv) > 1 else "cartoon"
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 2
    db.init()
    if arg == "motion":  # /proef_beweging: one part fully moving, as a proef (Jim 19 Dec)
        from ops.experiments import emberfall_motion
        emberfall_motion.main(int(sys.argv[2]) if len(sys.argv) > 2 else None)
        return
    if arg.startswith("dry"):
        try:
            telegram.send(dry_run(n, rewrite=arg == "dry-new"))
        except costs.BudgetStop as e:
            telegram.send(f"⛔ Proefrun Part {n} gestopt door de budgetgrens: {e}")
        except Exception as e:
            telegram.send(f"⚠️ Proefrun Part {n} lukte niet: {str(e)[:300]}")
            raise
        return
    from ops.workflows import emberfall
    emberfall.make(n)


if __name__ == "__main__":
    main()
