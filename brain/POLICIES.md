# Policies (strict)

## Human-in-the-loop: only Jim decides
No agent, script or workflow may do any of these without Jim's explicit approval
(Telegram inline button or dashboard):
1. Choose the final niche.
2. Approve a video topic.
3. Approve a final script.
4. Publish videos or shorts (uploads stay private/unlisted until Jim publishes).
5. Buy paid software or services, or create paid accounts.
6. Exceed the monthly budget of €100.

Approval is enforced in code (pipeline state + bot), not only in prompts.
Claude Code is additionally blocked by a hook from running publish or purchase commands.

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
- Every paid API call goes through `pipeline/costs.py` and is logged.
- Cheapest model that does the job: Haiku for checks, Sonnet for writing.
