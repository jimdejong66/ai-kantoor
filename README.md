# AI Kantoor

Basis voor het AI Operations Center. Stap 1 van het plan: kennis (brain/), huisregels (CLAUDE.md),
medewerkers (.claude/agents), werkprocedures (.claude/skills) en een veiligheidshook.
De volledige pijplijn (5 workflows, Telegram-bot, weekrapport) staat in `ops/`; installatie en dagelijks gebruik in `docs/RUNBOOK.md`.
Gratis proefdraai zonder sleutels: `python -m ops.run demo`.

## Wat staat waar
| Map | Inhoud |
| --- | --- |
| `CLAUDE.md`, `.claude/rules/` | Korte huisregels die Claude Code elke sessie leest |
| `brain/` | Second Brain in 3 lagen, zie `brain/README.md`; werkprocessen in `brain/sops/` |
| `.claude/agents/` | researcher, scriptwriter, fact-checker, visual-director, analyst |
| `.claude/skills/` | retention-script, fact-check, youtube-seo, cost-report |
| `.claude/hooks/guard.py` | Blokkeert publiceren, goedkeuren, aankopen en budgetwijzigingen door Claude |
| `ops/` | Workflows, FFmpeg-engine, API-koppelingen, databaseschema, prompts |
| `docs/` | ARCHITECTURE (keuzes en waarom), ROADMAP, RUNBOOK, DASHBOARD, CLIPPING (clip-afdeling) |
| `ops/dashboard/` | Dashboard "AI Operations Center": `python3 ops/dashboard/build.py --open` |
| `deploy/` | Installatiescript en systemd-diensten voor de server |
| `.env.example` | Welke sleutels nodig zijn (echte waarden in `.env`, nooit committen) |

## Zelf in gebruik nemen op je Mac
1. Installeer Claude Code (zie https://code.claude.com/docs/en/quickstart) en log in met je Claude Pro-account.
2. Haal de repository op en open de map in Claude Code.
3. Test de beveiliging: vraag Claude `echo publish` uit te voeren; dat moet geblokkeerd worden.
4. Typ `/agents` om de medewerkers te zien.
