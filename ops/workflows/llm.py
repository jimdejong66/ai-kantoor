"""All Claude API calls go through here: prompt caching, cost logging, budget guard, mock mode."""
import json
import re

from . import config, context, costs, db
from . import mocks

# Server tools (names from the Claude API pricing docs, 2026-12-09)
WEB_TOOLS = [
    {"type": "web_search_20260209", "name": "web_search", "max_uses": 8},
    {"type": "web_fetch_20260209", "name": "web_fetch", "max_uses": 12},
]


def ask(role: str, step: str, user: str, *, model: str | None = None, video_id: str | None = None,
        max_tokens: int = 4000, web: bool = False, estimate_eur: float = 0.10) -> str:
    """Send one request. `role` names the agent for logging and mock answers."""
    model = model or config.MODEL_WRITER
    costs.guard(estimate_eur, video_id)
    if config.mock("anthropic"):
        text = mocks.llm(role, user)
        costs.record("anthropic", 0.0, f"mock {role}", video_id)
        return text

    import anthropic
    client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
    system = [{"type": "text", "text": context.system_for(step), "cache_control": {"type": "ephemeral"}}]
    kwargs = dict(model=model, max_tokens=max_tokens, system=system, messages=[{"role": "user", "content": user}])
    if web:
        kwargs["tools"] = WEB_TOOLS
    resp = client.messages.create(**kwargs)
    text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
    usd = costs.llm_cost_usd(model, resp.usage)
    searches = getattr(getattr(resp.usage, "server_tool_use", None), "web_search_requests", 0) or 0
    usd += searches * config.WEB_SEARCH_USD
    costs.record("anthropic", costs.usd_to_eur_incl_vat(usd),
                 f"{role} {model} in={resp.usage.input_tokens} out={resp.usage.output_tokens} searches={searches}", video_id)
    db.event(role, f"klaar ({model}, €{costs.usd_to_eur_incl_vat(usd):.3f})", video_id)
    return text


def ask_json(role: str, step: str, user: str, **kw):
    """Like ask(), but expects a JSON object or array somewhere in the answer."""
    text = ask(role, step, user + "\n\nAnswer with JSON only.", **kw)
    match = re.search(r"(\{.*\}|\[.*\])", text, re.S)
    if not match:
        raise ValueError(f"{role}: no JSON in answer: {text[:200]}")
    return json.loads(match.group(1))
