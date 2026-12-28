"""StrangeRoria's own TikTok numbers of this moment (Display API, free). Read only: this module can never post.

Separate from tiktok.py, which posts drafts and stays switched off (Jim, 16 Dec 2026). Nothing here talks to TikTok until
Jim links the account himself with /livetiktok in Telegram; it uses the TikTok developer app he already has."""
import json
import secrets
import time
import urllib.parse
from pathlib import Path

import requests

from ops.workflows import config

AUTH = "https://www.tiktok.com/v2/auth/authorize/"
API = "https://open.tiktokapis.com/v2"
SCOPES = "user.info.basic,video.list"


def _state() -> Path:
    return config.DATA / "tiktok_stats_oauth.json"


def _redirect() -> str:
    return f"{config.PUBLIC_MEDIA_URL}/tiktok-callback"  # already registered in Jim's TikTok app


def app_ready() -> bool:
    return Path(config.TIKTOK_APP_FILE).exists() and bool(config.PUBLIC_MEDIA_URL)


def linked() -> bool:
    return config.TIKTOK_STATS_TOKEN_FILE.exists()


def waiting() -> bool:
    return _state().exists()


def _app() -> dict:
    return json.loads(Path(config.TIKTOK_APP_FILE).read_text())


def auth_url() -> str:
    state = secrets.token_urlsafe(16)
    _state().write_text(json.dumps({"state": state}))
    return AUTH + "?" + urllib.parse.urlencode({"client_key": _app()["client_key"], "scope": SCOPES, "state": state,
                                                "response_type": "code", "redirect_uri": _redirect()})


def _token_call(**form) -> dict:
    app = _app()
    r = requests.post(f"{API}/oauth/token/", timeout=30, data={
        "client_key": app["client_key"], "client_secret": app["client_secret"], **form})
    body = r.json()
    if r.status_code >= 400 or "access_token" not in body:
        raise RuntimeError(str(body.get("error_description") or body.get("error") or r.status_code)[:200])
    body["expires_at"] = time.time() + int(body.get("expires_in", 86400)) - 300
    return body


def _save(token: dict) -> None:
    f = config.TIKTOK_STATS_TOKEN_FILE
    f.parent.mkdir(parents=True, exist_ok=True)
    f.touch(mode=0o600)
    f.write_text(json.dumps(token))


def _get(token: dict, method: str, path: str, **kw) -> dict:
    r = requests.request(method, f"{API}{path}", timeout=30, headers={"Authorization": f"Bearer {token['access_token']}"}, **kw)
    body = r.json()
    err = body.get("error") or {}
    if r.status_code >= 400 or err.get("code", "ok") != "ok":
        raise RuntimeError(str(err.get("message") or err.get("code") or r.status_code)[:200])
    return body["data"]


def finish(pasted: str) -> str:
    """Jim pasted the address TikTok ended on. Returns the account's name; refuses a sign-in without the views right."""
    q = urllib.parse.parse_qs(urllib.parse.urlparse(pasted.strip()).query)
    if q.get("state", [""])[0] != json.loads(_state().read_text())["state"]:
        raise ValueError("dit adres hoort niet bij de laatste link")
    if "code" not in q:
        raise ValueError(q.get("error_description", ["TikTok gaf geen toestemming"])[0])
    token = _token_call(code=q["code"][0], grant_type="authorization_code", redirect_uri=_redirect())
    if "video.list" not in token.get("scope", ""):
        raise ValueError("je gaf geen toestemming om je video's te lezen; laat dat vinkje aan")
    name = _get(token, "GET", "/user/info/", params={"fields": "display_name"})["user"]["display_name"]
    _save(token)
    _state().unlink(missing_ok=True)
    return name


def videos(max_pages: int = 5) -> dict[str, dict]:
    """{video id: {views, likes}} for the newest 100 public videos."""
    token = json.loads(config.TIKTOK_STATS_TOKEN_FILE.read_text())
    if time.time() > token["expires_at"]:  # access tokens last a day, the refresh token a year
        token = {**token, **_token_call(grant_type="refresh_token", refresh_token=token["refresh_token"])}
        _save(token)
    out, body = {}, {"max_count": 20}
    for _ in range(max_pages):
        data = _get(token, "POST", "/video/list/", params={"fields": "id,view_count,like_count"}, json=body)
        for v in data.get("videos") or []:
            out[str(v["id"])] = {"views": int(v.get("view_count") or 0), "likes": int(v.get("like_count") or 0)}
        if not data.get("has_more"):
            break
        body["cursor"] = data["cursor"]
    return out
