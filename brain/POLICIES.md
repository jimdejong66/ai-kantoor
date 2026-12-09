# Policies (strict)

## Human-in-the-loop: only Jim decides
Approval gates in the production flow (Telegram inline button or dashboard):
- **Gate 1 – Topic:** Jim approves the video topic.
- **Gate 2 – Script & shorts:** Jim approves the final script and the 3 short-form fragments.
- **Gate 3 – Video & thumbnail:** Jim approves the rendered video, clips and thumbnail. This is also the permission to publish.

Also only Jim, outside the flow:
- Choose the final niche.
- Buy paid software or services, or create paid accounts.
- Exceed the monthly budget of €100 (incl. VAT).

Approval is enforced in code (status in the database can only be set to approved by the Telegram bot after Jim's click),
not only in prompts. Claude Code is additionally blocked by a hook from publishing, approving or buying.

## Anti-AI-slop
- No standard stock footage (e.g. Pexels) as the main visual source.
- Use unique AI-generated visuals plus data visualisations and maps, with motion (Ken Burns) and a scene change every 6–8 seconds.
- Every video needs its own angle, a clear argument and sources. Avoid templated storylines: YouTube lists
  image slideshows and template-like, mass-produced content as non-monetisable "inauthentic content".
- The AI voice never presents itself as a human or as an expert on financial, legal, health or political topics.
  Use YouTube's disclosure for synthetic content where required.

## Facts and sources
- Every factual claim in a script has a source in `data/<video-id>/sources.md`.
- No invented numbers, quotes or dates. Unknown = leave it out or mark it for Jim.

## Costs
- Every paid API call goes through `ops/workflows/costs.py` and is logged in the database.
- Target: max €7.10 variable cost per video package (1 long-form + 3 shorts). Above that, the workflow pauses and asks Jim.
- Hard stop: total spend in a calendar month (incl. VAT) reaches €90.
- Cheapest model that does the job: Haiku for checks, Sonnet for writing.
