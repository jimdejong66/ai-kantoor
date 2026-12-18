"""Emberfall scriptwriter (Jim, 16 Dec 2026): writes the next part with Claude when no script exists yet, so the
series can run on its schedule. The script is saved as data/emberfall/scripts/partN.json; /test_emberfall_dry shows
it first (free except this one Claude call). Costs count toward the Emberfall monthly cap (units 'emberfall-writer')."""
import json

from ops.experiments import emberfall_story as story
from ops.workflows import config, llm
from ops.workflows.context import prompt

WRITER_EST_EUR = 0.15  # Sonnet, ~6k tokens in, ~3k out (incl. thinking): about €0.05-0.15


def _previous(n: int, keep: int = 4) -> str:
    """The lines of the last few parts, so the story continues where it stopped."""
    out = []
    for k in range(max(1, n - keep), n):
        if not story.has_script(k):
            continue
        ep = story.episode(k)
        lines = " / ".join(s["line"] for s in story.shots(k))
        out.append(f"PART {k} \"{ep['title']}\": {lines}")
    return "\n".join(out) or "(this is the first part)"


def _check(ep: dict) -> dict:
    shots = ep.get("shots") or []
    if not 6 <= len(shots) <= 14:
        raise ValueError(f"script heeft {len(shots)} shots (verwacht 9-11)")
    for s in shots:
        for key in ("voice", "line", "picture"):
            if not s.get(key):
                raise ValueError(f"shot zonder '{key}'")
        s["voice"] = "r" if s["voice"] == "r" else "n"
        if s.get("char") not in story.CHARACTERS:
            s["char"] = None
    slam = ep.get("slam")
    ep["slam"] = slam if isinstance(slam, list) and len(slam) == 2 and 0 <= int(slam[0]) < len(shots) - 1 else None
    ep["keywords"] = [str(k).upper() for k in ep.get("keywords") or []][:12]
    return ep


def write(n: int, next_day: str = "SOON", force: bool = False) -> dict:
    """Return the script of part n; writes (and saves) it with Claude when there is none yet."""
    from ops.experiments.emberfall_pilot import guard  # Emberfall monthly cap + general budget stop
    f = story.script_file(n)
    if story.has_script(n) and not force:
        return story.episode(n)
    guard(WRITER_EST_EUR)
    chars = "\n".join(f"- {k}: {v}" for k, v in story.CHARACTERS.items())
    from ops.workflows import outliers  # weekly lessons from outlier Shorts (Jim, 18 Dec)
    text = prompt("emberfall_script", bible=story.BIBLE, characters=chars, previous=_previous(n), n=n,
                  next_n=n + 1, next_day=next_day, inspiration=outliers.inspiration() or "(none yet)")
    ep = _check(llm.ask_json("emberfall-writer", "emberfall", text, model=config.MODEL_WRITER,
                             estimate_eur=WRITER_EST_EUR, max_tokens=8000))
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(ep, indent=1, ensure_ascii=False))
    return story.episode(n)
