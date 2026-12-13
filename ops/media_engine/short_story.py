"""Shorts style v3 'story' (Jim, 10 Dec 2026): full-screen cartoon scenes that act out the story, a new shot every
2-3 s, a big headline at the top (year / key number / question) and one big word at a time at the bottom.
Format inspired by animated history shorts, but in Made or Broke's own dark palette and with our own simple figures.
This prototype draws everything with code. In production the backgrounds become AI images in one fixed flat-cartoon
style; headline, captions and cut effects stay code."""
import math
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 1080, 1920, 30
BG = (11, 17, 28)
FG = (240, 244, 248)
UP = (46, 204, 138)
DOWN = (235, 87, 87)
ACCENT = (247, 166, 74)
MUTED = (140, 152, 170)
SKIN = (236, 226, 214)
INTER = "/usr/share/fonts/opentype/inter/"


def _f(size, name="InterDisplay-Black.otf"):
    try:
        return ImageFont.truetype(INTER + name, size)
    except OSError:  # server without fonts-inter
        return ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", size)


F_HEAD, F_SUB, F_WORD, F_SIGN = _f(130), _f(78), _f(118), _f(64, "InterDisplay-Bold.otf")


def ease(t):
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


# ---------- figures ----------
def person(d, x, y, s=1.0, coat=(70, 90, 160), hat=None, glasses=False, arm="down", talk=0.0, t=0.0, prop=None):
    """Simple cartoon figure (round head, stick legs). y = feet. arm: down|point|up|wave."""
    S = lambda v: v * s
    bob = math.sin(t * 3 + x) * S(4)
    hy = y - S(560) + bob
    # legs
    for dx in (-30, 30):
        d.line([(x + S(dx), y - S(220)), (x + S(dx) * 1.2, y)], fill=(30, 34, 44), width=int(S(14)))
        d.ellipse([x + S(dx) * 1.2 - S(26), y - S(14), x + S(dx) * 1.2 + S(26), y + S(10)], fill=(30, 34, 44))
    # coat
    d.rounded_rectangle([x - S(80), hy + S(120), x + S(80), y - S(200)], int(S(40)), fill=coat)
    d.polygon([(x, hy + S(130)), (x - S(14), hy + S(160)), (x, hy + S(260)), (x + S(14), hy + S(160))], fill=FG)
    # arms
    sh = (x + S(70), hy + S(160))
    wave = math.sin(t * 8) * S(30)
    hand = {"down": (x + S(110), hy + S(330)), "point": (x + S(230), hy + S(150)),
            "up": (x + S(150), hy - S(10) + wave * 0.3), "wave": (x + S(170), hy + S(40) + wave)}[arm]
    d.line([sh, hand], fill=coat, width=int(S(26)))
    d.line([(x - S(70), hy + S(160)), (x - S(110), hy + S(330))], fill=coat, width=int(S(26)))
    d.ellipse([hand[0] - S(20), hand[1] - S(20), hand[0] + S(20), hand[1] + S(20)], fill=SKIN)
    d.ellipse([x - S(130), hy + S(310), x - S(90), hy + S(350)], fill=SKIN)
    if prop == "cash":
        d.rectangle([hand[0] - S(40), hand[1] - S(70), hand[0] + S(40), hand[1] - S(20)], fill=UP, outline=(20, 90, 60), width=3)
        d.text((hand[0] - S(12), hand[1] - S(72)), "$", font=_f(int(S(44))), fill=(20, 90, 60))
    # head
    d.ellipse([x - S(95), hy - S(80), x + S(95), hy + S(120)], fill=SKIN, outline=(30, 34, 44), width=int(S(6)))
    blink = (t + x * 0.01) % 3.3 < 0.12
    for ex in (-35, 35):
        if blink:
            d.line([(x + S(ex - 14), hy + S(10)), (x + S(ex + 14), hy + S(10))], fill=(30, 34, 44), width=int(S(6)))
        else:
            d.ellipse([x + S(ex - 12), hy - S(2), x + S(ex + 12), hy + S(22)], fill=(30, 34, 44))
        if glasses:
            d.ellipse([x + S(ex - 30), hy - S(18), x + S(ex + 30), hy + S(38)], outline=(30, 34, 44), width=int(S(5)))
    mh = S(6 + 26 * talk)
    d.ellipse([x - S(26), hy + S(62) - mh / 2, x + S(26), hy + S(62) + mh / 2], fill=(120, 40, 40))
    if hat == "cap":
        d.chord([x - S(95), hy - S(110), x + S(95), hy + S(40)], 180, 360, fill=ACCENT)
        d.rectangle([x, hy - S(40), x + S(130), hy - S(26)], fill=ACCENT)
    elif hat == "hard":
        d.chord([x - S(100), hy - S(115), x + S(100), hy + S(50)], 180, 360, fill=(250, 200, 60))
        d.rectangle([x - S(115), hy - S(36), x + S(115), hy - S(22)], fill=(250, 200, 60))


