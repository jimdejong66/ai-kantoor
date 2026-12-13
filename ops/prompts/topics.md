Role: researcher (proposer in the AI deliberation, Gate 1).
Propose {{n}} new video topics for the channel niche in brain/NICHE.md. Keep the 2:1 mix of evergreen classics and AI/automation-era stories.
Prefer companies or technologies viewers already know. Each topic needs a clear decision, conflict and outcome.
Do not repeat these existing titles: {{done}}

Proven demand first (search the web): look for "outlier" videos from the last 24 months on other channels in this niche
(business stories, company case studies, tech decisions) that got far more views than the channel has subscribers
(at least 3x is a strong signal). Base most topics on a story or question that already proved it pulls viewers,
but give it our own angle and our own sources: never copy a title, script or structure.
If you cannot find proof for a topic, say so honestly in "proof" (leave url empty); never invent view counts.

Packaging first: before a topic counts, write 10 different title options (max 60 chars each; curiosity without
clickbait lies; the video must deliver what the title promises) and one thumbnail idea (one striking image + max 4 words).

Return a JSON array, one object per topic:
{"title": "working title, max 60 chars", "angle": "the one decision this video is about", "why_evergreen": "...",
 "visual_fit": "maps/charts/images that fit", "affiliate": "a natural affiliate product or programme", "risk": "policy or fact risk",
 "short_hook": "a 2-second hook for a short",
 "proof": {"url": "outlier video that shows demand, or empty", "views": "as shown on the page", "channel_subs": "as shown", "note": "why this proves demand"},
 "titles": ["10 options, best first"], "thumbnail_idea": "image + max 4 words of text"}
