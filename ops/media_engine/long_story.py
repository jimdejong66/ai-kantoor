"""Long-form 16:9 in the cartoon style: the scene's cartoon image full-frame, a new framing every ~4 s
(wide, closer left, closer right) with a punch-in on each cut, a big headline when a number is spoken,
and bold outlined captions of 3 words at a time. Charts/cards are shown calm and whole. Drawn with Pillow."""
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from ops.media_engine.short_v2 import ACCENT, DOWN, FG, UP, _is_key, _number, ease

W, H, FPS = 1920, 1080, 30
INTER = "/usr/share/fonts/opentype/inter/"


def _f(size):
    try:
        return ImageFont.truetype(INTER + "InterDisplay-Black.otf", size)
    except OSError:
        return ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", size)


F_CAP = _f(72)
_CACHE: dict = {}

# framings: (zoom, x-centre, y-centre) as fractions of the image
FRAMES = [(1.0, 0.5, 0.5), (1.35, 0.35, 0.5), (1.35, 0.65, 0.5), (1.2, 0.5, 0.42)]


def _img(path):
    if path not in _CACHE:
        if len(_CACHE) > 3:
            _CACHE.clear()
        _CACHE[path] = Image.open(path).convert("RGB").resize((W, H))
    return _CACHE[path]


def _view(src, framing, lt, dur, calm):
    z0, fx, fy = (1.0, 0.5, 0.5) if calm else framing
    z = z0 if calm else z0 + 0.06 * lt / dur + 0.06 * (1 - ease(lt / 0.2))
    cw, ch = W / z, H / z
    cx = min(max(fx * W, cw / 2), W - cw / 2)
    cy = min(max(fy * H, ch / 2), H - ch / 2)
    return src.crop((int(cx - cw / 2), int(cy - ch / 2), int(cx + cw / 2), int(cy + ch / 2))).resize((W, H))


def _outlined(d, xy, text, font, fill, stroke=8):
    d.text(xy, text, font=font, fill=fill, stroke_width=stroke, stroke_fill=(0, 0, 0))


def render(timings: list[dict], stills: list[Path], kinds: list[str], total: float, out: Path,
           verdict: str = "", shot_s: float = 4.0) -> Path:
    words, prev = [], ""
    for tm in timings:
        for w in tm["words"]:
            words.append(dict(w, key=_is_key(w["w"], prev)))
            prev = w["w"]
    shots, k = [], 0
    for i, tm in enumerate(timings):
        start = 0.0 if i == 0 else tm["start"]
        end = timings[i + 1]["start"] if i + 1 < len(timings) else total
        n = max(1, round((end - start) / shot_s))
        for j in range(n):
            a, b = start + (end - start) * j / n, start + (end - start) * (j + 1) / n
            head = ""
            ws = [w for w in tm["words"] if a <= w["start"] < b]
            for x, w in enumerate(ws):
                if _number(w["w"]) is not None:
                    head = w["w"].strip(".,")
                    nxt = ws[x + 1]["w"].strip(".,").lower() if x + 1 < len(ws) else ""
                    if nxt in ("billion", "million", "percent", "years", "thousand", "dollars"):
                        head += " " + nxt
                    break
            shots.append(dict(start=a, end=b, path=stills[i], calm=kinds[i] not in ("image", "map"),
                              framing=FRAMES[k % len(FRAMES)], head=head.upper()))
            k += 1
    if verdict in ("MADE", "BROKE"):
        shots[-1]["stamp"] = verdict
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
        im = _view(_img(sc["path"]), sc["framing"], lt, dur, sc["calm"])
        d = ImageDraw.Draw(im)
        if sc.get("stamp"):
            col = UP if sc["stamp"] == "MADE" else DOWN
            s = 1.5 - 0.5 * ease(lt / 0.3)
            f = _f(int(200 * s))
            tw = d.textlength(sc["stamp"], font=f)
            d.rounded_rectangle([(W - tw) / 2 - 50, 380 - 30 * s, (W + tw) / 2 + 50, 400 + 240 * s], 30,
                                outline=col, width=16, fill=(0, 0, 0))
            d.text(((W - tw) / 2, 390), sc["stamp"], font=f, fill=col)
        if sc["head"] and not sc["calm"]:
            size = int(130 * (1.2 - 0.2 * ease(lt / 0.25)))
            f = _f(size)
            tw = d.textlength(sc["head"], font=f)
            _outlined(d, ((W - tw) / 2, 60), sc["head"], f, FG, 10)
        if words and words[wi]["start"] <= t <= words[wi]["end"] + 0.8:
            g0 = wi - (wi % 3)
            group = words[g0:g0 + 3]
            parts = [(w["w"].upper().strip(",."), (UP if w["key"] else FG) if w["start"] <= t else (150, 158, 172))
                     for w in group]
            total_w = sum(d.textlength(p, font=F_CAP) for p, _ in parts) + 26 * (len(parts) - 1)
            x = (W - total_w) / 2
            for p, col in parts:
                _outlined(d, (x, H - 160), p, F_CAP, col, 9)
                x += d.textlength(p, font=F_CAP) + 26
        proc.stdin.write(im.tobytes())
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError("ffmpeg failed for long-form cartoon")
    return out
