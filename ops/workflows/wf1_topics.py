"""Workflow 1 — Research & Ideation with Gate 1 decided by AI deliberation."""
import json

from . import config, db, deliberation, llm
from .context import prompt


def run(n: int = 5) -> list[str]:
    with db.connect() as con:
        done = [r[0] for r in con.execute("SELECT title FROM topics UNION SELECT title FROM videos")]
    options = llm.ask_json("researcher-topics", "research", prompt("topics", n=n, done=json.dumps(done)),
                           model=config.MODEL_WRITER, web=True, max_tokens=8000, estimate_eur=0.40)
    db.event("researcher", f"{len(options)} onderwerpen voorgesteld")
    critic = llm.ask_json("critic-topics", "deliberation", prompt("critic_topics", options=json.dumps(options, indent=1)),
                          model=config.MODEL_WRITER, estimate_eur=0.08)
    ranked = deliberation.rank_topics(critic["scores"])
    chosen_titles = {s["title"] for s in ranked[: config.VIDEOS_PER_WEEK]}
    chosen = [o for o in options if o["title"] in chosen_titles]
    best = {s["title"]: s.get("best_title") for s in ranked}
    for o in chosen:  # the critic's best title goes first, so script and SEO build on it
        bt = best.get(o["title"])
        if bt:
            o["titles"] = [bt] + [t for t in o.get("titles", []) if t != bt]
    rationale = "; ".join(f"{s['title']} {s['total']}/30, verpakking {s.get('packaging', '?')}/5" for s in ranked) or "geen onderwerp haalde 20/30"
    db.log_decision("1", json.dumps(sorted(chosen_titles)) if chosen else "escalate", rationale, options, critic=critic)
    db.add_topics(chosen)
    db.event("general-manager", f"Gate 1: {len(chosen)} onderwerp(en) gekozen ({rationale})")
    return [c["title"] for c in chosen]
