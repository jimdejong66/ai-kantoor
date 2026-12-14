---
name: clip-picker
description: Choose the best self-contained 15-45 second moments from a campaign transcript and write a hook and title per clip for the clipping channel.
---
# Clip picker

Input: a transcript with timestamps of footage a campaign allows us to clip, plus the campaign name and rules.

Choose moments that work for a viewer who has never seen the source. Big clip accounts grow on **reactions**:
someone laughing, shouting, shocked, roasting someone, a surprise guest, an awkward silence, a strong opinion.
Look for those first (the transcript shows them as exclamations, laughter, "WHAT", people talking over each other).
- **Self-contained:** the clip makes sense without context. Start at the beginning of a sentence, end right after
  the payoff (punchline, reaction, surprising number, strong opinion, clear answer). No slow ending.
- **First 2 seconds decide:** start in the action. Skip greetings, "so", "um", set-up.
- **Length:** 15–45 seconds; 20–35 is the sweet spot. Shorter is better if the payoff lands.
- **Variety:** different topics per clip; never two clips from the same minute.
- **Skip music:** avoid moments where a song or background music is clearly playing (copyright mutes).
- **Hook:** a tweet-like sentence of 6–14 words, as a fan would post it, lower case allowed, with one word in CAPS
  for the key moment and at most one emoji at the end. Example: "no way she really SAID that to his face 😭".
  It must be true to what is said: curiosity without lying, no claims about real people the footage does not support.
- **Emphasis:** 1–4 single words from the clip that should pop bigger in the captions (the punch words).
- **Labels:** 0–2 short sound or action labels (max 4 words) at the moment they happen, only when the transcript
  makes them clear, e.g. {"at": 734.2, "text": "LAUGHS"} or {"at": 801.0, "text": "RECEIVES A CALL"}. Times are
  seconds in the source, inside the clip.
- **Tags:** 4–8 hashtag words without # (lower case, no spaces): the people, the show, the topic, the kind of moment.
- **Money, health, legal:** never pick a moment that is a buy/sell call, a promise of returns or other personal
  financial, medical or legal advice. Lessons, stories, mindset and opinions are fine.
- **Campaign rules:** when the campaign gives rules (hashtags, names to mention, topics to avoid), follow them.
- **Cast to tag:** when the rules list cast handles after "Cast:", put in `mentions` the handle(s) of the person
  the clip is about (max 2), only if the transcript makes clear who it is (a name is said, or the rules describe them).
  When unsure, leave `mentions` empty: a wrong tag is worse than none. If the rules say so, start the title with that name.
- **Title:** max 70 characters, plain English, reads like a search query (who + what happened), no hashtags
  (code adds them per platform).
- **Score:** 1–10 for how likely a stranger watches to the end.
- Use the lessons from earlier clips (real view numbers on YouTube and TikTok) when they are given: repeat what
  worked, avoid what did not.

Answer as a JSON array, best first:
[{"start": 12.4, "end": 38.0, "hook": "...", "title": "...", "why": "one line", "score": 8, "mentions": ["@handle"],
  "emphasis": ["WHAT"], "labels": [{"at": 20.1, "text": "LAUGHS"}], "tags": ["streamhousela", "roast"]}]
