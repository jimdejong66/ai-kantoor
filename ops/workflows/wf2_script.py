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


def writer_model(video_id: str) -> str:
    """The model for the writing roles of this video: the test model if the video was picked for the test."""
    f = config.DATA / video_id / "writer_model.txt"
    if config.TEST_WRITER_VIDEOS <= 0 or not f.exists():  # test off: marked videos also finish on the normal model
        return config.MODEL_WRITER
    return f.read_text().strip()


def test_videos() -> list:
    """Videos that took part in the writer-model test (folder marked with writer_model.txt), oldest first."""
    return [v for v in db.videos() if writer_model(v["id"]) == config.TEST_WRITER_MODEL != config.MODEL_WRITER]


def pick_for_test(video_id: str) -> bool:
    """Jim's quality test (14 Dec 2026): mark this new video for the test model while the test window is open."""
    if config.TEST_WRITER_VIDEOS <= 0 or dt.date.today().isoformat() > config.TEST_WRITER_UNTIL:
        return False
    tried = test_videos()
    done = [v for v in tried if v["status"] not in ("escalated", "failed")]
    if len(done) >= config.TEST_WRITER_VIDEOS or len(tried) >= config.TEST_WRITER_TRIES:
        return False
    (config.DATA / video_id / "writer_model.txt").write_text(config.TEST_WRITER_MODEL)
    db.event("general-manager", f"test: deze video wordt geschreven met {config.TEST_WRITER_MODEL}", video_id)
    return True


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
    pick_for_test(video_id)
    return video_id


def run(video_id: str) -> str:
    folder = config.DATA / video_id
    brief = json.loads((folder / "topic.json").read_text())
    writer = writer_model(video_id)  # Sonnet normally; Fable 5.2 for Jim's quality test

    if (folder / "sources.md").exists():  # retry after a failure: research was already paid for
        sources = (folder / "sources.md").read_text()
    else:
        sources = llm.ask("researcher-sources", "research",
                          prompt("sources", title=brief["title"], angle=brief["angle"], today=dt.date.today().isoformat()),
                          model=writer, video_id=video_id, web=True, max_tokens=8000,
                          estimate_eur=0.60 if writer == config.MODEL_WRITER else 2.40)
        (folder / "sources.md").write_text(sources)
        db.event("researcher", "bronnen verzameld", video_id)

    # A script skipped earlier over a few unsupported lines (/opnieuw): cut those lines, no new writing costs.
    old = folder / "deliberation.json"
    if (folder / "script.json").exists() and old.exists():
        last = (json.loads(old.read_text()) or [{}])[-1]
        cut = deliberation.trim(json.loads((folder / "script.json").read_text()), last.get("fact_check", {}).get("missing") or []) \
            if last.get("outcome") == "escalate" and deliberation.can_trim(last.get("fact_check", {}), last.get("critic", {})) else None
        if cut:
            script, removed = cut
            log = json.loads(old.read_text())
            log.append({"round": "trim", "removed": removed, "outcome": "final"})
            db.event("fact-checker", f"{len(removed)} onbewezen zin(nen) geschrapt; script gaat door", video_id)
            return _finish(video_id, folder, brief, script, sources, log, "final")

    script = llm.ask_json("scriptwriter", "script",
                          prompt("script", title=brief["title"], angle=brief["angle"], affiliate=brief.get("affiliate", ""),
                                 titles=json.dumps(brief.get("titles", [])[:10], ensure_ascii=False),
                                 thumbnail_idea=brief.get("thumbnail_idea", ""),
                                 max_images=config.MAX_AI_IMAGES, sources=sources),
                          model=writer, video_id=video_id, max_tokens=16000,
                          estimate_eur=0.40 if writer == config.MODEL_WRITER else 1.60)
    log = []
    for round_no in range(0, 3):
        s_json = json.dumps(script, ensure_ascii=False)
        fact = llm.ask_json("fact-checker", "factcheck", prompt("factcheck", sources=sources, script=s_json),
                            model=config.MODEL_CHECKER, video_id=video_id, max_tokens=4000, estimate_eur=0.05)
        critic = llm.ask_json("critic-script", "deliberation", prompt("critic_script", script=s_json),
                              model=writer, video_id=video_id, max_tokens=3000,
                              estimate_eur=0.15 if writer == config.MODEL_WRITER else 0.60)
        outcome = deliberation.script_outcome(fact, critic, round_no)
        log.append({"round": round_no + 1, "fact_check": fact, "critic": critic, "outcome": outcome})
        db.event("general-manager", f"Gate 2 ronde {round_no + 1}: {outcome}", video_id)
        if outcome != "revise":
            break
        script = llm.ask_json("scriptwriter-revise", "script",
                              prompt("revise", round=round_no + 2, sources=sources, factcheck=json.dumps(fact),
                                     critic=json.dumps(critic), script=s_json),
                              model=writer, video_id=video_id, max_tokens=16000,
                              estimate_eur=0.40 if writer == config.MODEL_WRITER else 1.60)

    if outcome == "escalate" and deliberation.can_trim(log[-1]["fact_check"], log[-1]["critic"]):
        # Only a few unsupported lines left after all rounds: cut them instead of skipping the whole script.
        cut = deliberation.trim(script, log[-1]["fact_check"].get("missing") or [])
        if cut:
            script, removed = cut
            outcome = "final"
            log.append({"round": "trim", "removed": removed, "outcome": outcome})
            db.event("fact-checker", f"{len(removed)} onbewezen zin(nen) geschrapt; script gaat door", video_id)
    return _finish(video_id, folder, brief, script, sources, log, outcome)


def _finish(video_id: str, folder, brief: dict, script: dict, sources: str, log: list, outcome: str) -> str:
    checked = next(r for r in reversed(log) if "critic" in r)  # last real check round (not the trim step)
    (folder / "script.json").write_text(json.dumps(script, indent=2, ensure_ascii=False))
    (folder / "deliberation.json").write_text(json.dumps(log, indent=2, ensure_ascii=False))
    db.log_decision("2", outcome, f"{len(log)} ronde(s), {words(script)} woorden", "script.json",
                    critic=checked["critic"], fact_check=checked["fact_check"], video_id=video_id)
    if outcome == "final":
        if checked["critic"].get("shorts"):
            script["shorts"] = checked["critic"]["shorts"][:3]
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
