"""FFmpeg montage: 16:9 main video from stills + voice, and 9:16 shorts with big captions.

Every scene has one still (AI image upscaled to 1080p, or a code-made chart/map). Scenes longer than
SHOT_SECONDS are split into several shots with a different slow camera move, so the picture changes every 6-8 s.
"""
import json
import math
import subprocess
from pathlib import Path

from ops.workflows import config

FPS = 30
W, H = config.VIDEO_SIZE
SW, SH = config.SHORT_SIZE
ENC = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-r", str(FPS)]


def ff(*args: str, cwd: Path | None = None) -> None:
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args], check=True, cwd=cwd)


def duration(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True, check=True).stdout
    return float(out.strip())


# Slow camera moves (zoom in / zoom out / pan left / pan right); zoompan works on an oversized frame to avoid jitter.
MOVES = [
    ("min(1.0+0.0007*on,1.15)", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"),
    ("max(1.15-0.0007*on,1.0)", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"),
    ("1.12", "(iw-iw/zoom)*on/{n}", "ih/2-(ih/zoom/2)"),
    ("1.12", "(iw-iw/zoom)*(1-on/{n})", "ih/2-(ih/zoom/2)"),
]


def shot(still: Path, seconds: float, move: int, out: Path, still_chart: bool = False) -> Path:
    frames = max(1, round(seconds * FPS))
    if still_chart:  # charts and cards: very gentle zoom so text stays readable
        z, x, y = "min(1.0+0.0002*on,1.04)", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
    else:
        z, x, y = MOVES[move % len(MOVES)]
    vf = (f"scale={W * 2}:{H * 2},zoompan=z='{z}':x='{x.format(n=frames)}':y='{y}':d={frames}:s={W}x{H}:fps={FPS},"
          f"setsar=1")
    ff("-loop", "1", "-i", str(still), "-vf", vf, "-frames:v", str(frames), *ENC, "-an", str(out))
    return out


def plan_shots(timings: list[dict], total: float) -> list[tuple[int, float]]:
    """Returns (scene index, seconds) per shot. A scene runs until the next scene starts (no gaps, no black)."""
    shots = []
    for i, t in enumerate(timings):
        start = 0.0 if i == 0 else t["start"]
        end = timings[i + 1]["start"] if i + 1 < len(timings) else total
        length = max(0.5, end - start)
        parts = max(1, math.ceil(length / (config.SHOT_SECONDS + 1)))
        for _ in range(parts):
            shots.append((i, length / parts))
    return shots


def main_video(folder: Path, stills: list[Path], kinds: list[str], timings: list[dict], voice: Path,
               out: Path, music: Path | None = None, style: str = "", verdict: str = "") -> Path:
    """style "robot" (long_v2) or "cartoon" (long_story); anything else or an error: classic slow camera moves."""
    work = folder / "shots"
    work.mkdir(exist_ok=True)
    total = duration(voice) + 0.8
    silent = folder / "video_silent.mp4"
    done = False
    if style in ("robot", "cartoon"):
        try:
            import copy
            from ops.media_engine import long_story, long_v2
            mod = long_v2 if style == "robot" else long_story
            mod.render(copy.deepcopy(timings), stills, kinds, total, silent.resolve(), verdict=verdict)
            done = True
        except Exception as e:  # never lose the video over the new style
            print(f"{style} style failed, using classic montage: {e}")
            _log_fallback(out, style, e)
    if not done:
        files = []
        for k, (scene, seconds) in enumerate(plan_shots(timings, total)):
            f = work / f"shot_{k:03d}.mp4"
            shot(stills[scene], seconds, k, f, still_chart=kinds[scene] == "chart")
            files.append(f)
        (work / "list.txt").write_text("".join(f"file '{f.name}'\n" for f in files))
        ff("-f", "concat", "-safe", "0", "-i", "list.txt", "-c", "copy", str(silent.resolve()), cwd=work)
    if music and music.exists():
        audio = ["-i", str(voice), "-stream_loop", "-1", "-i", str(music), "-filter_complex",
                 "[1:a]loudnorm=I=-14:TP=-1.5[v];[2:a]volume=0.07[m];[v][m]amix=inputs=2:duration=first:normalize=0[a]",
                 "-map", "0:v", "-map", "[a]"]
    else:
        audio = ["-i", str(voice), "-map", "0:v", "-map", "1:a", "-af", "loudnorm=I=-14:TP=-1.5"]
    ff("-i", str(silent), *audio, "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-shortest", str(out))
    return out


def _ts(t: float, ass: bool = False) -> str:
    h, rem = divmod(max(0.0, t), 3600)
    m, s = divmod(rem, 60)
    if ass:
        return f"{int(h)}:{int(m):02d}:{s:05.2f}"
    return f"{int(h):02d}:{int(m):02d}:{int(s):02d},{int((s % 1) * 1000):03d}"


def srt(timings: list[dict], out: Path, words_per_line: int = 8) -> Path:
    """Subtitle file for the long-form video (uploaded or kept for reference; not burned in)."""
    lines, n = [], 1
    for t in timings:
        ws = t["words"]
        for i in range(0, len(ws), words_per_line):
            g = ws[i:i + words_per_line]
            lines.append(f"{n}\n{_ts(g[0]['start'])} --> {_ts(g[-1]['end'])}\n{' '.join(w['w'] for w in g)}\n")
            n += 1
    out.write_text("\n".join(lines))
    return out


def _short_ass(words: list[dict], hook: str, t0: float, out: Path) -> Path:
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {SW}
PlayResY: {SH}

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,DejaVu Sans,86,&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,7,2,2,60,60,520,1
Style: Hook,DejaVu Sans,78,&H003DA3E8,&H00FFFFFF,&H00000000,&HAA000000,-1,0,0,0,100,100,0,0,3,18,0,8,70,70,260,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ev = []
    if hook:
        ev.append(f"Dialogue: 1,{_ts(0, True)},{_ts(2.2, True)},Hook,,0,0,0,,{hook.upper()}")
    for i in range(0, len(words), 3):
        g = words[i:i + 3]
        start, end = g[0]["start"] - t0, (words[i + 3]["start"] if i + 3 < len(words) else g[-1]["end"]) - t0
        text = " ".join(w["w"] for w in g).replace("{", "(").replace("}", ")")
        ev.append(f"Dialogue: 0,{_ts(start, True)},{_ts(end, True)},Cap,,0,0,0,,{text.upper()}")
    out.write_text(head + "\n".join(ev) + "\n")
    return out


def _outro(spec: dict) -> str:
    """Last-seconds banner of a short that sends viewers to the full video (Jim's growth plan, 13 Dec 2026)."""
    from ops.media_engine.short_v2 import DEFAULT_OUTRO
    text = " ".join(str(spec.get("outro") or "").split())
    return text if text and len(text.split()) <= 6 and len(text) <= 34 else DEFAULT_OUTRO  # too long: half a sentence reads wrong


def short(main: Path, timings: list[dict], spec: dict, out: Path, max_seconds: float = 58.0,
          stills: list[Path] | None = None, kinds: list[str] | None = None, style: str | None = None,
          story_images: list[Path] | None = None) -> Path:
    """9:16 short. Style "v2" (default since 10 Dec 2026, Jim's choice): switching shots with stage, office,
    full-frame images and the robot narrator (ops/media_engine/short_v2.py). Style "classic" or any v2 error:
    blurred background, 16:9 picture in the middle, big word captions."""
    a, b = int(spec["from_scene"]) - 1, int(spec["to_scene"]) - 1
    a, b = max(0, a), min(len(timings) - 1, max(a, b))
    t0 = timings[a]["start"]
    t1 = min(timings[b]["end"] + 0.4, t0 + max_seconds)
    words = [w for t in timings[a:b + 1] for w in t["words"] if w["start"] < t1]
    style = style or config.SHORT_STYLE
    if style == "clip" and stills and words:
        try:
            return _clip_short(main, t0, t1, words, spec, out, story_images or stills[a:b + 1],
                               ["image"] * len(story_images) if story_images else (kinds or ["image"] * len(stills))[a:b + 1])
        except Exception as e:  # never lose a short over the new style
            print(f"clip-style short failed, using v2 style: {e}")
            _log_fallback(out, "clip", e)
            style = "v2"
    if style == "story" and story_images and words:
        try:
            from ops.media_engine import short_story
            audio = out.with_suffix(".m4a")
            ff("-ss", f"{t0:.2f}", "-to", f"{t1:.2f}", "-i", str(main.resolve()), "-vn", "-c:a", "aac", "-b:a", "192k",
               str(audio.resolve()))
            rel = [dict(w=w["w"], start=w["start"] - t0, end=w["end"] - t0) for w in words]
            short_story.make(rel, story_images, audio, out, hook=spec.get("hook", ""),
                             verdict=str(spec.get("verdict", "")).upper(), outro=_outro(spec))
            audio.unlink(missing_ok=True)
            return out
        except Exception as e:
            print(f"short_story failed, using v2 style: {e}")
            _log_fallback(out, "tekenfilm", e)
            style = "v2"
    if style == "v2" and stills and words:
        try:
            from ops.media_engine import short_v2
            audio = out.with_suffix(".m4a")
            ff("-ss", f"{t0:.2f}", "-to", f"{t1:.2f}", "-i", str(main.resolve()), "-vn", "-c:a", "aac", "-b:a", "192k",
               str(audio.resolve()))
            rel = [dict(w=w["w"], start=w["start"] - t0, end=w["end"] - t0) for w in words]
            short_v2.make(rel, stills[a:b + 1], (kinds or ["image"] * len(stills))[a:b + 1], audio, out,
                          hook=spec.get("hook", ""), verdict=str(spec.get("verdict", "")).upper(), outro=_outro(spec))
            audio.unlink(missing_ok=True)
            return out
        except Exception as e:  # never lose a short over the new style
            print(f"short_v2 failed, using classic style: {e}")
            _log_fallback(out, "robot", e)
    ass = _short_ass(words, spec.get("hook", ""), t0, out.with_suffix(".ass"))
    vf = (f"[0:v]split[a][b];[a]scale={SW}:{SH}:force_original_aspect_ratio=increase,crop={SW}:{SH},gblur=sigma=30,"
          f"eq=brightness=-0.12[bg];[b]scale={SW}:-2[fg];[bg][fg]overlay=0:(H-h)/2-80,ass={ass.name}[v]")
    ff("-ss", f"{t0:.2f}", "-to", f"{t1:.2f}", "-i", str(main.resolve()), "-filter_complex", vf, "-map", "[v]", "-map", "0:a",
       *ENC, "-c:a", "aac", "-b:a", "160k", str(out.resolve()), cwd=out.parent)
    return out


def _clip_short(main: Path, t0: float, t1: float, words: list[dict], spec: dict, out: Path,
                pics: list[Path], kinds: list[str]) -> Path:
    """Shorts in the clip style (Jim, 14 Dec 2026): the video's own pictures full screen, ONE big yellow word at a
    time, the hook in a white box on top for the whole short, and "full story" in the last seconds.
    Reuses the clipping code (clip.render); no extra AI calls."""
    from ops.media_engine import clip, short_v2
    audio, raw = out.with_suffix(".m4a"), out.with_name(out.stem + "_raw.mp4")
    ff("-ss", f"{t0:.2f}", "-to", f"{t1:.2f}", "-i", str(main.resolve()), "-vn", "-c:a", "aac", "-b:a", "192k",
       str(audio.resolve()))
    rel = [dict(w=w["w"], start=w["start"] - t0, end=w["end"] - t0) for w in words]
    try:
        short_v2.pictures(rel, pics, kinds, audio, raw)
        dur = duration(raw)
        punch, prev = [], ""
        for w in rel:  # numbers and names are shown a size bigger (same rule as the v2 keywords)
            if short_v2._is_key(w["w"], prev):
                punch.append(w["w"])
            prev = w["w"]
        verdict = str(spec.get("verdict", "")).upper()
        labels = [dict(at=max(0.0, dur - 4.0), text=verdict)] if verdict in ("MADE", "BROKE") else []
        clip.render(raw, 0.0, dur, rel, spec.get("hook", ""), out, cta=_outro(spec), emphasis=punch, labels=labels)
    finally:
        audio.unlink(missing_ok=True)
        raw.unlink(missing_ok=True)
        out.with_suffix(".ass").unlink(missing_ok=True)
    return out


def _log_fallback(out: Path, style: str, err: Exception) -> None:
    """Makes a style fallback visible (dashboard events + server log) instead of only printing it."""
    try:
        from ops.workflows import db
        db.event("editor", f"{out.name}: {style}-stijl mislukt, oude stijl gebruikt ({type(err).__name__}: {str(err)[:150]})",
                 out.parent.parent.name)
    except Exception:
        pass


def contact_sheet(stills: list[Path], out: Path, cols: int = 8) -> Path:
    """Small overview image of all visuals, sent to Jim with the Gate 3 package."""
    from PIL import Image
    rows = max(1, math.ceil(len(stills) / cols))
    sheet = Image.new("RGB", (cols * 240, rows * 135), "black")
    for i, s in enumerate(stills):
        sheet.paste(Image.open(s).convert("RGB").resize((240, 135)), ((i % cols) * 240, (i // cols) * 135))
    sheet.save(out, quality=85)
    return out


def save_json(obj, path: Path) -> None:
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False))
