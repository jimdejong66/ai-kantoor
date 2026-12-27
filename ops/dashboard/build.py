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
CLIP_MIN_PAYOUT_VIEWS = int(os.environ.get("CLIP_MIN_PAYOUT_VIEWS", "10000"))  # Content Rewards/Reach: pas uitbetaling vanaf 10k views per clip
try:  # dezelfde vaste kosten als de budgetstop (ops/workflows/costs.month_total_eur)
    sys.path.insert(0, str(ROOT))
    from ops.workflows.config import FIXED_MONTHLY_EUR as FIXED_MONTHLY
except Exception:  # dashboard blijft werken zonder de pijplijn
    FIXED_MONTHLY = {"claude_pro": 20.80, "elevenlabs_creator": 22.90, "hetzner_cpx12": 14.51}
WEEK_TARGET = {"long": 3, "shorts": 9}  # brain/COMPANY.md

# Volgorde van een video, docs/ARCHITECTURE.md
STATUSES = ["topic_selected", "script_final", "assets_done", "rendered", "awaiting_gate3",
            "video_approved", "published"]
DONE_RENDER = ("rendered", "awaiting_gate3", "video_approved", "published")
STATUS_NL = {
    "topic_selected": "Onderwerp gekozen (Gate 1)", "script_draft": "Script in de maak",
    "script_final": "Script klaar (Gate 2)", "assets_done": "Beelden en stem klaar", "rendered": "Video gemonteerd",
    "awaiting_gate3": "Wacht op jouw akkoord (Gate 3)", "video_approved": "Goedgekeurd door Jim",
    "published": "Ingepland op YouTube", "escalated": "Overgeslagen: haalde de fact-check niet", "rejected": "Afgekeurd",
    "failed": "Vastgelopen",
}
# Wie er aan de beurt is bij welke status
STATUS_WORKER = {
    "topic_selected": "scriptwriter", "script_draft": "fact-checker", "script_final": "visual-director",
    "assets_done": "video-editor", "rendered": "telegram-bot", "video_approved": "publisher",
}

SERVICE_NL = {"claude_pro": "Claude Pro", "anthropic": "Claude API", "elevenlabs": "ElevenLabs",
              "fal": "fal.ai beelden", "hetzner": "Server", "youtube": "YouTube", "clipping": "Claude API (clips)"}

# Namen in de tabel events -> medewerker op het dashboard
EVENT_AGENT = {"editor": "video-editor", "render-engine": "video-editor", "asset-producer": "visual-director"}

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
    {"id": "clipping", "name": "Clipping", "sub": "Campagnes · Clips · Views",
     "staff": [{"agent": "clip-scout", "label": "Clip-scout", "model": "claude-sonnet-5-5", "when": "ops/workflows/clipping.py",
                "desc": "Kiest de sterkste momenten uit campagnevideo's en schrijft per clip een eigen hook."},
               {"agent": "clip-subtitler", "label": "Ondertitelaar", "when": "ops/integrations/clipsource.py",
                "desc": "Schrijft gratis op de server uit wat er gezegd wordt, woord voor woord."},
               {"agent": "clip-editor", "label": "Knipper", "when": "ops/media_engine/clip.py",
                "desc": "Knipt 9:16-clips met grote ondertitels en de hook bovenin."},
               {"agent": "clip-counter", "label": "Clip-teller", "when": "ops/workflows/clipping.py",
                "desc": "Plaatst clips na Jims 🚀, telt de views en rekent de verwachte opbrengst uit."}]},
]
CLIP_AGENTS = ("clip-scout", "clip-subtitler", "clip-editor", "clip-counter")


# Welke productiestap (ops/workflows/context.py) door welke medewerker wordt gedaan
STEP_AGENT = {"research": ["researcher"], "deliberation": ["critic", "general-manager"],
              "script": ["scriptwriter"], "factcheck": ["fact-checker"], "analytics": ["analyst"],
              "clipping": ["clip-scout"]}
SKILL_NL = {
    "retention-script": "Schrijft een Engels long-form script (±1.800–2.000 woorden) dat kijkers vasthoudt, met 3 hooks voor shorts en een beeldplan.",
    "youtube-seo": "Maakt titels, beschrijving met bronnen, hoofdstukken en tags voor YouTube.",
    "fact-check": "Controleert elke bewering in het script tegen de bronnen en de huisregels, zonder zelf te herschrijven.",
    "cost-report": "Maakt het kosten- en budgetrapport tegen de grens van €100 per maand.",
    "clip-picker": "Kiest zelfstandige momenten van 20–59 s met een sterke eerste zin en schrijft per clip een eerlijke hook en titel. Leert van de views van eerdere clips.",
}
NOTE_NL = {
    "visual-director": "Geen eigen skill: het beeldplan komt mee uit de skill retention-script; daarna maakt code de beelden, kaarten en grafieken.",
    "general-manager": "Geen eigen skill: weegt de oordelen van criticus en fact-checker volgens de overleg-SOP en besluit.",
    "critic": "Geen eigen skill: beoordeelt onderwerpen en scripts volgens de overleg-SOP.",
    "researcher": "Geen eigen skill: zoekt onderwerpen en bronnen volgens de research-SOP.",
}
# Medewerkers die een programma zijn (geen AI met skills): wat ze gebruiken
PROGRAM_NL = {
    "telegram-bot": "Telegram-bot (ops/bot.py)", "publisher": "YouTube-koppeling (ops/integrations/youtube.py)",
    "image-maker": "fal.ai (ops/integrations/fal.py)", "voice-artist": "ElevenLabs (ops/integrations/elevenlabs.py)",
    "video-editor": "FFmpeg (ops/media_engine)",
    "clip-subtitler": "faster-whisper, gratis spraak-naar-tekst (ops/integrations/clipsource.py)",
    "clip-editor": "FFmpeg (ops/media_engine/clip.py)",
    "clip-counter": "Telegram-knoppen + YouTube-koppeling van het clipkanaal (ops/workflows/clipping.py)",
}


