"""Instagram clip account (Clip Drop Daily): publish a clip as Reel and as story with the Instagram API
(Business Login for Instagram, graph.instagram.com). Works for Jim's own professional account because it has a
role on our Meta app; no App Review needed for that. Free.

Linking from Jim's phone: Meta App Dashboard → Instagram → API setup → "Generate token" for the clip account,
then in Telegram: /koppelinsta <token>. Tokens last 60 days; refresh() renews them (called daily by the clip run)."""
import datetime as dt
import json
import secrets
import shutil
import subprocess
import time
from pathlib import Path

from ops.integrations.switched_off import http

from ops.workflows import config

requests = http("Instagram/Meta")  # TikTok/Meta switched off unless SOCIAL_ENABLED=1 (Jim, 16 Dec 2026)

API = "https://graph.instagram.com"
FB_API = "https://graph.facebook.com/v23.0"  # system-user tokens from Meta's "Unified login" setup use this host


class NotReady(Exception):
    """Instagram could not process the video (in time)."""


def _token() -> dict:
    return json.loads(Path(config.INSTAGRAM_TOKEN_FILE).read_text())


def _save(data: dict) -> None:
    p = Path(config.INSTAGRAM_TOKEN_FILE)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data))
    p.chmod(0o600)


def _api(data: dict) -> str:
    return data.get("api", API)


def _get(path: str, token: str, base: str = API, **params) -> dict:
    r = requests.get(f"{base}/{path}", params={**params, "access_token": token}, timeout=60)
    if r.status_code >= 400:
        raise RuntimeError(_error(r))
    return r.json()


def _post(path: str, token: str, base: str = API, **params) -> dict:
    r = requests.post(f"{base}/{path}", data={**params, "access_token": token}, timeout=120)
    if r.status_code >= 400:
        raise RuntimeError(_error(r))
    return r.json()


def _error(r) -> str:
    try:
        return r.json().get("error", {}).get("message", r.text)[:200]
    except ValueError:
        return r.text[:200]


def link(text: str) -> str:
    """Store the token Jim pasted; returns the account's @username.
    Two kinds of token work: an Instagram-login token (graph.instagram.com, 60 days, refreshed weekly) and a
    system-user token from the "Unified login" setup (graph.facebook.com, never expires). For the second kind the
    Instagram account id is needed: found via the token, or Jim adds the number shown under the account name."""
    parts = text.split()
    token, ig_id = parts[0], (parts[1] if len(parts) > 1 else "")
    try:
        me = _get("me", token, fields="user_id,username,account_type")
        data = {"token": token, "user_id": str(me.get("user_id") or me.get("id")), "username": me.get("username", ""),
                "refreshed": dt.date.today().isoformat()}
        _save(data)
        try:
            refresh(force=True)
        except Exception:
            pass  # a short-lived token cannot be refreshed; it still works for an hour
        return data["username"]
    except RuntimeError as ig_error:
        if not ig_id:
            try:
                pages = _get("me/accounts", token, base=FB_API, fields="instagram_business_account{id,username}")
                ig_id = next((p["instagram_business_account"]["id"] for p in pages.get("data", [])
                              if p.get("instagram_business_account")), "")
            except RuntimeError:
                ig_id = ""
        if not ig_id:
            raise RuntimeError(f"{ig_error}. Is het een token uit 'Unified login'? Stuur dan: /koppelinsta <token> "
                               "<nummer onder de accountnaam>")
        acc = _get(ig_id, token, base=FB_API, fields="id,username")
        data = {"token": token, "user_id": str(acc["id"]), "username": acc.get("username", ""), "api": FB_API,
                "refreshed": dt.date.today().isoformat()}
        _save(data)
        return data["username"]


def refresh(force: bool = False) -> None:
    """Long-lived tokens last 60 days and can be renewed once they are a day old; we do it weekly."""
    if config.mock("instagram"):
        return
    data = _token()
    if data.get("api") == FB_API:
        return  # system-user tokens never expire
    if not force and data.get("refreshed", "") > (dt.date.today() - dt.timedelta(days=7)).isoformat():
        return
    new = _get("refresh_access_token", data["token"], grant_type="ig_refresh_token")
    data.update(token=new["access_token"], refreshed=dt.date.today().isoformat())
    _save(data)


