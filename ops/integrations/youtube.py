"""YouTube Data API v3 (upload, privacy, thumbnail) and YouTube Analytics API v2.

One-time login on Jim's Mac:  python -m ops.integrations.youtube auth
That stores a refresh token in secrets/youtube_token.json, which the VPS then uses."""
import datetime as dt
import sys
from pathlib import Path

from ops.workflows import config

SCOPES = ["https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube",
          "https://www.googleapis.com/auth/yt-analytics.readonly"]


def _creds(token_file: str | None = None):
    """Made or Broke by default; the clipping channel passes config.YOUTUBE_CLIPS_TOKEN_FILE."""
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    token_file = token_file or config.YOUTUBE_TOKEN_FILE
    creds = Credentials.from_authorized_user_file(token_file, SCOPES)
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        Path(token_file).write_text(creds.to_json())
    return creds


def auth() -> None:
    from google_auth_oauthlib.flow import InstalledAppFlow
    flow = InstalledAppFlow.from_client_secrets_file(config.YOUTUBE_CLIENT_SECRET_FILE, SCOPES)
    # Fixed port so it works over an SSH tunnel (ssh -L 8080:localhost:8080) from Jim's Mac.
    creds = flow.run_local_server(port=8080, open_browser=False)
    Path(config.YOUTUBE_TOKEN_FILE).parent.mkdir(parents=True, exist_ok=True)
    Path(config.YOUTUBE_TOKEN_FILE).write_text(creds.to_json())
    print("YouTube-koppeling opgeslagen in", config.YOUTUBE_TOKEN_FILE)


class UploadLimit(Exception):
    """YouTube's daily upload limit for the channel was reached (new channels have a low limit)."""


