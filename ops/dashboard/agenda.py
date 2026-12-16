"""Agenda: punten uit docs/AGENDA.md plus wat Jim via Telegram toevoegt (data/agenda.json).
Alleen standaard-Python; gebruikt door het dashboard en de Telegram-bot."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / "docs" / "AGENDA.md"
MONTHS = "jan feb mrt apr mei jun jul aug sep okt nov dec".split()
DAYS = "ma di wo do vr za zo".split()


def _store() -> Path:
    return Path(os.environ.get("AI_KANTOOR_DATA", ROOT / "data")) / "agenda.json"


def _read_store() -> dict:
    try:
        return json.loads(_store().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"items": [], "done": []}


def _write_store(data: dict) -> None:
    p = _store()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def _key(when: str, what: str) -> str:
    return hashlib.sha1(f"{when}|{what}".encode()).hexdigest()[:10]


def _date(when: str) -> dt.date | None:
    try:
        return dt.date.fromisoformat(when.strip())
    except ValueError:
        return None


def label(when: str) -> str:
    d = _date(when)
    return f"{DAYS[d.weekday()]} {d.day} {MONTHS[d.month - 1]}" if d else when


def load(include_done: bool = False, auto: dict[str, bool] | None = None) -> list[dict]:
    """Alle punten, gesorteerd: eerst op datum, daarna punten zonder datum.
    auto: wat het systeem zelf kan zien (bijv. {"clipkanaal": True}); een punt met die code in de kolom
    'Klaar als' wordt dan vanzelf afgevinkt en met datum bewaard, zodat het dashboard 'net afgerond' kan tonen."""
    items = []
    started = False
    for line in DOC.read_text(encoding="utf-8").splitlines() if DOC.exists() else []:
        cells = [c.strip() for c in line.strip().strip("|").split("|")] if line.strip().startswith("|") else None
        if not cells or len(cells) < 2:
            continue
        if cells[0].lower() == "wanneer":
            started = True
            continue
        if not started or set(cells[0]) <= set("-: "):
            continue
        cells += [""] * (5 - len(cells))
        items.append({"when": cells[0], "what": cells[1], "who": cells[2] or "Jim",
                      "done": cells[3].lower() == "klaar", "auto": cells[4], "source": "repo"})
    store = _read_store()
    items += [{**i, "source": "telegram"} for i in store.get("items", [])]
    done_at = store.setdefault("done_at", {})
    changed = False
    for n, i in enumerate(items):
        i["order"] = n
        i["key"] = _key(i["when"], i["what"])
        code = (i.get("auto") or "").strip().lower()
        if code and (auto or {}).get(code) and i["key"] not in store.setdefault("done", []):
            store["done"].append(i["key"])
            done_at[i["key"]] = dt.date.today().isoformat()
            changed = True
        i["done"] = i.get("done") or i["key"] in store.get("done", [])
        i["done_at"] = done_at.get(i["key"], "")
        i["label"] = label(i["when"])
        d = _date(i["when"])
        i["date"] = d.isoformat() if d else ""
        i["overdue"] = bool(d and d < dt.date.today() and not i["done"])
    if changed:
        try:
            _write_store(store)
        except OSError:
            pass  # alleen-lezen omgeving: dan volgende keer opnieuw
    items.sort(key=lambda i: (i["date"] == "", i["date"], i["order"]))
    return items if include_done else [i for i in items if not i["done"]]


def add(text: str) -> str:
    """'/agenda boekhouder bellen' of met optionele datum '/agenda 17-12 boekhouder bellen'."""
    text = text.strip()
    if not text:
        return listing()
    when = ""
    m = re.match(r"^(\d{1,2})[-/.](\d{1,2})(?:[-/.](\d{2,4}))?\s+(.+)$", text)
    if m:
        day, month, year, text = int(m[1]), int(m[2]), m[3], m[4]
        today = dt.date.today()
        y = int(year) + (2000 if year and len(year) == 2 else 0) if year else today.year
        try:
            d = dt.date(y, month, day)
        except ValueError:
            return "Die datum ken ik niet. Voorbeeld: /agenda 17-12 boekhouder bellen"
        if not year and d < today:
            d = d.replace(year=y + 1)
        when = d.isoformat()
    data = _read_store()
    data.setdefault("items", []).append({"when": when, "what": text, "who": "Jim"})
    _write_store(data)
    return f"☑️ Op je checklist gezet: {text}" + (f" ({label(when)})" if when else "")


def done(number: str) -> str:
    items = load()
    try:
        item = items[int(number) - 1]
    except (ValueError, IndexError):
        return "Welk nummer? Kijk met /agenda en typ bijvoorbeeld: /afgerond 2"
    data = _read_store()
    data.setdefault("done", []).append(item["key"])
    data.setdefault("done_at", {})[item["key"]] = dt.date.today().isoformat()
    _write_store(data)
    return f"✅ Afgevinkt: {item['what']}"


def recent(days: int = 7, items: list[dict] | None = None) -> list[dict]:
    """Punten die de laatste dagen zijn afgevinkt (door Jim of vanzelf), nieuwste eerst."""
    since = (dt.date.today() - dt.timedelta(days=days)).isoformat()
    items = load(include_done=True) if items is None else items
    return sorted([i for i in items if i["done"] and i.get("done_at", "") >= since], key=lambda i: i["done_at"], reverse=True)


def listing() -> str:
    items = load()
    if not items:
        return "☑️ Je checklist is leeg. Toevoegen: /agenda <wat je wilt uitzoeken>"
    lines = [f"{n}. {i['what']}" + (f" ({i['label']})" if i["when"] else "") + (f" – {i['who']}" if i["who"] != "Jim" else "")
             for n, i in enumerate(items, 1)]
    return ("☑️ Checklist\n" + "\n".join(lines) +
            "\n\nToevoegen: /agenda <punt>  (datum mag, hoeft niet: /agenda 17-12 <punt>)\nAfvinken: /afgerond <nummer>")
