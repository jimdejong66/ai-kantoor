"""Clipping branch: one 9:16 clip from a campaign source, in the style of big clip accounts (Jim, 14 Dec 2026):
- the picture fills the whole screen (centre crop); 'breed' keeps the old look (whole picture on a blurred copy);
- captions ONE word at a time, big yellow Anton letters with a thick black edge, each word 'pops' in;
  punch words (!, ?, or chosen by the clip-scout) are a size bigger;
- the hook is a short tweet-like sentence (black on a white rounded box, may end with one emoji), on screen
  for the whole clip;
- now and then a sound label such as *RECEIVES A CALL* (chosen by the clip-scout, true to the transcript);
- the campaign's call-to-action in the last 4 seconds;
- our own touch (Jim, 17 Dec: TikTok favours clips that add something): a gentle punch-zoom on the punchline
  and our own short reaction line popping up there;
- a look to test (Jim, 20 Dec): split screen, the clip on top and moving 'filler' below (gameplay Jim sends with
  /vulbeeld, else our own code-made satisfying loops), which keeps the eye busy and makes the clip less of a copy."""
import random
import re
import subprocess
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from ops.media_engine.render import ENC, SH, SW, _ts, ff
from ops.workflows import config

FONTS_DIR = config.ROOT / "assets" / "fonts"
CAP_FONT = "Anton"  # assets/fonts/Anton-Regular.ttf (SIL Open Font License), found by libass via fontsdir
BOX_FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
EMOJI_FONT = "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf"  # package fonts-noto-color-emoji
HOOK_TOP = 200     # top of the hook box (whole clip)
CTA_BOTTOM = 250   # distance from the bottom of the call-to-action box (last 4 s)
EDGE_ZOOM = 1.0    # Jim 17 Dec: no extra zoom (1.08 + 1.3 was too much on top of the 9:16 crop)
PUNCH_ZOOM = 1.15  # gentle zoom on the punchline (Jim 17 Dec: 1.3 was too much)
PUNCH_S = 2.5      # how long the punch-zoom and the reaction line stay
PUNCH_FACE_Y = 0.35  # zoom towards the upper middle, where faces usually are
REACTION_TOP = 760  # our reaction box sits in the middle, clear of hook, captions and call-to-action
CAP_BOTTOM = 640   # distance of the one-word captions from the bottom (a bit below the middle, like Liu)
SPLIT_H = SH // 2  # split screen: the clip fills the top half, the filler the bottom half
SPLIT_CAP_BOTTOM = SH - SPLIT_H - 70  # captions sit on the seam between the two halves
SPLIT_REACTION_TOP = SPLIT_H + 190    # our reaction line goes in the bottom half, clear of the captions
FILLER_DIR = config.DATA / "filler"   # Jim's own gameplay videos (/vulbeeld)
# free fallback: a colourful 'game of life' animation, made by FFmpeg itself (no one else's footage)
FILLER_LIFE = ("life=s=180x160:mold=20:r=30:ratio=0.12:death_color=#101018:life_color=#ffd400:mold_color=#1c1640,"
               "scale={w}:{h}:flags=neighbor")
EMOJI = re.compile("[☀-➿\U0001F000-\U0001FAFF]")
EMOJI_EXTRA = re.compile("[️‍\U0001F3FB-\U0001F3FF]")


def _clean(s: str) -> str:
    return s.replace("{", "(").replace("}", ")").replace("\\", "/").replace("\n", " ")


def _word(w: str) -> str:
    """What is shown of one spoken word: upper case, no commas or full stops, keeps ! ? and apostrophes."""
    w = re.sub(r"[^\w!?'’%$&-]", "", w.strip()).strip("-")
    return _clean(w).upper()


def _key(w: str) -> str:
    return re.sub(r"[^a-z0-9]", "", w.lower())