def upload_private(path: Path, title: str, description: str, tags: list[str], thumbnail: Path | None = None,
                   publish_at: str | None = None) -> str:
    """Uploads as PRIVATE (optionally scheduled with publish_at, only after Jim's Gate 3 approval).
    Raises UploadLimit when YouTube refuses more uploads today."""
    if config.mock("youtube"):
        print(f"[youtube mock] upload private: {title}")
        return "MOCK_" + path.stem
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload
    yt = build("youtube", "v3", credentials=_creds())
    body = {"snippet": {"title": title[:100], "description": description[:5000], "tags": tags[:30], "categoryId": "27"},
            "status": {"privacyStatus": "private", "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True}}  # AI disclosure field; verify on first upload
    if publish_at:
        body["status"]["publishAt"] = publish_at
    req = yt.videos().insert(part="snippet,status", body=body, media_body=MediaFileUpload(str(path), resumable=True))
    resp = None
    try:
        while resp is None:
            _, resp = req.next_chunk()
    except Exception as e:
        if "exceeded the number of videos" in str(e) or "uploadLimitExceeded" in str(e):
            raise UploadLimit(str(e)[:200]) from e
        raise
    vid = resp["id"]
    if thumbnail:
        try:
            yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(str(thumbnail))).execute()
        except Exception as e:  # custom thumbnails need a verified channel
            print("thumbnail niet gezet:", e)
    return vid


def set_thumbnail(video_id: str, path: Path) -> str:
    """Returns '' when it worked, otherwise the reason (custom thumbnails need a phone-verified channel)."""
    if config.mock("youtube"):
        return ""
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload
    try:
        build("youtube", "v3", credentials=_creds()).thumbnails().set(
            videoId=video_id, media_body=MediaFileUpload(str(path))).execute()
        return ""
    except Exception as e:
        return str(e)[:200]


def delete_if_private(video_id: str) -> bool:
    """Removes a superseded draft. Only ever deletes videos that are still private (never published ones)."""
    if config.mock("youtube") or not video_id:
        return False
    from googleapiclient.discovery import build
    yt = build("youtube", "v3", credentials=_creds())
    items = yt.videos().list(part="status", id=video_id).execute().get("items", [])
    if items and items[0]["status"]["privacyStatus"] == "private":
        yt.videos().delete(id=video_id).execute()
        return True
    return False


def set_public(youtube_id: str, publish_at: str | None = None) -> None:
    """Only called by the Telegram bot after Jim approved Gate 3. publish_at = ISO time for scheduling."""
    if config.mock("youtube"):
        print(f"[youtube mock] publish {youtube_id} at {publish_at or 'now'}")
        return
    from googleapiclient.discovery import build
    yt = build("youtube", "v3", credentials=_creds())
    status = {"privacyStatus": "private", "publishAt": publish_at} if publish_at else {"privacyStatus": "public"}
    status["selfDeclaredMadeForKids"] = False
    yt.videos().update(part="status", body={"id": youtube_id, "status": status}).execute()


def add_to_series_playlist(video_id: str, name: str = "Made or Broke: every story") -> str:
    """Adds an approved long video to the channel's public series playlist (created once; id kept in
    data/playlist.json). Playlists help viewers binge and give YouTube more signals. Returns '' or the error."""
    import json
    if config.mock("youtube") or not video_id:
        return ""
    from googleapiclient.discovery import build
    yt = build("youtube", "v3", credentials=_creds())
    store = config.DATA / "playlist.json"
    try:
        pid = json.loads(store.read_text()).get("id") if store.exists() else None
        if not pid:
            pid = yt.playlists().insert(part="snippet,status", body={
                "snippet": {"title": name, "description": "Tech decisions that made or broke companies. "
                            "One story at a time, with sources in every description."},
                "status": {"privacyStatus": "public"}}).execute()["id"]
            store.write_text(json.dumps({"id": pid}))
        yt.playlistItems().insert(part="snippet", body={"snippet": {
            "playlistId": pid, "resourceId": {"kind": "youtube#video", "videoId": video_id}}}).execute()
        return ""
    except Exception as e:
        return str(e)[:200]


def yt_subs() -> int:
    from googleapiclient.discovery import build
    st = build("youtube", "v3", credentials=_creds()).channels().list(part="statistics", mine=True).execute()
    return int(st["items"][0]["statistics"].get("subscriberCount", 0))


def public_views(ids: list[str], token_file: str) -> dict[str, dict]:
    """Views and likes of right now for public videos of any channel: {video id: {views, likes}}."""
    from googleapiclient.discovery import build
    yt = build("youtube", "v3", credentials=_creds(token_file))
    out = {}
    for i in range(0, len(ids), 50):  # YouTube allows 50 ids per request
        for v in yt.videos().list(part="statistics", id=",".join(ids[i:i + 50])).execute().get("items", []):
            st = v["statistics"]
            if "viewCount" in st:
                out[v["id"]] = {"views": int(st["viewCount"]), "likes": int(st.get("likeCount", 0))}
    return out


def subscribers_of(handle: str, token_file: str) -> int:
    """Public subscriber count of any channel (YouTube rounds it down above 1,000)."""
    from googleapiclient.discovery import build
    st = build("youtube", "v3", credentials=_creds(token_file)).channels().list(
        part="statistics", forHandle=handle).execute()
    return int(st["items"][0]["statistics"].get("subscriberCount", 0))


def weekly_stats(days: int = 7) -> dict:
    if config.mock("youtube"):
        return {"mock": True, "views": 0, "minutes_watched": 0, "avg_view_duration_s": 0, "subscribers_gained": 0}
    from googleapiclient.discovery import build
    yta = build("youtubeAnalytics", "v2", credentials=_creds())
    end = dt.date.today()
    start = end - dt.timedelta(days=days)
    res = yta.reports().query(ids="channel==MINE", startDate=start.isoformat(), endDate=end.isoformat(),
                              metrics="views,estimatedMinutesWatched,averageViewDuration,subscribersGained").execute()
    row = (res.get("rows") or [[0, 0, 0, 0]])[0]
    total = yta.reports().query(ids="channel==MINE", startDate=(end - dt.timedelta(days=365)).isoformat(),
                                endDate=end.isoformat(), metrics="estimatedMinutesWatched").execute()
    hours_365 = ((total.get("rows") or [[0]])[0][0]) / 60
    subs = yt_subs()
    return {"views": row[0], "minutes_watched": row[1], "avg_view_duration_s": row[2], "subscribers_gained": row[3],
            "watch_hours_365d": round(hours_365, 1), "ypp_target_hours": 8000,
            "subscribers_total": subs}


def video_stats(ids: list[str], days: int = 28) -> dict:
    """Views and average view duration per video id (for the robot-vs-cartoon style comparison)."""
    ids = [i for i in ids if i]
    if not ids or config.mock("youtube"):
        return {}
    from googleapiclient.discovery import build
    yta = build("youtubeAnalytics", "v2", credentials=_creds())
    end = dt.date.today()
    res = yta.reports().query(ids="channel==MINE", startDate=(end - dt.timedelta(days=days)).isoformat(),
                              endDate=end.isoformat(), metrics="views,averageViewDuration,averageViewPercentage",
                              dimensions="video", filters="video==" + ",".join(ids[:200])).execute()
    return {r[0]: {"views": r[1], "avg_view_s": r[2], "avg_view_pct": r[3]} for r in res.get("rows") or []}


def thumbnail_ctr(video_id: str, start: str, end: str | None = None) -> dict:
    """Thumbnail impressions and click-through rate (%) of one video between two dates (YYYY-MM-DD).
    Returns {} when YouTube does not give these numbers (yet): callers then simply skip CTR."""
    if config.mock("youtube") or not video_id:
        return {}
    from googleapiclient.discovery import build
    try:
        yta = build("youtubeAnalytics", "v2", credentials=_creds())
        res = yta.reports().query(ids="channel==MINE", startDate=start, endDate=end or dt.date.today().isoformat(),
                                  metrics="videoThumbnailImpressions,videoThumbnailImpressionsClickRate",
                                  dimensions="video", filters=f"video=={video_id}").execute()
    except Exception as e:
        print("CTR niet beschikbaar:", str(e)[:150])
        return {}
    rows = res.get("rows") or []
    if not rows:
        return {"impressions": 0, "ctr": 0.0}
    return {"impressions": int(rows[0][1]), "ctr": round(float(rows[0][2]), 2)}


def retention_at(video_id: str, seconds: float, duration_s: float, days: int = 28) -> float | None:
    """Share of viewers (%) still watching after `seconds` (audience retention curve). None when unknown."""
    if config.mock("youtube") or not video_id or duration_s <= 0:
        return None
    from googleapiclient.discovery import build
    end = dt.date.today()
    try:
        yta = build("youtubeAnalytics", "v2", credentials=_creds())
        res = yta.reports().query(ids="channel==MINE", startDate=(end - dt.timedelta(days=days)).isoformat(),
                                  endDate=end.isoformat(), metrics="audienceWatchRatio",
                                  dimensions="elapsedVideoTimeRatio", filters=f"video=={video_id}").execute()
    except Exception as e:
        print("kijkcurve niet beschikbaar:", str(e)[:150])
        return None
    rows = res.get("rows") or []
    if not rows:
        return None
    target = min(1.0, seconds / duration_s)
    ratio = min(rows, key=lambda r: abs(float(r[0]) - target))[1]
    return round(float(ratio) * 100, 1)


# ---------- Clipping channel (separate channel, never Made or Broke) ----------
CLIPS_AUTH = "clips_oauth.json"
REDIRECT = "http://localhost:8080/"


def clips_auth_url() -> str:
    """Step 1 of linking the clip channel from Jim's phone, without Terminal: a Google sign-in link.
    After choosing the clip channel Google sends the browser to localhost (a page that does not load);
    Jim copies that address and pastes it in Telegram, then clips_auth_finish() stores the token."""
    return channel_auth_url(CLIPS_AUTH)


def channel_auth_url(state_name: str) -> str:
    import json
    from google_auth_oauthlib.flow import Flow
    flow = Flow.from_client_secrets_file(config.YOUTUBE_CLIENT_SECRET_FILE, SCOPES, redirect_uri=REDIRECT)
    url, state = flow.authorization_url(access_type="offline", prompt="consent select_account")
    (config.DATA / state_name).write_text(json.dumps({"state": state, "verifier": flow.code_verifier}))
    return url


def clips_auth_finish(pasted: str) -> str:
    """Returns the linked channel's name. Refuses Made or Broke's own channel."""
    return channel_auth_finish(pasted, CLIPS_AUTH, config.YOUTUBE_CLIPS_TOKEN_FILE,
                               {config.YOUTUBE_TOKEN_FILE: "Made or Broke"}, "het clipkanaal")


def channel_auth_finish(pasted: str, state_name: str, token_file: str, refuse: dict[str, str], wanted: str) -> str:
    """Stores the token of the channel Jim picked. refuse = {token file: name} of channels it must NOT be."""
    import json
    import os
    from google_auth_oauthlib.flow import Flow
    from googleapiclient.discovery import build
    saved = json.loads((config.DATA / state_name).read_text())
    flow = Flow.from_client_secrets_file(config.YOUTUBE_CLIENT_SECRET_FILE, SCOPES, redirect_uri=REDIRECT,
                                         state=saved["state"], code_verifier=saved.get("verifier"))
    os.environ["OAUTHLIB_INSECURE_TRANSPORT"] = "1"  # the localhost address is http; the code itself goes over https
    flow.fetch_token(authorization_response=pasted.strip())
    creds = flow.credentials
    me = build("youtube", "v3", credentials=creds).channels().list(part="snippet", mine=True).execute()
    items = me.get("items") or []
    if not items:
        raise ValueError("dit Google-account heeft nog geen YouTube-kanaal")
    cid, name = items[0]["id"], items[0]["snippet"]["title"]
    for other, label in refuse.items():
        if Path(other).exists():
            ids = build("youtube", "v3", credentials=_creds(other)).channels().list(part="id", mine=True).execute()
            if cid in [i["id"] for i in ids.get("items", [])]:
                raise ValueError(f"'{name}' is het kanaal van {label}. Kies bij het inloggen {wanted}")
    Path(token_file).parent.mkdir(parents=True, exist_ok=True)
    Path(token_file).write_text(creds.to_json())
    (config.DATA / state_name).unlink(missing_ok=True)
    return name


# ---------- Emberfall channel (Jim 16 Dec 2026) ----------
EMBERFALL_AUTH = "emberfall_oauth.json"


def emberfall_auth_url() -> str:
    return channel_auth_url(EMBERFALL_AUTH)


def emberfall_auth_finish(pasted: str) -> str:
    return channel_auth_finish(pasted, EMBERFALL_AUTH, config.YOUTUBE_EMBERFALL_TOKEN_FILE,
                               {config.YOUTUBE_TOKEN_FILE: "Made or Broke", config.YOUTUBE_CLIPS_TOKEN_FILE: "de clips"},
                               "het Emberfall-kanaal")


def upload_emberfall(path: Path, title: str, description: str, tags: list[str], publish_at: str) -> str:
    """Only after Jim's 🚀: uploads private with publishAt, so YouTube puts it live itself at that time."""
    if config.mock("youtube_emberfall"):
        print(f"[youtube-emberfall mock] scheduled {title} at {publish_at}")
        return "MOCKEF_" + path.stem
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload
    yt = build("youtube", "v3", credentials=_creds(config.YOUTUBE_EMBERFALL_TOKEN_FILE))
    body = {"snippet": {"title": title[:100], "description": description[:5000], "tags": tags[:30], "categoryId": "1"},
            "status": {"privacyStatus": "private", "publishAt": publish_at, "selfDeclaredMadeForKids": False,
                       "containsSyntheticMedia": True}}
    req = yt.videos().insert(part="snippet,status", body=body, media_body=MediaFileUpload(str(path), resumable=True))
    resp = None
    try:
        while resp is None:
            _, resp = req.next_chunk()
    except Exception as e:
        if "exceeded the number of videos" in str(e) or "uploadLimitExceeded" in str(e):
            raise UploadLimit(str(e)[:200]) from e
        raise
    return resp["id"]


def upload_clip_public(path: Path, title: str, description: str, tags: list[str]) -> tuple[str, bool]:
    """Only called by the Telegram bot right after Jim tapped 🚀 Plaatsen. Public at once, because campaign
    links must be submitted within 30 minutes of posting. Returns (video id, really public?): YouTube keeps
    uploads from API projects that did not pass its audit private, whatever we ask."""
    if config.mock("youtube_clips"):
        print(f"[youtube-clips mock] upload public: {title}")
        return "MOCKCLIP_" + path.stem, True
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload
    yt = build("youtube", "v3", credentials=_creds(config.YOUTUBE_CLIPS_TOKEN_FILE))
    body = {"snippet": {"title": title[:100], "description": description[:5000], "tags": tags[:30], "categoryId": "24"},
            "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False,
                       "containsSyntheticMedia": False}}  # real stream footage: no AI label (Jim, 17 Dec)
    req = yt.videos().insert(part="snippet,status", body=body, media_body=MediaFileUpload(str(path), resumable=True))
    resp = None
    try:
        while resp is None:
            _, resp = req.next_chunk()
    except Exception as e:
        if "exceeded the number of videos" in str(e) or "uploadLimitExceeded" in str(e):
            raise UploadLimit(str(e)[:200]) from e
        raise
    vid = resp["id"]
    try:
        items = yt.videos().list(part="status", id=vid).execute().get("items", [])
        public = bool(items) and items[0]["status"].get("privacyStatus") == "public"
    except Exception:
        public = True
    return vid, public


