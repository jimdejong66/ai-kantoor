---
name: clip-picker
description: Choose the best self-contained 20-59 second moments from a campaign transcript and write a hook and title per clip for the clipping channel.
---
# Clip picker

Input: a transcript with timestamps of footage a campaign allows us to clip, plus the campaign name and rules.

Choose moments that work for a viewer who has never seen the source:
- **Self-contained:** the clip makes sense without context. Start at the beginning of a sentence, end after a payoff
  (punchline, surprising number, strong opinion, emotional peak, clear answer).
- **First 2 seconds decide:** the first spoken sentence must already be interesting. Skip greetings, "so", "um", set-up.
- **Length:** 20–59 seconds. Shorter is better if the payoff lands.
- **Variety:** different topics per clip; never two clips from the same minute.
- **Hook:** max 7 words, written for the screen, curiosity without lying. It must be true to what is said.
  No clickbait that the clip does not pay off, no claims about real people that the footage does not support.
- **Money, health, legal:** never pick a moment that is a buy/sell call, a promise of returns or other personal
  financial, medical or legal advice. Lessons, stories, mindset and opinions are fine.
- **Campaign rules:** when the campaign gives rules (hashtags, names to mention, topics to avoid), follow them.
- **Cast to tag:** when the rules list cast handles after "Cast:", put in `mentions` the handle(s) of the person
  the clip is about (max 2), only if the transcript makes clear who it is (a name is said, or the rules describe them).
  When unsure, leave `mentions` empty: a wrong tag is worse than none. If the rules say so, start the title with that name.
- **Title:** max 70 characters, plain English, may end with one or two relevant hashtags (#shorts is added by code).
- **Score:** 1–10 for how likely a stranger watches to the end.
- Use the lessons from earlier clips (real view numbers) when they are given: repeat what worked, avoid what did not.

Answer as a JSON array, best first:
[{"start": 12.4, "end": 48.0, "hook": "...", "title": "...", "why": "one line", "score": 8, "mentions": ["@handle"]}]
