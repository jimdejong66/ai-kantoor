"""Eén vastgepind Telegram-bericht met wat er nu op Jim wacht. De bot werkt het stil bij (bewerken = geen piepje).
Wordt bijgewerkt na elke productieronde, elke clipronde en na elke knop die Jim indrukt."""
from __future__ import annotations

import datetime as dt
import json
import sqlite3

from ops.integrations import telegram
from ops.workflows import config

FILE = "pinned.json"


def _rows(sql: str, args=()) -> list:
    try:
        con = sqlite3.connect(config.DB_PATH)
        con.row_factory = sqlite3.Row
        try:
            return con.execute(sql, args).fetchall()
        finally:
            con.close()
    except sqlite3.Error:
        return []


def clip_items() -> list[str]:
    """What the clip branch wants from Jim; not shown while it is switched off."""
    out = []
    n = (_rows("SELECT COUNT(*) FROM clip_items WHERE status = 'awaiting_jim'") or [[0]])[0][0]
    if n:
        out.append(f"✂️ {n} clip{'s' if n != 1 else ''} wacht{'en' if n != 1 else ''} op 🚀 of ❌ "
                   f"(beste moment: {config.CLIP_BEST_TIME})")
    if (_rows("SELECT COUNT(*) FROM clip_campaigns WHERE active = 1") or [[0]])[0][0] and not (_rows(
            "SELECT COUNT(*) FROM clip_items i JOIN clip_campaigns c ON c.id = i.campaign_id "
            "WHERE i.status IN ('planned', 'awaiting_jim') AND c.active = 1") or [[0]])[0][0] and not (_rows(
            "SELECT COUNT(*) FROM clip_sources s JOIN clip_campaigns c ON c.id = s.campaign_id "
            "WHERE s.status IN ('queued', 'picked') AND c.active = 1") or [[0]])[0][0]:
        out.append("🎞️ Clips zijn op: stuur een nieuwe aflevering met /bron <campagnenr> <link>")
    late = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=24)).strftime("%Y-%m-%d %H:%M:%S")
    m = (_rows("SELECT COUNT(*) FROM clip_items WHERE status = 'posted' AND posted_at >= ?", (late,)) or [[0]])[0][0]
    if m:
        out.append(f"⏱️ {m} clip{'s' if m != 1 else ''} nog indienen bij de campagne (✅ Ingediend bij de clip)")
    return out


def items() -> list[str]:
    out = []
    for v in _rows("SELECT title FROM videos WHERE status = 'awaiting_gate3' ORDER BY updated_at"):
        out.append(f"🎬 Video beoordelen: {v['title']} (knoppen bij de video)")
    if config.clipping_on():
        out += clip_items()
    recent = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=2)).strftime("%Y-%m-%d %H:%M:%S")
    f = (_rows("SELECT id, title FROM videos WHERE status = 'failed' AND updated_at >= ? ORDER BY updated_at DESC LIMIT 1",
               (recent,)) or [None])[0]
    if f:
        why = config.DATA / f["id"] / "last_error.txt"
        why = f" ({why.read_text().strip()[:160]})" if why.exists() else ""
        out.append(f"❗ Vastgelopen: {f['title']}{why} · stuur /opnieuw")
    empty = _rows("SELECT at FROM events WHERE lower(message) LIKE '%credit balance is too low%' ORDER BY at DESC LIMIT 1")
    if empty and not _rows("SELECT 1 FROM costs WHERE service = 'anthropic' AND at > ? LIMIT 1", (empty[0]["at"],)):
        out.append("💳 Claude API-tegoed is op · opwaarderen: https://console.anthropic.com/settings/billing")
    else:
        try:
            from ops.workflows import apicredit
            st = apicredit.status()
            if apicredit.low(st):
                out.append(f"💳 Claude API-tegoed bijna op: ± ${st['usd']:.2f}, {apicredit.summary(st)} · "
                           f"opwaarderen: {apicredit.BILLING_URL} en daarna /tegoed <saldo>")
        except Exception:
            pass
    return out


def text() -> str:
    it = items()
    try:
        from zoneinfo import ZoneInfo
        now = dt.datetime.now(ZoneInfo("Europe/Amsterdam")).strftime("%H:%M")
    except Exception:
        now = ""
    head = "📌 <b>Wacht op jou</b>"
    body = "\n".join(telegram.esc(x) for x in it) if it else "Niets. Het team werkt door ✅"
    return f"{head}\n{body}\n<i>bijgewerkt {now} · dashboard: /kantoor</i>"


def buttons() -> list:
    """'🚀 Alles plaatsen' when two or more clips wait for Jim (one tap instead of one per clip)."""
    if not config.clipping_on():
        return []
    n = (_rows("SELECT COUNT(*) FROM clip_items WHERE status = 'awaiting_jim'") or [[0]])[0][0]
    return [[(f"🚀 Alles plaatsen ({n})", "cl:all:0")]] if n >= 2 else []


def refresh() -> None:
    """Edit the pinned message; send and pin a new one if there is none yet (or it was deleted)."""
    if config.mock("telegram") and not config.FORCE_MOCK:
        return
    f = config.DATA / FILE
    try:
        state = json.loads(f.read_text())
    except (OSError, ValueError):
        state = {}
    new = text()
    core = new.rsplit("\n", 1)[0]  # without the time: only edit when something really changed
    if state.get("msg") and state.get("core") == core:
        return
    try:
        if not (state.get("msg") and telegram.edit(state["msg"], new, buttons())):
            state["msg"] = telegram.send(new, buttons=buttons(), html=True, silent=True)
            if state["msg"]:
                telegram.pin(state["msg"])
        state["core"] = core
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(state))
    except Exception as e:  # never break a run over the pinned message
        print("Vastgepind bericht bijwerken mislukt:", e)
