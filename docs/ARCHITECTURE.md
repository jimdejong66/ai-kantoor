# Architectuur

Kort: vijf vaste workflows in Python op een Hetzner-VPS, met de Claude API voor de denkstappen en
FFmpeg voor de montage. De AI-medewerkers beslissen via overleg over niche, onderwerp en script; Jim keurt alleen de eindvideo goed via Telegram. Claude Code (Claude Pro) is de
werkplaats om alles te bouwen en te onderhouden. Uitgebreid advies: zie het adviesdocument in het project.

## Optievergelijking (brief sectie 5, gecontroleerd 9 dec 2026)
| Optie | Status | Keuze | Reden |
| --- | --- | --- | --- |
| Claude Code CLI | Stabiel | Ja: bouwen, testen, handmatig draaien | Zit in Claude Pro |
| Subagents `.claude/agents/` | Stabiel | Ja: researcher, scriptwriter, fact-checker, visual-director, analyst | Voor werk in Claude Code; productie roept de API direct aan |
| Skills `.claude/skills/` | Stabiel | Ja: retention-script, fact-check, youtube-seo, cost-report; ffmpeg-render volgt in stap 3 | Zelfde procedures voor Claude Code en als bron voor de prompts |
| Agent Teams | Experimenteel, standaard uit | Nee | Gebruikt veel meer tokens; niet beschikbaar in `-p`/Agent SDK; onze stappen zijn lineair |
| MCP | Stabiel | Later (YouTube Analytics) | Voor de productie zijn gewone API-adapters eenvoudiger |
| Hooks | Stabiel | Ja | Blokkeren publiceren/goedkeuren/kopen; later kostencheck |
| Cloud scheduled tasks | Research preview | Optioneel: wekelijks rapport | Max. 1 run per uur per taak, beperkt netwerk, telt mee in Pro-limieten |
| Claude Managed Agents | Beta | Nee | $0,08 per sessie-uur + tokens; elke montage door een agent-loop kost tokens; of FFmpeg en grote mediabestanden praktisch werken is niet geverifieerd; je hebt toch nog een server nodig voor Telegram |
| Claude Agent SDK | Stabiel | Fase 2 | Voor een GM-agent die zelf plant; werkt met API-sleutel |
| Messages API | Stabiel | Ja: alle AI-stappen | Afgebakend, goedkoop, voorspelbaar; JSON-uitvoer voor storyboard en metadata |
| n8n + PostgreSQL | — | Nee, voorlopig | Extra systemen om te beheren; Python + SQLite volstaat voor 1 kanaal |
| Eigen Python + FFmpeg op VPS | — | Ja | FFmpeg-rendering vraagt een echte machine; CX33 ~€12/mnd incl. btw |

## Abonnement versus API
- **Claude Pro** (Jim): Claude Code interactief, eventueel een cloud scheduled task. Bevat geen API-tegoed.
- **Anthropic API-sleutel**: alle Claude-stappen in de workflows. Apart gefactureerd per gebruik, met een maximum in de Console.
- Productie gebruikt nooit Jims inlog- of sessietokens.

## Context per workflowstap (`ops/workflows/context.py`)
| Workflow | Model | Brain-bestanden als systeemprompt |
| --- | --- | --- |
| 1 Research | Sonnet | COMPANY, GOALS, NICHE, POLICIES, sops/01, laatste LEARNINGS |
| 2 Script | Sonnet | POLICIES, STYLEGUIDE, NICHE, sops/02, skill retention-script |
| 2 Fact-check | Haiku (aparte call) | POLICIES, skill fact-check; alleen script + bronnen |
| 3 Assets | geen LLM | — |
| 4 Render | geen LLM | — |
| 5 Analytics | Haiku | GOALS, sops/05, kostentabel |

## Status van een video
topic_selected (Gate 1, AI-overleg) → script_final (Gate 2, AI-overleg) → assets_done → rendered → awaiting_gate3 (privé op YouTube, bericht aan Jim) → video_approved (Gate 3, Jim) → published (ingepland via publishAt).
Afwijkingen: `escalated` (overleg kwam er niet uit), `rejected` (Jim keurde af), `failed` (technische fout).

## Code per workflow
| Stap | Bestand | Wat |
| --- | --- | --- |
| 1 | `ops/workflows/wf1_topics.py` | 5 voorstellen (web search), critic scoort, GM kiest top 3 |
| 2 | `ops/workflows/wf2_script.py` | bronnen, script, max 3 rondes fact-check + critic, metadata |
| 3 | `ops/workflows/wf3_assets.py` | ElevenLabs-stem met woordtijden, fal.ai-beelden, kaarten/grafieken (`ops/media_engine/visuals.py`) |
| 4 | `ops/workflows/wf4_render.py` | FFmpeg-montage (`ops/media_engine/render.py`): 16:9, 3 shorts 9:16, thumbnails, ondertitels |
| 5 | `ops/workflows/wf5_gate3.py` | privé upload + Gate 3-bericht; `ops/bot.py` verwerkt Jims klik |
| 6 | `ops/workflows/clipping.py` | clip-afdeling: bron ophalen + uitschrijven (`ops/integrations/clipsource.py`), Claude kiest momenten, 9:16 knippen (`ops/media_engine/clip.py`), Jim keurt met 🚀, views tellen; eigen timer elke 20 min, zelfde slot als `tick`. Zie `docs/CLIPPING.md` |
| — | `ops/workflows/report.py` | weekrapport (Haiku) naar Telegram, leerpunten naar LEARNINGS.md |
| — | `ops/workflows/training.py` | wekelijkse trainingsronde (Haiku, direct na het weekrapport): elke AI-medewerker krijgt een lessenboekje (max 10 lessen, `data/lessons/`) uit Jims feedback, afkeuringen, fact-check/criticus-bevindingen en kijkcijfers; het boekje gaat mee in zijn eigen prompt. Zichtbaar op het dashboard en via /lessen. |
| — | `ops/run.py` | één commando: `init`, `tick`, `bot`, `report`, `status`, `demo` |
Een systemd-timer draait elke 30 minuten `tick` (één stap, één video tegelijk); zie `deploy/`.
Bij twijfel gaat een video naar `escalated` en krijgt Jim een bericht. Alleen de Telegram-bot zet `video_approved`, na Jims klik.
Het overleg (voorsteller, criticus, fact-checker, GM als voorzitter) staat in `brain/sops/00-ai-overleg.md`; elk besluit komt in de tabel `ai_decisions`.
