"""Shorts style v2 (Jim, 10 Dec 2026): split screen like popular explainer reels, in our own look.

Top: dark stage with spotlights; each scene is an animated element (counter, chart drawing itself, MADE/BROKE
stamp, or an AI image with slow zoom), plus our small recurring mascot (the logo's fork-arrow).
Middle: big captions revealed word by word; keywords in orange serif italic.
Bottom: an animated cartoon robot narrator (our own design, clearly not a human or an expert) whose mouth
moves while words are spoken and who switches gesture per sentence.
Everything is drawn with code (Pillow) and encoded with FFmpeg: no extra costs."""
import math
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H, FPS = 1080, 1920, 30
STAGE_H = 1060
BG = (11, 17, 28)
FG = (240, 244, 248)
UP = (46, 204, 138)
DOWN = (235, 87, 87)
ACCENT = (247, 166, 74)
MUTED = (120, 132, 150)
INTER = "/usr/share/fonts/opentype/inter/"
SERIF_IT = "/usr/share/fonts/truetype/liberation/LiberationSerif-BoldItalic.ttf"


def _font(name, size):
    try:
        return ImageFont.truetype(name, size)
    except OSError:
        return ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", size)


F_CAP = _font(INTER + "Inter-Bold.otf", 64)
F_KEY = _font(SERIF_IT, 72)
F_BIG = _font(INTER + "InterDisplay-Black.otf", 190)
F_MID = _font(INTER + "Inter-Bold.otf", 52)
F_SMALL = _font(INTER + "Inter-Medium.otf", 36)
F_STAMP = _font(INTER + "InterDisplay-Black.otf", 170)


def ease(t):
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


# ---------- stage ----------
def _stage_base(t):
    im = Image.new("RGB", (W, STAGE_H), BG)
    glow = Image.new("RGB", (W, STAGE_H), (0, 0, 0))
    g = ImageDraw.Draw(glow)
    sway = math.sin(t * 0.8) * 40
    for x0, col in ((260 + sway, (120, 50, 40)), (820 - sway, (60, 40, 110))):
        g.polygon([(x0 - 60, 0), (x0 + 60, 0), (x0 + 330, STAGE_H - 80), (x0 - 330, STAGE_H - 80)], fill=col)
    glow = glow.filter(ImageFilter.GaussianBlur(60))
    im = Image.blend(im, glow, 0.55)
    d = ImageDraw.Draw(im)
    for i in range(6):  # floor
        y = STAGE_H - 80 + i * 14
        d.line([(0, y), (W, y)], fill=(22 + i * 2, 30 + i * 2, 46 + i * 2), width=2)
    return im


def _mascot(d, x, y, s, t):
    """Small recurring fork-arrow mascot with a bounce and blinking eye."""
    y += -abs(math.sin(t * 5)) * 10
    w = max(3, int(s * 0.12))
    jx = x - 0.2 * s
    d.line([(x - s, y), (jx, y)], fill=FG, width=w)
    for col, dy in ((UP, -1), (DOWN, 1)):
        ex, ey = x + 0.6 * s, y + dy * 0.6 * s
        d.line([(jx, y), (ex, ey)], fill=col, width=w)
        ang = math.atan2(ey - y, ex - jx)
        tip = (ex + 0.2 * s * math.cos(ang), ey + 0.2 * s * math.sin(ang))
        px, py = -math.sin(ang), math.cos(ang)
        bx, by = ex - 0.15 * s * math.cos(ang), ey - 0.15 * s * math.sin(ang)
        d.polygon([tip, (bx + 0.18 * s * px, by + 0.18 * s * py), (bx - 0.18 * s * px, by - 0.18 * s * py)], fill=col)
    r = w * 1.6
    d.ellipse([jx - r, y - r, jx + r, y + r], fill=FG)
    if (t * 1.3) % 3 > 0.12:  # eye (blinks briefly)
        d.ellipse([jx - r * 0.45, y - r * 0.45, jx + r * 0.45, y + r * 0.45], fill=BG)


