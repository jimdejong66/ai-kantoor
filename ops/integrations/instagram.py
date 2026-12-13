"""Instagram clip account (Clip Drop Daily): publish a clip as Reel and as story with the Instagram API
(Business Login for Instagram, graph.instagram.com). Works for Jim's own professional account because it has a
role on our Meta app; no App Review needed for that. Free.

Linking from Jim's phone: Meta App Dashboard → Instagram → API setup → "Generate token" for the clip account,
then in Telegram: /koppelinsta <token>. Tokens last 60 days; refresh() renews them (called daily by the clip run)."""
import datetime as dt
import json
import secrets
import shutil
import time
from pathlib import Path

import requests

from ops.workflows import config

API = "https://graph.instagram.com"


class NotReady(Exception):
    """Instagram could not process the video (in time)."""


def _token() -> dict:
    return json.loads(Path(config.INSTAGRAM_TOKEN_FILE).read_text())


def _save(data: dict) -> None:
    p = Path(config.INSTAGRAM_TOKEN_FILE)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data))
    p.chmod(0o600)


def _get(path: str, token: str, **params) -> dict:
    r = requests.get(f"{API}/{path}", params={**params, "access_token": token}, timeout=60)
    if r.status_code >= 400:
        raise RuntimeError(_error(r))
    return r.json()


def _post(path: str, token: str, **params) -> dict:
    r = requests.post(f"{API}/{path}", data={**params, "access_token": token}, timeout=120)
    if r.status_code >= 400:
        raise RuntimeError(_error(r))
    return r.json()


def _error(r) -> str:
    try:
        return r.json().get("error", {}).get("message", r.text)[:200]
    except ValueError:
        return r.text[:200]


def link(token: str) -> str:
    """Store the token Jim pasted; returns the account's @username. Short-lived tokens are swapped for 60-day ones."""
    token = token.strip()
    me = _get("me", token, fields="user_id,username,account_type")
    data = {"token": token, "user_id": str(me.get("user_id") or me.get("id")), "username": me.get("username", ""),
            "refreshed": dt.date.today().isoformat()}
    _save(data)
    try:
        refresh(force=True)
    except Exception:
        pass  # a short-lived token cannot be refreshed; it still works for an hour, Jim will be told when it stops
    return data["username"]


def refresh(force: bool = False) -> None:
    """Long-lived tokens last 60 days and can be renewed once they are a day old; we do it weekly."""
    if config.mock("instagram"):
        return
    data = _token()
    if not force and data.get("refreshed", "") > (dt.date.today() - dt.timedelta(days=7)).isoformat():
        return
    new = _get("refresh_access_token", data["token"], grant_type="ig_refresh_token")
    data.update(token=new["access_token"], refreshed=dt.date.today().isoformat())
    _save(data)


def _public_copy(path: Path) -> tuple[Path, str]:
    config.PUBLIC_MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    name = f"{secrets.token_urlsafe(18)}.mp4"  # unguessable; deleted after publishing
    dest = config.PUBLIC_MEDIA_DIR / name
    shutil.copyfile(path, dest)
    dest.chmod(0o644)
    return dest, f"{config.PUBLIC_MEDIA_URL}/{name}"


def _publish(data: dict, wait_s: int = 300, **params) -> str:
    container = _post(f"{data['user_id']}/media", data["token"], **params)["id"]
    deadline = time.time() + wait_s
    while True:
        status = _get(container, data["token"], fields="status_code,status").get("status_code")
        if status == "FINISHED":
            break
        if status in ("ERROR", "EXPIRED") or time.time() > deadline:
            raise NotReady(f"Instagram kon de video niet verwerken ({status})")
        time.sleep(8)
    return _post(f"{data['user_id']}/media_publish", data["token"], creation_id=container)["id"]


def post_clip(path: Path, caption: str, story: bool = True) -> dict:
    """Publish a Reel (and optionally the same video as story). Returns {'reel': url, 'story': bool}."""
    if config.mock("instagram"):
        print(f"[instagram mock] reel{' + story' if story else ''}: {path.name}")
        return {"reel": "https://www.instagram.com/reel/MOCK/", "story": story}
    data = _token()
    public, url = _public_copy(path)
    try:
        reel_id = _publish(data, media_type="REELS", video_url=url, caption=caption[:2200], share_to_feed="true")
        permalink = _get(reel_id, data["token"], fields="permalink").get("permalink", "")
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
