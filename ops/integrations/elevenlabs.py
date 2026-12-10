"""ElevenLabs text-to-speech with character timestamps.
Docs (checked 2026-12-09): POST https://api.elevenlabs.io/v1/text-to-speech/{voice_id}/with-timestamps"""
import base64
import subprocess
from pathlib import Path

import requests

from ops.workflows import config, costs

URL = "https://api.elevenlabs.io/v1/text-to-speech/{voice}/with-timestamps"
CHUNK_CHARS = 4500


def _chunks(paragraphs: list[str]) -> list[list[int]]:
    """Group paragraph indexes into requests of at most CHUNK_CHARS characters."""
    groups, current, size = [], [], 0
    for i, p in enumerate(paragraphs):
        if current and size + len(p) > CHUNK_CHARS:
            groups.append(current)
            current, size = [], 0
        current.append(i)
        size += len(p) + 1
    if current:
        groups.append(current)
    return groups


def _mock_tts(text: str, out: Path) -> dict:
    seconds = max(2.0, len(text.split()) / 2.5)  # ~150 words per minute
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono",
                    "-t", f"{seconds:.2f}", "-q:a", "9", str(out)], check=True)
    per = seconds / max(1, len(text))
    return {"characters": list(text), "character_start_times_seconds": [i * per for i in range(len(text))],
            "character_end_times_seconds": [(i + 1) * per for i in range(len(text))]}


def synthesize(paragraphs: list[str], folder: Path, video_id: str) -> tuple[Path, list[dict]]:
    """Returns the full audio file and per-paragraph timings [{start, end, words: [{w, start, end}]}]."""
    parts, timings, offset = [], [], 0.0
    # Check the whole voice-over up front, so we never stop halfway through a video.
    need = int(sum(len(p) + 1 for p in paragraphs) * config.ELEVENLABS_CREDITS_PER_CHAR)
    used = costs.elevenlabs_credits_this_month()
    if used + need > config.ELEVENLABS_MONTHLY_CREDITS:
        raise costs.BudgetStop(f"ElevenLabs-credits deze maand niet genoeg: {used} gebruikt + {need} nodig "
                               f"> {config.ELEVENLABS_MONTHLY_CREDITS}.")
    for gi, group in enumerate(_chunks(paragraphs)):
        text = "\n".join(paragraphs[i] for i in group)
        part = folder / f"voice_{gi:02d}.mp3"
        if config.mock("elevenlabs"):
            align = _mock_tts(text, part)
        else:
            r = requests.post(URL.format(voice=config.ELEVENLABS_VOICE_ID),
                              headers={"xi-api-key": config.ELEVENLABS_API_KEY, "Content-Type": "application/json"},
                              json={"text": text, "model_id": config.ELEVENLABS_MODEL,
                                    "voice_settings": config.ELEVENLABS_VOICE_SETTINGS,
                                    "previous_text": paragraphs[group[0] - 1] if group[0] else None},
                              timeout=300)
            r.raise_for_status()
            body = r.json()
            part.write_bytes(base64.b64decode(body["audio_base64"]))
            align = body["alignment"]
        costs.record("elevenlabs", 0.0, f"{int(len(text) * config.ELEVENLABS_CREDITS_PER_CHAR)} credits ({len(text)} chars, subscription)", video_id)
        timings += _paragraph_timings([paragraphs[i] for i in group], align, offset)
        offset += _duration(part)
        parts.append(part)
    audio = folder / "voice.mp3"
    listfile = folder / "voice_parts.txt"
    listfile.write_text("".join(f"file '{p.name}'\n" for p in parts))
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(listfile),
                    "-c", "copy", str(audio)], check=True, cwd=folder)
    return audio, timings


def _duration(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True, check=True).stdout
    return float(out.strip())


def _paragraph_timings(paragraphs: list[str], align: dict, offset: float) -> list[dict]:
    chars = align["characters"]
    starts, ends = align["character_start_times_seconds"], align["character_end_times_seconds"]
    result, pos = [], 0
    for p in paragraphs:
        words, i = [], pos
        for w in p.split():
            # find the word's first character from the current position
            while i < len(chars) and chars[i].isspace():
                i += 1
            j = min(i + len(w), len(chars)) - 1
            if i < len(chars):
                words.append({"w": w, "start": offset + starts[i], "end": offset + ends[max(i, j)]})
            i = j + 1
        pos = i  # whitespace (the newline) is skipped at the next word
        if words:
            result.append({"start": words[0]["start"], "end": words[-1]["end"], "words": words})
        else:
            result.append({"start": offset, "end": offset, "words": []})
    return result