def _scene(im, sc, lt, dur):
    d = ImageDraw.Draw(im)
    k = sc["kind"]
    p = ease(lt / 0.8)
    if k == "counter":
        val = sc["to"] - (sc["to"] - sc.get("from_", sc.get("from", 0))) * (1 - ease(lt / 1.6))
        txt = sc.get("fmt", "{:.0f}").format(val)
        tw = d.textlength(txt, font=F_BIG)
        d.text(((W - tw) / 2, 330), txt, font=F_BIG, fill=sc.get("color", FG))
        lab = sc.get("label", "")
        d.text(((W - d.textlength(lab, font=F_SMALL)) / 2, 560), lab, font=F_SMALL, fill=MUTED)
    elif k == "chart":
        pts = sc["points"]
        x0, x1, y0, y1 = 140, 940, 220, 820
        lo, hi = min(pts), max(pts)
        xy = [(x0 + (x1 - x0) * i / (len(pts) - 1), y1 - (y1 - y0) * (v - lo) / (hi - lo or 1)) for i, v in enumerate(pts)]
        d.rounded_rectangle([x0 - 50, y0 - 120, x1 + 50, y1 + 60], 28, outline=(40, 52, 72), width=3, fill=(14, 22, 36))
        d.text((x0, y0 - 95), sc.get("title", ""), font=F_MID, fill=FG)
        n = max(2, int(len(xy) * ease(lt / (dur * 0.7))))
        col = sc.get("color", UP)
        d.line(xy[:n], fill=col, width=10, joint="curve")
        ex, ey = xy[n - 1]
        d.ellipse([ex - 14, ey - 14, ex + 14, ey + 14], fill=col)
        if sc.get("end_label") and n == len(xy):
            d.text((ex - 260, ey - 90), sc["end_label"], font=F_MID, fill=col)
    elif k == "stamp":
        word, col = sc["word"], (UP if sc["word"] == "MADE" else DOWN)
        scale = 1.6 - 0.6 * ease(lt / 0.35)
        f = _font(INTER + "InterDisplay-Black.otf", int(170 * scale))
        tw = d.textlength(word, font=f)
        box = [(W - tw) / 2 - 50, 380 - 40 * scale, (W + tw) / 2 + 50, 380 + 200 * scale]
        d.rounded_rectangle(box, 30, outline=col, width=14)
        d.text(((W - tw) / 2, 380 - 20 * scale), word, font=f, fill=col)
        if sc.get("sub"):
            d.text(((W - d.textlength(sc["sub"], font=F_SMALL)) / 2, 760), sc["sub"], font=F_SMALL, fill=MUTED)
    elif k == "image":
        src = _load(sc["path"])
        z = 1.0 + 0.08 * (lt / dur)
        fw, fh = 900, 620
        crop_w, crop_h = src.width / z, src.width / z * fh / fw
        cx, cy = src.width / 2, src.height / 2
        pic = src.crop((int(cx - crop_w / 2), int(cy - crop_h / 2), int(cx + crop_w / 2), int(cy + crop_h / 2))).resize((fw, fh))
        mask = Image.new("L", (fw, fh), 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, fw, fh], 30, fill=255)
        im.paste(pic, ((W - fw) // 2, 200), mask)
    if p < 1:  # quick fade-in per scene
        im.paste(Image.blend(_stage_base(0), im, p))


# ---------- narrator ----------
def _narrator(d, t, talking, pose):
    cx, top = W // 2, 1420
    bob = math.sin(t * 2.2) * 6
    # body with brand-coloured tie
    d.rounded_rectangle([cx - 230, top + 300 + bob, cx + 230, H + 40], 90, fill=(52, 62, 80))
    d.polygon([(cx, top + 330 + bob), (cx - 28, top + 380 + bob), (cx, top + 520 + bob), (cx + 28, top + 380 + bob)], fill=ACCENT)
    # arms per pose: 0 = relaxed, 1 = pointing up, 2 = both hands open
    arm = (70, 82, 104)
    sh_l, sh_r = (cx - 220, top + 360 + bob), (cx + 220, top + 360 + bob)
    wave = math.sin(t * 6) * 12
    if pose == 1:
        hands = [(cx - 300, top + 560 + bob), (cx + 330, top + 120 + bob + wave)]
    elif pose == 2:
        hands = [(cx - 380, top + 230 + bob - wave), (cx + 380, top + 230 + bob + wave)]
    else:
        hands = [(cx - 300, top + 580 + bob), (cx + 300, top + 580 + bob)]
    for sh, hd in zip((sh_l, sh_r), hands):
        d.line([sh, hd], fill=arm, width=46)
        d.ellipse([hd[0] - 40, hd[1] - 40, hd[0] + 40, hd[1] + 40], fill=(200, 210, 222))
    # head: friendly robot, clearly not a person
    hy = top + bob
    d.line([(cx, hy - 40), (cx, hy - 100)], fill=MUTED, width=10)
    d.ellipse([cx - 22, hy - 130, cx + 22, hy - 86], fill=ACCENT if int(t * 2) % 2 else UP)
    d.rounded_rectangle([cx - 210, hy - 40, cx + 210, hy + 300], 70, fill=(214, 222, 232))
    d.rounded_rectangle([cx - 175, hy + 10, cx + 175, hy + 255], 50, fill=(18, 26, 40))
    blink = (t % 3.7) < 0.12
    for ex in (cx - 75, cx + 75):
        if blink:
            d.line([(ex - 32, hy + 105), (ex + 32, hy + 105)], fill=UP, width=10)
        else:
            d.ellipse([ex - 32, hy + 72, ex + 32, hy + 136], fill=UP)
            d.ellipse([ex - 8, hy + 86, ex + 10, hy + 104], fill=FG)
    open_ = (abs(math.sin(t * 16)) * 0.8 + 0.2) if talking else 0.08
    mh = 10 + 46 * open_
    d.rounded_rectangle([cx - 60, hy + 190 - mh / 2, cx + 60, hy + 190 + mh / 2], 18, fill=UP)


# ---------- captions ----------
def _captions(d, words, t):
    """Shows the current line (up to ~5 words); spoken words white, upcoming dim, keywords orange serif."""
    cur = max((i for i, w in enumerate(words) if w["start"] <= t), default=0)
    line_start = cur - (cur % 5)
    line = words[line_start:line_start + 5]
    fonts = [F_KEY if w.get("key") else F_CAP for w in line]
    widths = [d.textlength(w["w"], font=f) for w, f in zip(line, fonts)]
    total = sum(widths) + 22 * (len(line) - 1)
    x = (W - total) / 2
    for w, f, wd in zip(line, fonts, widths):
        spoken = w["start"] <= t
        col = (ACCENT if w.get("key") else FG) if spoken else (70, 80, 98)
        y = 1150 if f is F_CAP else 1142
        d.text((x, y), w["w"], font=f, fill=col)
        x += wd + 22



# ---------- extra full-frame layouts (v2b: Jim wants the video to keep switching shots) ----------
def _office(t, talking, pose, sc, lt, dur):
    """Full-frame office: robot behind a desk, night skyline in the window, monitor shows the scene's element."""
    im = Image.new("RGB", (W, H), (18, 24, 36))
    d = ImageDraw.Draw(im)
    # window with skyline
    d.rounded_rectangle([90, 160, 990, 900], 24, fill=(24, 34, 58), outline=(60, 72, 96), width=10)
    for i, (bx, bw, bh) in enumerate(((120, 120, 420), (260, 90, 560), (370, 150, 330), (540, 110, 620), (670, 140, 450), (830, 140, 520))):
        d.rectangle([bx, 890 - bh, bx + bw, 890], fill=(30 + i * 3, 42 + i * 3, 68 + i * 2))
        for wy in range(int(890 - bh) + 30, 870, 44):
            for wx in range(bx + 16, bx + bw - 16, 34):
                if (wx * 7 + wy * 3 + int(t * 0.7)) % 5 == 0:
                    d.rectangle([wx, wy, wx + 14, wy + 20], fill=(250, 214, 140))
    d.line([(540, 160), (540, 900)], fill=(60, 72, 96), width=10)
    # robot (behind desk)
    _narrator_at(d, t, talking, pose, cx=W // 2, top=760, scale=1.0)
    # desk + monitor
    d.rectangle([0, 1330, W, H], fill=(46, 36, 30))
    d.rectangle([0, 1330, W, 1370], fill=(74, 58, 46))
    mx0, my0 = 600, 1010
    d.rounded_rectangle([mx0, my0, mx0 + 400, my0 + 270], 16, fill=(10, 14, 22), outline=(90, 100, 120), width=8)
    d.rectangle([mx0 + 180, my0 + 270, mx0 + 220, 1330], fill=(90, 100, 120))
    pts = sc.get("points") or [1, 2, 2.5, 4, 6, 9, 14]
    n = max(2, int(len(pts) * ease(lt / max(0.5, dur * 0.7))))
    lo, hi = min(pts), max(pts)
    xy = [(mx0 + 30 + 340 * i / (len(pts) - 1), my0 + 240 - 200 * (v - lo) / (hi - lo or 1)) for i, v in enumerate(pts)]
    d.line(xy[:n], fill=sc.get("color", UP), width=7)
    # lamp + mug
    d.polygon([(140, 1150), (260, 1150), (230, 1080), (170, 1080)], fill=ACCENT)
    d.rectangle([195, 1150, 205, 1330], fill=(90, 100, 120))
    d.rounded_rectangle([380, 1250, 450, 1330], 12, fill=(200, 210, 222))
    return im


def _servers(t, sc, lt, dur):
    """Full-frame illustrative server hall with blinking LEDs, slow push-in (stand-in for an AI image)."""
    z = 1.0 + 0.10 * (lt / dur)
    base = Image.new("RGB", (W, H), (8, 12, 20))
    d = ImageDraw.Draw(base)
    vp = (W / 2, 820)
    for side in (-1, 1):
        for i in range(7):
            x_near = W / 2 + side * (560 - i * 62)
            h = 1400 - i * 150
            w = 120 - i * 12
            x0 = x_near - (w if side > 0 else 0)
            y0 = vp[1] - h / 2
            d.rectangle([x0, y0, x0 + w, y0 + h], fill=(26 + i * 3, 32 + i * 3, 44 + i * 3), outline=(50, 60, 80))
            for ly in range(int(y0) + 20, int(y0 + h) - 20, max(10, 40 - i * 4)):
                on = (ly * 13 + i * 31 + int(t * 8)) % 7 < 3
                col = UP if (ly + i) % 3 else (90, 170, 255)
                if on:
                    d.ellipse([x0 + 10, ly, x0 + 10 + max(4, 12 - i), ly + max(4, 12 - i)], fill=col)
    d.polygon([(W / 2 - 60, vp[1]), (W / 2 + 60, vp[1]), (W, H), (0, H)], fill=(16, 22, 34))
    cw, ch = W / z, H / z
    im = base.crop((int((W - cw) / 2), int((H - ch) / 2), int((W + cw) / 2), int((H + ch) / 2))).resize((W, H))
    if sc.get("tag"):
        dd = ImageDraw.Draw(im)
        tw = dd.textlength(sc["tag"], font=F_MID)
        dd.rounded_rectangle([(W - tw) / 2 - 30, 180, (W + tw) / 2 + 30, 270], 20, fill=(0, 0, 0))
        dd.text(((W - tw) / 2, 195), sc["tag"], font=F_MID, fill=FG)
    return im


def _closeup(t, talking, pose):
    im = Image.new("RGB", (W, H), (14, 20, 32))
    glow = Image.new("RGB", (W, H), (0, 0, 0))
    ImageDraw.Draw(glow).ellipse([140, 300, 940, 1300], fill=(40, 90, 70))
    im = Image.blend(im, glow.filter(ImageFilter.GaussianBlur(120)), 0.6)
    _narrator_at(ImageDraw.Draw(im), t, talking, pose, cx=W // 2, top=520, scale=1.9)
    return im


def _narrator_at(d, t, talking, pose, cx, top, scale):
    """Same robot as _narrator, positioned and scaled freely."""
    s = scale
    bob = math.sin(t * 2.2) * 6 * s
    P = lambda x, y: (cx + x * s, top + y * s + bob)
    R = lambda x0, y0, x1, y1: [cx + x0 * s, top + y0 * s + bob, cx + x1 * s, top + y1 * s + bob]
    d.rounded_rectangle(R(-230, 300, 230, 900), int(90 * s), fill=(52, 62, 80))
    d.polygon([P(0, 330), P(-28, 380), P(0, 520), P(28, 380)], fill=ACCENT)
    wave = math.sin(t * 6) * 12
    hands = {1: [(-300, 560), (330, 120 + wave)], 2: [(-380, 230 - wave), (380, 230 + wave)]}.get(pose, [(-300, 580), (300, 580)])
    for sh, hd in zip(((-220, 360), (220, 360)), hands):
        d.line([P(*sh), P(*hd)], fill=(70, 82, 104), width=int(46 * s))
        hx, hy = P(*hd)
        d.ellipse([hx - 40 * s, hy - 40 * s, hx + 40 * s, hy + 40 * s], fill=(200, 210, 222))
    d.line([P(0, -40), P(0, -100)], fill=MUTED, width=int(10 * s))
    d.ellipse(R(-22, -130, 22, -86), fill=ACCENT if int(t * 2) % 2 else UP)
    d.rounded_rectangle(R(-210, -40, 210, 300), int(70 * s), fill=(214, 222, 232))
    d.rounded_rectangle(R(-175, 10, 175, 255), int(50 * s), fill=(18, 26, 40))
    blink = (t % 3.7) < 0.12
    for ex in (-75, 75):
        if blink:
            d.line([P(ex - 32, 105), P(ex + 32, 105)], fill=UP, width=int(10 * s))
        else:
            d.ellipse(R(ex - 32, 72, ex + 32, 136), fill=UP)
            d.ellipse(R(ex - 8, 86, ex + 10, 104), fill=FG)
    open_ = (abs(math.sin(t * 16)) * 0.8 + 0.2) if talking else 0.08
    mh = 10 + 46 * open_
    d.rounded_rectangle(R(-60, 190 - mh / 2, 60, 190 + mh / 2), int(18 * s), fill=UP)


def _captions_at(d, words, t, y):
    cur = max((i for i, w in enumerate(words) if w["start"] <= t), default=0)
    line_start = cur - (cur % 4)
    line = words[line_start:line_start + 4]
    fonts = [F_KEY if w.get("key") else F_CAP for w in line]
    widths = [d.textlength(w["w"], font=f) for w, f in zip(line, fonts)]
    total = sum(widths) + 22 * (len(line) - 1)
    x = (W - total) / 2
    d.rounded_rectangle([x - 36, y - 26, x + total + 36, y + 100], 30, fill=(0, 0, 0))
    for w, f, wd in zip(line, fonts, widths):
        col = (ACCENT if w.get("key") else FG) if w["start"] <= t else (90, 100, 118)
        d.text((x, y if f is F_CAP else y - 8), w["w"], font=f, fill=col)
        x += wd + 22


def render(scenes: list[dict], words: list[dict], out: Path, audio: Path | None = None, total: float | None = None,
           hook: str = "", outro: str = "", bare: bool = False):
    """scenes: [{start, end, layout: split|office|full|closeup|fullimg|fitimg, kind, ...}]; words: [{w, start, end, key?, pose?}].
    bare=True: pictures only, no captions/hook/outro (the clip style adds those afterwards, see pictures())."""
    total = total or max(words[-1]["end"], scenes[-1]["end"]) + 0.6
    if bare:
        hook = outro = ""
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
           "-r", str(FPS), "-i", "-"]
    if audio:
        cmd += ["-i", str(audio), "-c:a", "aac", "-b:a", "192k", "-shortest"]
    cmd += ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "medium", "-crf", "20", "-movflags", "+faststart", str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    pose_for = {}
    for i, w in enumerate(words):
        pose_for[i] = w.get("pose", pose_for.get(i - 1, 0))
    for f in range(int(total * FPS)):
        t = f / FPS
        sc = next((s for s in scenes if s["start"] <= t < s["end"]), scenes[-1])
        lt, dur = t - sc["start"], sc["end"] - sc["start"]
        talking = any(w["start"] <= t < w["end"] for w in words)
        cur = max((i for i, w in enumerate(words) if w["start"] <= t), default=0)
        pose = pose_for.get(cur, 0)
        layout = sc.get("layout", "split")
        if bare and layout == "fitimg":
            frame = _fit_image(sc["path"], lt, dur)
        elif bare:
            frame = _full_image(sc["path"], lt, dur)
        elif layout == "fullimg":
            frame = _full_image(sc["path"], lt, dur)
            _captions_at(ImageDraw.Draw(frame), words, t, 1500)
        elif layout == "office":
            frame = _office(t, talking, pose, sc, lt, dur)
            _captions_at(ImageDraw.Draw(frame), words, t, 1560)
        elif layout == "full":
            frame = _servers(t, sc, lt, dur)
            _captions_at(ImageDraw.Draw(frame), words, t, 1500)
        elif layout == "closeup":
            frame = _closeup(t, talking, pose)
            _captions_at(ImageDraw.Draw(frame), words, t, 1640)
        else:
            frame = Image.new("RGB", (W, H), BG)
            stage = _stage_base(t)
            _scene(stage, sc, lt, dur)
            _mascot(ImageDraw.Draw(stage), 160 + ((t * 70) % (W - 320)), STAGE_H - 140, 60, t)
            frame.paste(stage, (0, 0))
            d = ImageDraw.Draw(frame)
            _captions(d, words, t)
            _narrator(d, t, talking, pose)
        if lt < 0.12:  # cut accent: short zoom punch
            z = 1.06 - 0.5 * lt
            cw, ch = int(W / z), int(H / z)
            frame = frame.crop(((W - cw) // 2, (H - ch) // 2, (W + cw) // 2, (H + ch) // 2)).resize((W, H))
        if hook and t < 2.4:
            _hook(ImageDraw.Draw(frame), hook)
        elif outro and t > total - OUTRO_S:
            _hook(ImageDraw.Draw(frame), outro)  # points viewers to the full video (counts as watch hours)
        try:
            proc.stdin.write(frame.tobytes())
        except BrokenPipeError:  # ffmpeg stops at the end of the audio (-shortest)
            break
    try:
        proc.stdin.close()
    except BrokenPipeError:
        pass
    if proc.wait() != 0:
        raise RuntimeError(f"ffmpeg failed for {out}")
    return out


OUTRO_S = 2.5  # last seconds of a short: banner that points to the full video
DEFAULT_OUTRO = "FULL STORY ON THE CHANNEL"


def _hook(d, text):
    text = text.upper()
    size = 76
    while d.textlength(text, font=_font(INTER + "InterDisplay-Black.otf", size)) > W - 120 and size > 44:
        size -= 4
    f = _font(INTER + "InterDisplay-Black.otf", size)
    tw = d.textlength(text, font=f)
    d.rounded_rectangle([(W - tw) / 2 - 36, 70, (W + tw) / 2 + 36, 100 + size + 20], 24, fill=ACCENT)
    d.text(((W - tw) / 2, 88), text, font=f, fill=BG)


# ---------- production entry point ----------
_IMG = {}


def _load(path):
    if path not in _IMG:
        _IMG.clear()  # keep at most one big image in memory
        _IMG[path] = Image.open(path).convert("RGB")
    return _IMG[path]


def _full_image(path, lt, dur):
    """Full-frame 9:16 crop of an AI image with a slow push-in."""
    src = _load(path)
    z = 1.0 + 0.08 * (lt / dur)
    ch = src.height / z
    cw = ch * W / H
    if cw > src.width:
        cw = src.width / z
        ch = cw * H / W
    cx, cy = src.width / 2, src.height / 2
    return src.crop((int(cx - cw / 2), int(cy - ch / 2), int(cx + cw / 2), int(cy + ch / 2))).resize((W, H))


_FIT = {}


def _fit_image(path, lt, dur):
    """A chart or map (16:9, with text) shown whole on a dark blurred copy of itself, slow push-in."""
    if path not in _FIT:
        _FIT.clear()
        src = _load(path)
        ch = src.height
        cw = ch * W // H
        bg = src.crop(((src.width - cw) // 2, 0, (src.width + cw) // 2, ch)).resize((W // 4, H // 4))
        bg = bg.filter(ImageFilter.GaussianBlur(8)).resize((W, H)).point(lambda v: int(v * 0.55))
        fg = src.resize((W, round(src.height * W / src.width)))
        _FIT[path] = (bg, fg)
    bg, fg = _FIT[path]
    z = 1.0 + 0.05 * (lt / dur)
    frame = bg.copy()
    f = fg.resize((round(fg.width * z), round(fg.height * z)))
    frame.paste(f, ((W - f.width) // 2, (H - f.height) // 2 - 120))
    return frame


def pictures(words: list[dict], stills: list[Path], kinds: list[str], audio: Path, out: Path,
             shot_s: float = 2.5) -> Path:
    """Clip-style base (Jim, 14 Dec 2026): only the video's own pictures, full screen, a cut every ~shot_s seconds.
    AI images fill the screen; charts and maps are shown whole. Captions and hook are added by clip.render."""
    pics = [(p, k) for p, k in zip(stills, kinds) if Path(p).exists()]
    if not pics:
        raise ValueError("geen beelden voor de short")
    total = words[-1]["end"] + 0.5
    scenes, t, k = [], 0.0, 0
    while t < total:
        end = min(total, t + shot_s)
        p, kind = pics[k % len(pics)]
        scenes.append(dict(start=t, end=end, layout="fullimg" if kind == "image" else "fitimg", path=p))
        t, k = end, k + 1
    return render(scenes, words, out, audio=audio, total=total, bare=True)


def _is_key(word: str, prev: str) -> bool:
    w = word.strip(".,!?;:\"'()")
    if any(c.isdigit() for c in w):
        return True
    return bool(w[:1].isupper() and len(w) > 3 and prev and not prev.endswith((".", "!", "?")))


def _number(word: str):
    import re
    m = re.match(r"^\$?(\d[\d,]*\.?\d*)", word.strip("\"'("))
    if not m:
        return None
    try:
        return float(m.group(1).replace(",", ""))
    except ValueError:
        return None


def plan(words: list[dict], stills: list[Path], kinds: list[str], shot_s: float = 2.3) -> list[dict]:
    """Cuts every ~shot_s seconds, rotating layouts; a number being spoken gets a counter shot."""
    total = words[-1]["end"] + 0.5
    images = [p for p, k in zip(stills, kinds) if k == "image" and Path(p).exists()]
    charts = [p for p, k in zip(stills, kinds) if k != "image" and Path(p).exists()]
    cycle = ["split_img", "full", "office", "split_chart", "closeup", "full", "split_img"]
    scenes, t, k, used_nums = [], 0.0, 0, set()
    while t < total:
        end = min(total, t + shot_s)
        num_word = next((w for w in words if t <= w["start"] < end and _number(w["w"]) is not None
                         and w["w"] not in used_nums), None)
        kind = cycle[k % len(cycle)]
        if num_word and kind not in ("office", "closeup"):
            used_nums.add(num_word["w"])
            val = _number(num_word["w"])
            is_year = 1800 <= val <= 2100 and "$" not in num_word["w"]
            fmt = "{:.0f}" if is_year else ("${:,.0f}" if "$" in num_word["w"] else "{:,.0f}")
            nxt = next((w["w"] for w in words if w["start"] > num_word["start"]), "")
            label = nxt.strip(".,").lower() if nxt.strip(".,").lower() in ("billion", "million", "percent", "years",
                                                                        "thousand", "dollars") else ""
            scenes.append(dict(start=t, end=end, layout="split", kind="counter", to=val, fmt=fmt,
                               from_=val - 40 if is_year else 0, label=label, color=UP))
        elif kind == "full" and images:
            scenes.append(dict(start=t, end=end, layout="fullimg", path=images[k % len(images)]))
        elif kind == "split_chart" and charts:
            scenes.append(dict(start=t, end=end, layout="split", kind="image", path=charts[k % len(charts)]))
        elif kind in ("split_img", "full", "split_chart") and (images or charts):
            pool = images or charts
            scenes.append(dict(start=t, end=end, layout="split", kind="image", path=pool[k % len(pool)]))
        elif kind == "closeup":
            scenes.append(dict(start=t, end=end, layout="closeup"))
        else:
            scenes.append(dict(start=t, end=end, layout="office", color=UP))
        t, k = end, k + 1
    return scenes


def make(words: list[dict], stills: list[Path], kinds: list[str], audio: Path, out: Path, hook: str = "",
         verdict: str = "", outro: str = "") -> Path:
    """words: [{w, start, end}] relative to the clip start. Adds keywords, gestures and a final MADE/BROKE stamp."""
    ws, prev, pose = [], "", 0
    for w in words:
        if prev.endswith((".", "!", "?")):
            pose = (pose + 1) % 3
        ws.append(dict(w=w["w"], start=w["start"], end=w["end"], key=_is_key(w["w"], prev), pose=pose))
        prev = w["w"]
    scenes = plan(ws, stills, kinds)
    if verdict in ("MADE", "BROKE") and scenes:
        last = scenes[-1]
        scenes[-1] = dict(start=last["start"], end=last["end"], layout="split", kind="stamp", word=verdict)
    return render(scenes, ws, out, audio=audio, hook=hook, outro=outro)