def captions(words: list[dict], t0: float, t1: float, out: Path, emphasis=(), labels=(), style: str = "word",
             cap_bottom: int = CAP_BOTTOM) -> Path:
    """ASS file: one word at a time (pop-in), bigger punch words, and the sound labels (absolute times in `labels`).
    style 'phrase' (a look to test): up to three white words at a time instead of one big yellow word."""
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {SW}
PlayResY: {SH}
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{CAP_FONT},150,&H0000DCFF,&H0000DCFF,&H00000000,&H96000000,0,0,0,0,100,100,2,0,1,9,4,2,40,40,{cap_bottom},1
Style: Phr,{CAP_FONT},115,&H00FFFFFF,&H00FFFFFF,&H00000000,&H96000000,0,0,0,0,100,100,1,0,1,7,3,2,60,60,{cap_bottom},1
Style: Lbl,{CAP_FONT},72,&H00E6E6E6,&H00E6E6E6,&H00000000,&H96000000,0,0,0,0,100,100,3,0,1,6,2,8,60,60,560,1
Style: Cta,DejaVu Sans,54,&H00FFFFFF,&H00FFFFFF,&H00E85C3F,&H00E85C3F,-1,0,0,0,100,100,0,0,3,18,0,2,80,80,250,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    punch = {_key(e) for e in emphasis if _key(e)}
    ev = []
    inside = [w for w in words if w["start"] >= t0 - 0.05 and w["end"] <= t1 + 0.3]
    shown = [(w, _word(w["w"])) for w in inside]
    shown = [(w, s) for w, s in shown if s.strip("!?'’")]
    if style == "phrase":
        groups = [shown[i:i + 3] for i in range(0, len(shown), 3)]
        for gi, grp in enumerate(groups):
            start = max(0.0, grp[0][0]["start"] - t0)
            nxt = groups[gi + 1][0][0]["start"] - t0 if gi + 1 < len(groups) else grp[-1][0]["end"] - t0 + 0.3
            end = min(max(nxt, start + 0.2), grp[-1][0]["end"] - t0 + 0.8, t1 - t0)
            text = " ".join(t for _, t in grp)
            ev.append(f"Dialogue: 0,{_ts(start, True)},{_ts(max(start + 0.05, end), True)},Phr,,0,0,0,,"
                      r"{\fscx115\fscy115\t(0,90,\fscx100\fscy100)}" + text)
        shown = []
    for i, (w, text) in enumerate(shown):
        start = max(0.0, w["start"] - t0)
        nxt = shown[i + 1][0]["start"] - t0 if i + 1 < len(shown) else w["end"] - t0 + 0.3
        end = min(max(nxt, start + 0.12), w["end"] - t0 + 0.8, t1 - t0)  # no word lingers through a long pause
        big = text.endswith(("!", "?")) or _key(text) in punch
        size = r"\fscx125\fscy125" if big else ""
        pop = r"{\fscx135\fscy135\t(0,90," + (size or r"\fscx100\fscy100") + ")}" if not big else \
              r"{\fscx150\fscy150\t(0,110," + size + ")}"
        ev.append(f"Dialogue: 0,{_ts(start, True)},{_ts(max(start + 0.05, end), True)},Cap,,0,0,0,,{pop}{text}")
    for lb in labels:
        at = float(lb.get("at", 0)) - t0
        txt = _clean(str(lb.get("text", ""))).strip(" *").upper()
        if txt and 0 <= at < t1 - t0:
            ev.append(f"Dialogue: 1,{_ts(at, True)},{_ts(min(at + 1.8, t1 - t0), True)},Lbl,,0,0,0,,"
                      r"{\fad(80,120)}" + f"*{txt}*")
    out.write_text(head + "\n".join(ev) + "\n", encoding="utf-8")
    return out


def split_emoji(text: str) -> tuple[str, str]:
    """('text without emoji', 'first emoji or empty')."""
    found = EMOJI.findall(text)
    plain = " ".join(EMOJI_EXTRA.sub("", EMOJI.sub("", text)).split())
    return plain, (found[0] if found else "")


