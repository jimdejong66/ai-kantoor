"""Central settings. Reads .env from the repository root; nothing secret lives in code."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _load_env(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_env(ROOT / ".env")

DATA = Path(os.environ.get("AI_KANTOOR_DATA", ROOT / "data"))
# Learnings written on the server (Jim's feedback, weekly report). Lives in data/, not in git, so "git pull" never conflicts.
LIVE_LEARNINGS = DATA / "learnings_live.md"
DB_PATH = DATA / "state.db"
STOP_FLAG = DATA / "STOP"  # created by /stop in Telegram; every workflow checks it
MOB_ACTIVE_FLAG = DATA / "mob_active"  # Jim 16 Dec 2026: Made or Broke paused for the Emberfall test; /hervat creates it


# Jim, 16 Dec 2026 (Emberfall v2): the system does ONE thing, Emberfall on YouTube Shorts. The old branches stay in
# the code but are switched off here: no timers, no Telegram commands, no API calls, no costs. "1" turns one back on.
MOB_ENABLED = os.environ.get("MOB_ENABLED", "0") == "1"            # Made or Broke (long-form + shorts)
CLIPPING_ENABLED = os.environ.get("CLIPPING_ENABLED", "1") == "1"  # Clip Drop Daily (on/off: see clipping_on)
SOCIAL_ENABLED = os.environ.get("SOCIAL_ENABLED", "0") == "1"      # TikTok + Meta/Instagram APIs (also for Emberfall)
# Jim, 27 Dec 2026: the strange-worlds series is the main project; Emberfall and clipping are paused, not removed.
# Both are off unless their flag exists, so an update pauses them without Jim having to do anything.
EMBERFALL_ON_FLAG = DATA / "emberfall_on"  # /emberfall aan creates it, /emberfall uit removes it
CLIPPING_ON_FLAG = DATA / "clipping_on"  # /clipdrop aan creates it, /clipdrop uit removes it
UPDATE_REQUEST_FLAG = DATA / "update_requested"
AUTOUPDATE_OFF_FLAG = DATA / "autoupdate_off"  # /autoupdate uit: no automatic update every 10 min (Jim 17 Dec: on)  # /update_server + Bevestigen -> the server updates itself once


def clipping_on() -> bool:
    """Clip Drop Daily: off since 27 Dec 2026 (Jim), /clipdrop aan|uit in
    Telegram; CLIPPING_ENABLED=0 in .env switches it off for good. TikTok/Instagram stay off (SOCIAL_ENABLED)."""
    return CLIPPING_ENABLED and CLIPPING_ON_FLAG.exists()


def emberfall_on() -> bool:
    """Emberfall makes new parts by itself: off since 27 Dec 2026 (Jim), /emberfall aan|uit in Telegram. Parts that
    are already scheduled on YouTube still go live."""
    return EMBERFALL_ON_FLAG.exists()


def mob_paused() -> bool:
    """Made or Broke starts no new videos while paused (videos already in production finish; /pauze, /hervat)."""
    return not MOB_ENABLED or not MOB_ACTIVE_FLAG.exists()

# Mock mode: no paid calls. On automatically when a key is missing, or force with MOCK_MODE=1.
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
ELEVENLABS_API_KEY = os.environ.get("ELEVENLABS_API_KEY", "")
# Default voice "Bill" (American, trustworthy, narration; ElevenLabs default voice, chosen by AI deliberation 2026-12-09).
# Backup: "George" JBFqnCBsd6RMkjVDRZzb (British, warm). Not a secret; override in .env.
ELEVENLABS_VOICE_ID = os.environ.get("ELEVENLABS_VOICE_ID") or "TX3LPaxmHKxFdv7VOQHJ"  # Liam (young, energetic); was Bill pqHfZKP75CvOlQylNhV4 until 11 Dec 2026
FAL_KEY = os.environ.get("FAL_KEY", "")
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_OWNER_CHAT_ID = os.environ.get("TELEGRAM_OWNER_CHAT_ID", "")
YOUTUBE_CLIENT_SECRET_FILE = os.environ.get("YOUTUBE_CLIENT_SECRET_FILE", str(ROOT / "secrets" / "client_secret.json"))
YOUTUBE_TOKEN_FILE = os.environ.get("YOUTUBE_TOKEN_FILE", str(ROOT / "secrets" / "youtube_token.json"))

# StrangeRoria (main project since 27 Dec 2026): numbers and planning come from Buffer, see ops/workflows/morning.py
BUFFER_KEY_FILE = Path(os.environ.get("BUFFER_KEY_FILE", ROOT / "secrets" / "buffer_key"))
BUFFER_ORG_ID = os.environ.get("BUFFER_ORG_ID", "6b2186b270d5bddc3914a39c")
STRANGERORIA_HANDLE = "StrangeRoria"
STRANGERORIA_START = "2026-12-27"  # older Instagram posts in Buffer belong to Clip Drop Daily
STRANGERORIA_PER_WEEK = 4

FORCE_MOCK = os.environ.get("MOCK_MODE", "0") == "1"


def mock(service: str) -> bool:
    keys = {"anthropic": ANTHROPIC_API_KEY, "elevenlabs": ELEVENLABS_API_KEY and ELEVENLABS_VOICE_ID,
            "fal": FAL_KEY, "telegram": TELEGRAM_BOT_TOKEN and TELEGRAM_OWNER_CHAT_ID,
            "youtube": Path(YOUTUBE_TOKEN_FILE).exists(),
            "youtube_clips": Path(YOUTUBE_CLIPS_TOKEN_FILE).exists(),  # defined below
            "instagram": Path(INSTAGRAM_TOKEN_FILE).exists() and bool(PUBLIC_MEDIA_URL),
            "tiktok": Path(TIKTOK_TOKEN_FILE).exists(),
            "youtube_emberfall": Path(YOUTUBE_EMBERFALL_TOKEN_FILE).exists(),
            "tiktok_emberfall": Path(TIKTOK_EMBERFALL_TOKEN_FILE).exists()}
    if service in ("tiktok", "instagram", "tiktok_emberfall") and not SOCIAL_ENABLED:
        return True  # switched off (Jim, 16 Dec): behave as "not linked", never call the API
    return FORCE_MOCK or not keys.get(service)


# Models (checked 2026-12-09, platform.claude.com/docs/en/about-claude/pricing)
MODEL_WRITER = os.environ.get("MODEL_WRITER", "claude-sonnet-5-5")
MODEL_CHECKER = os.environ.get("MODEL_CHECKER", "claude-haiku-5-5")
LLM_EFFORT = os.environ.get("LLM_EFFORT", "medium")  # low|medium|high: more effort = more thinking tokens = more cost
# USD per million tokens: input, output, cache write (5 min), cache read
PRICES = {
    "claude-sonnet-5-5": (2.00, 10.00, 2.50, 0.10),
    "claude-haiku-5-5": (0.10, 0.50, 0.125, 0.01),  # prompts up to 100k tokens
    "claude-fable-5-2": (8.00, 40.00, 10.00, 0.20),  # 4x Sonnet; only for the quality test below
}
# Quality test (Jim, 14 Dec 2026): the next video(s) the team starts get Claude Fable 5.2 for the writing roles
# (researcher, scriptwriter, critic) instead of Sonnet, so Jim can compare. Fact-check and SEO stay on Haiku.
# Only videos started up to and including TEST_WRITER_UNTIL; at most TEST_WRITER_VIDEOS finished scripts and
# TEST_WRITER_TRIES attempts (a skipped script may be retried once). Set TEST_WRITER_VIDEOS=0 to switch the test off.
TEST_WRITER_MODEL = os.environ.get("TEST_WRITER_MODEL", "claude-fable-5-2")
TEST_WRITER_UNTIL = os.environ.get("TEST_WRITER_UNTIL", "2026-12-16")
TEST_WRITER_VIDEOS = int(os.environ.get("TEST_WRITER_VIDEOS", "0"))  # Jim, 14 Dec 21:48: test stopped
TEST_WRITER_TRIES = int(os.environ.get("TEST_WRITER_TRIES", "2"))
WEB_SEARCH_USD = 0.01  # $10 per 1,000 searches
FAL_USD_PER_MP = float(os.environ.get("FAL_USD_PER_MP", "0.025"))  # FLUX dev, rounded up per megapixel

# Money (all budget rules are in EUR incl. VAT)
USD_TO_EUR = float(os.environ.get("USD_TO_EUR", "0.86"))
VAT = float(os.environ.get("VAT", "1.21"))
MONTHLY_BUDGET_EUR = float(os.environ.get("MONTHLY_BUDGET_EUR", "100"))  # brain/GOALS.md, incl. btw
MONTHLY_HARD_STOP_EUR = float(os.environ.get("MONTHLY_HARD_STOP_EUR", "90"))
# Budgetmaand loopt van de 21e t/m de 20e (Jim, 16 dec 2026): dan waardeert hij op (topup-herinnering op de 21e).
BUDGET_MONTH_START_DAY = int(os.environ.get("BUDGET_MONTH_START_DAY", "21"))


def budget_period(now=None):
    """Huidige budgetmaand: (begin, einde) als UTC-tekst 'YYYY-MM-DD HH:MM:SS' zoals SQLite tijden opslaat,
    plus de eerste en laatste dag (datum, Nederlandse tijd). Begin = de 21e 00:00 in Nederland."""
    import datetime as _dt
    try:
        from zoneinfo import ZoneInfo
        nl = ZoneInfo("Europe/Amsterdam")
    except Exception:
        nl = _dt.timezone(_dt.timedelta(hours=1))
    now = now or _dt.datetime.now(_dt.timezone.utc)
    today = now.astimezone(nl).date()
    d = BUDGET_MONTH_START_DAY
    y, m = (today.year, today.month) if today.day >= d else ((today.year, today.month - 1) if today.month > 1 else (today.year - 1, 12))
    first = _dt.date(y, m, d)
    nxt = _dt.date(y + (m == 12), m % 12 + 1, d)
    utc = lambda day: _dt.datetime.combine(day, _dt.time(), nl).astimezone(_dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    return {"start": utc(first), "end": utc(nxt), "first": first, "last": nxt - _dt.timedelta(days=1)}
PACKAGE_CAP_EUR = float(os.environ.get("PACKAGE_CAP_EUR", "7.10"))
# Fixed monthly costs incl. VAT, counted in full from day 1 of the month
FIXED_MONTHLY_EUR = {
    "claude_pro": float(os.environ.get("FIXED_CLAUDE_PRO_EUR", "20.80")),
    "elevenlabs_creator": float(os.environ.get("FIXED_ELEVENLABS_EUR", "22.90")),
    "hetzner_cpx12": float(os.environ.get("FIXED_HETZNER_EUR", "14.51")),
}
# Creator plan (checked 2026-12-09 on the signup page): 121,000 credits per month.
# multilingual_v2 / v3 cost 1 credit per character; flash / turbo models cost 0.5 (cheaper, slightly flatter voice).
ELEVENLABS_MONTHLY_CREDITS = int(os.environ.get("ELEVENLABS_MONTHLY_CREDITS", "121000"))
ELEVENLABS_MODEL = os.environ.get("ELEVENLABS_MODEL", "eleven_multilingual_v2")
ELEVENLABS_CREDITS_PER_CHAR = 0.5 if ("flash" in ELEVENLABS_MODEL or "turbo" in ELEVENLABS_MODEL) else 1.0
# Livelier long-form narration (Jim, 10 Dec: "the full video is a bit boring"). Lower stability = more
# expression; style adds emphasis; speed slightly up. Same credit cost.
ELEVENLABS_VOICE_SETTINGS = {
    "stability": float(os.environ.get("VOICE_STABILITY", "0.35")),
    "similarity_boost": float(os.environ.get("VOICE_SIMILARITY", "0.75")),
    "style": float(os.environ.get("VOICE_STYLE", "0.35")),
    "use_speaker_boost": True,
    "speed": float(os.environ.get("VOICE_SPEED", "1.06")),
}

# Production
VIDEOS_PER_WEEK = int(os.environ.get("VIDEOS_PER_WEEK", "3"))  # publish rhythm (slots Mon/Wed/Fri)
# Work ahead (Jim, 11 Dec 2026): keep BUFFER_VIDEOS finished videos waiting/scheduled; never more than
# MAX_VIDEOS_PER_MONTH new videos per calendar month (ElevenLabs Creator ~11 videos; €90 stop still applies).
BUFFER_VIDEOS = int(os.environ.get("BUFFER_VIDEOS", "1"))  # Jim: always 1 video in stock
MAX_VIDEOS_PER_MONTH = int(os.environ.get("MAX_VIDEOS_PER_MONTH", "14"))  # incl. skipped scripts
MAX_SKIPS_PER_DAY = int(os.environ.get("MAX_SKIPS_PER_DAY", "2"))  # skipped scripts per day before pausing
MAX_AI_IMAGES = int(os.environ.get("MAX_AI_IMAGES", "32"))
IMAGE_GEN_SIZE = (1024, 576)  # <= 1 MP, billed as 1 MP; upscaled locally to 1080p
VIDEO_SIZE = (1920, 1080)
SHORT_SIZE = (1080, 1920)
SHORT_STYLE = os.environ.get("SHORT_STYLE", "clip")  # clip = clip-account look (14 Dec); v2 = robot narrator; classic = old look
SHOT_SECONDS = 7.0  # a new visual every 6-8 s
FONT = os.environ.get("FONT_PATH", "")

# Release schedule after Jim's Gate 3 click (hypothesis: US afternoon audience; analyst may propose changes)
PUBLISH_DAYS = [int(d) for d in os.environ.get("PUBLISH_DAYS", "0,2,4").split(",")]  # Mon, Wed, Fri
PUBLISH_HOUR_UTC = int(os.environ.get("PUBLISH_HOUR_UTC", "15"))

# Clipping branch (Jim, 12 Dec 2026): short clips from brand/streamer campaigns (Whop Content Rewards) on a
# SEPARATE YouTube channel, never on Made or Broke. Cutting, captions and uploads are free on the server; only
# Claude choosing the moments costs money, with its own small monthly cap inside the €90 stop.
YOUTUBE_CLIPS_TOKEN_FILE = os.environ.get("YOUTUBE_CLIPS_TOKEN_FILE", str(ROOT / "secrets" / "youtube_clips_token.json"))
# Emberfall (Jim 16 Dec 2026): animated series, own YouTube channel + TikTok account
YOUTUBE_EMBERFALL_TOKEN_FILE = os.environ.get("YOUTUBE_EMBERFALL_TOKEN_FILE",
                                              str(ROOT / "secrets" / "youtube_emberfall_token.json"))
TIKTOK_EMBERFALL_TOKEN_FILE = os.environ.get("TIKTOK_EMBERFALL_TOKEN_FILE",
                                             str(ROOT / "secrets" / "tiktok_emberfall_token.json"))
EMBERFALL_HOUR_NL = int(os.environ.get("EMBERFALL_HOUR_NL", "19"))  # shorts live at 19:00 Amsterdam = US midday
EMBERFALL_DAYS = os.environ.get("EMBERFALL_DAYS", "0,2,4")  # Mon, Wed, Fri (Jim 17 Dec: 3 parts a week fit the €25 cap)
EMBERFALL_MONTHLY_CAP_EUR = float(os.environ.get("EMBERFALL_MONTHLY_CAP_EUR", "25"))  # Claude + fal.ai per budget month
EMBERFALL_AHEAD = int(os.environ.get("EMBERFALL_AHEAD", "2"))  # parts scheduled ahead before the next one is made
# Image-to-video for the hook, the cliffhanger and at most one action scene (Kling 2.6 Pro: $0.07/s, 5 s = $0.35).
EMBERFALL_I2V_MODEL = os.environ.get("EMBERFALL_I2V_MODEL", "fal-ai/kling-video/v2.6/pro/image-to-video")
EMBERFALL_I2V_USD_PER_S = float(os.environ.get("EMBERFALL_I2V_USD_PER_S", "0.07"))
# Proef "volledig bewegend" (Jim 19 Dec 2026, /proef_beweging): every shot becomes video, like the framethesis.studio
# reel Jim sent. A cheaper model than Kling Pro (Kling 2.5 Turbo Standard, $0.042/s per the fal.ai price list as
# copied by LiteLLM on 19 Dec; check on fal.ai). The proef stops hard at its own cap.
EMBERFALL_FULL_I2V_MODEL = os.environ.get("EMBERFALL_FULL_I2V_MODEL",
                                          "fal-ai/kling-video/v2.5-turbo/standard/image-to-video")
EMBERFALL_FULL_I2V_USD_PER_S = float(os.environ.get("EMBERFALL_FULL_I2V_USD_PER_S", "0.042"))
EMBERFALL_PROEF_CAP_EUR = float(os.environ.get("EMBERFALL_PROEF_CAP_EUR", "6"))
CLIP_MONTHLY_CAP_EUR = float(os.environ.get("CLIP_MONTHLY_CAP_EUR", "5"))
CLIPS_PER_DAY = int(os.environ.get("CLIPS_PER_DAY", "3"))  # clips offered to Jim per day (14 Dec evening: back to 3, saves costs)
CLIP_PICK_MODEL = os.environ.get("CLIP_PICK_MODEL", MODEL_CHECKER)  # Haiku chooses clip moments (cheaper, Jim 14 Dec)
CLIP_MAX_REPLACEMENTS = int(os.environ.get("CLIP_MAX_REPLACEMENTS", "3"))  # a ❌ clip gets a stand-in, at most this many a day
CLIP_BEST_TIME = os.environ.get("CLIP_BEST_TIME", "19:00–23:00")  # NL time: UK evening + US afternoon (Buffer 2026 data)
CLIP_MOMENTS_PER_SOURCE = int(os.environ.get("CLIP_MOMENTS_PER_SOURCE", "10"))  # chosen once, rendered over the days
CLIP_MIN_S = float(os.environ.get("CLIP_MIN_S", "10"))  # Jim 17 Dec: short and sharp, 10-20 s, joke in the first 2 s
CLIP_MAX_S = float(os.environ.get("CLIP_MAX_S", "20"))
YOUTUBE_COOKIES_FILE = os.environ.get("YOUTUBE_COOKIES_FILE", str(ROOT / "secrets" / "youtube_cookies.txt"))
CLIP_FRAME = os.environ.get("CLIP_FRAME", "fill")  # fill = whole screen (centre crop); fit = whole picture, blurred sides
CLIP_MAX_SOURCE_GB = int(os.environ.get("CLIP_MAX_SOURCE_GB", "8"))  # bigger source files are refused (small disk)
CLIP_MAX_SOURCE_MIN = int(os.environ.get("CLIP_MAX_SOURCE_MIN", "90"))  # only the first 90 min are transcribed
CLIP_TEST_DAYS = int(os.environ.get("CLIP_TEST_DAYS", "34"))  # first clip 13 Dec + 34 = ±16 Jan (Jim, 16 Dec: test a month); then pause until /clipsdoor
CLIP_DEFAULT_CPM_USD = float(os.environ.get("CLIP_DEFAULT_CPM_USD", "1.0"))
# Jim's growth plan (13 Dec 2026): prefer campaigns paying at least $1 per 1000 views; better-paying campaigns go first.
CLIP_GOOD_CPM_USD = float(os.environ.get("CLIP_GOOD_CPM_USD", "1.0"))
CLIP_PLATFORM_FEE = float(os.environ.get("CLIP_PLATFORM_FEE", "0.10"))  # Whop keeps ~10% of payouts
# Clip channel on Instagram and TikTok (Jim, 13 Dec 2026). Instagram: Reel + story published by the API (own
# account with a role on our Meta app, no long review). TikTok: unaudited apps may only post privately, so clips go
# to the TikTok inbox as a draft and Jim taps "post" in the app. Both free.
INSTAGRAM_TOKEN_FILE = os.environ.get("INSTAGRAM_TOKEN_FILE", str(ROOT / "secrets" / "instagram_token.json"))
INSTAGRAM_STORY = os.environ.get("INSTAGRAM_STORY", "1") == "1"  # also post every clip as a story
TIKTOK_APP_FILE = os.environ.get("TIKTOK_APP_FILE", str(ROOT / "secrets" / "tiktok_app.json"))  # client key + secret
# StrangeRoria's TikTok numbers, read only (ops/integrations/tiktok_stats.py); exists after /livetiktok
TIKTOK_STATS_TOKEN_FILE = Path(os.environ.get("TIKTOK_STATS_TOKEN_FILE", ROOT / "secrets" / "tiktok_stats_token.json"))
TIKTOK_TOKEN_FILE = os.environ.get("TIKTOK_TOKEN_FILE", str(ROOT / "secrets" / "tiktok_token.json"))
# Instagram fetches the video from a public web address: the server's web page has a /pub/ folder without password
# (deploy/caddy_public.sh). Files there get a random name and are deleted once Instagram has them.
PUBLIC_MEDIA_DIR = Path(os.environ.get("PUBLIC_MEDIA_DIR", "/var/www/kantoor/pub"))
PUBLIC_MEDIA_URL = os.environ.get("PUBLIC_MEDIA_URL", "https://167-233-238-242.sslip.io/pub").rstrip("/")
WHISPER_MODEL = os.environ.get("WHISPER_MODEL", "base")  # local speech-to-text (free); "small" = better but slower
