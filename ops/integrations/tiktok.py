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

from ops.integrations.switched_off import http

from ops.workflows import config

requests = http("TikTok")  # TikTok/Meta switched off unless SOCIAL_ENABLED=1 (Jim, 16 Dec 2026)

AUTH = "https://www.tiktok.com/v2/auth/authorize/"
API = "https://open.tiktokapis.com/v2"
SCOPES = "user.info.basic,video.upload,video.list"  # video.list: views of the posted clips (dashboard)
STATE = "tiktok_oauth.json"
_ACCOUNT = {"name": "clips"}  # which linked TikTok account the calls below use: 'clips' or 'emberfall'


def _tok() -> str:
    return config.TIKTOK_EMBERFALL_TOKEN_FILE if _ACCOUNT["name"] == "emberfall" else config.TIKTOK_TOKEN_FILE


def _mock() -> bool:
    return config.mock("tiktok_emberfall" if _ACCOUNT["name"] == "emberfall" else "tiktok")


class account:
    """with tiktok.account("emberfall"): ... uses the Emberfall TikTok account (same developer app)."""
    def __init__(self, name: str):
        self.name, self.prev = name, None

    def __enter__(self):
        self.prev, _ACCOUNT["name"] = _ACCOUNT["name"], self.name

    def __exit__(self, *exc):
        _ACCOUNT["name"] = self.prev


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
    (config.DATA / STATE).write_text(json.dumps({"state": state, "account": _ACCOUNT["name"]}))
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
    p = Path(_tok())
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
    with account(saved.get("account", "clips")):
        _token_call(code=q["code"][0], grant_type="authorization_code", redirect_uri=redirect_uri())
        (config.DATA / STATE).unlink(missing_ok=True)
        r = requests.get(f"{API}/user/info/", params={"fields": "display_name"},
                         headers={"Authorization": f"Bearer {_access()}"}, timeout=30)
        return r.json().get("data", {}).get("user", {}).get("display_name", "TikTok-account")


def _access() -> str:
    """Access tokens last 24 h; the refresh token a year."""
    tok = json.loads(Path(_tok()).read_text())
    if time.time() > tok.get("expires_at", 0):
        tok = _token_call(grant_type="refresh_token", refresh_token=tok["refresh_token"])
    return tok["access_token"]


def video_list(max_pages: int = 10) -> list[dict]:
    """Public TikTok posts on the clip account (scope video.list): id, view_count, title, video_description."""
    out, cursor = [], None
    for _ in range(max_pages):
        body = {"max_count": 20} | ({"cursor": cursor} if cursor else {})
        r = requests.post(f"{API}/video/list/", params={"fields": "id,view_count,title,video_description,create_time"},
                          json=body, timeout=30,
                          headers={"Authorization": f"Bearer {_access()}", "Content-Type": "application/json"})
        res = r.json() if r.content else {}
        err = res.get("error") or {}
        if r.status_code >= 400 or err.get("code", "ok") != "ok":
            code = err.get("code") or r.status_code
            if "scope" in str(code).lower() or "scope" in str(err.get("message", "")).lower():
                raise PermissionError("geen leesrecht (video.list)")
            raise RuntimeError(f"TikTok: {err.get('message') or code}")
        data = res.get("data") or {}
        out += data.get("videos") or []
        if not data.get("has_more"):
            break
        cursor = data.get("cursor")
    return out


def video_views(max_pages: int = 10) -> dict:
    """Total views of the public TikTok posts on the clip account (scope video.list). {'views', 'videos'}."""
    videos = video_list(max_pages)
    return {"views": sum(int(v.get("view_count") or 0) for v in videos), "videos": len(videos)}


CHUNK = 10 * 1024 * 1024  # TikTok: chunks of 5-64 MB; files up to 64 MB may go in one piece


def _plan(size: int) -> tuple[int, int]:
    """(chunk_size, total_chunk_count) by TikTok's rules: count = size // chunk, the last chunk takes the rest."""
    if size <= 64 * 1024 * 1024:
        return size, 1
    return CHUNK, size // CHUNK


def send_draft(path: Path) -> str:
    """Upload the clip to Jim's TikTok inbox. Returns the publish id.
    Checks TikTok's answer per piece: 201 = everything received, 206 = send the next piece. Anything else is an error
    (before, a half-finished upload looked fine and then hung on PROCESSING_UPLOAD forever)."""
    if _mock():
        print(f"[tiktok mock] draft: {path.name}")
        return "MOCK"
    size = path.stat().st_size
    chunk, count = _plan(size)
    headers = {"Authorization": f"Bearer {_access()}", "Content-Type": "application/json; charset=UTF-8"}
    r = requests.post(f"{API}/post/publish/inbox/video/init/", headers=headers, timeout=60, json={
        "source_info": {"source": "FILE_UPLOAD", "video_size": size, "chunk_size": chunk, "total_chunk_count": count}})
    body = r.json()
    if r.status_code >= 400 or body.get("error", {}).get("code", "ok") != "ok":
        raise RuntimeError(body.get("error", {}).get("message") or r.text[:200])
    data = body["data"]
    blob = path.read_bytes()
    for i in range(count):
        first = i * chunk
        last = size - 1 if i == count - 1 else first + chunk - 1
        part = blob[first:last + 1]
        for attempt in range(3):
            try:
                up = requests.put(data["upload_url"], data=part, timeout=300, headers={
                    "Content-Type": "video/mp4", "Content-Length": str(len(part)),
                    "Content-Range": f"bytes {first}-{last}/{size}"})
            except requests.RequestException as e:
                if attempt == 2:
                    raise RuntimeError(f"verbinding met TikTok viel weg tijdens uploaden ({type(e).__name__})")
                continue
            if up.status_code in (200, 201, 206):
                break
            if attempt == 2 or up.status_code in (400, 403, 404):
                raise RuntimeError(f"uploaden naar TikTok mislukte ({up.status_code}: {up.text[:120]})")
        last_piece = i == count - 1
        if last_piece and up.status_code == 206:
            raise RuntimeError(f"TikTok zegt dat de video niet compleet is ({up.headers.get('Content-Range', '?')})")
    return data["publish_id"]


def status(publish_id: str) -> tuple[str, str]:
    """One status lookup: (status, reason). Status is e.g. SEND_TO_USER_INBOX, PROCESSING_UPLOAD or FAILED.
    While uploading, the reason says how much TikTok received."""
    if _mock() or publish_id == "MOCK":
        return "SEND_TO_USER_INBOX", ""
    r = requests.post(f"{API}/post/publish/status/fetch/", timeout=30, json={"publish_id": publish_id},
                      headers={"Authorization": f"Bearer {_access()}", "Content-Type": "application/json; charset=UTF-8"})
    body = r.json() if r.content else {}
    data = body.get("data") or {}
    if r.status_code >= 400:
        return "", (body.get("error") or {}).get("message") or str(r.status_code)
    reason = data.get("fail_reason") or ""
    if data.get("status") == "PROCESSING_UPLOAD" and "uploaded_bytes" in data:
        reason = f"TikTok ontving {data['uploaded_bytes'] / 1e6:.1f} MB"
    return data.get("status", ""), reason


def draft_status(publish_id: str, wait_s: int = 90) -> str:
    """Wait until TikTok has processed the upload. Returns '' when it is in Jim's inbox, otherwise the reason."""
    if _mock() or publish_id == "MOCK":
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
