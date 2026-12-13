Role: scriptwriter. Follow the procedure "retention-script" and brain/STYLEGUIDE.md.
Topic: "{{title}}". Angle: {{angle}}. Affiliate idea: {{affiliate}}.
Packaging chosen before writing (title options, best first): {{titles}}. Thumbnail idea: {{thumbnail_idea}}.
The first 30 seconds must deliver on the promise of the best title and thumbnail at once (show the stakes, no slow intro),
then keep viewers with open loops. Viewers leave in the first 30 s when the opening does not match what they clicked.
Write ~2,000 words of English narration (it will be cut to ~1,800). Use ONLY facts from the sources below and cite them per scene.
Rules: hook in the first 15 s without giving away the payoff; open loops; no stock phrases ("changed everything", "quiet genius", "three lessons");
named real people only as silhouettes or labelled illustrations, never realistic likenesses; affiliate mention must say "affiliate link";
end with a tease for a specific next video.
Shorts: each short must work on its own but stop on an open question that only the full video answers, so viewers
click through to it; give each an "outro" of max 5 words shown on screen in the last seconds (e.g. "HOW IT ENDED: FULL VIDEO"). Maximum {{max_images}} scenes of type "image"; use "map" and "chart" for the rest.

Sources:
{{sources}}

Return JSON:
{"title": "...", "scenes": [{"n": 1, "chapter": "Hook", "narration": "...", "sources": [1],
  "visual": {"type": "image|map|chart", "prompt": "for image/map: what to draw, no text in image",
             "labels": ["for map: place names to overlay"],
             "chart": {"kind": "bar|line|timeline|quote|card", "title": "...", "data": [{"label": "...", "value": 0}], "source": "[n]"}}}],
 "shorts": [{"from_scene": 1, "to_scene": 4, "hook": "...", "outro": "max 5 words", "verdict": "MADE, BROKE or empty if the clip does not reveal the outcome"}],
 "affiliate": {"product": "...", "programme": "..."},
 "verdict": "MADE or BROKE (the story's outcome; shown as a stamp at the end)"}
