"""TikTok clip account (Clip Drop Daily). TikTok only lets audited apps post publicly, and it does not audit tools
that post to your own account. So clips go to Jim's TikTok inbox as a draft (Content Posting API, 'upload' mode,
scope video.upload); Jim taps the notification in the app, pastes the caption from Telegram and posts. Free.

Linking from Jim's phone: /tiktokapp <client key> <client secret> once, then /koppeltiktok: a TikTok sign-in link
that ends on a page of our own web server that shows nothing; Jim pastes that address back in Telegram."""
import json
import secrets
import time
import urllib.parse
from pathlib import Path

import requests

from ops.workflows import config

AUTH = "https://www.tiktok.com/v2/auth/authorize/"
API = "https://open.tiktokapis.com/v2"
SCOPES = "user.info.basic,video.upload"
STATE = "tiktok_oauth.json"


def redirect_uri() -> str:
    return f"{config.PUBLIC_MEDIA_URL}/tiktok-callback"


def set_app(text: str) -> str:
    parts = text.split()
    if len(parts) != 2:
        return "Gebruik: /tiktokapp <client key> <client secret> (staan in je TikTok-ontwikkelaarsapp)."
    p = Path(config.TIKTOK_APP_FILE)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"client_key": parts[0], "client_secret": parts[1]}))
    p.chmod(0o600)
    return "🔑 TikTok-app opgeslagen. Stuur nu /koppeltiktok. Verwijder je bericht met de sleutels gerust uit de chat."


def _app() -> dict:
    return json.loads(Path(config.TIKTOK_APP_FILE).read_text())


def auth_url() -> str:
    state = secrets.token_urlsafe(16)
    (config.DATA / STATE).write_text(json.dumps({"state": state}))
    q = {"client_key": _app()["client_key"], "scope": SCOPES, "response_type": "code",
         "redirect_uri": redirect_uri(), "state": state}
    return AUTH + "?" + urllib.parse.urlencode(q)


def _token_call(**form) -> dict:
    app = _app()
    r = requests.post(f"{API}/oauth/token/", data={"client_key": app["client_key"],
                                                  "client_secret": app["client_secret"], **form},
                      headers={"Content-Type": "application/x-www-form-urlencoded"}, timeout=60)
    body = r.json()
    if r.status_code >= 400 or "access_token" not in body:
        raise RuntimeError(body.get("error_description") or body.get("error") or r.text[:200])
    body["expires_at"] = time.time() + int(body.get("expires_in", 86400)) - 300
    p = Path(config.TIKTOK_TOKEN_FILE)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(body))
    p.chmod(0o600)
    return body


def auth_finish(pasted: str) -> str:
    """Returns the TikTok display name."""
    q = urllib.parse.parse_qs(urllib.parse.urlparse(pasted.strip()).query)
    saved = json.loads((config.DATA / STATE).read_text())
    if q.get("state", [""])[0] != saved["state"]:
        raise ValueError("deze link hoort niet bij de laatste /koppeltiktok; stuur /koppeltiktok opnieuw")
    if "code" not in q:
        raise ValueError(q.get("error_description", ["TikTok gaf geen toestemming"])[0])
    _token_call(code=q["code"][0], grant_type="authorization_code", redirect_uri=redirect_uri())
    (config.DATA / STATE).unlink(missing_ok=True)
    r = requests.get(f"{API}/user/info/", params={"fields": "display_name"},
                     headers={"Authorization": f"Bearer {_access()}"}, timeout=30)
    return r.json().get("data", {}).get("user", {}).get("display_name", "TikTok-account")


def _access() -> str:
    """Access tokens last 24 h; the refresh token a year."""
    tok = json.loads(Path(config.TIKTOK_TOKEN_FILE).read_text())
    if time.time() > tok.get("expires_at", 0):
        tok = _token_call(grant_type="refresh_token", refresh_token=tok["refresh_token"])
    return tok["access_token"]


def send_draft(path: Path) -> str:
    """Upload the clip to Jim's TikTok inbox. Returns the publish id."""
    if config.mock("tiktok"):
        print(f"[tiktok mock] draft: {path.name}")
        return "MOCK"
    size = path.stat().st_size
    headers = {"Authorization": f"Bearer {_access()}", "Content-Type": "application/json; charset=UTF-8"}
    r = requests.post(f"{API}/post/publish/inbox/video/init/", headers=headers, timeout=60, json={
        "source_info": {"source": "FILE_UPLOAD", "video_size": size, "chunk_size": size, "total_chunk_count": 1}})
    body = r.json()
    if r.status_code >= 400 or body.get("error", {}).get("code", "ok") != "ok":
        raise RuntimeError(body.get("error", {}).get("message") or r.text[:200])
    data = body["data"]
    with open(path, "rb") as f:
        up = requests.put(data["upload_url"], data=f, timeout=300, headers={
            "Content-Type": "video/mp4", "Content-Length": str(size), "Content-Range": f"bytes 0-{size - 1}/{size}"})
    if up.status_code >= 400:
        raise RuntimeError(f"uploaden naar TikTok mislukte ({up.status_code})")
    return data["publish_id"]


def status(publish_id: str) -> tuple[str, str]:
    """One status lookup: (status, reason). Status is e.g. SEND_TO_USER_INBOX, PROCESSING_UPLOAD or FAILED."""
    if config.mock("tiktok") or publish_id == "MOCK":
        return "SEND_TO_USER_INBOX", ""
    r = requests.post(f"{API}/post/publish/status/fetch/", timeout=30, json={"publish_id": publish_id},
                      headers={"Authorization": f"Bearer {_access()}", "Content-Type": "application/json; charset=UTF-8"})
    body = r.json() if r.content else {}
    data = body.get("data") or {}
    if r.status_code >= 400:
        return "", (body.get("error") or {}).get("message") or str(r.status_code)
    return data.get("status", ""), data.get("fail_reason") or ""


def draft_status(publish_id: str, wait_s: int = 90) -> str:
    """Wait until TikTok has processed the upload. Returns '' when it is in Jim's inbox, otherwise the reason."""
    if config.mock("tiktok") or publish_id == "MOCK":
        return ""
    import time
    deadline, status = time.time() + wait_s, ""
    while time.time() < deadline:
        r = requests.post(f"{API}/post/publish/status/fetch/", timeout=30, json={"publish_id": publish_id},
                          headers={"Authorization": f"Bearer {_access()}", "Content-Type": "application/json; charset=UTF-8"})
        body = r.json() if r.content else {}
        data = body.get("data") or {}
        status = data.get("status", "")
        if status == "SEND_TO_USER_INBOX" or status == "PUBLISH_COMPLETE":
            return ""
        if status == "FAILED":
            return f"TikTok kon de video niet verwerken ({data.get('fail_reason') or 'geen reden'})"
        if r.status_code >= 400:
            return f"status opvragen mislukte: {(body.get('error') or {}).get('message') or r.status_code}"
        time.sleep(6)
    return f"TikTok is na {wait_s} s nog bezig ({status or 'onbekend'}); kijk over een paar minuten in je meldingen"