def agent_skills() -> dict[str, dict]:
    """Per medewerker: skills en Second Brain-bestanden die het kantoor in productie meegeeft."""
    try:
        from ops.workflows.context import STEP_FILES, STEP_SKILLS
    except Exception:
        STEP_FILES, STEP_SKILLS = {}, {}
    descs = {}
    for f in sorted((ROOT / ".claude" / "skills").glob("*/SKILL.md")):
        m = re.search(r"^description:\s*(.*)$", read(f), re.M)
        descs[f.parent.name] = m.group(1).strip() if m else ""
    out: dict[str, dict] = {}
    for step, agents_ in STEP_AGENT.items():
        for a in agents_:
            o = out.setdefault(a, {"skills": [], "knowledge": []})
            for sk in STEP_SKILLS.get(step, []):
                if sk not in [x["name"] for x in o["skills"]]:
                    o["skills"].append({"name": sk, "desc": SKILL_NL.get(sk) or descs.get(sk, "")})
            for kf in STEP_FILES.get(step, []):
                if kf not in o["knowledge"]:
                    o["knowledge"].append(kf)
    return out


def lesson_books(folder: Path) -> dict[str, dict]:
    """Lessenboekjes uit de wekelijkse trainingsronde (data/lessons/<medewerker>.json)."""
    out = {}
    for f in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        try:
            b = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        out[f.stem] = {"trained": b.get("trained"),
                       "lessons": [{"nl": l.get("nl") or l.get("text", ""), "since": l.get("since", "")}
                                   for l in b.get("lessons", [])]}
    return out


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
    out = []
    for r in rows:
        if len(r) < 3:
            continue
        num = re.match(r"\d+", r[0])
        out.append({"step": num.group(0) if num else re.sub(r"[✓◐]", "", r[0]).strip(),
                    "what": re.split(r":|\(", clean(r[1]))[0].strip()[:90],
                    "done": "✓" in r[0], "half": "◐" in r[0],
                    "eta": clean(r[3]) if len(r) >= 4 and clean(r[3]).lower() != "klaar" else ""})
    return out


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
        return {"videos": [], "costs": [], "decisions": [], "approvals": [], "clips": [], "events": [], "topics": [],
                "clip_campaigns": [], "clip_items": [], "clip_sources": [], "renders": []}
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    data = {
        "videos": db_rows(con, "SELECT * FROM videos"),
        "costs": db_rows(con, "SELECT * FROM costs ORDER BY at"),
        "decisions": db_rows(con, "SELECT id, video_id, gate, decision, rationale, decided_at FROM ai_decisions"),
        "approvals": db_rows(con, "SELECT video_id, decision, note, decided_at FROM approvals"),
        "clips": db_rows(con, "SELECT video_id FROM clips"),
        "events": db_rows(con, "SELECT at, agent, video_id, message FROM events ORDER BY at DESC, id DESC LIMIT 300"),
        "renders": db_rows(con, "SELECT at, video_id FROM events WHERE agent = 'editor' AND message LIKE 'hoofdvideo klaar%' "
                                "AND at >= datetime('now', '-8 days')"),
        "topics": db_rows(con, "SELECT title FROM topics WHERE used = 0"),
        "clip_campaigns": db_rows(con, "SELECT * FROM clip_campaigns ORDER BY id"),
        "clip_items": db_rows(con, "SELECT * FROM clip_items"),  # incl. tt_views, ig_url, tt_publish_id (later kolommen)
        "clip_sources": db_rows(con, "SELECT id, campaign_id, status, error FROM clip_sources"),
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


def reached_stage(video_id: str, extra: list[Path]) -> str:
    """Laatste stap waarvan de bestanden er zijn (zelfde regels als ops/run.py retry)."""
    for base in [ROOT / "data", *extra]:
        f = base / video_id
        if (f / "final" / "main.mp4").exists():
            return "rendered"
        if (f / "visuals.json").exists():
            return "assets_done"
        if (f / "metadata.json").exists():
            return "script_final"
    return "topic_selected"


def upload_waiting() -> bool:
    f = ROOT / "data" / "youtube_upload_wait"
    try:
        return dt.datetime.now(dt.timezone.utc) < dt.datetime.fromisoformat(f.read_text().strip())
    except (OSError, ValueError):
        return False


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
        st = v.get("status") or "topic_selected"
        idx = STATUSES.index(st) if st in STATUSES else (0 if st == "script_draft" else -1)
        label = STATUS_NL.get(st, st)
        if st == "failed":  # toon hoe ver hij kwam, zoals /opnieuw dat ook bepaalt
            reached = reached_stage(v["id"], extra)
            idx = STATUSES.index(reached)
            label = f"Vastgelopen na: {STATUS_NL[reached].lower()} · /opnieuw in Telegram"
        elif st == "rendered" and upload_waiting():
            label = "Klaar, wacht op YouTube-uploadlimiet"
        vlist.append({"id": v["id"], "title": v.get("title") or v["id"], "status": st,
                      "status_nl": label, "pct": round(100 * (idx + 1) / len(STATUSES)) if idx >= 0 else 0,
                      "updated": v.get("updated_at"), "publish_at": v.get("publish_at"), "clips": clip_count.get(v["id"], 0),
                      "words": v.get("words"), "rounds": v.get("rounds"), "hooks": v.get("hooks")})
    vlist.sort(key=lambda v: v["updated"] or "", reverse=True)

    # Wie is aan het werk
    busy = {}
    for v in vlist:
        w = STATUS_WORKER.get(v["status"])
        if w and w not in busy:
            busy[w] = v["title"]

    for e in db["events"]:  # clip-afdeling: wie de laatste 20 minuten iets deed
        if e["agent"] in CLIP_AGENTS and e["agent"] not in busy and norm_time(e["at"]) >= (now - dt.timedelta(minutes=20)).isoformat():
            busy[e["agent"]] = e["message"]

    depts = []
    skillmap = agent_skills()
    books = lesson_books(db_path.parent / "lessons")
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
                          "desc": s.get("desc") or info.get("desc", ""), "model": info.get("model", "") or s.get("model", ""),
                          "skills": skillmap.get(s["agent"], {}).get("skills", []),
                          "knowledge": skillmap.get(s["agent"], {}).get("knowledge", []),
                          "program": PROGRAM_NL.get(s["agent"], ""), "note": NOTE_NL.get(s["agent"], ""),
                          "lessons": books.get(s["agent"], {}).get("lessons", []),
                          "trained": books.get(s["agent"], {}).get("trained")})
        depts.append({"name": d["name"], "sub": d["sub"], "staff": staff})

    # Kosten: per budgetmaand (21e t/m 20e), dezelfde regel als de €90-stop in ops/workflows/costs.py
    period = budget_period(now)
    in_period = lambda c: period["start"] <= norm_db(c["at"]) < period["end"]
    today = now.strftime("%Y-%m-%d")
    var_month = sum(c["cost_eur_incl_vat"] for c in db["costs"] if in_period(c))
    var_today = sum(c["cost_eur_incl_vat"] for c in db["costs"] if str(c["at"]).startswith(today))
    by_service = {}
    for c in db["costs"]:
        if in_period(c):
            by_service[c["service"]] = by_service.get(c["service"], 0) + c["cost_eur_incl_vat"]
    for k, v in FIXED_MONTHLY.items():
        if k not in by_service:
            by_service[k] = v
    month_total = sum(by_service.values())
    buf = buffer(db["costs"], now)
    stop_eur = min(MONTH_LIMIT, HARD_STOP + max(0.0, buf["eur"]))  # zelfde regel als costs.hard_stop_eur

    # Weekdoelen: wat er deze week (vanaf maandag 00:00 Nederlandse tijd) echt online kwam of af is.
    # Eén bron per cijfer: 'online' komt uit publish_at (zelfde regel als de productielijn), 'gemonteerd' uit
    # het editor-event, shorts uit youtube.json van de video's die deze week online gaan.
    week_start = week_start_utc(now)
    week_end = week_start_utc(now + dt.timedelta(days=7))
    nowdb = norm_db(now.isoformat())
    this_week = [v for v in vlist if v["status"] in ("video_approved", "published")
                 and week_start <= norm_db(v.get("publish_at")) < week_end]
    online_week = sum(1 for v in this_week if norm_db(v.get("publish_at")) <= nowdb)
    shorts_week = sum(uploaded_shorts(v["id"], extra) for v in this_week)
    rendered_week = {e["video_id"] for e in db.get("renders", []) if e.get("video_id") and norm_db(e["at"]) >= week_start}
    stock = pipeline(vlist, now)["stock"]
    goals = [
        {"text": f"{WEEK_TARGET['long']} video's online", "have": online_week, "need": WEEK_TARGET["long"],
         "hint": "lange video's met publicatiedatum deze week, al openbaar"},
        {"text": f"{WEEK_TARGET['shorts']} shorts ingepland", "have": shorts_week, "need": WEEK_TARGET["shorts"],
         "hint": "shorts op YouTube gezet bij de video's van deze week"},
        {"text": f"{WEEK_TARGET['long']} nieuwe video's gemonteerd", "have": len(rendered_week), "need": WEEK_TARGET["long"],
         "hint": "hoofdvideo deze week klaar gemaakt"},
        {"text": "Altijd 1 video op voorraad", "have": min(stock, 1), "need": 1,
         "hint": "goedgekeurd en ingepland, nog niet openbaar"},
    ]

    # Live activiteit
    titles = {v["id"]: v["title"] for v in vlist}
    act = []
    labels = {s["agent"]: s["label"] for d in DEPARTMENTS for s in d["staff"]}
    for e in db["events"]:
        who = EVENT_AGENT.get(e["agent"], e["agent"])
        act.append({"at": e["at"], "who": labels.get(who, e["agent"]), "kind": "event",
                    "text": e["message"] + (f" ({titles[e['video_id']]})" if e.get("video_id") in titles else "")})
    for d in ([] if db["events"] else db["decisions"]):  # events bevat de besluiten al
        gate = {"niche": "Niche", "1": "Gate 1", "2": "Gate 2"}.get(str(d["gate"]), str(d["gate"]))
        act.append({"at": d["decided_at"], "who": "General Manager", "kind": "decision",
                    "text": f"{gate}: {d['decision']}"})
    grouped: dict[tuple, dict] = {}
    for c in db["costs"]:
        key = (str(c["at"])[:13], c["service"], c.get("video_id"))  # per uur, dienst en video
        g = grouped.setdefault(key, {"at": c["at"], "sum": 0.0, "n": 0})
        g["at"], g["sum"], g["n"] = max(g["at"], c["at"]), g["sum"] + c["cost_eur_incl_vat"], g["n"] + 1
    for (_, service, vid), g in grouped.items():
        if g["sum"] <= 0:
            continue  # gratis proefdraai of nulregel: geen ruis in de feed
        act.append({"at": g["at"], "who": SERVICE_NL.get(service, service), "kind": "cost",
                    "text": f"€{g['sum']:.2f}".replace(".", ",") + (f" ({g['n']}×)" if g["n"] > 1 else "")
                    + (f" voor {titles.get(vid, vid)}" if vid else "")})
    for a in db["approvals"]:
        act.append({"at": a["decided_at"], "who": "Jim", "kind": "approval",
                    "text": f"{a['decision']}: {titles.get(a['video_id'], a['video_id'])}"})
    for v in vlist:
        if v["updated"] and not db["events"]:
            act.append({"at": v["updated"], "who": "Productie", "kind": "video", "text": f"{v['title']}: {v['status_nl']}"})
    act += git_log()
    act.sort(key=lambda a: norm_time(a["at"]), reverse=True)

    waiting = [v for v in vlist if v["status"] == "awaiting_gate3"]
    clips = clip_summary(db, now)
    ag = agenda_items({"clipkanaal": bool(clips.get("channel_linked")), "campagne": bool(db["clip_campaigns"]),
                       "voorraad": stock > 0, "tegoed": credit_known()})  # escalated = team slaat het over, niets voor Jim
    rm = roadmap()
    views = view_items(db_path)
    return {
        "generated": now.isoformat(),
        "has_db": db_path.exists(),
        "niche": niche(),
        "departments": depts,
        "videos": vlist,
        "waiting": waiting,
        "costs": {"today": round(var_today, 2), "month": round(month_total, 2), "variable_month": round(var_month, 2),
                  "by_service": {k: round(v, 2) for k, v in sorted(by_service.items(), key=lambda x: -x[1])},
                  "limit": MONTH_LIMIT, "stop": stop_eur, "measured": bool(db["costs"]),
                  "fixed": round(sum(FIXED_MONTHLY.values()), 2), "daily": daily_costs(db["costs"], now),
                  "period": {"first": period["first"].isoformat(), "last": period["last"].isoformat(),
                             "days": (period["last"] - period["first"]).days + 1},
                  "buffer": buf},
        "goals": goals,
        "agenda": ag["open"],
        "agenda_done": ag["recent"],
        "clipping": clips,
        "api": api_breakdown(db["costs"], db["videos"], now),
        "credits": credit_items(db["costs"], month_total, stop_eur),
        "alerts": alerts(db),
        "views": views,
        "growth": growth_items(views.get("rows", [])),
        "pipeline": pipeline(vlist, now),
        "emberfall": emberfall_items(),
        "oddworlds": oddworlds_status(),
        "topics": [t["title"] for t in db["topics"]][:5],
        "activity": act[:14],
        "roadmap": rm,
        "decisions": decisions()[-6:][::-1],
        "counts": {"staff": sum(1 for d in depts for s in d["staff"] if s["state"] != "gepland"),
                   "planned": sum(1 for d in depts for s in d["staff"] if s["state"] == "gepland"),
                   "depts": len(depts), "videos": len(vlist),
                   "events_today": sum(1 for e in db["events"] if norm_time(e["at"]).startswith(today)),
                   "steps_done": sum(1 for r in rm if r["done"]), "steps": len(rm)},
    }


