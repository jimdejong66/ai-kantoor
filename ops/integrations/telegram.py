"""Telegram Bot API (plain HTTPS). Only Jim's chat id is ever answered."""
import json
from pathlib import Path

import requests

from ops.workflows import config

API = "https://api.telegram.org/bot{token}/{method}"


def _call(method: str, files=None, **params):
    if config.mock("telegram"):
        print(f"[telegram mock] {method}: {json.dumps(params, ensure_ascii=False)[:300]}")
        return {"ok": True, "result": []}
    r = requests.post(API.format(token=config.TELEGRAM_BOT_TOKEN, method=method), data=params, files=files, timeout=120)
    r.raise_for_status()
    return r.json()


def send(text: str, buttons: list[list[tuple[str, str]]] | None = None) -> None:
    params = {"chat_id": config.TELEGRAM_OWNER_CHAT_ID, "text": text[:4000]}
    if buttons:
        params["reply_markup"] = json.dumps({"inline_keyboard": [[{"text": t, "callback_data": d} for t, d in row]
                                                                 for row in buttons]})
    _call("sendMessage", **params)


def send_photo(path: Path, caption: str = "") -> None:
    if config.mock("telegram"):
        return _call("sendPhoto", caption=caption, photo=str(path))
    with open(path, "rb") as f:
        _call("sendPhoto", files={"photo": f}, chat_id=config.TELEGRAM_OWNER_CHAT_ID, caption=caption[:1000])


def send_video(path: Path, caption: str = "") -> None:
    """Telegram bots can send files up to 50 MB; used for the shorts preview."""
    if path.stat().st_size > 49 * 1024 * 1024:
        return send(f"(bestand te groot voor Telegram: {path.name})")
    if config.mock("telegram"):
        return _call("sendVideo", caption=caption, video=str(path))
    # Pass the real size: without it some Telegram apps show a 9:16 short stretched to a wide frame.
    import subprocess
    try:
        wh = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                             "-of", "csv=p=0", str(path)], capture_output=True, text=True).stdout.strip().split(",")
        w, h = int(wh[0]), int(wh[1])
    except Exception:
        w, h = 1080, 1920
    with open(path, "rb") as f:
        _call("sendVideo", files={"video": f}, chat_id=config.TELEGRAM_OWNER_CHAT_ID, caption=caption[:1000],
              width=w, height=h, supports_streaming="true")


def send_document(path: Path, caption: str = "") -> None:
    if config.mock("telegram"):
        return _call("sendDocument", caption=caption, document=str(path))
    with open(path, "rb") as f:
        _call("sendDocument", files={"document": f}, chat_id=config.TELEGRAM_OWNER_CHAT_ID, caption=caption[:1000])


def updates(offset: int, timeout: int = 50) -> list[dict]:
    return _call("getUpdates", offset=offset, timeout=timeout).get("result", [])


def answer_callback(callback_id: str, text: str) -> None:
    _call("answerCallbackQuery", callback_query_id=callback_id, text=text)


def is_owner(update: dict) -> bool:
    """In a private chat the chat id equals Jim's user id; accept only updates sent by that user."""
    item = update.get("message") or update.get("callback_query") or {}
    return str(item.get("from", {}).get("id")) == str(config.TELEGRAM_OWNER_CHAT_ID)
