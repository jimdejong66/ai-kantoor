"""Long-form 16:9 in the robot style (Jim, 10 Dec 2026: "de video toch ook, niet alleen de short").

Per script scene the picture switches every ~LONG_SHOT_SECONDS between layouts:
- full:    the scene's AI image full-frame with a slow push-in, small robot in a corner bubble
- stage:   dark spotlight stage on the left with the image/chart/counter, robot narrator on the right
- office:  robot at its desk, the scene's image on the big wall screen
- closeup: robot close-up with the key number or keyword next to it
Charts/cards (text images) are always shown large and calm so they stay readable.
Captions: word by word at the bottom, keywords in orange serif italic. All drawn with Pillow: no extra costs."""
import math
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from ops.media_engine.short_v2 import (ACCENT, BG, DOWN, F_CAP, F_KEY, FG, INTER, MUTED, UP, _font, _is_key,
                                       _narrator_at, _number, ease)

W, H, FPS = 1920, 1080, 30
F_NUM = _font(INTER + "InterDisplay-Black.otf", 170)
F_LAB = _font(INTER + "Inter-Medium.otf", 40)
F_CAP_L = _font(INTER + "Inter-Bold.otf", 54)
F_KEY_L = _font("/usr/share/fonts/truetype/liberation/LiberationSerif-BoldItalic.ttf", 60)

_CACHE: dict = {}


def _img(path):
    if path not in _CACHE:
        if len(_CACHE) > 3:
            _CACHE.clear()
        _CACHE[path] = Image.open(path).convert("RGB")
    return _CACHE[path]


def _glow(step):
    """Spotlight background, cached per sway step (blur is expensive)."""
    key = ("glow", step)
    if key not in _CACHE:
        im = Image.new("RGB", (W, H), BG)
        g = Image.new("RGB", (W, H), (0, 0, 0))
        gd = ImageDraw.Draw(g)
        sway = math.sin(step / 12 * 2 * math.pi) * 50
        for x0, col in ((380 + sway, (120, 50, 40)), (1000 - sway, (60, 40, 110))):
            gd.polygon([(x0 - 70, 0), (x0 + 70, 0), (x0 + 380, H), (x0 - 380, H)], fill=col)
        _CACHE[key] = Image.blend(im, g.filter(ImageFilter.GaussianBlur(70)), 0.55)
    return _CACHE[key].copy()


def _fit(src, box_w, box_h, z=1.0):
    """Cover-crop src to box size with zoom z (centre)."""
    sw, sh = src.width / z, src.height / z
    if sw / sh > box_w / box_h:
        sw = sh * box_w / box_h
    else:
        sh = sw * box_h / box_w
    cx, cy = src.width / 2, src.height / 2
    return src.crop((int(cx - sw / 2), int(cy - sh / 2), int(cx + sw / 2), int(cy + sh / 2))).resize((box_w, box_h))


def _rounded(im, pic, xy, r=28):
    mask = Image.new("L", pic.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, pic.width, pic.height], r, fill=255)
    im.paste(pic, xy, mask)


def _bubble(im, t, talking, pose):
    """Small robot in a round bubble, bottom-right (used on full-frame images)."""
    b = Image.new("RGB", (320, 320), (20, 28, 44))
    _narrator_at(ImageDraw.Draw(b), t, talking, pose, cx=160, top=110, scale=0.42)
    mask = Image.new("L", (320, 320), 0)
    ImageDraw.Draw(mask).ellipse([0, 0, 319, 319], fill=255)
    small = b.resize((200, 200))
    im.paste(small, (W - 250, H - 390), mask.resize((200, 200)))
    ImageDraw.Draw(im).ellipse([W - 252, H - 392, W - 48, H - 188], outline=UP, width=5)


def _captions(d, words, t):
    cur = max((i for i, w in enumerate(words) if w["start"] <= t), default=0)
    if t > words[cur]["end"] + 1.2:
        return
    s = cur - (cur % 7)
    line = words[s:s + 7]
    fonts = [F_KEY_L if w.get("key") else F_CAP_L for w in line]
    widths = [d.textlength(w["w"], font=f) for w, f in zip(line, fonts)]
    total = sum(widths) + 18 * (len(line) - 1)
    x, y = (W - total) / 2, H - 130
    d.rounded_rectangle([x - 30, y - 18, x + total + 30, y + 78], 26, fill=(0, 0, 0))
    for w, f, wd in zip(line, fonts, widths):
        col = (ACCENT if w.get("key") else FG) if w["start"] <= t else (95, 105, 122)
        d.text((x, y if f is F_CAP_L else y - 6), w["w"], font=f, fill=col)
        x += wd + 18


