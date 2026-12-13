"""Thumbnail test (Jim's growth plan, 13 Dec 2026): our own version of YouTube's "Test & Compare",
because that YouTube feature cannot be used through the API.

How it works, per published long video (checked once a day from the tick):
1. Jim's choice (or option 1) stays on for WINDOW_DAYS. If it gets at least GOOD_CTR % clicks, it stays: done.
2. Otherwise the other options get WINDOW_DAYS each, and the one with the best click rate stays on.
3. Jim picking a thumbnail in Telegram always wins and ends the test.
Free: it only reads YouTube Analytics and swaps the picture. If YouTube gives no click numbers, nothing changes.
State per video: data/<id>/final/thumb_test.json. Results go into the weekly report and the training round."""
import datetime as dt
import json

from ops.integrations import telegram, youtube

from . import config, db

WINDOW_DAYS = 3
MIN_IMPRESSIONS = 300  # fewer impressions say nothing yet
GOOD_CTR = 5.0  # % — a healthy click rate for a new channel; above it we keep Jim's choice
GIVE_UP_DAYS = 14  # an option that never reaches MIN_IMPRESSIONS: stop testing, keep what is on


def _state_file(video_id: str):
    return config.DATA / video_id / "final" / "thumb_test.json"


def jim_choice(video_id: str) -> int:
    f = config.DATA / video_id / "final" / "thumb_choice"
    try:
        return int(f.read_text().strip())
    except Exception:
        return 1


def record_jim_choice(video_id: str, option: int) -> None:
    """Called by the bot when Jim picks a thumbnail: his choice wins and ends a running test."""
    final = config.DATA / video_id / "final"
    final.mkdir(parents=True, exist_ok=True)
    (final / "thumb_choice").write_text(str(option))
    f = _state_file(video_id)
    if f.exists():
        state = json.loads(f.read_text())
        if not state.get("done"):
            state.update(done=True, kept=option, reason="Jim koos zelf")
            f.write_text(json.dumps(state, indent=1))


def _options(video_id: str) -> list[int]:
    final = config.DATA / video_id / "final"
    return [i for i in range(1, 4) if (final / f"thumb_{i}.jpg").exists()]


def step(video_id: str, youtube_id: str, published: str, today: dt.date | None = None) -> str:
    """Advance the test of one video by at most one step. Returns what happened (for logs and tests)."""
    today = today or dt.date.today()
    f = _state_file(video_id)
    if f.exists():
        state = json.loads(f.read_text())
    else:
        first = jim_choice(video_id)
        order = [first] + [i for i in _options(video_id) if i != first]
        state = {"order": order, "idx": 0, "since": published[:10] or today.isoformat(), "results": {}}
    if state.get("done") or state.get("unavailable"):
        return "klaar"
    since = dt.date.fromisoformat(state["since"])
    days = (today - since).days
    if days < WINDOW_DAYS:
        return "wacht"
    current = state["order"][state["idx"]]
    ctr = youtube.thumbnail_ctr(youtube_id, state["since"], today.isoformat())
    if not ctr:
        state["unavailable"] = True
        f.write_text(json.dumps(state, indent=1))
        db.event("analyst", "thumbnailtest: YouTube geeft (nog) geen klikcijfers; test overgeslagen", video_id)
        return "geen cijfers"
    if ctr["impressions"] < MIN_IMPRESSIONS and days < GIVE_UP_DAYS:
        return "te weinig vertoningen"
    state["results"][str(current)] = ctr
    if ctr["impressions"] < MIN_IMPRESSIONS:
        state.update(done=True, kept=current, reason="te weinig vertoningen om te testen")
    elif state["idx"] == 0 and ctr["ctr"] >= GOOD_CTR:
        state.update(done=True, kept=current, reason=f"{ctr['ctr']}% klikken is goed")
    elif state["idx"] + 1 < len(state["order"]):
        state["idx"] += 1
        nxt = state["order"][state["idx"]]
        err = youtube.set_thumbnail(youtube_id, config.DATA / video_id / "final" / f"thumb_{nxt}.jpg")
        if err:
            state.update(done=True, kept=current, reason=f"wisselen lukte niet: {err[:80]}")
        else:
            state["since"] = today.isoformat()
            db.event("analyst", f"thumbnailtest: optie {current} {ctr['ctr']}% klikken; nu optie {nxt} proberen", video_id)
    else:
        best = max(state["results"], key=lambda k: state["results"][k]["ctr"])
        if int(best) != current:
            youtube.set_thumbnail(youtube_id, config.DATA / video_id / "final" / f"thumb_{best}.jpg")
        state.update(done=True, kept=int(best), reason="beste klikratio")
    f.write_text(json.dumps(state, indent=1))
    if state.get("done") and len(state["results"]) > 1:
        line = ", ".join(f"optie {k}: {v['ctr']}%" for k, v in sorted(state["results"].items()))
        title = (db.video(video_id) or {"title": video_id})["title"]
        telegram.send(f"🖼️ Thumbnailtest '{title}' klaar ({line}). Optie {state['kept']} blijft staan. "
                      "Het team neemt dit mee in de training.")
    return "stap"


def run() -> None:
    """Once a day: one step for every published long video that is live."""
    flag = config.DATA / "thumb_test_day"
    today = dt.date.today().isoformat()
    if flag.exists() and flag.read_text().strip() == today:
        return
    flag.write_text(today)
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    for v in db.videos("published"):
        if v["youtube_id"] and (v["publish_at"] or "") <= now and len(_options(v["id"])) > 1:
            try:
                step(v["id"], v["youtube_id"], v["publish_at"] or "")
            except Exception as e:  # a failed test must never block production
                db.event("analyst", f"thumbnailtest mislukt: {str(e)[:120]}", v["id"])
