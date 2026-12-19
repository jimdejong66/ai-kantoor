"""Proef "volledig bewegend" (Jim 19 Dec 2026). Jim sent a reel (framethesis.studio) where nothing stands still: every
shot is AI video, faces act, the camera moves, and the picture changes every 2-3 s. This makes one Emberfall part that
way, so Jim can compare it with the normal hybrid version before he chooses a rhythm or a budget.

How: the stills and voice lines of the part are reused (free when the part was already made). Every shot becomes a
5 s video (10 s when the line is longer) with a cheaper image-to-video model than the normal Kling Pro
(config.EMBERFALL_FULL_I2V_MODEL). Shots longer than ±3.4 s are cut in two (the second half a punch-in on the same
video), so the picture changes about every 2-3 s. Hard cuts instead of cross-fades, same captions and sound.
Nothing is uploaded: the result goes to Telegram as a proef. Hard stop at config.EMBERFALL_PROEF_CAP_EUR for one run,
on top of the normal budget stop and the Emberfall cap (every call goes through emberfall_pilot.guard).

Run: /proef_beweging [nr] in Telegram, or python -m ops.experiments.emberfall_pilot motion [nr]"""
from pathlib import Path

from ops.experiments import emberfall_pilot as pilot
from ops.integrations import telegram
from ops.media_engine.render import ENC, FPS, duration, ff
from ops.workflows import config, costs

SPLIT_FROM = 3.4   # a shot this long or longer is cut in two (faster pace, like the example reel)
PUNCH = 1.25       # zoom of the second half of a split shot
STRETCH_MAX = 1.12  # a 5 s video may be slowed down this much before a 10 s video is ordered


def part_dir(n: int) -> Path:
    return pilot.OUT if n == 1 else pilot.OUT / f"part{n}"


def default_part() -> int:
    """The newest part whose stills already exist (then only the videos cost money), else the next part."""
    made = [n for n in range(1, 200) if (part_dir(n) / "cartoon" / "shot_01.jpg").exists()]
    if made:
        return max(made)
    from ops.workflows import emberfall
    return emberfall.next_part(emberfall.load())


def clip_seconds(length: float) -> int:
    return 5 if length <= 5 * STRETCH_MAX else 10


def motion_prompt(sh: dict, look: str) -> str:
    """What moves in the shot. Every shot acts: faces, hands, camera."""
    act = ("the character speaks with lively, expressive facial animation, eyes and eyebrows moving, natural "
           "gestures" if sh["voice"] == "r" else
           "the characters move and react naturally, expressive faces, blinking, small gestures")
    extra = f"{sh['motion']}. " if sh.get("motion") else ""
    return (f"{extra}{act}, dynamic cinematic camera movement, hair, cloth, snow and embers moving, smooth "
            f"animated-film motion, keep the same characters and style. {look}")


def estimate(n: int) -> float:
    """EUR incl. VAT for the videos of part n (the stills are already there, or cost ±€0.50 extra)."""
    pilot.select(n)
    d = part_dir(n) / "motion"
    total = 0.0
    for i, sh in enumerate(pilot.SH_):
        if (d / f"move_{i + 1:02d}.mp4").exists():
            continue
        line = part_dir(n) / f"line_{i + 1:02d}.mp3"
        length = duration(line) + 0.55 if line.exists() else 4.0
        total += pilot.anim_eur(clip_seconds(length), config.EMBERFALL_FULL_I2V_USD_PER_S)
    return round(total, 2)


def shot_video(clip: Path, length: float, out: Path) -> Path:
    """Fits a video to its slot (slightly slowed if needed) and, for longer shots, cuts to a punch-in halfway."""
    clip_len = duration(clip)
    f = max(1.0, length / max(clip_len, 0.1))
    base = (f"scale={pilot.SW}:{pilot.SH}:force_original_aspect_ratio=increase,crop={pilot.SW}:{pilot.SH},"
            f"setpts={f:.4f}*PTS,fps={FPS},tpad=stop_mode=clone:stop_duration=0.5,setsar=1")
    if length < SPLIT_FROM:
        ff("-i", str(clip), "-vf", base, "-t", f"{length:.3f}", *ENC, "-an", str(out))
        return out
    h = round(length / 2, 3)
    zw, zh = int(pilot.SW * PUNCH) // 2 * 2, int(pilot.SH * PUNCH) // 2 * 2
    graph = (f"[0:v]{base},split[a][b];[a]trim=0:{h},setpts=PTS-STARTPTS[a1];"
             f"[b]trim={h}:{length:.3f},setpts=PTS-STARTPTS,scale={zw}:{zh},"
             f"crop={pilot.SW}:{pilot.SH}:(iw-{pilot.SW})/2:(ih-{pilot.SH})*0.35,setsar=1[b1];"
             "[a1][b1]concat=n=2:v=1:a=0[v]")
    ff("-i", str(clip), "-filter_complex", graph, "-map", "[v]", "-t", f"{length:.3f}", *ENC, "-an", str(out))
    return out