def channel_views(ids: list[str]) -> dict[str, int]:
    """Lifetime view counts of Made or Broke videos (Data API statistics, 1 quota unit per 50 videos, free)."""
    ids = [i for i in ids if i and not i.startswith("MOCK")]
    if not ids or config.mock("youtube"):
        return {}
    from googleapiclient.discovery import build
    yt = build("youtube", "v3", credentials=_creds())
    out = {}
    for i in range(0, len(ids), 50):
        res = yt.videos().list(part="statistics", id=",".join(ids[i:i + 50])).execute()
        out.update({r["id"]: int(r["statistics"].get("viewCount", 0)) for r in res.get("items", [])})
    return out


def clip_views(ids: list[str]) -> dict[str, int]:
    """Public view counts (Data API statistics, 1 quota unit per 50 videos)."""
    ids = [i for i in ids if i and not i.startswith("MOCK")]
    if not ids or config.mock("youtube_clips"):
        return {}
    from googleapiclient.discovery import build
    yt = build("youtube", "v3", credentials=_creds(config.YOUTUBE_CLIPS_TOKEN_FILE))
    out = {}
    for i in range(0, len(ids), 50):
        res = yt.videos().list(part="statistics", id=",".join(ids[i:i + 50])).execute()
        out.update({r["id"]: int(r["statistics"].get("viewCount", 0)) for r in res.get("items", [])})
    return out