def clip_summary(db: dict, now: dt.datetime) -> dict:
    """Clip-afdeling in één oogopslag (zelfde rekenregels als ops/workflows/clipping.summary)."""
    try:
        from ops.workflows.config import (CLIP_MONTHLY_CAP_EUR, CLIP_PLATFORM_FEE, CLIP_TEST_DAYS, CLIPS_PER_DAY, DATA,
                                          USD_TO_EUR, YOUTUBE_CLIPS_TOKEN_FILE)
    except Exception:
        CLIP_MONTHLY_CAP_EUR, CLIP_PLATFORM_FEE, CLIP_TEST_DAYS, CLIPS_PER_DAY, USD_TO_EUR = 5.0, 0.10, 34, 3, 0.86
        DATA, YOUTUBE_CLIPS_TOKEN_FILE = ROOT / "data", str(ROOT / "secrets" / "youtube_clips_token.json")
    camps, items = db["clip_campaigns"], db["clip_items"]
    cpm = {c["id"]: c["cpm_usd"] for c in camps}
    active = {c["id"] for c in camps if c["active"]}
    online = [i for i in items if i["status"] in ("posted", "submitted")]
    first = min((norm_time(i["posted_at"]) for i in online if i["posted_at"]), default="")
    day = (now - dt.datetime.fromisoformat(first)).days + 1 if first else 0
    period = budget_period(now)  # clip-limiet per budgetmaand, net als costs.month_service_eur
    cost = sum(c["cost_eur_incl_vat"] for c in db["costs"]
               if c["service"] == "clipping" and period["start"] <= norm_db(c["at"]) < period["end"])
    try:
        state = json.loads((Path(DATA) / "clip_state.json").read_text())
    except (OSError, ValueError):
        state = {}
    token = Path(YOUTUBE_CLIPS_TOKEN_FILE)
    try:
        from ops.workflows.config import clipping_on
        off = not clipping_on()  # /clipdrop uit: nothing to decide for Jim, the numbers stay visible
    except Exception:
        off = False

    # Per clip per platform: YouTube (views) en TikTok (tt_views). Instagram-views per clip zijn niet leesbaar.
    def per_platform(i: dict) -> list[int]:
        return [i.get("views") or 0, i.get("tt_views") or 0]

    def total(i: dict) -> int:
        return sum(per_platform(i))

    # Uitbetaling pas vanaf CLIP_MIN_PAYOUT_VIEWS per clip per platform (Content Rewards/Reach: 10.000).
    earned = sum(v / 1000 * cpm.get(i["campaign_id"], 1) * (1 - CLIP_PLATFORM_FEE) * USD_TO_EUR
                 for i in online for v in per_platform(i) if v >= CLIP_MIN_PAYOUT_VIEWS)
    paying = sum(1 for i in online for v in per_platform(i) if v >= CLIP_MIN_PAYOUT_VIEWS)
    best = max((v for i in online for v in per_platform(i)), default=0)

    # Content Rewards telt elke plek apart: 1 clip op YouTube + TikTok + Instagram = 3 inzendingen.
    def places(i: dict) -> int:
        return sum(1 for k in ("youtube_id", "tt_publish_id", "ig_url") if i.get(k))
    sub = [i for i in online if i["status"] == "submitted"]

    def failed(cid: int) -> int:
        """Mislukte bronvideo's die nog aandacht vragen: alleen bij een lopende campagne en zonder latere geslaagde bron."""
        if cid not in active:
            return 0
        srcs = [s for s in db["clip_sources"] if s["campaign_id"] == cid]
        last_ok = max((s["id"] for s in srcs if s["status"] == "done"), default=0)
        return sum(1 for s in srcs if s["status"] == "failed" and s["id"] > last_ok)

    today = now.strftime("%Y-%m-%d")
    return {
        "campaigns": [{"id": c["id"], "name": c["name"], "cpm": c["cpm_usd"], "active": bool(c["active"]),
                       "clips": sum(1 for i in online if i["campaign_id"] == c["id"]),
                       "views": sum(total(i) for i in online if i["campaign_id"] == c["id"]),
                       "failed": failed(c["id"])}
                      for c in camps],
        "off": off, "waiting": 0 if off else sum(1 for i in items if i["status"] == "awaiting_jim"),
        "planned": sum(1 for i in items if i["status"] == "planned" and i["campaign_id"] in active),
        "posted": len(online), "submitted": len(sub), "submissions": sum(places(i) for i in sub),
        # zelfde telling als het dagmaximum van de bot (clipping.offered_today): alleen lopende campagnes
        "today": sum(1 for i in items if i["campaign_id"] in active and norm_time(i["rendered_at"]).startswith(today)),
        "per_day": CLIPS_PER_DAY,
        "views": sum(total(i) for i in online),
        "expected_eur": round(earned, 2), "paying": paying, "best": best, "min_views": CLIP_MIN_PAYOUT_VIEWS,
        "cost_eur": round(cost, 2), "cap_eur": CLIP_MONTHLY_CAP_EUR,
        "test_day": min(day, CLIP_TEST_DAYS), "test_days": CLIP_TEST_DAYS, "paused": bool(state.get("paused")),
        "channel_linked": token.exists(),
        "top": sorted([{"hook": i["hook"] or i["title"], "views": total(i)} for i in online], key=lambda x: -x["views"])[:3],
    }


