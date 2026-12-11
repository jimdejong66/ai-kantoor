"""YouTube Data API v3 (upload, privacy, thumbnail) and YouTube Analytics API v2.

One-time login on Jim's Mac:  python -m ops.integrations.youtube auth
That stores a refresh token in secrets/youtube_token.json, which the VPS then uses."""
import datetime as dt
import sys
from pathlib import Path

from ops.workflows import config

SCOPES = ["https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube",
          "https://www.googleapis.com/auth/yt-analytics.readonly"]


def _creds():
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    creds = Credentials.from_authorized_user_file(config.YOUTUBE_TOKEN_FILE, SCOPES)
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        Path(config.YOUTUBE_TOKEN_FILE).write_text(creds.to_json())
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


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "auth":
    auth()
