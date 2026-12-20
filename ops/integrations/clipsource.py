"""Clipping branch: fetch a campaign's source video and turn its speech into words with timestamps.

Both are free and run on the server: yt-dlp downloads (YouTube, Google Drive, Dropbox, direct mp4 links),
faster-whisper transcribes locally (no API costs). Heavy libraries are imported only when needed, so the
rest of the office keeps working when they are not installed yet."""
import json
import subprocess
from pathlib import Path

from ops.workflows import config

MOCK_WORDS = ("Most people think the hard part is starting but the real secret is what you do after the first "
              "failure because that is where everybody quits and that is exactly where the money is").split()


class SourceError(Exception):
    """The source could not be downloaded or read; Jim gets a plain-Dutch message."""


def download(url: str, folder: Path, from_s: float = 0) -> Path:
    """The source video as one file. With from_s (a campaign that only allows a later part of a long stream) only
    CLIP_MAX_SOURCE_MIN minutes from that point are downloaded, so the file starts there."""
    folder.mkdir(parents=True, exist_ok=True)
    done = sorted(folder.glob("source.*"))
    done = [p for p in done if p.suffix in (".mp4", ".mkv", ".webm", ".mov")]
    if done:
        return done[0]
    if config.FORCE_MOCK:
        out = folder / "source.mp4"
        subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                        "testsrc2=size=1280x720:rate=30:duration=100", "-f", "lavfi", "-i", "sine=frequency=330:duration=100",
                        "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-shortest", str(out)], check=True)
        return out
    try:
        if "youtu" in url:
            update_ytdlp()
        import yt_dlp
    except ImportError as e:
        raise SourceError("de downloader (yt-dlp) is nog niet geïnstalleerd op de server") from e
    opts = {
        "outtmpl": str(folder / "source.%(ext)s"), "noplaylist": True, "quiet": True, "no_warnings": True,
        "format": "bv*[height<=1080]+ba/b[height<=1080]/b", "merge_output_format": "mp4",
        "match_filter": yt_dlp.utils.match_filter_func("!is_live & duration <? 14400"),
        "js_runtimes": {"deno": {}, "node": {}},  # YouTube needs a JavaScript runtime since 2025
        "retries": 3,
        "max_filesize": config.CLIP_MAX_SOURCE_GB * 1024 ** 3,  # the server disk is small
    }
    cookies = Path(config.YOUTUBE_COOKIES_FILE)
    if cookies.exists():  # YouTube asks servers in data centres to sign in; Jim's exported cookies do that
        opts["cookiefile"] = str(cookies)
    if from_s:  # only the allowed part; long streams (12 h) are fine then
        opts["download_ranges"] = yt_dlp.utils.download_range_func(None, [(from_s, from_s + config.CLIP_MAX_SOURCE_MIN * 60)])
        opts["match_filter"] = yt_dlp.utils.match_filter_func("!is_live")
    import shutil
    free_gb = shutil.disk_usage(folder).free / 1024 ** 3
    if free_gb < config.CLIP_MAX_SOURCE_GB + 3:
        raise SourceError(f"er is te weinig ruimte op de server ({free_gb:.0f} GB vrij)")
    try:
        _download_with_fallbacks(yt_dlp, opts, url)
    except Exception as e:
        msg = str(e)
        if blocked(msg):
            if cookies.exists():
                raise SourceError("YouTube blokkeert de server, ook met je cookies. Waarschijnlijk zijn ze verlopen: "
                                  "exporteer ze opnieuw en stuur het bestand met /ytcookies (zie docs/CLIPPING.md)") from e
            raise SourceError("YouTube blokkeert downloads vanaf de server. Stuur één keer je YouTube-cookies: "
                              "exporteer cookies.txt en stuur het bestand naar de bot met als bijschrift /ytcookies "
                              "(stappen: docs/CLIPPING.md). Of stuur een Google Drive- of Dropbox-link") from e
        raise SourceError(f"downloaden lukte niet ({msg[:160]})") from e
    files = [p for p in sorted(folder.glob("source.*")) if p.suffix in (".mp4", ".mkv", ".webm", ".mov")]
    if not files:
        raise SourceError(f"er kwam geen videobestand binnen (is de link openbaar, en is het bestand kleiner dan "
                          f"{config.CLIP_MAX_SOURCE_GB} GB?)")
    return files[0]


