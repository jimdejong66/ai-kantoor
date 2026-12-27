"""Telegram message as soon as a StrangeRoria video is really online, or when posting failed (Jim, 27 Dec 2026).

ai-kantoor-posted.timer runs this every 5 minutes, but Buffer's free plan allows about 3,000 requests a month. So Buffer
is asked only once an hour (to learn the planning), and every run while a video should be going live."""
import datetime as dt
import json

from ops.integrations import buffer, telegram
from . import config, morning

UTC = dt.timezone.utc
REFRESH = dt.timedelta(minutes=58)  # how often the planning is read when nothing is due
WATCH = dt.timedelta(hours=2)       # after its planned time a video is checked every run for this long
PATIENCE = dt.timedelta(minutes=30)  # then stop waiting for a slow channel and tell Jim what is known
FINAL = ("sent", "error")


def _file():
    return config.DATA / "posted.json"


def _time(iso: str | None) -> dt.datetime | None:
    return dt.datetime.fromisoformat(iso.replace("Z", "+00:00")) if iso else None


def _at(post: dict) -> dt.datetime | None:
    return _time(post["sentAt"] or post["dueAt"])


def message(posts: list[dict]) -> str:
    """One video, one message (HTML): a link per channel, or why it is not there."""
    esc = telegram.esc
    head = ("❗ Niet overal geplaatst" if any(p["status"] == "error" for p in posts) else
            "✅ Je video staat online" if all(p["status"] == "sent" for p in posts) else "⏳ Plaatsen duurt langer dan normaal")
    lines = [head, esc(morning._name(posts[0])), ""]
    for p in sorted(posts, key=lambda p: list(morning.PLATFORMS).index(p["channelService"])
                    if p["channelService"] in morning.PLATFORMS else 9):
        label = morning.PLATFORMS.get(p["channelService"], p["channelService"])
        link = p.get("externalLink") or ""
        if p["status"] == "sent":
            lines.append(f'{label}: <a href="{esc(link).replace(chr(34), "&quot;")}">bekijk</a>'
                         if link.startswith("https://") else f"{label}: geplaatst")
        elif p["status"] == "error":
            why = (p.get("error") or {}).get("message") or "geen reden gegeven"
            lines.append(f"{label}: mislukt ({esc(str(why)[:200])})")
        else:
            lines.append(f"{label}: Buffer is nog bezig, je krijgt bericht zodra het gelukt is")
    if any(p["status"] == "error" for p in posts):
        lines += ["", "Opnieuw proberen kan op https://publish.buffer.com"]
    return "\n".join(lines)


def check(now: dt.datetime | None = None) -> int:
    """One run of the timer. Returns how many messages were sent."""
    if not buffer.linked():
        return 0
    now = now or dt.datetime.now(UTC)
    try:
        state = json.loads(_file().read_text())
    except (OSError, ValueError):
        state = {"since": now.isoformat(), "told": [], "late": [], "due": [], "read": None}  # nothing older is reported
    read = _time(state["read"])
    hot = any(_time(d) <= now <= _time(d) + WATCH for d in state["due"])
    if read and not hot and now - read < REFRESH:
        return 0

    posts = buffer.posts("scheduled, sending, sent, error", pages=1,
                         fields=buffer.FIELDS + " externalLink error { message }")
    since = _time(state["since"])
    due = [p for p in posts if _at(p) and since <= _at(p) <= now]
    told, late, count = set(state["told"]), set(state["late"]), 0
    for g in morning.group(due):
        fresh = [p for p in g if p["status"] in FINAL and p["id"] not in told]
        waiting = [p for p in g if p["status"] not in FINAL]
        overdue = [p for p in waiting if now - _at(p) > PATIENCE]
        if waiting and len(overdue) < len(waiting):
            continue  # some channels are still busy: wait, so Jim gets one message per video
        news = fresh + [p for p in overdue if p["id"] not in late]
        if news:
            telegram.send(message(news), html=True)
            told |= {p["id"] for p in fresh}
            late |= {p["id"] for p in overdue}
            count += 1
    ids = {p["id"] for p in posts}
    state.update(read=now.isoformat(), told=sorted(told & ids), late=sorted(late & ids),
                 due=sorted({p["dueAt"] for p in posts if p["status"] not in FINAL and p["dueAt"]}))
    _file().write_text(json.dumps(state))
    return count


if __name__ == "__main__":
    try:
        print("meldingen:", check())
    except buffer.BufferError as e:  # the 09:00 message tells Jim when the link with Buffer is broken
        print("Buffer:", e)
