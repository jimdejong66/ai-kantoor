"""Buffer (free plan): what is planned and how the StrangeRoria posts do on YouTube, TikTok and Instagram.

Only reads. Buffer also imports posts that were placed outside Buffer, so every video is in here. Buffer refreshes
the numbers about once a day. Jim makes the key himself and sends it with /koppelbuffer in Telegram.
Docs: https://developers.buffer.com/examples/get-posts-with-metrics.html"""
import json
import time

import requests

from ops.workflows import config

API = "https://api.buffer.com"
KEYS_URL = "https://publish.buffer.com/settings/api"
FIELDS = "id text status dueAt sentAt channelService externalLink metricsUpdatedAt metrics { type value }"
PAGES = 5  # 100 posts per page; 4 videos a week on 3 channels = 12 posts a week


class BufferError(Exception):
    """Message in Dutch, safe to show to Jim (never contains the key)."""


def key() -> str:
    f = config.BUFFER_KEY_FILE
    return f.read_text().strip() if f.exists() else ""


def linked() -> bool:
    return bool(key())


def save_key(value: str) -> None:
    f = config.BUFFER_KEY_FILE
    f.parent.mkdir(parents=True, exist_ok=True)
    f.touch(mode=0o600)
    f.chmod(0o600)
    f.write_text(value.strip())


def _query(query: str) -> dict:
    for attempt in range(3):
        try:
            r = requests.post(API, json={"query": query}, timeout=30,
                              headers={"Authorization": f"Bearer {key()}"})
        except requests.RequestException as e:
            error = f"Buffer was niet bereikbaar ({type(e).__name__})"
        else:
            if r.status_code in (401, 403):
                raise BufferError(f"de Buffer-sleutel werkt niet (meer). Maak een nieuwe op {KEYS_URL} "
                                  "en stuur /koppelbuffer <sleutel>")
            try:
                body = r.json()
            except ValueError:
                body = {}
            if body.get("errors"):
                raise BufferError(f"Buffer gaf een fout: {str(body['errors'][0].get('message'))[:200]}")
            if r.ok and body.get("data"):
                return body["data"]
            error = f"Buffer gaf foutcode {r.status_code}"
        if attempt < 2:
            time.sleep(10)
    raise BufferError(error)


def posts(status: str, pages: int = PAGES, fields: str = FIELDS) -> list[dict]:
    """All posts with this status (sent, scheduled, sending, error; or several with commas), newest first, with their metrics as {type: value}."""
    out, after = [], ""
    for _ in range(pages):
        cursor = f", after: {json.dumps(after)}" if after else ""
        res = _query(f"""query {{ posts(first: 100{cursor}, input: {{
            organizationId: {json.dumps(config.BUFFER_ORG_ID)},
            sort: [{{ field: dueAt, direction: desc }}],
            filter: {{ status: [{status}] }} }}) {{
            pageInfo {{ hasNextPage endCursor }} edges {{ node {{ {fields} }} }} }} }}""")["posts"]
        for edge in res["edges"]:
            node = edge["node"]
            node["metrics"] = {m["type"]: m["value"] for m in node.get("metrics") or []}
            out.append(node)
        if not res["pageInfo"]["hasNextPage"]:
            break
        after = res["pageInfo"]["endCursor"]
    return out
