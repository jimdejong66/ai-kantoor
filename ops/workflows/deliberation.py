"""The General Manager's rules from brain/sops/00-ai-overleg.md, applied in code."""
RUBRIC = ["curiosity", "evergreen", "visual_fit", "affiliate", "risk", "originality"]
PASS_SCORE = 20
PACKAGING_MIN = 3  # title + thumbnail must be clickable (Jim's growth plan, 13 Dec 2026)


def rank_topics(scores: list[dict]) -> list[dict]:
    """Return passing topics, best first. A topic passes at >= 20/30 with no 0 on any criterion and a packaging
    score (best title + thumbnail idea) of at least 3/5. Ties are broken by packaging."""
    passing = []
    for s in scores:
        values = [int(s.get(k, 0)) for k in RUBRIC]
        s["total"] = sum(values)
        packaging = int(s.get("packaging", PACKAGING_MIN))
        if s["total"] >= PASS_SCORE and min(values) > 0 and packaging >= PACKAGING_MIN:
            passing.append(s)
    return sorted(passing, key=lambda s: (s["total"], int(s.get("packaging", 0))), reverse=True)


def script_outcome(fact_check: dict, critic: dict, round_no: int, max_rounds: int = 2) -> str:
    """'final', 'revise' or 'escalate' (SOP: passes when the fact-check has no missing claims and the critic
    raises no policy issue; the critic's editorial points get revision rounds while rounds remain)."""
    if critic.get("verdict") == "escalate":
        return "escalate"
    if critic.get("policy_doubt"):  # fixable (e.g. a line that sounds like advice): revise while rounds remain
        return "revise" if round_no < max_rounds else "escalate"
    facts_ok = fact_check.get("verdict") == "pass" and not fact_check.get("missing")
    if facts_ok:
        return "final" if critic.get("verdict") == "pass" or round_no >= max_rounds else "revise"
    return "revise" if round_no < max_rounds else "escalate"


MAX_TRIM = 3  # at most this many unsupported sentences are cut; more means the script itself is weak


def can_trim(fact_check: dict, critic: dict) -> bool:
    """Only unsupported claims are left (no policy problem, critic did not reject): cut those sentences instead
    of throwing away the whole script (Jim, 15 Dec 2026: 8 of 10 scripts were skipped over one or two lines)."""
    missing = fact_check.get("missing") or []
    policy = str(fact_check.get("policy", "ok")).strip().lower()
    return (bool(missing) and len(missing) <= MAX_TRIM and policy.startswith("ok")
            and critic.get("verdict") != "escalate" and not critic.get("policy_doubt"))


def _norm(s: str) -> str:
    """Same length as s: curly quotes and dashes made plain, lower case (so positions stay valid)."""
    return s.translate(str.maketrans("‘’“”–—", "''\"\"--")).lower()


def _words(s: str) -> set:
    import re
    return set(re.findall(r"[a-z0-9$%]+", _norm(s)))


def trim(script: dict, missing: list[dict]) -> tuple[dict, list[str]] | None:
    """Removes the sentence(s) holding each unsupported claim from the narration. Returns (script, removed
    sentences), or None when a claim cannot be found or a scene would be left without narration."""
    import copy
    import re
    script = copy.deepcopy(script)
    scenes = script.get("scenes", [])
    removed = []
    for m in missing:
        quote = _norm(str(m.get("quote", ""))).strip(" .\"'")
        if not quote:
            return None
        order = sorted(scenes, key=lambda s: s.get("n") != m.get("scene"))  # the named scene first
        hit = None
        for sc in order:
            sentences = re.split(r"(?<=[.!?])\s+", sc.get("narration", ""))
            for i, sen in enumerate(sentences):
                q = _words(quote)
                if quote in _norm(sen) or (len(q) >= 4 and len(q & _words(sen)) >= 0.85 * len(q)):
                    hit = (sc, sentences, i)
                    break
            if hit:
                break
        if not hit:
            return None
        sc, sentences, i = hit
        removed.append(sentences.pop(i))
        sc["narration"] = " ".join(sentences).strip()
        if len(sc["narration"].split()) < 4:
            return None
    return script, removed
