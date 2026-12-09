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
    # Current models think before answering (adaptive thinking is on by default) and thinking counts
    # against max_tokens, so leave room and stream (long requests time out without streaming).
    kwargs = dict(model=model, max_tokens=max(max_tokens, 32000), system=system,
                  messages=[{"role": "user", "content": user}], output_config={"effort": config.LLM_EFFORT})
    if web:
        kwargs["tools"] = WEB_TOOLS
    if model.startswith("claude-sonnet-5-5"):
        # If a safety classifier declines, the API retries on a fallback model inside the same call.
        kwargs["betas"] = ["server-side-fallback-2026-07-01"]
        kwargs["fallbacks"] = "default"
    text, usd, searches = "", 0.0, 0
    for _ in range(4):  # pause_turn: a long web-search turn can need a continuation
        with client.beta.messages.stream(**kwargs) as stream:
            resp = stream.get_final_message()
        usd += costs.llm_cost_usd(model, resp.usage)
        searches += getattr(getattr(resp.usage, "server_tool_use", None), "web_search_requests", 0) or 0
        text += "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
        if resp.stop_reason != "pause_turn":
            break
        kwargs["messages"] = kwargs["messages"] + [{"role": "assistant", "content": resp.content}]
    usd += searches * config.WEB_SEARCH_USD
    eur = costs.usd_to_eur_incl_vat(usd)
    costs.record("anthropic", eur, f"{role} {model} out={resp.usage.output_tokens} searches={searches} "
                 f"stop={resp.stop_reason}", video_id)
    db.event(role, f"klaar ({model}, €{eur:.3f}, stop={resp.stop_reason})", video_id)
    if resp.stop_reason == "refusal":
        cat = getattr(getattr(resp, "stop_details", None), "category", None)
        raise ValueError(f"{role}: model declined (category {cat})")
    if not text.strip():
        raise ValueError(f"{role}: empty answer (stop_reason={resp.stop_reason})")
    return text


def ask_json(role: str, step: str, user: str, **kw):
    """Like ask(), but expects a JSON object or array somewhere in the answer."""
    text = ask(role, step, user + "\n\nAnswer with JSON only.", **kw)
    match = re.search(r"(\{.*\}|\[.*\])", text, re.S)
    if not match:
        raise ValueError(f"{role}: no JSON in answer: {text[:200]}")
    return json.loads(match.group(1))
