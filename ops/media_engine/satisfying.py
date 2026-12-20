"""Free 'satisfying' filler for the bottom half of split-screen clips (Jim, 20 Dec 2026: "satisfying things are
better for doomscrollers"). Made by code, so it is our own footage: no one else's video, no cost.

Two loops, rendered once on the server and kept in data/filler_auto/:
- balls: coloured balls bounce inside a slowly turning ring and leave fading trails;
- pendulum: a pendulum wave (rows of dots swinging at slightly different speeds, falling in and out of patterns).
They are drawn small (540x480) and scaled up by FFmpeg, which keeps rendering to a few minutes on a small server."""
import colorsys
import math
import random
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from ops.workflows import config

AUTO_DIR = config.DATA / "filler_auto"
W, H = 540, 480       # drawing size; FFmpeg scales it to the bottom half (1080x960)
FPS = 30
SECONDS = 40          # a loop this long gives each clip a different stretch
BG = (12, 12, 20)


def _colour(h: float) -> tuple[int, int, int]:
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, 0.75, 1.0)
    return int(r * 255), int(g * 255), int(b * 255)


def _balls(frames: int, seed: int = 7):
    rnd = random.Random(seed)
    cx, cy, ring = W / 2, H / 2, min(W, H) * 0.44
    balls = []
    for i in range(9):
        a = rnd.uniform(0, 2 * math.pi)
        balls.append({"x": cx + math.cos(a) * ring * 0.4, "y": cy + math.sin(a) * ring * 0.4,
                      "vx": rnd.uniform(-6, 6), "vy": rnd.uniform(-9, -4), "r": 9, "h": i / 9})
    trail = Image.new("RGB", (W, H), BG)
    fade = Image.new("RGB", (W, H), BG)
    for f in range(frames):
        trail = Image.blend(trail, fade, 0.08)  # old trails fade away
        d = ImageDraw.Draw(trail)
        for b in balls:
            b["vy"] += 0.25  # gravity
            b["x"] += b["vx"]
            b["y"] += b["vy"]
            dx, dy = b["x"] - cx, b["y"] - cy
            dist = math.hypot(dx, dy)
            if dist > ring - b["r"]:  # bounce off the ring, a little colour shift on every hit
                nx, ny = dx / dist, dy / dist
                dot = b["vx"] * nx + b["vy"] * ny
                b["vx"] -= 2 * dot * nx
                b["vy"] -= 2 * dot * ny
                b["x"], b["y"] = cx + nx * (ring - b["r"]), cy + ny * (ring - b["r"])
                b["h"] += 0.03
            d.ellipse([b["x"] - b["r"], b["y"] - b["r"], b["x"] + b["r"], b["y"] + b["r"]], fill=_colour(b["h"]))
        frame = trail.copy()
        fd = ImageDraw.Draw(frame)
        turn = f / FPS * 0.6
        for k in range(48):  # dashed ring that turns slowly
            a0 = turn + k * 2 * math.pi / 48
            fd.arc([cx - ring - 4, cy - ring - 4, cx + ring + 4, cy + ring + 4], math.degrees(a0),
                   math.degrees(a0) + 4.5, fill=_colour(k / 48 + f / 900), width=4)
        yield frame


def _pendulum(frames: int):
    rows = 15
    base = 2 * math.pi / (SECONDS * FPS)  # the whole pattern returns to a line once per loop, so it loops smoothly
    glow_bg = Image.new("RGB", (W, H), BG)
    for f in range(frames):
        img = glow_bg.copy()
        d = ImageDraw.Draw(img)
        for i in range(rows):
            y = 36 + i * (H - 72) / (rows - 1)
            x = W / 2 + math.cos(base * (20 + i) * f) * W * 0.4
            col = _colour(i / rows + f / 1200)
            d.line([W / 2, y, x, y], fill=tuple(c // 4 for c in col), width=3)
            d.ellipse([x - 12, y - 12, x + 12, y + 12], fill=col)
        glow = img.filter(ImageFilter.GaussianBlur(6))
        yield Image.blend(img, glow, 0.35)


KINDS = {"balls": _balls, "pendulum": _pendulum}


def make(kind: str, out: Path, seconds: int = SECONDS) -> Path:
    """Render one loop to an mp4 (frames piped straight into FFmpeg)."""
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".part.mp4")
    proc = subprocess.Popen(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                             "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-vf", "scale=1080:960:flags=bicubic",
                             "-c:v", "libx264", "-preset", "veryfast", "-crf", "24", "-pix_fmt", "yuv420p", str(tmp)],
                            stdin=subprocess.PIPE)
    try:
        for frame in KINDS[kind](seconds * FPS):
            proc.stdin.write(frame.tobytes())
    finally:
        proc.stdin.close()
        proc.wait()
    if proc.returncode:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"satisfying filler '{kind}' could not be made")
    tmp.replace(out)
    return out


def files(make_missing: bool = True) -> list[Path]:
    """The ready loops; missing ones are made first (once, a few minutes in the clip round)."""
    out = []
    for kind in KINDS:
        p = AUTO_DIR / f"{kind}.mp4"
        if not p.exists() and make_missing:
            try:
                make(kind, p)
            except Exception:
                continue
        if p.exists():
            out.append(p)
    return out
