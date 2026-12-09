---
name: retention-script
description: Write an English high-retention long-form YouTube script (~1,800-2,000 words) with a subtle affiliate CTA, 3 short-form hooks and an image storyboard for a topic chosen at Gate 1 (AI deliberation).
---
1. Read `brain/STYLEGUIDE.md`, `brain/POLICIES.md`, `brain/sops/02-script.md` and `data/<video-id>/topic.md`.
2. Outline: hook (≤15 s), promise, 4–6 chapters with open loops, conclusion, call to action.
3. Write the script (~1,800–2,000 words) to `data/<video-id>/script.md`. Place one subtle affiliate CTA where it helps the viewer; mark it `[AFFILIATE: product]`.
4. Storyboard: a `[SCENE n]` marker every 6–8 s with either `[IMAGE: prompt]` (max ~40 per video in the test phase) or `[MAP: …]` / `[CHART: data + source]` for the rest. Write it to `data/<video-id>/storyboard.json`.
5. Sources: every factual claim referenced [1], [2] with URL, title and date opened in `data/<video-id>/sources.md`.
6. Shorts: mark the 3 strongest standalone 45–60 s fragments with start/end lines and a 2-second hook in `data/<video-id>/shorts.md`.
7. Set status to `script_draft`. Never to final yourself: Gate 2 is decided by the AI deliberation (critic + fact-check).
