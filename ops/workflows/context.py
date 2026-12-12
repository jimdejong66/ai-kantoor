"""How production workflows get company knowledge (they do not read CLAUDE.md).

Each step loads a fixed set of Second Brain files and skills as its system prompt.
The prompt is cached by the Claude API, so repeating it costs ~5% of normal input price."""
from . import config

BRAIN = config.ROOT / "brain"
SKILLS = config.ROOT / ".claude" / "skills"
PROMPTS = config.ROOT / "ops" / "prompts"

STEP_FILES = {
    "research": ["COMPANY.md", "GOALS.md", "NICHE.md", "POLICIES.md", "sops/01-research.md", "LEARNINGS.md"],
    "deliberation": ["COMPANY.md", "GOALS.md", "NICHE.md", "POLICIES.md", "sops/00-ai-overleg.md"],
    "script": ["NICHE.md", "POLICIES.md", "STYLEGUIDE.md", "sops/02-script.md"],
    "factcheck": ["POLICIES.md"],
    "analytics": ["GOALS.md", "sops/05-publish-analytics.md", "LEARNINGS.md"],
    "training": ["POLICIES.md", "STYLEGUIDE.md", "sops/00-ai-overleg.md"],
    "clipping": ["POLICIES.md", "sops/06-clipping.md"],
}
STEP_SKILLS = {"script": ["retention-script", "youtube-seo"], "factcheck": ["fact-check"], "analytics": ["cost-report"],
               "clipping": ["clip-picker"]}


def _strip_frontmatter(text: str) -> str:
    if text.startswith("---"):
        parts = text.split("---", 2)
        return parts[2].strip() if len(parts) == 3 else text
    return text


def system_for(step: str) -> str:
    parts = ["You work for an automated faceless YouTube company. Company knowledge follows. "
             "Follow POLICIES strictly. Never invent facts, numbers or sources."]
    for name in STEP_FILES.get(step, []):
        path = BRAIN / name
        if path.exists():
            parts.append(f"<file name=\"brain/{name}\">\n{path.read_text()}\n</file>")
    for skill in STEP_SKILLS.get(step, []):
        path = SKILLS / skill / "SKILL.md"
        if path.exists():
            parts.append(f"<procedure name=\"{skill}\">\n{_strip_frontmatter(path.read_text())}\n</procedure>")
    if step in ("research", "deliberation", "script", "analytics") and config.LIVE_LEARNINGS.exists():
        recent = config.LIVE_LEARNINGS.read_text()[-6000:]  # newest feedback; bounded so prompts stay small
        parts.append("<file name=\"Jim's feedback and recent learnings (newest last; Jim's feedback outranks proposals)\">\n"
                     f"{recent}\n</file>")
    from . import training  # each employee gets its own lesson book (weekly training round)
    lessons = training.lessons_for_step(step)
    if lessons:
        parts.append(lessons)
    if step == "clipping":
        lessons = config.DATA / "clip_lessons.md"  # written by the clip counter from real view numbers
        if lessons.exists():
            parts.append(f"<file name=\"What worked on our clip channel so far (real views)\">\n{lessons.read_text()[-4000:]}\n</file>")
    return "\n\n".join(parts)


def prompt(name: str, **values) -> str:
    text = (PROMPTS / f"{name}.md").read_text()
    for key, value in values.items():
        text = text.replace("{{" + key + "}}", str(value))
    return text
