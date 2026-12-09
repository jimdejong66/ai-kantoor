"""Code-made visuals: charts, quote cards, map label overlays, upscaling and thumbnails (1920x1080)."""
import textwrap
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from ops.workflows import config

W, H = config.VIDEO_SIZE
BG, FG, ACCENT, MUTED = "#0f1720", "#f2efe6", "#e8a33d", "#8a96a3"


def font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    candidates = [config.FONT,
                  "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                  "/System/Library/Fonts/Supplemental/Arial Bold.ttf" if bold else "/System/Library/Fonts/Supplemental/Arial.ttf",
                  "/Library/Fonts/Arial.ttf"]
    for c in candidates:
        if c and Path(c).exists():
            return ImageFont.truetype(c, size)
    return ImageFont.load_default(size)


def upscale(src: Path, out: Path) -> Path:
    img = Image.open(src).convert("RGB")
    img = img.resize((W, int(W * img.height / img.width)), Image.LANCZOS)
    if img.height < H:
        img = img.resize((int(img.width * H / img.height), H), Image.LANCZOS)
    left, top = (img.width - W) // 2, (img.height - H) // 2
    img.crop((left, top, left + W, top + H)).filter(ImageFilter.UnsharpMask(radius=2, percent=60)).save(out, quality=92)
    return out


def map_overlay(base: Path, labels: list[str], out: Path) -> Path:
    """AI draws a text-free map; code writes the place names so spelling is always right."""
    img = Image.open(base).convert("RGB")
    d = ImageDraw.Draw(img, "RGBA")
    f = font(46)
    for i, label in enumerate(labels[:6]):
        x, y = 90, 110 + i * 90
        d.rounded_rectangle((x - 20, y - 14, x + 30 + d.textlength(label, font=f), y + 62), 14, fill=(15, 23, 32, 200))
        d.ellipse((x - 6, y + 18, x + 10, y + 34), fill=ACCENT)
        d.text((x + 22, y), label, font=f, fill=FG)
    img.save(out, quality=92)
    return out


def chart(spec: dict, out: Path) -> Path:
    kind = spec.get("kind", "card")
    title, data, source = spec.get("title", ""), spec.get("data", []), spec.get("source", "")
    if kind in ("quote", "card") or not data:
        return card(title if kind == "card" else f"“{title}”", source, out)
    plt.rcParams.update({"font.size": 26, "text.color": FG, "axes.labelcolor": FG, "xtick.color": FG, "ytick.color": FG})
    fig, ax = plt.subplots(figsize=(W / 100, H / 100), dpi=100)
    fig.patch.set_facecolor(BG)
    ax.set_facecolor(BG)
    labels = [str(d.get("label", "")) for d in data]
    values = [float(d.get("value", 0)) for d in data]
    if kind == "line":
        ax.plot(labels, values, color=ACCENT, linewidth=6, marker="o", markersize=14)
    elif kind == "timeline":
        ax.hlines(0, 0, len(labels) - 1, color=MUTED, linewidth=4)
        ax.scatter(range(len(labels)), [0] * len(labels), s=500, color=ACCENT, zorder=3)
        for i, (lab, d) in enumerate(zip(labels, data)):
            ax.annotate(lab, (i, 0), xytext=(0, 40), textcoords="offset points", ha="center", fontsize=30, fontweight="bold")
            if d.get("note"):
                ax.annotate(textwrap.fill(str(d["note"]), 18), (i, 0), xytext=(0, -90), textcoords="offset points",
                            ha="center", fontsize=22, color=MUTED)
        ax.set_ylim(-1, 1)
        ax.axis("off")
    else:
        bars = ax.bar(labels, values, color=[ACCENT] + [MUTED] * (len(values) - 1), width=0.55)
        for b, v in zip(bars, values):
            ax.annotate(f"{v:,.2f}".rstrip("0").rstrip("."), (b.get_x() + b.get_width() / 2, v), xytext=(0, 10),
                        textcoords="offset points", ha="center", fontsize=34, fontweight="bold", color=FG)
    if kind != "timeline":
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        ax.spines["left"].set_color(MUTED)
        ax.spines["bottom"].set_color(MUTED)
    ax.set_title(textwrap.fill(title, 50), fontsize=40, fontweight="bold", pad=30, color=FG, loc="left")
    if source:
        fig.text(0.02, 0.02, f"Source: {source}", fontsize=18, color=MUTED)
    fig.savefig(out, facecolor=BG)
    plt.close(fig)
    return out


def card(text: str, source: str, out: Path) -> Path:
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    f = font(72)
    lines = textwrap.wrap(text, 32)[:6]
    y = H // 2 - len(lines) * 50
    for line in lines:
        d.text(((W - d.textlength(line, font=f)) // 2, y), line, font=f, fill=FG)
        y += 100
    d.rectangle((W // 2 - 80, y + 20, W // 2 + 80, y + 28), fill=ACCENT)
    if source:
        d.text((40, H - 60), f"Source: {source}", font=font(26, False), fill=MUTED)
    img.save(out, quality=92)
    return out


def thumbnail(base: Path, text: str, out: Path) -> Path:
    img = Image.open(base).convert("RGB").resize((1280, 720), Image.LANCZOS)
    shade = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(shade).rectangle((0, 0, 760, 720), fill=(0, 0, 0, 140))
    img = Image.alpha_composite(img.convert("RGBA"), shade).convert("RGB")
    d = ImageDraw.Draw(img)
    f = font(120)
    y = 140
    for line in textwrap.wrap(text.upper(), 12)[:3]:
        d.text((60, y), line, font=f, fill=FG, stroke_width=6, stroke_fill="black")
        y += 140
    d.rectangle((60, y + 10, 300, y + 26), fill=ACCENT)
    img.save(out, quality=92)
    return out