def _frame(sc, t, lt, dur, talking, pose):
    lay, path, chart = sc["layout"], sc.get("path"), sc.get("chart", False)
    if lay == "full":
        z = 1.0 if chart else 1.0 + 0.07 * lt / dur
        im = _fit(_img(path), W, H, z)
        if not chart:
            _bubble(im, t, talking, pose)
        return im
    if lay == "stage":
        im = _glow(int(t * 2) % 12)
        d = ImageDraw.Draw(im)
        if sc.get("number") is not None:
            val = sc["number"] * ease(lt / 1.4) if not sc.get("year") else sc["number"] - 30 * (1 - ease(lt / 1.4))
            txt = sc["fmt"].format(val)
            tw = d.textlength(txt, font=F_NUM)
            d.text((620 - tw / 2, 300), txt, font=F_NUM, fill=UP)
            lab = sc.get("label", "")
            d.text((620 - d.textlength(lab, font=F_LAB) / 2, 500), lab, font=F_LAB, fill=MUTED)
        elif path:
            pic = _fit(_img(path), 1080, 608, 1.0 if chart else 1.0 + 0.05 * lt / dur)
            _rounded(im, pic, (80, 110))
            d.rounded_rectangle([78, 108, 1162, 720], 28, outline=(60, 72, 96), width=4)
        if sc.get("stamp"):
            col = UP if sc["stamp"] == "MADE" else DOWN
            s = 1.5 - 0.5 * ease(lt / 0.35)
            f = _font(INTER + "InterDisplay-Black.otf", int(150 * s))
            tw = d.textlength(sc["stamp"], font=f)
            d.rounded_rectangle([620 - tw / 2 - 40, 290, 620 + tw / 2 + 40, 300 + 200 * s], 26, outline=col, width=12,
                                fill=(0, 0, 0))
            d.text((620 - tw / 2, 300), sc["stamp"], font=f, fill=col)
        _narrator_at(d, t, talking, pose, cx=1560, top=430, scale=0.95)
        return im
    if lay == "office":
        im = Image.new("RGB", (W, H), (24, 30, 46))
        d = ImageDraw.Draw(im)
        d.rectangle([0, 0, W, 90], fill=(18, 24, 36))
        if path:  # wall screen
            pic = _fit(_img(path), 900, 506, 1.0 + 0.04 * lt / dur)
            d.rounded_rectangle([890, 110, 1830, 656], 20, fill=(10, 12, 18))
            im.paste(pic, (910, 130))
        d.rounded_rectangle([90, 120, 760, 600], 18, fill=(26, 38, 64), outline=(60, 72, 96), width=10)
        for i, (bx, bw, bh) in enumerate(((110, 110, 300), (240, 90, 400), (350, 140, 250), (510, 110, 420), (640, 100, 330))):
            d.rectangle([bx, 590 - bh, bx + bw, 590], fill=(34 + i * 3, 46 + i * 3, 72 + i * 2))
            for wy in range(int(590 - bh) + 24, 570, 40):
                for wx in range(bx + 14, bx + bw - 14, 30):
                    if (wx * 7 + wy * 3 + int(t * 0.7)) % 5 == 0:
                        d.rectangle([wx, wy, wx + 12, wy + 18], fill=(250, 214, 140))
        _narrator_at(d, t, talking, pose, cx=620, top=540, scale=0.85)
        d.rectangle([0, 900, W, H], fill=(50, 40, 34))
        d.rectangle([0, 900, W, 930], fill=(76, 60, 48))
        d.polygon([(180, 820), (290, 820), (262, 760), (208, 760)], fill=ACCENT)
        d.rectangle([230, 820, 240, 900], fill=(90, 100, 120))
        return im
    # closeup
    im = _glow(int(t * 2) % 12)
    d = ImageDraw.Draw(im)
    _narrator_at(d, t, talking, pose, cx=560, top=300, scale=1.5)
    word = sc.get("word", "")
    if word:
        f = _font(INTER + "InterDisplay-Black.otf", 120)
        size = 120
        while d.textlength(word, font=f) > 820 and size > 50:
            size -= 6
            f = _font(INTER + "InterDisplay-Black.otf", size)
        d.text((1000, 380), word, font=f, fill=ACCENT)
    return im


