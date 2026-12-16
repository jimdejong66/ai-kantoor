# Policies (strict)

## Who decides what (changed 2026-12-09 at Jim's request)
Jim delegates content decisions to the AI staff and only reviews final results.

**Decided by AI deliberation** (see `sops/00-ai-overleg.md`):
- **Gate 1 – Topic:** chosen by the GM after proposer, critic and fact-checker have weighed in.
- **Gate 2 – Script & shorts:** passes automatically only when the fact-check and critic pass; otherwise escalated to Jim.
- **Niche:** chosen by AI deliberation; recorded in DECISIONS.md.

**Only Jim:**
- **Gate 3 – Final result:** Jim reviews the rendered video, clips and thumbnail. This is the only permission to publish.
- Buy paid software or services, or create paid accounts.
- Exceed the monthly budget of €100 (incl. VAT).

Gate 3 is enforced in code: only the Telegram bot can record Jim's approval, after his click.
Claude Code is additionally blocked by a hook from publishing, recording Jim's approval, or buying.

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
- Hard stop: total spend in a budget month (the 21st to the 20th, incl. VAT) reaches €90 plus the buffer (what stayed under €90 in earlier budget months), never above €100.
- Cheapest model that does the job: Haiku for checks, Sonnet for writing.
