"""Visual style per video (Jim, 10 Dec 2026): videos alternate between two styles, long-form and shorts alike.
- "robot":   switching shots with the robot narrator (ops/media_engine/long_v2.py and short_v2.py)
- "cartoon": the AI images are made as flat cartoon scenes, with big headlines and punchy captions
             (ops/media_engine/long_story.py and short_story.py). No extra cost: same number of images.
The weekly report compares views per style; later Jim picks one fixed style (set VIDEO_STYLE in .env)."""
import os

from . import config

STYLES = ("robot", "cartoon")
CARTOON_PROMPT = ("flat 2D cartoon illustration, simple characters with round heads and dot eyes, bold clean outlines, "
                  "storybook explainer style, dark navy palette with warm orange and mint green accents, "
                  "wide 16:9 scene, no text, no logos, no real people: ")


def get(video_id: str) -> str:
    """Fixed per video once chosen (data/<id>/style.txt). A video whose images already exist stays 'robot'."""
    folder = config.DATA / video_id
    f = folder / "style.txt"
    if f.exists():
        return f.read_text().strip()
    forced = os.environ.get("VIDEO_STYLE", "").strip()
    if forced in STYLES:
        style = forced
    elif any((folder / "visuals").glob("scene_*.jpg")):
        style = "robot"
    else:
        done = [p.read_text().strip() for p in config.DATA.glob("*/style.txt")]
        style = "cartoon" if done.count("robot") > done.count("cartoon") else "robot"
    folder.mkdir(parents=True, exist_ok=True)
    f.write_text(style)
    return style


def all_styles() -> dict:
    return {p.parent.name: p.read_text().strip() for p in config.DATA.glob("*/style.txt")}