def channel_listing(url: str) -> str:
    """The page that lists a channel's finished streams: twitch.tv/lacy -> its past broadcasts, kick.com/name -> its videos, a YouTube channel ->
    its streams tab. Any other link is used as it is."""
    u = url.strip().rstrip("/")
    if not u.startswith("http"):
        u = "https://" + u
    if "kick.com/" in u and "/videos" not in u:  # kick.com/name -> its list of past streams (yt-dlp kick:videos)
        return u.split("?")[0] + "/videos"
    if "twitch.tv/" in u and "/videos" not in u:
        return u + "/videos?filter=archives&sort=time"
    if ("youtube.com/@" in u or "youtube.com/c/" in u or "youtube.com/channel/" in u) and not u.endswith(
            ("/streams", "/videos")):
        return u + "/streams"
    return u


def latest_finished(url: str, look: int = 3) -> tuple[str, float] | None:
    """(link, duration in s) of the newest finished stream on a channel, or None. Free: only reads the listing."""
    if config.FORCE_MOCK:
        return None
    import yt_dlp
    base = {"quiet": True, "no_warnings": True, "skip_download": True, "js_runtimes": {"deno": {}, "node": {}}}
    cookies = Path(config.YOUTUBE_COOKIES_FILE)
    if cookies.exists():
        base["cookiefile"] = str(cookies)
    with yt_dlp.YoutubeDL({**base, "extract_flat": "in_playlist", "playlistend": look}) as ydl:
        listing = ydl.extract_info(channel_listing(url), download=False) or {}
    for e in (listing.get("entries") or [])[:look]:
        link = e.get("url") or e.get("webpage_url") or ""
        if not link:
            continue
        if not link.startswith("http") and e.get("id"):
            link = f"https://www.twitch.tv/videos/{e['id'].lstrip('v')}" if "twitch" in url else \
                f"https://www.youtube.com/watch?v={e['id']}"
        try:
            with yt_dlp.YoutubeDL(base) as ydl:
                info = ydl.extract_info(link, download=False) or {}
        except Exception:
            continue
        if info.get("is_live") or info.get("live_status") in ("is_live", "is_upcoming", "post_live"):
            continue  # still running: its recording is not complete yet
        return info.get("webpage_url") or link, float(info.get("duration") or 0)
    return None


def blocked(msg: str) -> bool:
    """YouTube refuses the server (data centre) or the cookies: these are worth another try with new cookies."""
    m = msg.lower()
    return any(k in m for k in ("sign in to confirm", "not a bot", "page needs to be reloaded", "login required",
                                "cookies are no longer valid", "http error 403"))


# Tried in this order: YouTube keeps changing what servers may do; when one way is refused the next one often works.
PLAYER_CLIENTS = [None, ["tv"], ["web_safari"], ["mweb"], ["tv_simply"]]


def update_ytdlp(force: bool = False) -> None:
    """yt-dlp must be the newest version to keep up with YouTube. At most once a day (or forced after a refusal)."""
    import sys
    import time
    stamp = config.DATA / "ytdlp_updated"
    if not force and stamp.exists() and time.time() - stamp.stat().st_mtime < 86400:
        return
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-U", "yt-dlp[default]"], timeout=300,
                   capture_output=True)
    stamp.parent.mkdir(parents=True, exist_ok=True)
    stamp.touch()


