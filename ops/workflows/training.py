"""Weekly training round: every AI employee learns from last week's real work (Jim's wish, 12 Dec 2026).

The general manager looks back at the week (Jim's feedback, Gate 3 rejections, fact-check and critic findings,
YouTube numbers) and keeps a small lesson book per employee (max 10 lessons each). Each employee gets its own
book in its system prompt (see context.py), so it really uses what it learned.

Lesson books live in data/lessons/ (not in git, so 'git pull' on the server never conflicts). They are layer 2
(working knowledge): Jim can have a lesson removed by simply saying so in Telegram; the next round drops it.
Lessons that hold up are promoted to the real skill files in a pull request, with Jim's OK.
Cost: one cheap model call per week (~€0.05)."""
import datetime as dt
import json

from ops.integrations import telegram

from . import config, db, llm
from .context import prompt

MAX_LESSONS = 10
LESSONS_DIR = config.DATA / "lessons"

# Who learns, in Dutch for Jim, and which production step uses their lesson book.
AGENTS = {
    "researcher": {"nl": "Onderzoeker", "steps": ["research"]},
    "critic": {"nl": "Criticus", "steps": ["deliberation"]},
    "general-manager": {"nl": "General manager", "steps": ["deliberation"]},
    "scriptwriter": {"nl": "Scriptschrijver", "steps": ["script"]},
    "visual-director": {"nl": "Beeldregisseur", "steps": ["script"]},
    "fact-checker": {"nl": "Fact-checker", "steps": ["factcheck"]},
    "analyst": {"nl": "Analist", "steps": ["analytics"]},
    "clip-scout": {"nl": "Clip-scout", "steps": ["clipping"]},
}


def book(agent: str) -> dict:
    path = LESSONS_DIR / f"{agent}.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"agent": agent, "trained": None, "lessons": []}


def all_books() -> dict[str, dict]:
    return {a: book(a) for a in AGENTS}


def lessons_for_step(step: str) -> str:
    """Lesson books of the employees working in this step, for the system prompt. Empty if none yet."""
    parts = []
    for agent, info in AGENTS.items():
        if step in info["steps"]:
            lessons = [l["text"] for l in book(agent)["lessons"] if l.get("text")]
            if lessons:
                parts.append(f"<lessons agent=\"{agent}\">\n" + "\n".join(f"- {t}" for t in lessons) + "\n</lessons>")
    if not parts:
        return ""
    return ("Lessons this team learned from its own past work (apply them; POLICIES and Jim's feedback win "
            "if they conflict):\n" + "\n".join(parts))


def _deliberations(days: int = 7) -> list[dict]:
    """Compact fact-check and critic findings of scripts made in the last days."""
    with db.connect() as con:
        rows = con.execute("SELECT id, title, status FROM videos WHERE created_at >= datetime('now', ?) "
                           "ORDER BY created_at", (f"-{days} days",)).fetchall()
    out = []
    for vid, title, status in rows:
        f = config.DATA / vid / "deliberation.json"
        if not f.exists():
            continue
        try:
            log = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            continue
        rounds = []
        for r in log:
            fc, cr = r.get("fact_check", {}), r.get("critic", {})
            rounds.append({"outcome": r.get("outcome"), "fact_missing": (fc.get("missing") or [])[:6],
                           "fact_weak": (fc.get("weak") or [])[:4], "critic_verdict": cr.get("verdict"),
                           "critic_problems": (cr.get("problems") or [])[:6]})
        out.append({"video": title or vid, "final_status": status, "rounds": rounds})
    return out


def evidence(report_data: dict | None = None) -> dict:
    """Everything the team did and heard this week, kept small so the call stays cheap."""
    feedback = config.LIVE_LEARNINGS.read_text(encoding="utf-8")[-5000:] if config.LIVE_LEARNINGS.exists() else ""
    data = {"jim_feedback_and_learnings_newest_last": feedback, "scripts_this_week": _deliberations()}
    if report_data:
        for k in ("youtube", "rejections", "style_comparison", "per_video", "videos_last_7_days"):
            if k in report_data:
                data[k] = report_data[k]
    text = json.dumps(data, ensure_ascii=False, default=str)
    if len(text) > 30000:  # keep the call cheap: drop the oldest scripts first
        while len(text) > 30000 and data["scripts_this_week"]:
            data["scripts_this_week"].pop(0)
            text = json.dumps(data, ensure_ascii=False, default=str)
    return data


def run(report_data: dict | None = None) -> str:
    """One training round. Returns the Dutch summary that was sent to Jim ('' if nothing changed)."""
    books = all_books()
    current = {a: [l["text"] for l in b["lessons"]] for a, b in books.items()}
    out = llm.ask_json("general-manager-training", "training",
                       prompt("training", agents=json.dumps({a: i["nl"] for a, i in AGENTS.items()}),
                              max_lessons=MAX_LESSONS, current=json.dumps(current, ensure_ascii=False, indent=1),
                              evidence=json.dumps(evidence(report_data), ensure_ascii=False, default=str)),
                       model=config.MODEL_CHECKER, max_tokens=4000, estimate_eur=0.05)
    today = dt.date.today().isoformat()
    LESSONS_DIR.mkdir(parents=True, exist_ok=True)
    changed = []
    for agent, new in (out.get("agents") or {}).items():
        if agent not in AGENTS or not isinstance(new, list):
            continue
        old = {l["text"]: l for l in books[agent]["lessons"]}
        lessons = []
        for item in new[:MAX_LESSONS]:
            text = (item.get("text") or "").strip() if isinstance(item, dict) else ""
            if not text:
                continue
            keep = old.get(text, {})
            lessons.append({"text": text, "nl": (item.get("nl") or keep.get("nl") or text).strip(),
                            "source": (item.get("source") or keep.get("source") or "").strip(),
                            "since": keep.get("since", today)})
        if [l["text"] for l in lessons] != list(old):
            changed.append(agent)
        (LESSONS_DIR / f"{agent}.json").write_text(json.dumps(
            {"agent": agent, "trained": today, "lessons": lessons}, ensure_ascii=False, indent=1), encoding="utf-8")
    summary = (out.get("summary_nl") or "").strip()
    db.event("general-manager", f"trainingsronde: {len(changed)} medewerkers leerden iets nieuws")
    if changed and summary:
        telegram.send("🎓 Training deze week\n\n" + summary +
                      "\n\nKlopt een les niet? Typ het gewoon, dan haalt het team hem weg. Alle lessen: /lessen")
        return summary
    return ""


def lessons_text() -> str:
    """All lesson books in Dutch, for /lessen in Telegram."""
    lines = []
    for agent, info in AGENTS.items():
        b = book(agent)
        if b["lessons"]:
            lines.append(f"\n{info['nl']}:")
            lines += [f"• {l['nl']}" for l in b["lessons"]]
    if not lines:
        return "🎓 Nog geen lessen. Na het eerstvolgende weekrapport doet het team zijn eerste trainingsronde."
    return "🎓 Wat het team geleerd heeft" + "\n".join(lines)
