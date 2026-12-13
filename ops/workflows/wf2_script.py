"""Workflow 2 — Sources, script, fact-check and critic; Gate 2 decided by AI deliberation."""
import datetime as dt
import json
import re

from . import config, db, deliberation, llm
from .context import prompt


def slug(title: str) -> str:
    return dt.date.today().isoformat() + "-" + re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40]


def words(script: dict) -> int:
    return sum(len(s["narration"].split()) for s in script["scenes"])


def write_markdown(folder, script: dict, status: str) -> None:
    lines = [f"# {script['title']}", f"Status: {status} · {words(script)} words", ""]
    for s in script["scenes"]:
        v = s["visual"]
        what = v.get("prompt") or json.dumps(v.get("chart", {}), ensure_ascii=False)
        lines += [f"[SCENE {s['n']}] [{v['type'].upper()}: {what}]", s["narration"] + " " + "".join(f"[{n}]" for n in s.get("sources", [])), ""]
    (folder / "script.md").write_text("\n".join(lines))


def start_next_video() -> str | None:
    topic = db.next_topic()
    if not topic:
        return None
    brief = json.loads(topic["brief"])
    video_id = slug(topic["title"])
    db.create_video(video_id, topic["title"])
    db.mark_topic_used(topic["id"])
    folder = config.DATA / video_id
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "topic.json").write_text(json.dumps(brief, indent=2, ensure_ascii=False))
    db.event("general-manager", f"nieuwe video gestart: {topic['title']}", video_id)
    return video_id


def run(video_id: str) -> str:
    folder = config.DATA / video_id
    brief = json.loads((folder / "topic.json").read_text())

    if (folder / "sources.md").exists():  # retry after a failure: research was already paid for
        sources = (folder / "sources.md").read_text()
    else:
        sources = llm.ask("researcher-sources", "research",
                          prompt("sources", title=brief["title"], angle=brief["angle"], today=dt.date.today().isoformat()),
                          video_id=video_id, web=True, max_tokens=8000, estimate_eur=0.60)
        (folder / "sources.md").write_text(sources)
        db.event("researcher", "bronnen verzameld", video_id)

    script = llm.ask_json("scriptwriter", "script",
                          prompt("script", title=brief["title"], angle=brief["angle"], affiliate=brief.get("affiliate", ""),
                                 titles=json.dumps(brief.get("titles", [])[:10], ensure_ascii=False),
                                 thumbnail_idea=brief.get("thumbnail_idea", ""),
                                 max_images=config.MAX_AI_IMAGES, sources=sources),
                          video_id=video_id, max_tokens=16000, estimate_eur=0.40)
    log = []
    for round_no in range(0, 3):
        s_json = json.dumps(script, ensure_ascii=False)
        fact = llm.ask_json("fact-checker", "factcheck", prompt("factcheck", sources=sources, script=s_json),
                            model=config.MODEL_CHECKER, video_id=video_id, max_tokens=4000, estimate_eur=0.05)
        critic = llm.ask_json("critic-script", "deliberation", prompt("critic_script", script=s_json),
                              video_id=video_id, max_tokens=3000, estimate_eur=0.15)
        outcome = deliberation.script_outcome(fact, critic, round_no)
        log.append({"round": round_no + 1, "fact_check": fact, "critic": critic, "outcome": outcome})
        db.event("general-manager", f"Gate 2 ronde {round_no + 1}: {outcome}", video_id)
        if outcome != "revise":
            break
        script = llm.ask_json("scriptwriter-revise", "script",
                              prompt("revise", round=round_no + 2, sources=sources, factcheck=json.dumps(fact),
                                     critic=json.dumps(critic), script=s_json),
                              video_id=video_id, max_tokens=16000, estimate_eur=0.40)

    (folder / "script.json").write_text(json.dumps(script, indent=2, ensure_ascii=False))
    (folder / "deliberation.json").write_text(json.dumps(log, indent=2, ensure_ascii=False))
    db.log_decision("2", outcome, f"{len(log)} ronde(s), {words(script)} woorden", "script.json",
                    critic=log[-1]["critic"], fact_check=log[-1]["fact_check"], video_id=video_id)
    if outcome == "final":
        if log[-1]["critic"].get("shorts"):
            script["shorts"] = log[-1]["critic"]["shorts"][:3]
        meta = llm.ask_json("seo", "script", prompt("metadata", script=json.dumps(script, ensure_ascii=False),
                                                     sources=sources, chapters="{chapters}",
                                                     titles=json.dumps(brief.get("titles", [])[:10], ensure_ascii=False),
                                                     thumbnail_idea=brief.get("thumbnail_idea", "")),
                            model=config.MODEL_CHECKER, video_id=video_id, estimate_eur=0.03)
        (folder / "metadata.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False))
        (folder / "script.json").write_text(json.dumps(script, indent=2, ensure_ascii=False))
        write_markdown(folder, script, "script_final")
        db.set_status(video_id, "script_final", title=script["title"])
    else:
        write_markdown(folder, script, "escalated")
        db.set_status(video_id, "escalated")
    return outcome
