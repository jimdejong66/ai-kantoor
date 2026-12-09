#!/usr/bin/env python3
"""Bouwt het dashboard "AI Operations Center" als één HTML-bestand.

Leest alleen wat er al is en schrijft niets terug:
- medewerkers uit .claude/agents/, niche/besluiten/doelen/roadmap uit brain/ en docs/
- video's, kosten, AI-besluiten en goedkeuringen uit data/state.db (zodra de pijplijn die vult)
- taakmappen data/<video-id>/ (script.md, deliberation.md) en eventueel extra mappen
- de laatste commits als kantoorlogboek

Gebruik:  python3 ops/dashboard/build.py            -> data/dashboard/index.html
          python3 ops/dashboard/build.py --open     -> bouwt en opent in de browser (Mac)
          python3 ops/dashboard/build.py --extra /pad/naar/proefvideos
Alleen standaard-Python, geen API-calls, geen kosten.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sqlite3
import subprocess
import sys
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent

MONTH_LIMIT = 100.0   # brain/GOALS.md, incl. btw
HARD_STOP = 90.0      # brain/POLICIES.md
FIXED_MONTHLY = {"claude_pro": 21.0}  # vaste kosten die al lopen (GOALS.md)
WEEK_TARGET = {"long": 3, "shorts": 9}  # brain/COMPANY.md

# Volgorde van een video, docs/ARCHITECTURE.md
STATUSES = ["idea", "topic_selected", "script_draft", "script_final", "assets_done",
            "rendered", "video_approved", "published"]
STATUS_NL = {
    "idea": "Idee", "topic_selected": "Onderwerp gekozen (Gate 1)", "script_draft": "Script in de maak",
    "script_final": "Script klaar (Gate 2)", "assets_done": "Beelden en stem klaar", "rendered": "Video gemonteerd",
    "video_approved": "Goedgekeurd door Jim", "published": "Online", "escalated": "Wacht op Jim",
    "failed": "Vastgelopen",
}
# Wie er aan de beurt is bij welke status
STATUS_WORKER = {
    "idea": "researcher", "topic_selected": "scriptwriter", "script_draft": "fact-checker",
    "script_final": "visual-director", "assets_done": "video-editor", "rendered": "jim",
    "video_approved": "publisher", "escalated": "jim",
}

# Afdelingen en medewerkers. "Gepland" wordt vanzelf "actief" zodra het bestand in `when` bestaat.
DEPARTMENTS = [
    {"id": "directie", "name": "Directie", "sub": "Overleg · Besluiten · Weekrapport",
     "staff": [{"agent": "general-manager", "label": "General Manager", "desc": "Zit het AI-overleg voor en beslist over niche, onderwerp en script, of legt het aan Jim voor."}]},
    {"id": "groei", "name": "Groei & Finance", "sub": "Kosten · Kanaal · Cijfers",
     "staff": [{"agent": "analyst", "label": "Analist", "desc": "Houdt kosten en budget bij en rapporteert wekelijks."},
               {"agent": "telegram-bot", "label": "Bode (Telegram)", "step": 4,
                "when": "ops/integrations/telegram.py", "desc": "Brengt goedkeuringen naar Jims telefoon."},
               {"agent": "publisher", "label": "Publisher", "step": 6,
                "when": "ops/integrations/youtube.py", "desc": "Zet video's klaar op YouTube na Jims akkoord."}]},
    {"id": "redactie", "name": "Research & Redactie", "sub": "Onderwerpen · Bronnen · Scripts",
     "staff": [{"agent": "researcher", "label": "Researcher", "desc": "Zoekt onderwerpen en feiten, altijd met bronnen."},
               {"agent": "scriptwriter", "label": "Scriptwriter", "desc": "Schrijft het Engelse script en de hooks voor de shorts."},
               {"agent": "critic", "label": "Criticus", "desc": "Zoekt zwakke plekken: saaie invalshoek, beleidsrisico, AI-slop."},
               {"agent": "fact-checker", "label": "Fact-checker", "desc": "Controleert elke bewering tegen de bronnen en de huisregels."}]},
    {"id": "productie", "name": "Productie", "sub": "Storyboard · Beeld · Stem · Montage",
     "staff": [{"agent": "visual-director", "label": "Visual Director", "desc": "Maakt het storyboard: beeldprompts, kaarten en grafieken."},
               {"agent": "image-maker", "label": "Beeldmaker", "step": 3,
                "when": "ops/integrations/fal.py", "desc": "Maakt AI-beelden via fal.ai."},
               {"agent": "voice-artist", "label": "Stem", "step": 3,
                "when": "ops/integrations/elevenlabs.py", "desc": "Spreekt het script in via ElevenLabs."},
               {"agent": "video-editor", "label": "Video Editor", "step": 3,
                "when": "ops/media_engine/render.py", "desc": "Monteert 16:9 en knipt 9:16 clips met FFmpeg."}]},
]


def read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""


def md_table(text: str, after: str | None = None) -> list[list[str]]:
    """Rijen van de eerste markdown-tabel (na een kop, indien opgegeven)."""
    if after and after in text:
        text = text.split(after, 1)[1]
    rows, started = [], False
    for line in text.splitlines():
        if line.strip().startswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if all(re.fullmatch(r":?-{3,}:?", c) for c in cells):
                continue
            rows.append(cells)
            started = True
        elif started:
            break
    return rows[1:]  # zonder kopregel


def clean(s: str) -> str:
    return re.sub(r"\*\*|`", "", s).strip()


def agents() -> dict[str, dict]:
    out = {}
    for f in sorted((ROOT / ".claude" / "agents").glob("*.md")):
        t = read(f)
        m = re.search(r"^---\n(.*?)\n---", t, re.S)
        meta = dict(re.findall(r"^(\w+):\s*(.*)$", m.group(1), re.M)) if m else {}
        out[meta.get("name", f.stem)] = {"desc": meta.get("description", ""), "model": meta.get("model", "")}
    return out


def roadmap() -> list[dict]:
    rows = md_table(read(ROOT / "docs" / "ROADMAP.md"))
    return [{"step": r[0].replace("✓", "").strip(), "what": clean(r[1]).split(":")[0][:90],
             "done": "✓" in r[0]} for r in rows if len(r) >= 3]


def niche() -> dict:
    t = read(ROOT / "brain" / "NICHE.md")
    m = re.search(r"## Chosen niche\s*\n\*\*(.+?)\*\*", t)
    p = re.search(r'Channel promise:\s*"(.+?)"', t)
    return {"name": m.group(1) if m else "Nog niet gekozen", "promise": p.group(1) if p else ""}


def decisions() -> list[dict]:
    rows = md_table(read(ROOT / "brain" / "DECISIONS.md"))
    return [{"date": r[0], "what": clean(r[1]), "by": clean(r[3])} for r in rows if len(r) >= 4]


def git_log(n: int = 12) -> list[dict]:
    try:
        out = subprocess.run(["git", "-C", str(ROOT), "log", f"-{n}", "--date=iso-strict", "--format=%ad|%s"],
                             capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    items = []
    for line in out.splitlines():
        at, _, msg = line.partition("|")
        items.append({"at": at, "who": "Bouwteam", "kind": "build", "text": msg})
    return items


def db_rows(con: sqlite3.Connection, sql: str) -> list[dict]:
    try:
        con.row_factory = sqlite3.Row
        return [dict(r) for r in con.execute(sql)]
    except sqlite3.Error:
        return []  # tabel bestaat (nog) niet


def from_db(path: Path) -> dict:
    if not path.exists():
        return {"videos": [], "costs": [], "decisions": [], "approvals": [], "clips": []}
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    data = {
        "videos": db_rows(con, "SELECT * FROM videos"),
        "costs": db_rows(con, "SELECT * FROM costs ORDER BY at"),
        "decisions": db_rows(con, "SELECT id, video_id, gate, decision, rationale, decided_at FROM ai_decisions"),
        "approvals": db_rows(con, "SELECT video_id, decision, note, decided_at FROM approvals"),
        "clips": db_rows(con, "SELECT video_id FROM clips"),
    }
    con.close()
    return data


def video_folders(dirs: list[Path]) -> list[dict]:
    """Taakmappen met script.md: titel en status uit de kopregels."""
    found = []
    for base in dirs:
        if not base.is_dir():
            continue
        for d in sorted(p for p in base.iterdir() if p.is_dir()):
            script = read(d / "script.md")
            if not script:
                continue
            title = re.search(r"^#\s+(.+)$", script, re.M)
            status = re.search(r"Status:\s*([a-z_]+)", script)
            shorts = read(d / "shorts.md")
            found.append({
                "id": d.name, "title": title.group(1).strip() if title else d.name,
                "status": status.group(1) if status else "script_draft",
                "updated_at": dt.datetime.fromtimestamp((d / "script.md").stat().st_mtime, dt.timezone.utc).isoformat(),
                "words": len(re.sub(r"\[[^\]]*\]", "", script).split()),
                "rounds": len(re.findall(r"^\|\s*\d+\s*\|", read(d / "deliberation.md"), re.M)),
                "hooks": len(re.findall(r"^\s*(?:\d+\.|-)\s+", shorts, re.M)),
            })
    return found


def build(extra: list[Path], db_path: Path = ROOT / "data" / "state.db") -> dict:
    now = dt.datetime.now(dt.timezone.utc)
    db = from_db(db_path)
    known = agents()

    # Video's: database wint, mappen vullen aan
    videos = {v["id"]: {**v, "source": "database"} for v in db["videos"]}
    for v in video_folders([ROOT / "data", *extra]):
        videos.setdefault(v["id"], {**v, "source": "map"})
        for k in ("words", "rounds", "hooks"):
            videos[v["id"]].setdefault(k, v[k])
    clip_count = {}
    for c in db["clips"]:
        clip_count[c["video_id"]] = clip_count.get(c["video_id"], 0) + 1
    vlist = []
    for v in videos.values():
        st = v.get("status") or "idea"
        idx = STATUSES.index(st) if st in STATUSES else 0
        vlist.append({"id": v["id"], "title": v.get("title") or v["id"], "status": st,
                      "status_nl": STATUS_NL.get(st, st), "pct": round(100 * (idx + 1) / len(STATUSES)),
                      "updated": v.get("updated_at"), "clips": clip_count.get(v["id"], 0),
                      "words": v.get("words"), "rounds": v.get("rounds"), "hooks": v.get("hooks")})
    vlist.sort(key=lambda v: v["updated"] or "", reverse=True)

    # Wie is aan het werk
    busy = {}
    for v in vlist:
        w = STATUS_WORKER.get(v["status"])
        if w and w not in busy:
            busy[w] = v["title"]

    depts = []
    for d in DEPARTMENTS:
        staff = []
        for s in d["staff"]:
            planned = "when" in s and not (ROOT / s["when"]).exists()
            info = known.get(s["agent"], {})
            exists = s["agent"] in known or "when" in s
            if not exists:
                continue
            state = "gepland" if planned else ("bezig" if s["agent"] in busy else "standby")
            staff.append({"id": s["agent"], "label": s["label"], "state": state,
                          "task": busy.get(s["agent"], ""), "step": s.get("step"),
                          "desc": s.get("desc") or info.get("desc", ""), "model": info.get("model", "")})
        depts.append({"name": d["name"], "sub": d["sub"], "staff": staff})

    # Kosten
    month = now.strftime("%Y-%m")
    today = now.strftime("%Y-%m-%d")
    var_month = sum(c["cost_eur_incl_vat"] for c in db["costs"] if str(c["at"]).startswith(month))
    var_today = sum(c["cost_eur_incl_vat"] for c in db["costs"] if str(c["at"]).startswith(today))
    by_service = {}
    for c in db["costs"]:
        if str(c["at"]).startswith(month):
            by_service[c["service"]] = by_service.get(c["service"], 0) + c["cost_eur_incl_vat"]
    for k, v in FIXED_MONTHLY.items():
        if k not in by_service:
            by_service[k] = v
    month_total = sum(by_service.values())

    # Weekdoelen, berekend uit de echte gegevens
    week_start = (now - dt.timedelta(days=now.weekday())).strftime("%Y-%m-%d")
    long_week = sum(1 for v in vlist if v["status"] in ("rendered", "video_approved", "published")
                    and (v["updated"] or "") >= week_start)
    shorts_week = sum(v["clips"] for v in vlist if (v["updated"] or "") >= week_start)
    goals = [
        {"text": f"{WEEK_TARGET['long']} long-form video's gemonteerd", "have": long_week, "need": WEEK_TARGET["long"]},
        {"text": f"{WEEK_TARGET['shorts']} shorts geknipt", "have": shorts_week, "need": WEEK_TARGET["shorts"]},
        {"text": "3 scripts door het AI-overleg (Gate 2)",
         "have": sum(1 for v in vlist if v["status"] not in ("idea", "topic_selected", "script_draft", "escalated", "failed")
                     and (v["updated"] or "") >= week_start), "need": WEEK_TARGET["long"]},
        {"text": f"Kosten deze maand onder €{HARD_STOP:.0f}", "have": int(month_total < HARD_STOP), "need": 1},
    ]

    # Live activiteit
    titles = {v["id"]: v["title"] for v in vlist}
    act = []
    for d in db["decisions"]:
        gate = {"niche": "Niche", "1": "Gate 1", "2": "Gate 2"}.get(str(d["gate"]), str(d["gate"]))
        act.append({"at": d["decided_at"], "who": "General Manager", "kind": "decision",
                    "text": f"{gate}: {d['decision']}"})
    for c in db["costs"][-20:]:
        act.append({"at": c["at"], "who": c["service"], "kind": "cost",
                    "text": f"€{c['cost_eur_incl_vat']:.2f}".replace(".", ",")
                    + (f" voor {titles.get(c['video_id'], c['video_id'])}" if c.get("video_id") else "")})
    for a in db["approvals"]:
        act.append({"at": a["decided_at"], "who": "Jim", "kind": "approval",
                    "text": f"{a['decision']}: {titles.get(a['video_id'], a['video_id'])}"})
    for v in vlist:
        if v["updated"]:
            act.append({"at": v["updated"], "who": "Productie", "kind": "video", "text": f"{v['title']}: {v['status_nl']}"})
    act += git_log()
    act.sort(key=lambda a: norm_time(a["at"]), reverse=True)

    evidence = {
        "2": niche()["name"] != "Nog niet gekozen",
        "3": any(v["status"] in ("rendered", "video_approved", "published") for v in vlist),
        "4": (ROOT / "ops" / "integrations" / "telegram.py").exists(),
        "6": any(v["status"] == "published" for v in vlist),
    }
    waiting = [v for v in vlist if v["status"] in ("rendered", "escalated")]
    rm = roadmap()
    for r in rm:
        r["done"] = r["done"] or evidence.get(r["step"], False)
    return {
        "generated": now.isoformat(),
        "has_db": db_path.exists(),
        "niche": niche(),
        "departments": depts,
        "videos": vlist,
        "waiting": waiting,
        "costs": {"today": round(var_today, 2), "month": round(month_total, 2), "variable_month": round(var_month, 2),
                  "by_service": {k: round(v, 2) for k, v in sorted(by_service.items(), key=lambda x: -x[1])},
                  "limit": MONTH_LIMIT, "stop": HARD_STOP, "measured": bool(db["costs"])},
        "goals": goals,
        "activity": act[:14],
        "roadmap": rm,
        "decisions": decisions()[-6:][::-1],
        "counts": {"staff": sum(1 for d in depts for s in d["staff"] if s["state"] != "gepland"),
                   "planned": sum(1 for d in depts for s in d["staff"] if s["state"] == "gepland"),
                   "depts": len(depts), "videos": len(vlist),
                   "steps_done": sum(1 for r in rm if r["done"]), "steps": len(rm)},
    }


def norm_time(s: str | None) -> str:
    """Zet '2026-12-09 15:00:00' (SQLite, UTC) en ISO-tijden om naar vergelijkbare ISO-tekst in UTC."""
    if not s:
        return ""
    try:
        t = dt.datetime.fromisoformat(str(s).replace("Z", "+00:00").replace(" ", "T"))
    except ValueError:
        return str(s)
    if t.tzinfo is None:
        t = t.replace(tzinfo=dt.timezone.utc)
    return t.astimezone(dt.timezone.utc).isoformat()


def render(data: dict, out: Path) -> Path:
    tpl = read(HERE / "template.html")
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(tpl.replace("/*__DATA__*/null", payload), encoding="utf-8")
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=ROOT / "data" / "dashboard" / "index.html")
    ap.add_argument("--extra", type=Path, action="append", default=[],
                    help="extra map met videomappen (bijv. proefvideo's)")
    ap.add_argument("--db", type=Path, default=ROOT / "data" / "state.db", help="SQLite-database van de pijplijn")
    ap.add_argument("--json", action="store_true", help="toon alleen de verzamelde gegevens")
    ap.add_argument("--open", action="store_true", help="open het dashboard na het bouwen")
    a = ap.parse_args()
    extra = a.extra + [Path(p) for p in os.environ.get("DASHBOARD_EXTRA", "").split(os.pathsep) if p]
    data = build(extra, a.db)
    for act in data["activity"]:
        act["at"] = norm_time(act["at"])
    if a.json:
        json.dump(data, sys.stdout, ensure_ascii=False, indent=1)
        return
    path = render(data, a.out)
    print(f"Dashboard bijgewerkt: {path}")
    if a.open:
        webbrowser.open(path.as_uri())


if __name__ == "__main__":
    main()
