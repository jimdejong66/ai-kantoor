"""Clipping branch: one 9:16 clip from a campaign source. Original picture centred on a blurred copy of itself,
big burned-in captions (3 words at a time) and the clip's own hook on top for the first 3 seconds
(black text on a white box with rounded corners, drawn as an image because subtitles cannot round corners)."""
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from ops.media_engine.render import ENC, SH, SW, _ts, ff


def _clean(s: str) -> str:
    return s.replace("{", "(").replace("}", ")").replace("\\", "/").replace("\n", " ")


def captions(words: list[dict], hook: str, t0: float, t1: float, out: Path, cta: str = "") -> Path:
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {SW}
PlayResY: {SH}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,DejaVu Sans,84,&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,7,2,2,60,60,470,1
Style: Hook,DejaVu Sans,74,&H00000000,&H00FFFFFF,&H0000D8FF,&H0000D8FF,-1,0,0,0,100,100,0,0,3,20,0,8,70,70,240,1
Style: Cta,DejaVu Sans,54,&H00FFFFFF,&H00FFFFFF,&H00E85C3F,&H00E85C3F,-1,0,0,0,100,100,0,0,3,18,0,2,80,80,250,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ev = []
    if hook:
        ev.append(f"Dialogue: 1,{_ts(0, True)},{_ts(3.0, True)},Hook,,0,0,0,,{_clean(hook).upper()}")
    if cta:  # campaign call-to-action, on screen for the last 4 seconds (campaign rule: CTA in every clip)
        ev.append(f"Dialogue: 2,{_ts(max(3.2, t1 - t0 - 4.0), True)},{_ts(t1 - t0, True)},Cta,,0,0,0,,{_clean(cta)}")
    inside = [w for w in words if w["start"] >= t0 - 0.05 and w["end"] <= t1 + 0.3]
    for i in range(0, len(inside), 3):
        g = inside[i:i + 3]
        start = max(0.0, g[0]["start"] - t0)
        end = (inside[i + 3]["start"] if i + 3 < len(inside) else g[-1]["end"]) - t0
        ev.append(f"Dialogue: 0,{_ts(start, True)},{_ts(min(end, t1 - t0), True)},Cap,,0,0,0,,"
                  f"{_clean(' '.join(w['w'] for w in g)).upper()}")
    out.write_text(head + "\n".join(ev) + "\n", encoding="utf-8")
    return out


BOX_FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
HOOK_TOP = 240     # top of the hook box (first 3 s)
CTA_BOTTOM = 250   # distance from the bottom of the call-to-action box (last 4 s)


def box_image(text: str, out: Path, size: int, wrap: int, top: int | None = None, bottom: int | None = None) -> Path:
    """Transparent full-frame PNG: black bold text on a white box with rounded corners, centred horizontally."""
    try:
        font = ImageFont.truetype(BOX_FONT, size)
    except OSError:
        font = ImageFont.load_default(size)
    img = Image.new("RGBA", (SW, SH), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    lines = "\n".join(textwrap.wrap(_clean(text), width=wrap)[:3])
    box = d.multiline_textbbox((0, 0), lines, font=font, spacing=12, align="center")
    w, h = box[2] - box[0], box[3] - box[1]
    pad_x, pad_y = int(size * 0.55), int(size * 0.4)
    y0 = top if top is not None else SH - (bottom or 0) - h - 2 * pad_y
    x0 = (SW - w) // 2 - pad_x
    d.rounded_rectangle((x0, y0, x0 + w + 2 * pad_x, y0 + h + 2 * pad_y), radius=int(size * 0.45),
                        fill=(255, 255, 255, 255))
    d.multiline_text(((SW - w) // 2 - box[0], y0 + pad_y - box[1]), lines, font=font, fill=(0, 0, 0, 255),
                     spacing=12, align="center")
    img.save(out)
    return out


def render(source: Path, start: float, end: float, words: list[dict], hook: str, out: Path, cta: str = "") -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    ass = captions(words, "", start, end, out.with_suffix(".ass"))  # hook and CTA are drawn as rounded boxes below
    dur = end - start
    inputs = ["-ss", f"{start:.2f}", "-t", f"{dur:.2f}", "-i", str(source.resolve())]
    boxes = []  # (png, enable-expression)
    if hook.strip():
        boxes.append((box_image(hook.upper(), out.with_name(out.stem + "_hook.png"), 70, 17, top=HOOK_TOP), "lt(t,3)"))
    if cta.strip():
        boxes.append((box_image(cta, out.with_name(out.stem + "_cta.png"), 54, 26, bottom=CTA_BOTTOM),
                      f"gte(t,{max(3.2, dur - 4.0):.2f})"))
    graph = (f"[0:v]split[a][b];[a]scale={SW}:{SH}:force_original_aspect_ratio=increase,crop={SW}:{SH},"
             f"boxblur=24:2,eq=brightness=-0.18[bg];[b]scale={SW}:{SH}:force_original_aspect_ratio=decrease[fg];"
             f"[bg][fg]overlay=(W-w)/2:(H-h)/2,ass={ass.name}[s0]")
    for i, (png, when) in enumerate(boxes, start=1):
        inputs += ["-i", png.name]
        graph += f";[s{i - 1}][{i}:v]overlay=0:0:enable='{when}'[s{i}]"
    ff(*inputs, "-filter_complex", graph,
       "-map", f"[s{len(boxes)}]", "-map", "0:a?", *ENC, "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2",
       "-movflags", "+faststart", out.name, cwd=out.parent)
    for png, _ in boxes:
        png.unlink(missing_ok=True)
    return out
