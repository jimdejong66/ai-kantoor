"""Logo and banner for the clipping channel 'Clip Drop Daily'. Run from the repo root:
python3 assets/brand_clips/make_brand.py"""
from PIL import Image, ImageDraw, ImageFont

F = "/usr/share/fonts/opentype/inter/"
BG = (16, 12, 24); FG = (250, 248, 252); HOT = (255, 46, 120); SUN = (255, 204, 0); MUTED = (170, 160, 190)
OUT = "assets/brand_clips/"


def drop(d, cx, cy, r):
    """A drop (point up) with a play triangle: 'clip drop'."""
    d.ellipse([cx - r, cy - r * 0.55, cx + r, cy + r * 1.45], fill=HOT)
    d.polygon([(cx - r * 0.86, cy + r * 0.25), (cx + r * 0.86, cy + r * 0.25), (cx, cy - r * 1.35)], fill=HOT)
    t = r * 0.5; py = cy + r * 0.5
    d.polygon([(cx - t * 0.7, py - t), (cx - t * 0.7, py + t), (cx + t * 1.05, py)], fill=FG)


def logo(path, size=800):
    big = size * 4
    im = Image.new("RGB", (big, big), BG); d = ImageDraw.Draw(im)
    d.ellipse([big * 0.06, big * 0.06, big * 0.94, big * 0.94], fill=SUN)
    d.ellipse([big * 0.1, big * 0.1, big * 0.9, big * 0.9], fill=BG)
    drop(d, big * 0.5, big * 0.44, big * 0.2)
    im.resize((size, size), Image.LANCZOS).save(path)


def banner(path):
    W, H = 2560, 1440
    im = Image.new("RGB", (W, H), BG); d = ImageDraw.Draw(im)
    for i, x in enumerate(range(-H, W, 140)):  # diagonal film-strip stripes
        d.line([(x, H), (x + H, 0)], fill=(26, 20, 38), width=46)
    t = ImageFont.truetype(F + "Inter-Black.otf", 132); s = ImageFont.truetype(F + "Inter-SemiBold.otf", 42)
    title, sub = "CLIP DROP DAILY", "The wildest moments from shows & streams, every day."
    icon, gap = 190, 50
    tw = d.textlength(title, font=t); total = icon + gap + tw
    x0 = (W - total) / 2; cy = H / 2 - 30
    drop(d, x0 + icon / 2, cy - 10, icon * 0.4)
    d.text((x0 + icon + gap, cy - 96), title, font=t, fill=FG)
    d.text((x0 + icon + gap + 6, cy + 62), sub, font=s, fill=MUTED)
    print("safe-area check: width", round(max(total, icon + gap + d.textlength(sub, font=s))), "<= 1546")
    im.save(path)


if __name__ == "__main__":
    logo(OUT + "logo.png"); banner(OUT + "banner.png")
