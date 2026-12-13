"""Clipping branch: one 9:16 clip from a campaign source. Original picture centred on a blurred copy of itself,
big burned-in captions (3 words at a time) and the clip's own hook on top for the first 3 seconds."""
from pathlib import Path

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


def render(source: Path, start: float, end: float, words: list[dict], hook: str, out: Path, cta: str = "") -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    ass = captions(words, hook, start, end, out.with_suffix(".ass"), cta)
    graph = (f"[0:v]split[a][b];[a]scale={SW}:{SH}:force_original_aspect_ratio=increase,crop={SW}:{SH},"
             f"boxblur=24:2,eq=brightness=-0.18[bg];[b]scale={SW}:{SH}:force_original_aspect_ratio=decrease[fg];"
             f"[bg][fg]overlay=(W-w)/2:(H-h)/2,ass={ass.name}[v]")
    ff("-ss", f"{start:.2f}", "-t", f"{end - start:.2f}", "-i", str(source.resolve()), "-filter_complex", graph,
       "-map", "[v]", "-map", "0:a?", *ENC, "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2", "-movflags", "+faststart",
       out.name, cwd=out.parent)
    return out
