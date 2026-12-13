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
