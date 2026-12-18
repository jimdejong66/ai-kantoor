"""Fake answers for MOCK_MODE, so the whole pipeline can run without paid accounts."""
import json


def _script(title: str) -> dict:
    scenes = []
    kinds = ["image", "chart", "image", "map", "image", "chart"]
    for n in range(1, 25):
        kind = kinds[n % len(kinds)]
        visual = {"type": kind, "prompt": f"cinematic illustration for scene {n} of {title}, no text"}
        if kind == "map":
            visual["labels"] = ["Newark", "Houston"]
        if kind == "chart":
            visual["chart"] = {"kind": ["bar", "timeline", "quote"][n % 3], "title": f"Scene {n} data",
                               "data": [{"label": "1956", "value": 5.83}, {"label": "Ideal X", "value": 0.16}],
                               "source": "[1]"}
        scenes.append({"n": n, "chapter": "Hook" if n < 3 else f"Chapter {n // 4 + 1}",
                       "narration": ("This is mock narration for testing the pipeline end to end. " * 5).strip(),
                       "sources": [1], "visual": visual})
    return {"title": title, "scenes": scenes,
            "shorts": [{"from_scene": 3, "to_scene": 7, "hook": "Mock hook one."},
                       {"from_scene": 10, "to_scene": 14, "hook": "Mock hook two."},
                       {"from_scene": 18, "to_scene": 22, "hook": "Mock hook three."}],
            "affiliate": {"product": "The Box (book)", "programme": "Amazon Associates"}}


def llm(role: str, user: str) -> str:
    if role == "researcher-topics":
        return json.dumps([{"title": f"Mock Topic {i}", "angle": "a decision", "why_evergreen": "x", "visual_fit": "maps",
                            "affiliate": "book", "risk": "low", "short_hook": "hook", "proof": {"url": "", "views": "", "channel_subs": "",
                            "note": "mock"}, "titles": [f"Mock Title {i}"], "thumbnail_idea": "box, ONE BOX"}
                           for i in range(1, 6)])
    if role == "critic-topics":
        return json.dumps({"scores": [{"title": f"Mock Topic {i}", "curiosity": 4, "evergreen": 4, "visual_fit": 4,
                                       "affiliate": 3, "risk": 4, "originality": 3 + (i == 2), "packaging": 4, "best_title": f"Mock Title {i}",
                                       "note": "ok"} for i in range(1, 6)]})
    if role == "researcher-sources":
        return "# Sources — mock\n[1] Mock source. https://example.com (fact; number 5.83)\n"
    if role == "emberfall-outliers":
        return json.dumps([f"Mock lesson {i}: open on the moment everything goes wrong." for i in range(1, 6)])
    if role == "emberfall-writer":
        shots = [{"voice": "r" if i in (2, 7) else "n", "line": f"Mock line {i} about Rook and Cinder.",
                  "picture": f"mock scene {i} in the snowy square", "char": ["rook", "cinder", None][i % 3],
                  "action": i == 5, "motion": "camera pushes in" if i in (0, 5, 9) else ""} for i in range(10)]
        return json.dumps({"title": "THE FIRST TRIAL", "yt_title": "Mock title… #shorts", "next": "PART 4\\NWEDNESDAY",
                           "slam": [6, "ROUND\\NONE"], "keywords": ["ROOK", "CINDER"], "shots": shots})
    if role in ("scriptwriter", "scriptwriter-revise"):
        return json.dumps(_script("Mock Video"))
    if role == "fact-checker":
        return json.dumps({"verdict": "pass", "missing": [], "weak": [], "policy": "ok"})
    if role == "critic-script":
        return json.dumps({"verdict": "pass", "policy_doubt": False, "problems": [], "shorts": []})
    if role == "seo":
        return json.dumps({"titles": ["Mock Title"], "thumbnail_texts": ["ONE BOX"], "description": "Mock description.\n\nAffiliate links: ...",
                           "tags": ["business", "history"]})
    if role == "clip-scout":
        return json.dumps([{"start": 2.0 + i * 30, "end": 26.0 + i * 30, "hook": f"Mock hook {i + 1}",
                            "title": f"Mock clip {i + 1}", "why": "test", "score": 8 - i} for i in range(3)])
    if role == "analyst":
        return json.dumps({"report_nl": "Testrapport: nog geen echte cijfers.", "learnings": []})
    if role == "general-manager-training":
        return json.dumps({"agents": {"scriptwriter": [{"text": "Open with one surprising number in the first 10 seconds.",
                                                        "nl": "Begin met een verrassend getal.", "source": "mock"}]},
                           "summary_nl": "Scriptschrijver: begin met een verrassend getal."})
    return "{}"