# ---------- backgrounds ----------
def _sky(d, top=(14, 20, 40), bottom=(40, 40, 78), h=1100):
    for y in range(0, h, 8):
        k = y / h
        d.rectangle([0, y, W, y + 8], fill=tuple(int(a + (b - a) * k) for a, b in zip(top, bottom)))


def bg_street(d, t, sign):
    _sky(d)
    for i in range(40):
        sx, sy = (i * 263) % W, (i * 151) % 600
        if (i + int(t * 2)) % 9:
            d.ellipse([sx, sy, sx + 4, sy + 4], fill=(200, 210, 230))
    d.rectangle([90, 420, 990, 1460], fill=(52, 60, 84))
    for wy in range(470, 1000, 110):
        for wx in range(140, 960, 130):
            lit = (wx + wy + int(t * 0.8) * 37) % 3
            d.rectangle([wx, wy, wx + 80, wy + 70], fill=(250, 214, 140) if lit else (30, 36, 54))
    d.rounded_rectangle([200, 1040, 880, 1150], 18, fill=(20, 26, 40), outline=ACCENT, width=6)
    tw = d.textlength(sign, font=F_SIGN)
    d.text(((W - tw) / 2, 1058), sign, font=F_SIGN, fill=ACCENT)
    d.rectangle([440, 1220, 640, 1460], fill=(26, 32, 48))
    d.rectangle([0, 1460, W, H], fill=(36, 40, 52))
    d.rectangle([0, 1460, W, 1490], fill=(70, 76, 92))


def bg_servers(d, t):
    d.rectangle([0, 0, W, H], fill=(16, 22, 36))
    d.rectangle([0, 1450, W, H], fill=(28, 34, 50))
    for i, x in enumerate(range(40, W, 250)):
        d.rounded_rectangle([x, 300, x + 200, 1450], 10, fill=(34, 42, 62), outline=(70, 80, 104), width=4)
        for ly in range(340, 1420, 46):
            d.rectangle([x + 20, ly, x + 180, ly + 30], fill=(24, 30, 46))
            if (ly * 7 + i * 13 + int(t * 6)) % 5 < 3:
                d.ellipse([x + 150, ly + 9, x + 162, ly + 21], fill=UP if (ly + i) % 4 else (90, 170, 255))


def bg_office(d, t, chart):
    d.rectangle([0, 0, W, H], fill=(34, 40, 58))
    d.rectangle([0, 1450, W, H], fill=(58, 46, 38))
    d.rounded_rectangle([170, 360, 910, 860], 16, fill=FG, outline=(90, 100, 120), width=10)
    n = max(2, int(len(chart) * ease(t)))
    lo, hi = min(chart), max(chart)
    xy = [(220 + 640 * i / (len(chart) - 1), 820 - 400 * (v - lo) / (hi - lo or 1)) for i, v in enumerate(chart)]
    d.line(xy[:n], fill=UP, width=12)
    d.rectangle([150, 1230, 930, 1270], fill=(90, 70, 56))


def bg_growth(d, t, bars):
    _sky(d, (12, 30, 30), (20, 60, 50), 1460)
    d.rectangle([0, 1460, W, H], fill=(30, 40, 44))
    n = len(bars)
    for i, v in enumerate(bars):
        h = 1000 * v / max(bars) * ease(t * 1.4 - i * 0.08)
        x = 120 + i * (840 / n)
        d.rectangle([x, 1460 - h, x + 840 / n - 24, 1460], fill=UP if i == n - 1 else (40, 140, 100))


# ---------- overlays ----------
def _outlined(d, xy, text, font, fill, stroke=10):
    d.text(xy, text, font=font, fill=fill, stroke_width=stroke, stroke_fill=(0, 0, 0))


def headline(d, text, sub, lt):
    s = 1.25 - 0.25 * ease(lt / 0.25)
    size = int(130 * s)
    while d.textlength(text, font=_f(size)) > W - 100 and size > 40:
        size -= 4
    f = _f(size)
    tw = d.textlength(text, font=f)
    _outlined(d, ((W - tw) / 2, 150), text, f, FG)
    if sub and lt > 0.5:
        tw = d.textlength(sub, font=F_SUB)
        _outlined(d, ((W - tw) / 2, 310), sub, F_SUB, ACCENT, 8)


def word_caption(d, words, t):
    cur = next((w for w in reversed(words) if w["start"] <= t), None)
    if not cur or t > cur["end"] + 0.4:
        return
    k = ease((t - cur["start"]) / 0.12)
    f = _f(int(118 * (0.8 + 0.2 * k)))
    txt = cur["w"].upper().strip(",.")
    tw = d.textlength(txt, font=f)
    _outlined(d, ((W - tw) / 2, 1560), txt, f, UP if cur.get("key") else FG, 12)