ROLE_NL = {  # wie de Claude API aanroept (eerste woord van costs.units, zie llm.ask)
    "researcher-topics": "Onderwerpen zoeken (web)", "critic-topics": "Onderwerpen beoordelen",
    "researcher-sources": "Bronnen zoeken (web)", "scriptwriter": "Script schrijven", "scriptwriter-revise": "Script herschrijven",
    "fact-checker": "Fact-check", "critic-script": "Script beoordelen", "seo": "Titel en beschrijving",
    "clip-scout": "Clipmomenten kiezen", "analyst": "Weekrapport", "general-manager-training": "Trainingsronde",
}


def api_breakdown(costs: list[dict], videos: list[dict], now: dt.datetime, days: int = 7) -> dict:
    """Waar het Claude API-geld de laatste dagen heen ging, per taak, en hoeveel naar scripts die het niet haalden."""
    since = (now - dt.timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
    skipped = {v["id"] for v in videos if v.get("status") in ("escalated", "rejected")}
    by, wasted, total, n = {}, 0.0, 0.0, 0
    for c in costs:
        if c["service"] not in ("anthropic", "clipping") or norm_db(c["at"]) < since:
            continue
        eur = c["cost_eur_incl_vat"] or 0
        role = (c.get("units") or "?").split(" ")[0]
        if role == "mock" or eur <= 0:
            continue
        b = by.setdefault(ROLE_NL.get(role, role), {"eur": 0.0, "n": 0})
        b["eur"] += eur
        b["n"] += 1
        total += eur
        n += 1
        if c.get("video_id") in skipped:
            wasted += eur
    rows = sorted(({"name": k, "eur": round(v["eur"], 2), "n": v["n"]} for k, v in by.items()), key=lambda r: -r["eur"])
    return {"days": days, "total": round(total, 2), "per_day": round(total / days, 2), "calls": n,
            "wasted": round(wasted, 2), "rows": rows}


def credit_items(costs: list[dict], month_total: float, stop: float) -> list[dict]:
    try:
        sys.path.insert(0, str(HERE))
        import credits
        return credits.load(costs, month_total, stop)
    except Exception as e:  # tegoed mag het dashboard nooit breken
        print(f"Tegoed niet geladen: {e}", file=sys.stderr)
        return []


def week_start_utc(now: dt.datetime) -> str:
    """Maandag 00:00 in Nederland, als UTC-tekst zoals SQLite tijden opslaat ('YYYY-MM-DD HH:MM:SS')."""
    try:
        from zoneinfo import ZoneInfo
        nl = now.astimezone(ZoneInfo("Europe/Amsterdam"))
    except Exception:
        nl = now.astimezone(dt.timezone(dt.timedelta(hours=1)))
    monday = (nl - dt.timedelta(days=nl.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    return monday.astimezone(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def norm_db(s) -> str:
    """SQLite-tijd of ISO-tijd -> 'YYYY-MM-DD HH:MM:SS' (UTC) om te vergelijken."""
    return str(s or "").replace("T", " ")[:19]


def emberfall_items() -> dict | None:
    """Emberfall-serie (Jim 16 dec 2026): per deel waar het staat + of YouTube/TikTok gekoppeld zijn."""
    try:
        sys.path.insert(0, str(ROOT))
        from ops.workflows import emberfall
        return emberfall.overview()
    except Exception as e:
        print(f"Emberfall-blok niet gemaakt: {e}", file=sys.stderr)
        return None


def oddworlds_status() -> dict | None:
    """Rare-werelden-proef (Jim 27 dec): data/oddworlds/running.json bestaat zolang een proef loopt.
    Ouder dan 60 min = vastgelopen of afgebroken, dan niet meer als 'bezig' tonen."""
    try:
        sys.path.insert(0, str(ROOT))
        from ops.workflows import config
        f = config.DATA / "oddworlds" / "running.json"
        info = json.loads(f.read_text())
        age = dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(info["since"])
        return info if age < dt.timedelta(minutes=60) else None
    except (OSError, ValueError, KeyError, ImportError):
        return None


# Productielijn: welke stap, in gewone woorden (zelfde volgorde als STATUSES)
PIPE_STAGES = [("Onderwerp", ("topic_selected", "script_draft")), ("Script", ("script_final",)),
               ("Beelden + stem", ("assets_done",)), ("Gemonteerd", ("rendered",)),
               ("Wacht op jou", ("awaiting_gate3",)), ("Op voorraad", ()), ("Online", ())]


def pipeline(vlist: list[dict], now: dt.datetime) -> dict:
    """Aantal video's per stap van de productielijn, met titels; 'Op voorraad' = goedgekeurd maar nog niet openbaar."""
    stages = {name: [] for name, _ in PIPE_STAGES}
    nowiso = now.isoformat()
    for v in vlist:
        st = v["status"]
        if st in ("video_approved", "published"):
            pub = norm_time(v.get("publish_at"))
            stages["Op voorraad" if st == "video_approved" or (pub and pub > nowiso) else "Online"].append(v["title"])
            continue
        for name, sts in PIPE_STAGES:
            if st in sts:
                stages[name].append(v["title"])
    paused = not (Path(os.environ.get("AI_KANTOOR_DATA", ROOT / "data")) / "mob_active").exists()  # config.mob_paused
    return {"paused": paused,
            "stages": [{"name": n, "titles": stages[n], "jim": n == "Wacht op jou"} for n, _ in PIPE_STAGES],
            "failed": [v["title"] for v in vlist if v["status"] == "failed"],
            "stock": len(stages["Op voorraad"])}


def alerts(db: dict) -> list[dict]:
    """Dingen die Jim meteen moet zien. Nu: Claude API-tegoed op (fout van Anthropic, daarna geen gelukte API-call meer)."""
    out = []
    empty = [e for e in db["events"] if "credit balance is too low" in str(e.get("message", "")).lower()]
    if empty:
        last = max(norm_db(e["at"]) for e in empty)
        paid_after = any(c["service"] == "anthropic" and norm_db(c["at"]) > last for c in db["costs"])
        if not paid_after:
            out.append({"kind": "anthropic_empty", "text": "Claude API-tegoed is op: video's lopen vast.",
                        "action": "Waardeer op via console.anthropic.com/settings/billing en stuur daarna /opnieuw in Telegram.",
                        "url": "https://console.anthropic.com/settings/billing", "since": last})
    if not out:
        try:
            from ops.workflows import apicredit
            st = apicredit.status(db["costs"])
            if apicredit.low(st):
                out.append({"kind": "anthropic_low", "text": f"Claude API-tegoed bijna op: nog ± ${st['usd']:.2f}, {apicredit.summary(st)}.",
                            "action": "Waardeer op en stuur daarna /tegoed <nieuw saldo> in Telegram.",
                            "url": apicredit.BILLING_URL, "since": None})
        except Exception as e:
            print(f"Tegoedvoorspelling mislukt: {e}", file=sys.stderr)
    return out


def budget_period(now: dt.datetime) -> dict:
    """Budgetmaand van de 21e t/m de 20e (ops/workflows/config.budget_period)."""
    try:
        from ops.workflows.config import budget_period as bp
        return bp(now)
    except Exception:  # dashboard blijft werken zonder de pijplijn
        d = now.date() if now.day >= 21 else (now.replace(day=1) - dt.timedelta(days=1)).date()
        first = d.replace(day=21)
        nxt = (first.replace(day=28) + dt.timedelta(days=4)).replace(day=21)
        return {"start": f"{first} 00:00:00", "end": f"{nxt} 00:00:00", "first": first, "last": nxt - dt.timedelta(days=1)}


def buffer(costs: list[dict], now: dt.datetime) -> dict:
    try:
        from ops.workflows.costs import buffer_eur
        return buffer_eur(costs, now)
    except Exception as e:
        print(f"Buffer niet berekend: {e}", file=sys.stderr)
        return {"eur": 0.0, "months": []}


def daily_costs(costs: list[dict], now: dt.datetime) -> list[float]:
    """Wat er deze budgetmaand t/m elke dag is uitgegeven: vaste kosten op dag 1, daarna het gemeten gebruik erbij."""
    p = budget_period(now)
    first = dt.datetime.fromisoformat(p["start"]).replace(tzinfo=dt.timezone.utc)
    n = int((now - first).total_seconds() // 86400) + 1
    per_day = [0.0] * max(1, n)
    for c in costs:
        at = norm_db(c["at"])
        if p["start"] <= at < p["end"]:
            try:
                i = int((dt.datetime.fromisoformat(at).replace(tzinfo=dt.timezone.utc) - first).total_seconds() // 86400)
                per_day[min(len(per_day) - 1, max(0, i))] += c["cost_eur_incl_vat"]
            except ValueError:
                pass
    out, total = [], sum(FIXED_MONTHLY.values())
    for v in per_day:
        total += v
        out.append(round(total, 2))
    return out


def growth_items(view_rows: list[dict]) -> dict:
    try:
        sys.path.insert(0, str(HERE))
        import growth
        return growth.load(view_rows)
    except Exception as e:  # groeicijfers mogen het dashboard nooit breken
        print(f"Groeicijfers niet geladen: {e}", file=sys.stderr)
        return {"dates": [], "series": [], "ypp": None, "notes": [], "error": str(e)[:150]}


def view_items(db_path: Path) -> dict:
    try:
        sys.path.insert(0, str(HERE))
        import views
        return views.load(db_path)
    except Exception as e:  # weergaven mogen het dashboard nooit breken
        print(f"Weergaven niet geladen: {e}", file=sys.stderr)
        return {"rows": [], "at": None, "error": str(e)[:150]}


def agenda_items(auto: dict[str, bool]) -> dict:
    """Open punten plus wat de laatste 7 dagen is afgevinkt; punten met een 'Klaar als'-code vinken zichzelf af."""
    try:
        sys.path.insert(0, str(HERE))
        import agenda
        items = agenda.load(include_done=True, auto=auto)
        return {"open": [i for i in items if not i["done"]], "recent": agenda.recent(items=items)}
    except Exception as e:  # agenda mag het dashboard nooit breken
        print(f"Agenda niet geladen: {e}", file=sys.stderr)
        return {"open": [], "recent": []}


def credit_known() -> bool:
    """Heeft Jim het Claude API-saldo al eens doorgegeven met /tegoed?"""
    try:
        from ops.workflows import apicredit
        return apicredit._file().exists()
    except Exception:
        return False


def uploaded_shorts(video_id: str, extra: list[Path]) -> int:
    """Aantal shorts dat bij deze video al op YouTube staat (data/<id>/final/youtube.json)."""
    for d in [ROOT / "data", *extra]:
        try:
            return len(json.loads((d / video_id / "final" / "youtube.json").read_text()).get("shorts") or [])
        except (OSError, ValueError, AttributeError):
            continue
    return 0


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
    html = tpl.replace("/*__DATA__*/null", payload).replace("<!--__OFFICE3D__-->", read(HERE / "office3d.html"))
    out.write_text(html, encoding="utf-8")
    return out


def screenshot(html: Path, png: Path, width: int = 1600, static: Path | None = None) -> bool:
    """Maakt een afbeelding van het dashboard (voor Telegram). Werkt alleen als Playwright + Chromium er zijn.
    Met `static` ook een kopie zonder JavaScript, die ook in voorbeeldvensters (Telegram, Quick Look) goed toont."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return False
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.environ.get("DASHBOARD_CHROMIUM") or None)
            page = browser.new_page(viewport={"width": width, "height": 1000}, device_scale_factor=1)
            page.goto(html.resolve().as_uri() + "#cijfers")  # foto = cijfers, niet het 3D-kantoor
            page.wait_for_timeout(1500)  # lettertypen laden
            page.evaluate("document.querySelectorAll('#layBtn,#addBtn,#addMenu,.cx,#k3d,#k3dBack').forEach(e => e.remove())")  # slepen/weghalen kan niet in een foto/kopie
            png.parent.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(png), full_page=True)
            if static:
                page.evaluate("document.querySelectorAll('script').forEach(s => s.remove())")
                static.write_text(page.content(), encoding="utf-8")
            browser.close()
        return True
    except Exception as e:  # geen browser geïnstalleerd e.d.: dashboard zelf blijft werken
        print(f"Geen afbeelding gemaakt: {e}", file=sys.stderr)
        return False


def summary(data: dict) -> str:
    """Korte tekst in gewoon Nederlands voor Telegram."""
    busy = [f"{s['label']} ({s['task'][:40]})" for d in data["departments"] for s in d["staff"] if s["state"] == "bezig"]
    lines = ["🏢 AI-kantoor",
             "Aan de beurt: " + (", ".join(busy) if busy else "niemand, het team wacht op de volgende ronde"),
             f"Kosten deze maand: €{data['costs']['month']:.2f} van €{data['costs']['stop']:.0f}".replace(".", ",", 1)]
    if data["waiting"]:
        lines.append("Wacht op jou: " + ", ".join(v["title"][:40] for v in data["waiting"]))
    k = data.get("clipping") or {}
    if k.get("campaigns"):
        views, money = f"{k['views']:,}".replace(",", "."), f"{k['expected_eur']:.2f}".replace(".", ",")
        lines.append(f"Clips: {k['posted']} online, {views} views (YouTube+TikTok), verdiend €{money}"
                     + (f" · {k['waiting']} wachten op jou" if k["waiting"] else ""))
    if data["activity"]:
        a = data["activity"][0]
        lines.append(f"Laatst: {a['who']} – {a['text'][:80]}")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=ROOT / "data" / "dashboard" / "index.html")
    ap.add_argument("--extra", type=Path, action="append", default=[],
                    help="extra map met videomappen (bijv. proefvideo's)")
    ap.add_argument("--db", type=Path, default=ROOT / "data" / "state.db", help="SQLite-database van de pijplijn")
    ap.add_argument("--json", action="store_true", help="toon alleen de verzamelde gegevens")
    ap.add_argument("--open", action="store_true", help="open het dashboard na het bouwen")
    ap.add_argument("--live", action="store_true", help="webpagina op de server: herlaadt zichzelf elke 5 minuten")
    ap.add_argument("--png", type=Path, help="maak ook een afbeelding (vereist Playwright + Chromium)")
    a = ap.parse_args()
    extra = a.extra + [Path(p) for p in os.environ.get("DASHBOARD_EXTRA", "").split(os.pathsep) if p]
    data = build(extra, a.db)
    data["live"] = a.live
    for act in data["activity"]:
        act["at"] = norm_time(act["at"])
    if a.json:
        json.dump(data, sys.stdout, ensure_ascii=False, indent=1)
        return
    path = render(data, a.out)
    print(f"Dashboard bijgewerkt: {path}")
    if a.png and screenshot(path, a.png):
        print(f"Afbeelding: {a.png}")
    if a.open:
        webbrowser.open(path.as_uri())


if __name__ == "__main__":
    main()
