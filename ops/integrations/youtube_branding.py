"""Puts the channel look on YouTube: banner, description and keywords (all the API allows).
Channel name, handle and profile picture can only be changed by Jim in YouTube Studio.
Usage on the server:  .venv/bin/python -m ops.integrations.youtube_branding   (clip channel: add 'clips')"""
import sys
from pathlib import Path

from ops.workflows import config

BRAND = config.ROOT / "assets" / "brand"
BRAND_CLIPS = config.ROOT / "assets" / "brand_clips"


def apply(brand: Path = BRAND, token_file: str | None = None) -> str:
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload
    from ops.integrations.youtube import _creds

    yt = build("youtube", "v3", credentials=_creds(token_file))
    banner = yt.channelBanners().insert(
        media_body=MediaFileUpload(str(brand / "banner.png"), mimetype="image/png")).execute()
    ch = yt.channels().list(part="brandingSettings", mine=True).execute()["items"][0]
    bs = ch.get("brandingSettings", {})
    bs.setdefault("channel", {})
    bs["channel"]["description"] = (brand / "description.txt").read_text().strip()
    bs["channel"]["keywords"] = (brand / "keywords.txt").read_text().strip()
    bs["channel"]["defaultLanguage"] = "en"
    bs.setdefault("image", {})["bannerExternalUrl"] = banner["url"]
    yt.channels().update(part="brandingSettings", body={"id": ch["id"], "brandingSettings": bs}).execute()
    return "Banner, beschrijving en trefwoorden staan op YouTube."


def apply_clips() -> str:
    """Same for the clipping channel (Clip Drop Daily), with its own token."""
    return apply(BRAND_CLIPS, config.YOUTUBE_CLIPS_TOKEN_FILE)


if __name__ == "__main__":
    print(apply_clips() if "clips" in sys.argv[1:] else apply())
