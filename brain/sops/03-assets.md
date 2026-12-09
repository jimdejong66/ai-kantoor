# SOP Workflow 3 — Asset Generation
Owner: asset producer (code, no LLM).
1. ElevenLabs: voice-over with word-level timestamps → `audio.mp3`, `words.json`.
2. fal.ai FLUX: images from the storyboard at ≤1 MP → `images/`. Retry a failed image once, then flag.
3. Code renders maps and charts from `[MAP]` / `[CHART]` entries → `images/`.
4. Every call logged via `costs.py`; pause if the package passes €7.10.
