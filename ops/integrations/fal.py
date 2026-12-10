"""fal.ai FLUX image generation.
Sync HTTP endpoint https://fal.run/<model> with header 'Authorization: Key <FAL_KEY>' (verify on first real run).
Billing: per megapixel, rounded up; we request 1024x576 (0.59 MP = 1 MP billed) and upscale locally."""
from pathlib import Path

import requests
from PIL import Image, ImageDraw

from ops.workflows import config, costs

MODEL = "fal-ai/flux/dev"


def generate(prompt: str, out: Path, video_id: str, seed: int | None = None, size: tuple | None = None) -> Path:
    w, h = size or config.IMAGE_GEN_SIZE
    est = costs.usd_to_eur_incl_vat(costs.image_cost_usd(w, h))
    costs.guard(est, video_id)
    if config.mock("fal"):
        img = Image.new("RGB", (w, h), (30 + (hash(prompt) % 60), 40, 70))
        ImageDraw.Draw(img).text((20, 20), prompt[:90], fill=(230, 230, 230))
        img.save(out)
        costs.record("fal", 0.0, "mock image", video_id)
        return out
    body = {"prompt": prompt + ", no text, no watermark", "image_size": {"width": w, "height": h},
            "num_images": 1, "output_format": "jpeg", "enable_safety_checker": True}
    if seed is not None:
        body["seed"] = seed
    r = requests.post(f"https://fal.run/{MODEL}", headers={"Authorization": f"Key {config.FAL_KEY}"}, json=body, timeout=180)
    r.raise_for_status()
    url = r.json()["images"][0]["url"]
    out.write_bytes(requests.get(url, timeout=120).content)
    costs.record("fal", est, f"1 image {w}x{h}", video_id)
    return out
