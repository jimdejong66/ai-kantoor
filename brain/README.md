# Second Brain

Gedeeld bedrijfsgeheugen voor Jim, Claude Code en de productie-workflows. Markdown in git: gratis,
leesbaar en elke wijziging is terug te zien. Dynamische gegevens (videostatus, kosten, timestamps)
staan in SQLite, zie `ops/schemas/schema.sql`.

## Drie lagen
| Laag | Bestanden | Wie mag wijzigen |
| --- | --- | --- |
| 1. Goedgekeurd: feiten, regels, besluiten | COMPANY, GOALS, POLICIES, NICHE, STYLEGUIDE, SYSTEMS, DECISIONS, sops/ | Alleen met Jims akkoord. Claude Code vraagt toestemming per wijziging (settings.json) |
| 2. Observaties en voorstellen | LEARNINGS.md | Agents en workflows mogen toevoegen, met datum, herkomst en betrouwbaarheid. Jim promoveert een inzicht naar laag 1 |
| 3. Tijdelijke taakcontext | `data/<video-id>/` (niet in git) | De workflow van die video; wordt na publicatie gearchiveerd |

## Hoe productie-workflows hun context krijgen
De workflows draaien buiten Claude Code, als Python op de VPS, en roepen de Claude API direct aan.
Ze lezen CLAUDE.md niet. In plaats daarvan:
1. `ops/workflows/context.py` laadt per stap een vaste set brain-bestanden (bijv. Workflow 2: POLICIES, STYLEGUIDE, NICHE, sops/02-script.md).
2. Die tekst gaat als systeemprompt mee, met prompt caching zodat herhaling bijna niets kost.
3. Daarna volgt de taakcontext uit `data/<video-id>/`.
Welke bestanden per stap meegaan, staat in `docs/ARCHITECTURE.md`. Als later de Agent SDK wordt gebruikt,
kan die CLAUDE.md, rules en skills zelf laden.
