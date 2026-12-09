# AI Kantoor

Productiesysteem voor een Engelstalig faceless YouTube-kanaal (long-form 16:9) met afgeleide shorts (9:16).
Eigenaar: Jim (geen programmeerervaring, werkt op een Mac). Communiceer met Jim in eenvoudig Nederlands;
alle content voor het kanaal is Engels.

## Lees eerst
- `brain/README.md` — hoe de Second Brain is ingedeeld (3 lagen) en wie wat mag wijzigen
- `brain/POLICIES.md` — harde regels: goedkeuringspoorten, anti-slop, kosten. Bij twijfel wint dit bestand.
- `docs/ARCHITECTURE.md` — hoe het systeem werkt en waarom

## Waar staat wat
- `brain/` — bedrijfskennis; `brain/sops/` — werkprocessen per workflow
- `ops/workflows/` — Python-orkestratie van de 5 workflows; status in SQLite (`data/state.db`)
- `ops/media_engine/` — FFmpeg: 16:9 montage en 9:16 clips
- `ops/integrations/` — adapters voor Anthropic, ElevenLabs, fal.ai, YouTube, Telegram
- `ops/schemas/` — databaseschema; `ops/prompts/` — prompts voor de Claude API
- `data/<video-id>/` — tijdelijke taakcontext per video (niet in git)

## Werkregels voor Claude
- Leg eerst in gewone taal uit wat je gaat doen en waarom; daarna pas uitvoeren.
- Niche, onderwerp en script beslissen de AI-medewerkers via overleg (`brain/sops/00-ai-overleg.md`).
- Nooit publiceren, de eindvideo goedkeuren, betalen, accounts aanmaken of het budget verhogen. Dat doet alleen Jim.
- Goedgekeurde brain-bestanden alleen wijzigen met Jims akkoord; nieuwe inzichten gaan naar `brain/LEARNINGS.md`.
- Elke betaalde API-call loopt via `ops/workflows/costs.py` (logt kosten, stopt bij €90 per maand incl. btw).
- Productie gebruikt een Anthropic API-sleutel, nooit de inlog of sessie van Jims Claude-abonnement.
- Geheimen alleen in `.env`, nooit in code of in brain/.
