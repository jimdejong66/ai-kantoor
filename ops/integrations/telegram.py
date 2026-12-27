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


LONG = 700  # longer messages: first lines visible, the rest folded away (tap to read all)


def _markup(buttons):
    return json.dumps({"inline_keyboard": [[{"text": t, "callback_data": d} for t, d in row] for row in buttons or []]})


def _msg_id(res) -> int | None:
    r = (res or {}).get("result")
    return r.get("message_id") if isinstance(r, dict) else None


def esc(s: str) -> str:
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def fold(text: str, head_max: int = 320) -> str:
    """Long text -> HTML: the first lines stay visible, the rest sits in a folded quote (Telegram: tap to open)."""
    text = text.strip()
    cut = text.rfind("\n", 0, head_max)
    if cut < 40:
        cut = text.rfind(" ", 0, head_max)
    head, body = text[:cut].strip(), text[cut:].strip()
    body_html = esc(body)
    room = 4000 - len(esc(head)) - 60
    if len(body_html) > room:
        body_html = body_html[:room].rsplit("\n", 1)[0] + "\n… (de rest staat op het dashboard)"
    return f"{esc(head)}\n<blockquote expandable>{body_html}</blockquote>"


def send(text: str, buttons: list[list[tuple[str, str]]] | None = None, html: bool = False, silent: bool = False) -> int | None:
    """Send a message to Jim; returns its message id (for editing later). Long plain text is folded."""
    if not html and len(text) > LONG:
        text, html = fold(text), True
    params = {"chat_id": config.TELEGRAM_OWNER_CHAT_ID, "text": text[:4096] if html else text[:4000]}
    if html:
        params["parse_mode"] = "HTML"
        params["link_preview_options"] = json.dumps({"is_disabled": True})
    if silent:
        params["disable_notification"] = "true"
    if buttons:
        params["reply_markup"] = _markup(buttons)
    return _msg_id(_call("sendMessage", **params))


def edit(message_id: int, text: str, buttons=None, html: bool = True, caption: bool = False) -> bool:
    """Change a message that was sent before (no new notification). caption=True for a video/photo message."""
    if not message_id:
        return False
    params = {"chat_id": config.TELEGRAM_OWNER_CHAT_ID, "message_id": message_id,
              "reply_markup": _markup(buttons)}
    if caption:
        params["caption"] = text if html else text[:1024]  # HTML: caller keeps it short; slicing would break tags
    else:
        params["text"] = text if html else text[:4096]
        params["link_preview_options"] = json.dumps({"is_disabled": True})
    if html:
        params["parse_mode"] = "HTML"
    try:
        _call("editMessageCaption" if caption else "editMessageText", **params)
        return True
    except requests.HTTPError as e:  # 'message is not modified' counts as fine
        return "not modified" in (getattr(e.response, "text", "") or "")


def delete(message_id: int) -> bool:
    """Remove a message from the chat (used for messages in which Jim sent a key)."""
    try:
        _call("deleteMessage", chat_id=config.TELEGRAM_OWNER_CHAT_ID, message_id=message_id)
        return True
    except requests.RequestException:
        return False


def pin(message_id: int) -> None:
    _call("pinChatMessage", chat_id=config.TELEGRAM_OWNER_CHAT_ID, message_id=message_id, disable_notification="true")


def send_photo(path: Path, caption: str = "") -> None:
    if config.mock("telegram"):
        return _call("sendPhoto", caption=caption, photo=str(path))
    with open(path, "rb") as f:
        _call("sendPhoto", files={"photo": f}, chat_id=config.TELEGRAM_OWNER_CHAT_ID, caption=caption[:1000])


def send_video(path: Path, caption: str = "", buttons=None, html: bool = False) -> int | None:
    """Telegram bots can send files up to 50 MB; used for the shorts preview and the clip cards."""
    if path.stat().st_size > 49 * 1024 * 1024:
        return send(f"(bestand te groot voor Telegram: {path.name})")
    extra = {"reply_markup": _markup(buttons)} if buttons else {}
    if html:
        extra["parse_mode"] = "HTML"
    if config.mock("telegram"):
        return _msg_id(_call("sendVideo", caption=caption, video=str(path), **extra))
    # Pass the real size: without it some Telegram apps show a 9:16 short stretched to a wide frame.
    import subprocess
    try:
        wh = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                             "-of", "csv=p=0", str(path)], capture_output=True, text=True).stdout.strip().split(",")
        w, h = int(wh[0]), int(wh[1])
    except Exception:
        w, h = 1080, 1920
    with open(path, "rb") as f:
        return _msg_id(_call("sendVideo", files={"video": f}, chat_id=config.TELEGRAM_OWNER_CHAT_ID, caption=caption[:1024],
                             width=w, height=h, supports_streaming="true", **extra))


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


def download_file(file_id: str, dest: Path) -> Path:
    """Save a file Jim sent to the bot (Bot API limit: 20 MB)."""
    info = _call("getFile", file_id=file_id)["result"]
    r = requests.get(f"https://api.telegram.org/file/bot{config.TELEGRAM_BOT_TOKEN}/{info['file_path']}", timeout=120)
    r.raise_for_status()
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(r.content)
    return dest