def render(scenes, words, out: Path, audio: Path | None = None, total=None):
    total = total or max(words[-1]["end"], scenes[-1]["end"]) + 0.5
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
           "-r", str(FPS), "-i", "-"]
    if audio:
        cmd += ["-i", str(audio), "-c:a", "aac", "-b:a", "192k", "-shortest"]
    cmd += ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "medium", "-crf", "20", "-movflags", "+faststart", str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for fr in range(int(total * FPS)):
        t = fr / FPS
        sc = next((s for s in scenes if s["start"] <= t < s["end"]), scenes[-1])
        lt, dur = t - sc["start"], sc["end"] - sc["start"]
        talk = abs(math.sin(t * 15)) if any(w["start"] <= t < w["end"] for w in words) else 0.0
        im = Image.new("RGB", (W, H), BG)
        d = ImageDraw.Draw(im)
        bg = sc["bg"]
        if bg == "street":
            bg_street(d, t, sc.get("sign", ""))
        elif bg == "servers":
            bg_servers(d, t)
        elif bg == "office":
            bg_office(d, lt / dur, sc.get("chart", [1, 2, 3, 5, 8]))
        elif bg == "growth":
            bg_growth(d, lt / dur, sc.get("bars", [1, 2, 4, 7, 12, 20]))
        for i, p in enumerate(sc.get("people", [])):
            person(d, p["x"], p.get("y", 1500), p.get("s", 1.0), p.get("coat", (70, 90, 160)), p.get("hat"),
                   p.get("glasses", False), p.get("arm", "down"), talk if p.get("talks") else 0.0, t, p.get("prop"))
        if sc.get("stamp"):
            col = UP if sc["stamp"] == "MADE" else DOWN
            s = 1.6 - 0.6 * ease(lt / 0.3)
            f = _f(int(190 * s))
            tw = d.textlength(sc["stamp"], font=f)
            d.rounded_rectangle([(W - tw) / 2 - 50, 700 - 30 * s, (W + tw) / 2 + 50, 700 + 230 * s], 30, outline=col, width=16, fill=(0, 0, 0))
            d.text(((W - tw) / 2, 700), sc["stamp"], font=f, fill=col)
        # slow camera push-in + punch on each cut
        z = 1.0 + 0.05 * (lt / dur) + (0.08 * (1 - ease(lt / 0.2)))
        cw, ch = int(W / z), int(H / z)
        im = im.crop(((W - cw) // 2, (H - ch) // 2, (W + cw) // 2, (H + ch) // 2)).resize((W, H))
        d = ImageDraw.Draw(im)
        headline(d, sc.get("head", ""), sc.get("sub"), lt)
        word_caption(d, words, t)
        try:
            proc.stdin.write(im.tobytes())
        except BrokenPipeError:  # ffmpeg stops at the end of the audio (-shortest)
            break
    try:
        proc.stdin.close()
    except BrokenPipeError:
        pass
    proc.wait()
    return out


if __name__ == "__main__":  # style sample: Amazon / AWS
    import sys
    text = ["In", "2006", "Amazon*", "had", "a", "problem.", "Thousands", "of", "servers*", "sat", "idle", "most", "days.",
            "So", "an", "engineer", "asked:", "why", "not", "rent*", "them", "out?", "Today", "that", "side", "business",
            "earns", "over", "$100*", "billion*", "a", "year.", "Made*", "or", "broke?"]
    words, t = [], 0.3
    for w in text:
        key = w.endswith("*")
        w = w.rstrip("*")
        dd = 0.16 + 0.04 * len(w)
        words.append(dict(w=w, start=t, end=t + dd, key=key))
        t += dd + 0.05 + (0.3 if w.endswith((".", "?", ":")) else 0)
    BLUE, RED, GREY = (70, 90, 160), (170, 60, 60), (90, 96, 110)
    scenes = [
        dict(start=0, end=2.4, bg="street", sign="AMAZON.COM  HQ", head="2006",
             people=[dict(x=330, coat=BLUE, talks=True, arm="wave"), dict(x=760, coat=GREY, glasses=True)]),
        dict(start=2.4, end=4.9, bg="servers", head="IDLE SERVERS", sub="most of the year",
             people=[dict(x=540, coat=BLUE, hat="hard", arm="point", talks=True, s=1.1)]),
        dict(start=4.9, end=7.4, bg="office", head="RENT THEM OUT?", chart=[1, 1, 2, 3, 3, 4],
             people=[dict(x=300, coat=RED, arm="up", talks=True), dict(x=780, coat=BLUE, glasses=True)]),
        dict(start=7.4, end=10.0, bg="growth", head="$100 BILLION", sub="a year, today", bars=[1, 2, 4, 8, 14, 25, 45, 80, 108],
             people=[dict(x=880, y=1500, coat=BLUE, arm="up", prop="cash", talks=True, s=0.8)]),
        dict(start=10.0, end=30, bg="street", sign="AMAZON WEB SERVICES", head="MADE OR BROKE?", stamp="MADE",
             people=[dict(x=200, coat=BLUE, arm="wave"), dict(x=880, coat=RED, arm="up")]),
    ]
    print(render(scenes, words, Path(sys.argv[1] if len(sys.argv) > 1 else "story_sample.mp4"), total=t + 0.8))


# ---------- production entry point (backgrounds = AI cartoon images) ----------
STYLE_PROMPT = ("flat 2D cartoon illustration, simple characters with round heads and dot eyes, bold clean outlines, "
                "storybook explainer style, dark navy night palette with warm orange and mint green accents, "
                "vertical composition, no text, no logos, no real people: ")


def _cover(src, lt, dur):
    z = 1.0 + 0.06 * (lt / dur) + 0.08 * (1 - ease(lt / 0.2))
    ch = src.height / z
    cw = ch * W / H
    if cw > src.width:
        cw = src.width / z
        ch = cw * H / W
    cx, cy = src.width / 2, src.height / 2
    return src.crop((int(cx - cw / 2), int(cy - ch / 2), int(cx + cw / 2), int(cy + ch / 2))).resize((W, H))


def make(words: list[dict], images: list[Path], audio: Path, out: Path, hook: str = "", verdict: str = "",
         shot_s: float = 2.5, outro: str = "") -> Path:
    """words: [{w, start, end}] relative to clip start. New shot every ~shot_s s, cycling through the images.
    Headline per shot: a number being spoken (year, $ amount), else the hook on the first shot."""
    import re
    total = words[-1]["end"] + 0.5
    ws, prev = [], ""
    for w in words:
        key = bool(re.search(r"\d", w["w"])) or (w["w"][:1].isupper() and len(w["w"]) > 3
                                                and prev and not prev.endswith((".", "!", "?")))
        ws.append(dict(w=w["w"], start=w["start"], end=w["end"], key=key))
        prev = w["w"]
    shots, t, k = [], 0.0, 0
    while t < total:
        end = min(total, t + shot_s)
        head = ""
        for i, w in enumerate(ws):
            if t <= w["start"] < end and re.search(r"\d", w["w"]):
                head = w["w"].strip(".,")
                nxt = ws[i + 1]["w"].strip(".,").lower() if i + 1 < len(ws) else ""
                if nxt in ("billion", "million", "percent", "years", "thousand", "dollars"):
                    head += " " + nxt
                break
        if not head and k == 0:
            head = hook
        shots.append(dict(start=t, end=end, img=images[k % len(images)], head=head.upper()))
        t, k = end, k + 1
    if verdict in ("MADE", "BROKE"):
        shots[-1]["stamp"] = verdict
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
           "-r", str(FPS), "-i", "-", "-i", str(audio), "-c:a", "aac", "-b:a", "192k", "-shortest",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "medium", "-crf", "20", "-movflags", "+faststart", str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    cache = {}
    for fr in range(int(total * FPS)):
        tt = fr / FPS
        sc = next((s for s in shots if s["start"] <= tt < s["end"]), shots[-1])
        lt, dur = tt - sc["start"], sc["end"] - sc["start"]
        if sc["img"] not in cache:
            cache.clear()
            cache[sc["img"]] = Image.open(sc["img"]).convert("RGB")
        im = _cover(cache[sc["img"]], lt, dur)
        d = ImageDraw.Draw(im)
        if sc.get("stamp"):
            col = UP if sc["stamp"] == "MADE" else DOWN
            s = 1.6 - 0.6 * ease(lt / 0.3)
            f = _f(int(190 * s))
            tw = d.textlength(sc["stamp"], font=f)
            d.rounded_rectangle([(W - tw) / 2 - 50, 700 - 30 * s, (W + tw) / 2 + 50, 700 + 230 * s], 30,
                                outline=col, width=16, fill=(0, 0, 0))
            d.text(((W - tw) / 2, 700), sc["stamp"], font=f, fill=col)
        if outro and tt > total - 2.5:  # points viewers to the full video (counts as watch hours)
            headline(d, outro.upper(), None, tt - (total - 2.5))
        elif sc["head"]:
            headline(d, sc["head"], None, lt)
        word_caption(d, ws, tt)
        try:
            proc.stdin.write(im.tobytes())
        except BrokenPipeError:  # ffmpeg stops at the end of the audio (-shortest)
            break
    try:
        proc.stdin.close()
    except BrokenPipeError:
        pass
    if proc.wait() != 0:
        raise RuntimeError(f"ffmpeg failed for {out}")
    return out
