"""All Claude API calls go through here: prompt caching, cost logging, budget guard, mock mode."""
import json
import re

from . import config, context, costs, db
from . import mocks

# Server tools (names from the Claude API pricing docs, 2026-12-09)
WEB_TOOLS = [
    {"type": "web_search_20260209", "name": "web_search", "max_uses": 8},
    # max_content_tokens: a fetched page counts as input on every later step of the same turn; long pages
    # (whole reports, forums) were the biggest input cost. 12k tokens keeps the article body, drops the tail.
    {"type": "web_fetch_20260209", "name": "web_fetch", "max_uses": 12, "max_content_tokens": 12000},
]


def ask(role: str, step: str, user: str, *, model: str | None = None, video_id: str | None = None,
        max_tokens: int = 4000, web: bool = False, estimate_eur: float = 0.10, service: str = "anthropic") -> str:
    """Send one request. `role` names the agent for logging and mock answers.
    `service` is the cost line; the clipping branch uses "clipping" so its own monthly cap applies."""
    model = model or config.MODEL_WRITER
    costs.guard(estimate_eur, video_id, service)
    if config.mock("anthropic"):
        text = mocks.llm(role, user)
        costs.record(service, 0.0, f"mock {role}", video_id)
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
    if model.startswith(("claude-sonnet-5-5", "claude-fable-5-2")):
        # If a safety classifier declines, the API retries on a fallback model inside the same call.
        kwargs["betas"] = ["server-side-fallback-2026-07-01"]
        kwargs["fallbacks"] = "default"
    text, usd, searches = "", 0.0, 0
    tok = {"in": 0, "cr": 0, "cw": 0}
    for _ in range(4):  # pause_turn: a long web-search turn can need a continuation
        with client.beta.messages.stream(**kwargs) as stream:
            resp = stream.get_final_message()
        usd += costs.llm_cost_usd(model, resp.usage)
        for k, name in (("in", "input_tokens"), ("cr", "cache_read_input_tokens"), ("cw", "cache_creation_input_tokens")):
            tok[k] += getattr(resp.usage, name, 0) or 0
        searches += getattr(getattr(resp.usage, "server_tool_use", None), "web_search_requests", 0) or 0
        text += "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
        if resp.stop_reason != "pause_turn":
            break
        kwargs["messages"] = kwargs["messages"] + [{"role": "assistant", "content": resp.content}]
        # Continuation resends the whole turn so far (search results included): cache it, so the next
        # continuation reads it at 5% of the input price instead of paying full price again.
        # (extra_body: also works on older SDK versions without a cache_control argument)
        kwargs["extra_body"] = {"cache_control": {"type": "ephemeral"}}
    usd += searches * config.WEB_SEARCH_USD
    eur = costs.usd_to_eur_incl_vat(usd)
    costs.record(service, eur, f"{role} {model} out={resp.usage.output_tokens} in={tok['in']} cr={tok['cr']} "
                 f"cw={tok['cw']} searches={searches} stop={resp.stop_reason}", video_id)
    db.event(role, f"klaar ({model}, €{eur:.3f}, stop={resp.stop_reason})", video_id)
    if resp.stop_reason == "refusal":
        cat = getattr(getattr(resp, "stop_details", None), "category", None)
        raise ValueError(f"{role}: model declined (category {cat})")
    if not text.strip():
        raise ValueError(f"{role}: empty answer (stop_reason={resp.stop_reason})")
    return text


def _parse_json(text: str):
    """Find and parse the JSON object/array in a model answer. Tolerates code fences and small syntax slips."""
    text = re.sub(r"```(?:json)?", "", text)
    match = re.search(r"(\{.*\}|\[.*\])", text, re.S)
    if not match:
        raise ValueError("no JSON found")
    raw = match.group(1)
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        from json_repair import repair_json  # fixes unescaped quotes, trailing commas, missing commas
        fixed = repair_json(raw, return_objects=True)
        if not isinstance(fixed, (dict, list)) or not fixed:
            raise
        return fixed


def ask_json(role: str, step: str, user: str, **kw):
    """Like ask(), but expects a JSON object or array in the answer. One cheap repair round if it is broken."""
    text = ask(role, step, user + "\n\nAnswer with valid JSON only (escape double quotes inside strings).", **kw)
    try:
        return _parse_json(text)
    except Exception as first_error:
        db.event(role, f"JSON kapot ({first_error}); reparatieronde", kw.get("video_id"))
        fixed = ask(role + "-jsonfix", step, "The text below should be one valid JSON value but is broken. "
                    "Return the same content as valid JSON only, changing nothing else.\n\n" + text,
                    model=config.MODEL_CHECKER, video_id=kw.get("video_id"), max_tokens=32000, estimate_eur=0.05,
                    service=kw.get("service", "anthropic"))
        try:
            return _parse_json(fixed)
        except Exception:
            raise ValueError(f"{role}: answer was not valid JSON, also not after repair ({first_error})")