def _emoji_image(ch: str, height: int):
    """Colour emoji as a small RGBA image, or None when the emoji font is missing."""
    try:
        font = ImageFont.truetype(EMOJI_FONT, 109)  # Noto Color Emoji only exists at size 109
    except OSError:
        return None
    im = Image.new("RGBA", (160, 160), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((10, 10), ch, font=font, embedded_color=True)
    box = im.getbbox()
    if not box:
        return None
    im = im.crop(box)
    return im.resize((max(1, round(im.width * height / im.height)), height), Image.LANCZOS)


def box_image(text: str, out: Path, size: int, wrap: int, top: int | None = None, bottom: int | None = None) -> Path:
    """Transparent full-frame PNG: black bold text on a white rounded box, centred; one emoji at the end is drawn in colour."""
    try:
        font = ImageFont.truetype(BOX_FONT, size)
    except OSError:
        font = ImageFont.load_default(size)
    plain, emo = split_emoji(_clean(text))
    lines = textwrap.wrap(plain, width=wrap)[:3] or [""]
    img = Image.new("RGBA", (SW, SH), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    asc, desc = font.getmetrics()
    line_h, gap = asc + desc, int(size * 0.18)
    widths = [d.textlength(ln, font=font) for ln in lines]
    icon = _emoji_image(emo, int(size * 1.05)) if emo else None
    icon_w = (icon.width + int(size * 0.25)) if icon else 0
    widths[-1] += icon_w
    w, h = int(max(widths)), len(lines) * line_h + (len(lines) - 1) * gap
    pad_x, pad_y = int(size * 0.6), int(size * 0.45)
    y0 = top if top is not None else SH - (bottom or 0) - h - 2 * pad_y
    x0 = (SW - w) // 2 - pad_x
    d.rounded_rectangle((x0, y0, x0 + w + 2 * pad_x, y0 + h + 2 * pad_y), radius=int(size * 0.45),
                        fill=(255, 255, 255, 255))
    y = y0 + pad_y
    for i, ln in enumerate(lines):
        lx = (SW - widths[i]) / 2
        d.text((lx, y), ln, font=font, fill=(0, 0, 0, 255))
        if icon and i == len(lines) - 1:
            ix = int(lx + widths[i] - icon.width)
            img.alpha_composite(icon, (ix, int(y + (line_h - icon.height) / 2)))
        y += line_h + gap
    img.save(out)
    return out


def big_text_image(text: str, out: Path, size: int = 84, wrap: int = 18, top: int = HOOK_TOP) -> Path:
    """Transparent full-frame PNG: big white Anton letters with a thick black edge, no box (a hook look to test)."""
    try:
        font = ImageFont.truetype(str(FONTS_DIR / "Anton-Regular.ttf"), size)
    except OSError:
        font = ImageFont.load_default(size)
    plain, emo = split_emoji(_clean(text))
    lines = textwrap.wrap(plain.upper(), width=wrap)[:3] or [""]
    img = Image.new("RGBA", (SW, SH), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    asc, desc = font.getmetrics()
    line_h = asc + desc
    icon = _emoji_image(emo, int(size * 0.9)) if emo else None
    y = top
    for i, ln in enumerate(lines):
        w = d.textlength(ln, font=font) + ((icon.width + 16) if icon and i == len(lines) - 1 else 0)
        x = (SW - w) / 2
        d.text((x, y), ln, font=font, fill=(255, 255, 255, 255), stroke_width=8, stroke_fill=(0, 0, 0, 255))
        if icon and i == len(lines) - 1:
            img.alpha_composite(icon, (int(x + w - icon.width), int(y + (line_h - icon.height) / 2)))
        y += line_h
    img.save(out)
    return out


def filler_files() -> list[Path]:
    return sorted(p for p in FILLER_DIR.glob("*.mp4") if p.stat().st_size > 0) if FILLER_DIR.exists() else []


def _length(video: Path) -> float:
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
                           capture_output=True, text=True, timeout=30)
        return float(r.stdout.strip() or 0)
    except (ValueError, OSError, subprocess.SubprocessError):
        return 0.0


def filler_input(dur: float, rand=random) -> list[str]:
    """FFmpeg input for the bottom half: a random stretch of one of Jim's filler videos (sound is never used),
    else one of our own code-made satisfying loops, else FFmpeg's 'life' animation."""
    files = filler_files()
    if files:
        f = rand.choice(files)
        at = rand.uniform(0, max(0.0, _length(f) - dur - 1))
        return ["-stream_loop", "-1", "-ss", f"{at:.2f}", "-t", f"{dur:.2f}", "-i", str(f.resolve())]
    from ops.media_engine import satisfying  # Jim 20 Dec: satisfying loops work better for doomscrollers
    loops = satisfying.files(make_missing=not config.FORCE_MOCK)
    if loops:
        f = rand.choice(loops)
        at = rand.uniform(0, max(0.0, satisfying.SECONDS - dur - 1))
        return ["-stream_loop", "-1", "-ss", f"{at:.2f}", "-t", f"{dur:.2f}", "-i", str(f.resolve())]
    return ["-f", "lavfi", "-t", f"{dur:.2f}", "-i", FILLER_LIFE.format(w=SW // 2 * 2, h=SPLIT_H)]


def render(source: Path, start: float, end: float, words: list[dict], hook: str, out: Path, cta: str = "",
           emphasis=(), labels=(), frame: str = "fill", look: dict | None = None, punch: float | None = None,
           reaction: str = "") -> Path:
    """look: the variant being tested, e.g. {'cap': 'word'|'phrase', 'hook': 'box'|'big', 'layout': 'full'|'split'}
    (default: word + box + full screen).
    punch: second in the source of the punchline (zoom + reaction there); without it the middle of the clip."""
    look = look or {}
    out.parent.mkdir(parents=True, exist_ok=True)
    split = look.get("layout") == "split" and frame != "fit"
    ass = captions(words, start, end, out.with_suffix(".ass"), emphasis, labels, style=look.get("cap", "word"),
                   cap_bottom=SPLIT_CAP_BOTTOM if split else CAP_BOTTOM)
    dur = end - start
    inputs = ["-ss", f"{start:.2f}", "-t", f"{dur:.2f}", "-i", str(source.resolve())]
    if split:
        inputs += filler_input(dur)
    boxes = []  # (png, enable-expression or '' for the whole clip)
    if hook.strip():
        hook_png = out.with_name(out.stem + "_hook.png")
        boxes.append((big_text_image(hook, hook_png) if look.get("hook") == "big"
                      else box_image(hook, hook_png, 50, 30, top=HOOK_TOP), ""))
    at = (punch - start) if punch is not None and start + 1 <= punch < end - 0.5 else dur / 2
    until = min(at + PUNCH_S, dur)
    if reaction.strip():
        until_r = min(until, max(at + 1.2, dur - 4.0))  # gone before the call-to-action box comes in
        boxes.append((box_image(reaction, out.with_name(out.stem + "_react.png"), 50, 24,
                                top=SPLIT_REACTION_TOP if split else REACTION_TOP),
                      f"between(t,{at:.2f},{until_r:.2f})"))
    if cta.strip():
        boxes.append((box_image(cta, out.with_name(out.stem + "_cta.png"), 54, 26, bottom=CTA_BOTTOM),
                      f"gte(t,{max(3.2, dur - 4.0):.2f})"))
    if frame == "fit":  # whole picture on a darker blurred copy of itself (the look before 14 Dec)
        graph = (f"[0:v]split[a][b];[a]scale={SW}:{SH}:force_original_aspect_ratio=increase,crop={SW}:{SH},"
                 f"boxblur=24:2,eq=brightness=-0.18[bg];[b]scale={SW}:{SH}:force_original_aspect_ratio=decrease[fg];"
                 f"[bg][fg]overlay=(W-w)/2:(H-h)/2")
    else:  # fill the screen: centre crop, like the big clip accounts
        th = SPLIT_H if split else SH  # height of the clip's own part of the screen

        def zoomed(z: float, fy: float) -> str:
            w, h = int(SW * z) // 2 * 2, int(th * z) // 2 * 2
            return (f"scale={w}:{h}:force_original_aspect_ratio=increase,"
                    f"crop={SW}:{th}:(iw-{SW})/2:(ih-{th})*{fy},setsar=1")
        top_fy = PUNCH_FACE_Y if split else 0.5  # a half-height crop keeps the faces, which sit in the upper middle
        graph = (f"[0:v]split[v0][v1];[v0]{zoomed(EDGE_ZOOM, top_fy)}[base];[v1]{zoomed(EDGE_ZOOM * PUNCH_ZOOM, PUNCH_FACE_Y)}[pz];"
                 f"[base][pz]overlay=0:0:enable='between(t,{at:.2f},{until:.2f})'")
        if split:
            graph += (f"[top];[1:v]scale={SW}:{SH - SPLIT_H}:force_original_aspect_ratio=increase,"
                      f"crop={SW}:{SH - SPLIT_H},setsar=1,fps=30[low];[top][low]vstack=inputs=2:shortest=1")
    graph += f",ass={ass.name}:fontsdir={FONTS_DIR}[s0]"
    first = 2 if split else 1  # input 1 is the filler in split screen
    for i, (png, when) in enumerate(boxes, start=1):
        inputs += ["-i", png.name]
        graph += f";[s{i - 1}][{i + first - 1}:v]overlay=0:0" + (f":enable='{when}'" if when else "") + f"[s{i}]"
    ff(*inputs, "-filter_complex", graph,
       "-map", f"[s{len(boxes)}]", "-map", "0:a?", *ENC, "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2",
       "-movflags", "+faststart", out.name, cwd=out.parent)
    for png, _ in boxes:
        png.unlink(missing_ok=True)
    return out