def plan(timings: list[dict], stills: list[Path], kinds: list[str], total: float, shot_s: float = 4.0) -> list[dict]:
    """Splits every script scene into shots of ~shot_s seconds with rotating layouts."""
    rot = ["full", "stage", "office", "full", "closeup", "stage"]
    shots, k, used = [], 0, set()
    for i, tm in enumerate(timings):
        start = 0.0 if i == 0 else tm["start"]
        end = timings[i + 1]["start"] if i + 1 < len(timings) else total
        chart = kinds[i] != "image" and kinds[i] != "map"
        n = max(1, round((end - start) / shot_s))
        for j in range(n):
            a, b = start + (end - start) * j / n, start + (end - start) * (j + 1) / n
            ws = [w for w in tm["words"] if a <= w["start"] < b]
            sh = dict(start=a, end=b, path=stills[i], chart=chart)
            num = next((w for w in ws if _number(w["w"]) is not None and (i, w["w"]) not in used), None)
            if chart:  # text cards and charts: big and calm, alternating with the stage view
                sh["layout"] = "full" if j % 2 == 0 else "stage"
            elif num is not None and k % 3 == 1:
                used.add((i, num["w"]))
                v = _number(num["w"])
                year = 1800 <= v <= 2100 and "$" not in num["w"]
                sh.update(layout="stage", number=v, year=year,
                          fmt="{:.0f}" if year else ("${:,.0f}" if "$" in num["w"] else "{:,.0f}"),
                          label=" ".join(w["w"] for w in ws[ws.index(num) + 1:ws.index(num) + 3]).strip(".,"))
            else:
                sh["layout"] = rot[k % len(rot)]
                if sh["layout"] == "closeup":
                    keys = [w["w"].strip(".,!?\"'") for w in ws if w.get("key")]
                    sh["word"] = (keys[0] if keys else "").upper()
                    if not sh["word"]:
                        sh["layout"] = "full"
            shots.append(sh)
            k += 1
    return shots


def render(timings: list[dict], stills: list[Path], kinds: list[str], total: float, out: Path,
           verdict: str = "") -> Path:
    words, prev, pose = [], "", 0
    for tm in timings:
        for w in tm["words"]:
            if prev.endswith((".", "!", "?")):
                pose = (pose + 1) % 3
            w = dict(w, key=_is_key(w["w"], prev), pose=pose)
            words.append(w)
            prev = w["w"]
    for tm in timings:  # keyword flags for closeups
        tm["words"] = [dict(w, key=_is_key(w["w"], "x")) for w in tm["words"]]
    shots = plan(timings, stills, kinds, total)
    if verdict in ("MADE", "BROKE"):
        shots[-1].update(layout="stage", stamp=verdict, path=None)
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
           "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    si, wi = 0, 0
    for fr in range(int(total * FPS)):
        t = fr / FPS
        while si + 1 < len(shots) and shots[si + 1]["start"] <= t:
            si += 1
        while wi + 1 < len(words) and words[wi + 1]["start"] <= t:
            wi += 1
        sc = shots[si]
        lt, dur = t - sc["start"], max(0.1, sc["end"] - sc["start"])
        talking = words[wi]["start"] <= t < words[wi]["end"] + 0.05
        im = _frame(sc, t, lt, dur, talking, words[wi]["pose"])
        if lt < 0.1 and si > 0:  # cut accent
            z = 1.04 - 0.4 * lt
            cw, ch = int(W / z), int(H / z)
            im = im.crop(((W - cw) // 2, (H - ch) // 2, (W + cw) // 2, (H + ch) // 2)).resize((W, H))
        _captions(ImageDraw.Draw(im), words[max(0, wi - 8):wi + 8], t)
        proc.stdin.write(im.tobytes())
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError("ffmpeg failed for long-form v2")
    return out
