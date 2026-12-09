"""SQLite access: video status, events, decisions, approvals, costs."""
import json
import sqlite3
from contextlib import contextmanager

from . import config

SCHEMA = config.ROOT / "ops" / "schemas" / "schema.sql"


@contextmanager
def connect():
    config.DATA.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(config.DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    try:
        yield con
        con.commit()
    finally:
        con.close()


def init() -> None:
    with connect() as con:
        con.executescript(SCHEMA.read_text())


def event(agent: str, message: str, video_id: str | None = None) -> None:
    with connect() as con:
        con.execute("INSERT INTO events(agent, video_id, message) VALUES (?,?,?)", (agent, video_id, message))
    print(f"[{agent}] {video_id or '-'}: {message}")


def create_video(video_id: str, title: str) -> None:
    with connect() as con:
        con.execute("INSERT INTO videos(id, title, status) VALUES (?,?, 'topic_selected')", (video_id, title))


def set_status(video_id: str, status: str, **fields) -> None:
    cols = ", ".join(f"{k} = ?" for k in fields)
    sql = "UPDATE videos SET status = ?, updated_at = datetime('now')" + (f", {cols}" if cols else "") + " WHERE id = ?"
    with connect() as con:
        con.execute(sql, (status, *fields.values(), video_id))


def videos(status: str | None = None) -> list[sqlite3.Row]:
    with connect() as con:
        if status:
            return con.execute("SELECT * FROM videos WHERE status = ? ORDER BY created_at", (status,)).fetchall()
        return con.execute("SELECT * FROM videos ORDER BY created_at").fetchall()


def video(video_id: str) -> sqlite3.Row | None:
    with connect() as con:
        return con.execute("SELECT * FROM videos WHERE id = ?", (video_id,)).fetchone()


def log_decision(gate: str, decision: str, rationale: str, options, critic=None, fact_check=None,
                 scores=None, video_id: str | None = None) -> None:
    dump = lambda x: x if isinstance(x, str) or x is None else json.dumps(x, ensure_ascii=False)
    with connect() as con:
        con.execute(
            "INSERT INTO ai_decisions(video_id, gate, options, critic, fact_check, scores, decision, rationale)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (video_id, gate, dump(options), dump(critic), dump(fact_check), dump(scores), decision, rationale))


def record_jim_approval(video_id: str, decision: str, note: str = "") -> None:
    """Only called by the Telegram bot after Jim's own click (Gate 3)."""
    with connect() as con:
        con.execute("INSERT INTO approvals(video_id, gate, decision, note) VALUES (?, 3, ?, ?)",
                    (video_id, decision, note))


def add_topics(topics: list[dict]) -> None:
    with connect() as con:
        for t in topics:
            con.execute("INSERT INTO topics(title, brief) VALUES (?, ?)", (t["title"], json.dumps(t, ensure_ascii=False)))


def next_topic() -> sqlite3.Row | None:
    with connect() as con:
        return con.execute("SELECT * FROM topics WHERE used = 0 ORDER BY id LIMIT 1").fetchone()


def mark_topic_used(topic_id: int) -> None:
    with connect() as con:
        con.execute("UPDATE topics SET used = 1 WHERE id = ?", (topic_id,))
