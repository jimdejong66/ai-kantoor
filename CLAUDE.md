# AI Kantoor

Productiesysteem voor een Engelstalig faceless YouTube-kanaal (long-form 16:9) met afgeleide shorts (9:16).
Eigenaar: Jim. Communiceer met Jim in het Nederlands; alle content voor het kanaal is Engels.

## Lees eerst
- `brain/COMPANY.md` — wat het bedrijf doet
- `brain/GOALS.md` — doelen en budget
- `brain/POLICIES.md` — harde regels (goedkeuring, anti-slop, kosten). Bij twijfel wint dit bestand.
- `brain/STYLEGUIDE.md` en `brain/NICHE.md` — stijl en niche (niche nog niet gekozen)

## Architectuur
- `pipeline/` — Python, één script per stap: topic → script → voice → visuals → render → shorts → upload (als privé).
  Status per video in SQLite (`data/state.db`), alle bestanden per video in `data/<video-id>/`.
- `bot/` — Telegram-bot met inline knoppen voor de goedkeuringspoorten.
- `prompts/` — prompts die de pijplijn naar de Claude API stuurt.
- `.claude/agents/` en `.claude/skills/` — de "medewerkers" en hun werkprocedures voor werk in Claude Code.

## Werkregels voor Claude
- Leg eerst uit wat je gaat doen en waarom, in begrijpelijk Nederlands; daarna pas uitvoeren.
- Nooit publiceren, betalen, accounts aanmaken of het budget verhogen. Dat doet alleen Jim (zie POLICIES).
- Elke externe API-call loopt via `pipeline/costs.py`, dat kosten logt en stopt bij €90 per maand.
- Modellen: Haiku voor controles en samenvattingen, Sonnet voor scripts en onderwerpvoorstellen. Geen Opus in de pijplijn.
- Geheimen alleen in `.env` (staat in `.gitignore`), nooit in code of in brain/.
- Houd dit bestand kort; details horen in brain/ of in een skill.
