# Runbook: hoe je het kantoor gebruikt

## Sinds 27 dec 2026: de rare-werelden-serie is het hoofdproject
- **Emberfall op pauze, clipping gestopt.** Alles blijft bewaard. Weer aan: `/emberfall aan` en `/clipdrop aan`.
- `/emberfall` laat zien wat er nog ingepland staat op YouTube (dat gaat vanzelf live).

## Emberfall (YouTube Shorts), als het aan staat
- **Wat draait:** Emberfall, ma/wo/vr 19:00 NL. De server schrijft en maakt zelf het volgende deel als er minder
  dan 2 ingepland staan en er niets op jou wacht. Je krijgt het in Telegram met **✅ Goedkeuren** (dan pas naar
  YouTube Shorts, ingepland) of **❌ Afkeuren** (het schema wacht tot dat deel goed is).
- **Beeld:** alle scènes eerst als stilstaand beeld; alleen de hook, de cliffhanger en max. 1 actiescène worden
  5 s echte video (fal.ai). Vaste personages uit `assets/characters/` of via `/karakter <naam>` met een foto.
- **Budget:** Emberfall max €25 per budgetmaand (21e t/m 20e, Claude + fal.ai); bij de grens pauzeert het tot de 21e.
- **Proefrun:** `/test_emberfall_dry [nr]` = script + kostenberekening, zonder fal.ai en ElevenLabs.
- **Proef volledig bewegend:** `/proef_beweging [nr]` = één deel waarin álle scènes video zijn (goedkoper
  videomodel, beeldwissel ± elke 2-3 s), ± €3-5, harde grens €6. Alleen ter vergelijking; er wordt niets geüpload.
- **Uit:** Made or Broke, TikTok en Instagram/Meta (config: `MOB_ENABLED`, `SOCIAL_ENABLED`; de code staat er nog, maar doet niets en kost niets).
- **Server bijwerken:** automatisch elke 10 minuten als de tests slagen (Jim, 17 dec). `/autoupdate uit` zet dat
  stil; `/update_server` + **Bevestigen** installeert meteen.


## Wat Jim dagelijks doet
Niets, tot er een Telegram-bericht komt "🎬 Klaar voor jouw beoordeling (Gate 3)". Dan:
1. Open de link naar de (privé) video en de 3 shorts. Je bent ingelogd op YouTube, dus je kunt ze zien.
2. Kijk naar de thumbnail en het overzicht van alle beelden.
3. Druk op **✅ Goedkeuren** (video wordt ingepland op het volgende vaste moment: ma/wo/vr 16:00 NL-tijd,
   shorts de dagen erna) of **❌ Afkeuren** (blijft privé; stuur daarna één zin waarom, het team leert ervan).

## Telegram-commando's
| Commando | Wat het doet |
| --- | --- |
| `/status` | Laatste 10 video's en hun stand |
| `/kosten` | Kosten deze maand incl. btw, per dienst, tegenover de stop van €90 |
| `/stop` | **Noodstop**: geen enkele betaalde stap meer, tot je `/start` stuurt |
| `/start` | Weer verder na een noodstop |

Elke maandag 08:00 krijg je een weekrapport (kijkcijfers, kosten, wat het team heeft geleerd).

## Wat er automatisch gebeurt (elke 30 minuten één stap)
1. Onderwerpen: researcher stelt 5 voor, critic scoort, GM kiest de beste 3 (≥20/30). Alleen bij geen enkele voldoende krijg je bericht.
2. Script: bronnen, script, fact-check + critic, max 3 rondes. Lukt het niet: onderwerp overgeslagen, jij krijgt bericht.
3. Stem (ElevenLabs) + max 40 AI-beelden (fal.ai) + kaarten en grafieken door code.
4. Montage: hoofdvideo 16:9, 3 shorts 9:16, thumbnails.
5. Privé uploaden naar YouTube en het Gate 3-bericht naar jou.

Eén video tegelijk, maximaal 3 per week. Elke betaalde stap wordt vooraf gecontroleerd tegen €7,10 per pakket
en €90 per maand (incl. btw). Wordt een grens geraakt, dan pauzeert alles en krijg je "⛔ Gepauzeerd".

## Gratis proefdraai (zonder sleutels)
`python -m ops.run demo` maakt met nep-stem en nep-beelden een echte mp4 in `data/<video>/final/`.
Snelle controles: `python -m tests.test_core`.

## Eenmalige installatie
Claude doet het technische deel; Jim doet alleen de stappen met betaalgegevens of inloggen.
1. **Accounts** (zie het abonnementenoverzicht): Anthropic API, ElevenLabs, fal.ai, Hetzner, Google Cloud, Telegram-bot.
2. **Server**: Hetzner CPX12 (CX33 was niet leverbaar, dec 2026), Ubuntu 24.04, met je SSH-sleutel. Dan als root:
   - `ssh-keygen -t ed25519 -f /root/.ssh/github -N "" -q && cat /root/.ssh/github.pub` → als alleen-lezen deploy key in GitHub zetten
   - `GIT_SSH_COMMAND="ssh -i /root/.ssh/github -o StrictHostKeyChecking=accept-new" git clone git@github.com:jimdejong66/ai-kantoor.git /home/aikantoor/ai-kantoor`
   - `bash /home/aikantoor/ai-kantoor/deploy/setup_server.sh`
   De server heeft een "deploy key" (alleen-lezen) op GitHub nodig om de privé-repository op te halen.
3. **Sleutels**: vul `.env` op de server in (`nano /home/aikantoor/ai-kantoor/.env`). Nooit in chat of e-mail plakken.
4. **YouTube koppelen** (op je Mac, want er opent een browser):
   - Google Cloud: project maken, "YouTube Data API v3" en "YouTube Analytics API" aanzetten,
     OAuth-toestemmingsscherm "External", daarna **Publish app / In production** (anders verloopt de koppeling na 7 dagen;
     de waarschuwing "app niet geverifieerd" is bij eigen gebruik normaal — onzeker of Google dit later aanscherpt).
   - OAuth-client "Desktop app" downloaden als `secrets/client_secret.json`.
   - `python -m ops.integrations.youtube auth` → inloggen met het kanaal-account → `secrets/youtube_token.json`.
   - Dat bestand naar de server kopiëren: `scp secrets/youtube_token.json root@<server>:/home/aikantoor/ai-kantoor/secrets/`.
5. **Controle**: stuur `/status` naar je bot. Antwoord = alles draait.

## Als er iets misgaat
| Melding | Wat te doen |
| --- | --- |
| ❗ Er ging iets mis … status 'failed' | Vraag Claude Code: "kijk naar de failed video in data/ en de log (`journalctl -u ai-kantoor-tick`)" |
| ⛔ Gepauzeerd (budget) | Normaal gedrag. Volgende maand gaat het vanzelf verder; budget verhogen kan alleen Jim in `.env` |
| ⚠️ Script kwam niet door de fact-check | Niets doen; het team kiest een ander onderwerp |
| Geen berichten meer | `/status`. Geen antwoord: server herstarten in de Hetzner-console |

Een vastgelopen video opnieuw proberen: in de database de status terugzetten naar de laatste goede stap
(`topic_selected`, `script_final`, `assets_done` of `rendered`); de beelden die al betaald zijn, worden hergebruikt.

## Muziek (optioneel)
Zet een rechtenvrij muziekbestand (`.mp3`, bijv. uit de YouTube Audio Library) in `assets/music/`. Het wordt zacht
onder de stem gemixt. Zonder bestand: alleen stem.