def run(n: int) -> tuple[Path, float]:
    """Makes the fully moving version of part n. Returns the video and what this run cost (EUR incl. VAT)."""
    pilot.select(n)
    style = "cartoon"
    look = pilot.STYLES[style]
    cap = config.EMBERFALL_PROEF_CAP_EUR
    before = pilot.spent()
    est = estimate(n)
    if est > cap:
        raise costs.BudgetStop(f"proef zou ± €{est:.2f} kosten, de grens voor één proef is €{cap:.2f}")
    pilot.PART.mkdir(parents=True, exist_ok=True)
    voices, lines = [], []
    for i, sh in enumerate(pilot.SH_):  # reused from the normal part: free
        v = pilot.PART / f"line_{i + 1:02d}.mp3"
        lines.append(pilot.speak(sh["line"], pilot.NARRATOR if sh["voice"] == "n" else pilot.ROOK, v))
        voices.append(v)
    timing = pilot.plan([duration(v) for v in voices])
    imgs, urls = pilot.stills(style)
    d = pilot.PART / "motion"
    d.mkdir(parents=True, exist_ok=True)
    parts = []
    for i, (sh, (_, length)) in enumerate(zip(pilot.SH_, timing)):
        out = d / f"move_{i + 1:02d}.mp4"
        secs = clip_seconds(length)
        cost = pilot.anim_eur(secs, config.EMBERFALL_FULL_I2V_USD_PER_S)
        if not out.exists() and pilot.spent() - before + cost > cap:
            raise costs.BudgetStop(f"proefgrens €{cap:.2f} bereikt bij shot {i + 1} van {len(timing)}")
        clip = pilot.animate(pilot.data_uri(imgs[i]) or urls.get(i), imgs[i], motion_prompt(sh, look), out,
                             model=config.EMBERFALL_FULL_I2V_MODEL, seconds=secs,
                             usd_per_s=config.EMBERFALL_FULL_I2V_USD_PER_S, label="emberfall proef beweging")
        parts.append(shot_video(clip, length, d / f"cut_{i:02d}.mp4"))
        pilot.log(f"proef beweging: shot {i + 1}/{len(timing)} klaar")
    listing = d / "concat.txt"
    listing.write_text("".join(f"file '{p.name}'\n" for p in parts))
    silent = d / "silent.mp4"
    ff("-f", "concat", "-safe", "0", "-i", listing.name, *ENC, "-an", silent.name, cwd=d)
    total = sum(t[1] for t in timing)
    ass = pilot.captions(lines, [t[0] for t in timing], total, d / "captions.ass")
    audio = pilot.mix_audio(voices, [t[0] for t in timing], total, d / "audio.m4a")
    final = pilot.PART / f"emberfall_part{n}_beweging.mp4"
    ff("-i", silent.name, "-i", str(audio), "-vf", f"ass={ass.name}:fontsdir={pilot.FONTS}",
       "-map", "0:v", "-map", "1:a", *ENC, "-c:a", "copy", "-shortest", str(final), cwd=d)
    return final, round(pilot.spent() - before, 2)


def main(n: int | None = None) -> None:
    """Runs the proef and reports in Telegram (video, cost, comparison with the normal version)."""
    n = n or default_part()
    try:
        final, paid = run(n)
    except costs.BudgetStop as e:
        telegram.send(f"⛔ Proef volledig bewegend (Part {n}) gestopt door de budgetgrens: {e}")
        return
    except Exception as e:
        telegram.send(f"⚠️ Proef volledig bewegend (Part {n}) lukte niet: {str(e)[:300]}\n"
                      "Al gemaakte video's blijven bewaard; /proef_beweging nog een keer betaalt alleen wat ontbreekt.")
        raise
    from ops.workflows import emberfall
    normal = (emberfall.load()["parts"].get(str(n)) or {}).get("cost")
    shots = len(pilot.SH_)
    cmp = f"De gewone versie kostte €{normal:.2f}.\n" if isinstance(normal, (int, float)) else ""
    model = config.EMBERFALL_FULL_I2V_MODEL.split("/")[1]
    telegram.send_video(final, f"🧪 Proef volledig bewegend: Emberfall Part {n}\n"
                        f"Alle {shots} scènes bewegen ({model}), beeldwissel ± elke 2-3 s.\n"
                        f"Kosten deze proef: €{paid:.2f}. {cmp}"
                        "Dit is alleen een proef: er wordt niets geüpload. Vergelijk hem met de gewone versie en "
                        "laat in de chat weten wat je ervan vindt.")
