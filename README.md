# AI Kantoor

Basis voor het AI Operations Center. Stap 1 van het plan: kennis (brain/), huisregels (CLAUDE.md),
medewerkers (.claude/agents), werkprocedures (.claude/skills) en een veiligheidshook.
De pijplijn (pipeline/) en Telegram-bot (bot/) volgen in stap 3 en 4.

## Wat staat waar
| Map | Inhoud |
| --- | --- |
| `CLAUDE.md` | Korte huisregels die Claude Code elke sessie leest |
| `brain/` | Second Brain: bedrijf, doelen, beleid, niche, stijl |
| `.claude/agents/` | Subagents: research-analist, scriptredacteur, kwaliteitscontroleur, finance |
| `.claude/skills/` | Procedures: script-schrijven, fact-check, kostenrapport |
| `.claude/hooks/guard.py` | Blokkeert publiceren, goedkeuren, aankopen en budgetwijzigingen door Claude |
| `.env.example` | Welke sleutels later nodig zijn (echte waarden in `.env`, nooit committen) |

## Zelf in gebruik nemen
1. Zet deze map in een privé GitHub-repository (of laat Claude dat doen zodra GitHub gekoppeld is).
2. Open de map in Claude Code (`claude` in de terminal, of de desktop-app).
3. Test de hook: vraag Claude om `echo publish` uit te voeren; dat moet geblokkeerd worden.
4. Typ `/agents` om de medewerkers te zien en vraag de research-analist om een nichevergelijking.

Vereist: Python 3 (voor de hook).
