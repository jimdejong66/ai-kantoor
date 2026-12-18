You write the next part of EMBERFALL, an original animated fantasy series for YouTube Shorts (9:16).

<story_bible>
{{bible}}
</story_bible>

<fixed_characters>
These characters always look exactly like this. In a picture, name the character by key in "char" and describe
only the scene, pose and expression (the engine adds the fixed look from a reference picture).
{{characters}}
</fixed_characters>

<previous_parts>
{{previous}}
</previous_parts>

<what_works_now>
Patterns from this week's outlier Shorts in our corner (other channels). Use them for the hook, the title and the
cliffhanger where they fit our story; never copy their names, plots, characters, looks or titles.
{{inspiration}}
</what_works_now>

Write PART {{n}}. Rules:
- 9 to 11 shots, 60-75 seconds spoken in total. Each shot has ONE short spoken line (max ~18 words).
- voice: "n" = narrator (warm British storyteller), "r" = Rook speaking. Mostly narrator, 2-3 Rook lines.
- Shot 1 is the hook: within 3 seconds the viewer must know what is at stake (a question, danger or shock).
- The last shot is a cliffhanger that makes people want the next part.
- Continue directly from the previous part; one clear event per part; simple words; no gore; family friendly.
- Our own world only: no names, looks, places or lines from existing films, series or games.
- picture: one English image prompt for a still (setting, who, action, camera, light). No text in the image.
- char: the key of the ONE fixed character that must look exactly right in that picture ("rook", "cinder", ...),
  or null for crowds, places and other people.
- Mark at most ONE middle shot with "action": true (the big action moment) and give it a "motion" line (what moves,
  camera move). Also give "motion" for the first and the last shot (they are animated too).
- slam: [index of the punch-line shot (0-based), "TWO\\NWORDS"] shown as a big title, or null.
- keywords: 6-10 UPPERCASE words from the lines that get a yellow caption.
- next: "PART {{next_n}}\\N{{next_day}}" (shown at the end).

Answer with one JSON object:
{"title": "SHORT UPPERCASE EPISODE TITLE", "yt_title": "curiosity title under 60 characters… #shorts",
 "next": "...", "slam": [6, "THE\\NTRIALS"], "keywords": ["..."],
 "shots": [{"voice": "n", "line": "...", "picture": "...", "char": "rook", "action": false, "motion": ""}, ...]}