def _download_with_fallbacks(yt_dlp, opts: dict, url: str) -> None:
    last = None
    for i, client in enumerate(PLAYER_CLIENTS):
        o = dict(opts)
        if client:
            o["extractor_args"] = {"youtube": {"player_client": client}}
        try:
            with yt_dlp.YoutubeDL(o) as ydl:
                ydl.download([url])
            return
        except Exception as e:
            last = e
            if not blocked(str(e)) or "youtu" not in url:
                raise
    raise last


CHUNK_S = 600  # transcribe 10 minutes at a time


def transcribe(video: Path, folder: Path, progress=None) -> list[dict]:
    """Words with start/end in seconds, cached in words.json. Only the first CLIP_MAX_SOURCE_MIN minutes."""
    cache = folder / "words.json"
    if cache.exists():
        return json.loads(cache.read_text())
    max_s = config.CLIP_MAX_SOURCE_MIN * 60
    if config.FORCE_MOCK:
        words, t = [], 0.5
        while t < 95:
            for w in MOCK_WORDS:
                words.append({"w": w, "start": round(t, 2), "end": round(t + 0.35, 2)})
                t += 0.4
            words[-1]["w"] += "."
            t += 0.6
        cache.write_text(json.dumps(words))
        return words
    # Raw 16 kHz mono samples decoded by ffmpeg and handed to Whisper as an array: faster-whisper's own decoder
    # (PyAV) breaks on newer PyAV versions ("open() got an unexpected keyword argument 'metadata_errors'").
    # Done in 10-minute pieces, each saved as soon as it is ready: a whole episode at once filled the small
    # server's memory and the job was killed and restarted over and over (13 Dec 2026). A restart now resumes.
    try:
        from faster_whisper import WhisperModel
    except ImportError as e:
        raise SourceError("de ondertitelaar (faster-whisper) is nog niet geïnstalleerd op de server") from e
    import numpy as np
    model = None
    words = []
    for start in range(0, max_s, CHUNK_S):
        part = folder / f"words_{start:05d}.json"
        if part.exists():
            words += json.loads(part.read_text())
            continue
        audio = folder / "audio.pcm"
        subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss", str(start), "-i", str(video),
                        "-t", str(min(CHUNK_S, max_s - start)), "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le",
                        str(audio)], check=True)
        if audio.stat().st_size < 16000 * 2:  # less than a second left: end of the video
            audio.unlink(missing_ok=True)
            break
        if model is None:
            model = WhisperModel(config.WHISPER_MODEL, device="cpu", compute_type="int8", cpu_threads=2)
        samples = np.fromfile(audio, dtype=np.int16).astype(np.float32) / 32768.0
        audio.unlink(missing_ok=True)
        segments, _ = model.transcribe(samples, word_timestamps=True, vad_filter=True)
        chunk = [{"w": w.word.strip(), "start": round(start + w.start, 2), "end": round(start + w.end, 2)}
                 for seg in segments for w in (seg.words or []) if w.word.strip()]
        del samples
        part.write_text(json.dumps(chunk))
        words += chunk
        if progress:
            progress(min(start + CHUNK_S, max_s) // 60, max_s // 60)
    if len(words) < 30:
        raise SourceError("er wordt (bijna) niet gesproken in deze video; daar kan ik geen clips met ondertitels van maken")
    cache.write_text(json.dumps(words))
    for part in folder.glob("words_*.json"):
        part.unlink()
    return words


def transcript_text(words: list[dict], every_s: float = 8.0) -> str:
    """Compact transcript for Claude: one line per ~8 s with the start time, e.g. '[124.5] and then he said ...'."""
    lines, cur, t0 = [], [], None
    for w in words:
        if t0 is None:
            t0 = w["start"]
        cur.append(w["w"])
        if w["end"] - t0 >= every_s and w["w"][-1:] in ".?!," or w["end"] - t0 >= every_s * 2:
            lines.append(f"[{t0:.1f}] " + " ".join(cur))
            cur, t0 = [], None
    if cur:
        lines.append(f"[{t0:.1f}] " + " ".join(cur))
    return "\n".join(lines)