def daily_views(days: int = 28, token_file: str | None = None) -> dict[str, int]:
    """Views per day for the whole channel (YouTube Analytics; runs ~2 days behind). Free, 1 query."""
    from googleapiclient.discovery import build
    yta = build("youtubeAnalytics", "v2", credentials=_creds(token_file))
    end = dt.date.today()
    res = yta.reports().query(ids="channel==MINE", startDate=(end - dt.timedelta(days=days - 1)).isoformat(),
                              endDate=end.isoformat(), metrics="views", dimensions="day", sort="day").execute()
    return {r[0]: int(r[1]) for r in res.get("rows") or []}


def ypp_stats() -> dict:
    """Subscribers and long-form watch hours (shorts do not count for YPP), plus the pace of the last 28 days."""
    from googleapiclient.discovery import build
    yta = build("youtubeAnalytics", "v2", credentials=_creds())
    end = dt.date.today()

    def hours(days: int) -> tuple[float, bool]:
        q = dict(ids="channel==MINE", startDate=(end - dt.timedelta(days=days)).isoformat(), endDate=end.isoformat(),
                 metrics="estimatedMinutesWatched")
        try:  # zonder shorts; lukt het filter niet, dan het totaal (iets te gunstig)
            res = yta.reports().query(dimensions="creatorContentType", **q).execute()
            return sum(r[1] for r in res.get("rows") or [] if "short" not in str(r[0]).lower()) / 60, True
        except Exception:
            res = yta.reports().query(**q).execute()
            return ((res.get("rows") or [[0]])[0][0]) / 60, False

    h365, exact = hours(365)
    h28, _ = hours(28)
    g = yta.reports().query(ids="channel==MINE", startDate=(end - dt.timedelta(days=28)).isoformat(),
                            endDate=end.isoformat(), metrics="subscribersGained,subscribersLost").execute()
    gained, lost = ((g.get("rows") or [[0, 0]])[0] + [0, 0])[:2]
    return {"subs": yt_subs(), "hours": round(h365, 1), "hours_exact": exact,
            "subs_28d": int(gained) - int(lost), "hours_28d": round(h28, 1)}


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "auth":
    auth()