def _public_copy(path: Path) -> tuple[Path, str]:
    """Copy for Instagram's fetcher. Audio is re-encoded to Instagram's Reels spec (AAC 128 kbps, 48 kHz, stereo,
    moov atom first); the picture is copied unchanged. Falls back to a plain copy when ffmpeg fails."""
    config.PUBLIC_MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    name = f"{secrets.token_urlsafe(18)}.mp4"  # unguessable; deleted after publishing
    dest = config.PUBLIC_MEDIA_DIR / name
    try:
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(path), "-map", "0:v:0", "-map", "0:a:0?",
                        "-c:v", "copy", "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2",
                        "-movflags", "+faststart", str(dest)], check=True, capture_output=True, timeout=300)
    except Exception:
        shutil.copyfile(path, dest)
    dest.chmod(0o644)
    return dest, f"{config.PUBLIC_MEDIA_URL}/{name}"


def _check_public(url: str) -> None:
    """Instagram downloads the video itself; make sure the address works without a password."""
    try:
        r = requests.head(url, timeout=20, allow_redirects=True)
    except requests.RequestException as e:
        raise NotReady(f"het publieke videoadres is niet bereikbaar ({type(e).__name__})")
    if r.status_code != 200:
        raise NotReady(f"het publieke videoadres geeft HTTP {r.status_code}; Instagram kan de video dan niet ophalen")


def _publish(data: dict, wait_s: int = 300, **params) -> str:
    base = _api(data)
    container = _post(f"{data['user_id']}/media", data["token"], base, **params)["id"]
    deadline = time.time() + wait_s
    while True:
        info = _get(container, data["token"], base, fields="status_code,status")
        status = info.get("status_code")
        if status == "FINISHED":
            break
        if status in ("ERROR", "EXPIRED") or time.time() > deadline:
            detail = (info.get("status") or "").strip()
            raise NotReady(f"Instagram kon de video niet verwerken ({status or 'te lang bezig'})"
                           + (f": {detail[:160]}" if detail and detail != status else ""))
        time.sleep(8)
    return _post(f"{data['user_id']}/media_publish", data["token"], base, creation_id=container)["id"]


def post_clip(path: Path, caption: str, story: bool = True) -> dict:
    """Publish a Reel (and optionally the same video as story). Returns {'reel': url, 'story': bool}."""
    if config.mock("instagram"):
        print(f"[instagram mock] reel{' + story' if story else ''}: {path.name}")
        return {"reel": "https://www.instagram.com/reel/MOCK/", "story": story}
    data = _token()
    public, url = _public_copy(path)
    try:
        _check_public(url)
        reel_id = _publish(data, media_type="REELS", video_url=url, caption=caption[:2200], share_to_feed="true")
        permalink = _get(reel_id, data["token"], _api(data), fields="permalink").get("permalink", "")
        story_ok = False
        if story:
            try:
                _publish(data, media_type="STORIES", video_url=url)
                story_ok = True
            except Exception:
                story_ok = False  # the Reel counts most; Jim is told the story failed
        return {"reel": permalink, "story": story_ok}
    finally:
        public.unlink(missing_ok=True)


def ping() -> None:
    """A free read of the account; raises when Meta still blocks the app (used to notice the block is gone)."""
    if config.mock("instagram"):
        return
    data = _token()
    _get(data["user_id"], data["token"], _api(data), fields="id")


def reel_views(limit: int = 50) -> dict:
    """Views of the account's Reels (insights metric 'views'). Free. Returns {'reels': n, 'views': total}.
    Raises if the token may not read insights; the dashboard then shows that honestly."""
    if config.mock("instagram"):
        return {}
    data = _token()
    base = _api(data)
    media = _get(f"{data['user_id']}/media", data["token"], base, fields="id,media_product_type", limit=limit)
    reels = [m["id"] for m in media.get("data", []) if m.get("media_product_type") == "REELS"]
    total = 0
    for mid in reels:
        res = _get(f"{mid}/insights", data["token"], base, metric="views")
        vals = (res.get("data") or [{}])[0].get("values") or [{}]
        total += int(vals[0].get("value", 0) or 0)
    return {"reels": len(reels), "views": total}

