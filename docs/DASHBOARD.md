# Dashboard "AI Operations Center"

Eén pagina die laat zien hoe het kantoor ervoor staat: medewerkers per afdeling, wie aan de beurt is,
live activiteit, kosten tegen het budget, weekdoelen, video's in productie en de roadmap.

## Tabbladen Kantoor en Cijfers
Bovenaan kies je **Kantoor** (een draaibaar 3D-kantoor met de medewerkers als robotjes) of **Cijfers** (dit dashboard).
De pagina onthoudt je keuze; `#kantoor` of `#cijfers` achter het adres kiest er direct een.
Het 3D-kantoor (`ops/dashboard/office3d.html`, three.js via cdnjs) gebruikt dezelfde gegevens: wie bezig is zit te werken met een
tekstwolkje, klik op een robotje voor uitleg en lessen, links staat wat op jou wacht. De Telegram-foto blijft het cijferdashboard.

## Bekijken op je Mac
```
python3 ops/dashboard/build.py --open
```
Dit maakt `data/dashboard/index.html` en opent hem in je browser. Geen installatie, geen kosten, geen account.

## Live webpagina met wachtwoord
Eenmalig vanaf je Mac (Terminal), daarna nooit meer:
```
ssh -t root@167.233.238.242 "cd /home/aikantoor/ai-kantoor && sudo -u aikantoor git pull -q && bash deploy/setup_dashboard.sh"
```
Je kiest een wachtwoord; het script geeft het webadres (`https://167-233-238-242.sslip.io`, gebruiker `jim`).
De server ververst het dashboard elke 15 minuten (timer `ai-kantoor-dashboard`), de pagina herlaadt zichzelf elke 5 minuten.
Gratis: Caddy als webserver met automatisch HTTPS-certificaat, sslip.io als webadres. Nieuw wachtwoord: script opnieuw draaien.

## Bekijken op je telefoon (Telegram)
Stuur `/kantoor` naar de bot. Je krijgt een afbeelding van het kantoor met een korte samenvatting
(wie aan de beurt is, kosten, wat op jou wacht) en het volledige dashboard als bestand voor je Mac.
Voor de afbeelding heeft de server eenmalig een browser nodig (gratis):
`.venv/bin/pip install playwright && .venv/bin/playwright install --with-deps chromium`, daarna de bot herstarten.
Zonder die browser stuurt de bot alleen de tekst en het bestand.

## Hoe het vanzelf groeit
Het script leest alleen wat er al is en schrijft niets terug:
- medewerkers uit `.claude/agents/`; geplande medewerkers (beeld, stem, montage, Telegram, publisher)
  worden vanzelf actief zodra hun bestand in `ops/` bestaat (zie `DEPARTMENTS` in `ops/dashboard/build.py`)
- niche, besluiten en roadmap uit `brain/` en `docs/`
- video's, kosten, AI-besluiten, clips en goedkeuringen uit `data/state.db` zodra de pijplijn die vult
- taakmappen `data/<video-id>/` met `script.md` en `deliberation.md`
- de laatste commits als kantoorlogboek

De pijplijn roept na elke stap `python3 ops/dashboard/build.py` aan (of `build()` + `render()` vanuit Python),
dan is het scherm altijd bij. Extra mappen meenemen: `--extra <map>` of de variabele `DASHBOARD_EXTRA`.

## Wat het (nog) niet doet
- Goedkeuren gebeurt niet hier maar via Telegram (stap 4). Het dashboard toont alleen wat op Jim wacht.
- Geen hosting: het is een bestand op de server of je Mac; via Telegram haal je het op. Een online versie of live verversen kan later (stap 5/8), alleen met Jims akkoord als het geld kost.

## Agenda
Het blok "Agenda" leest `docs/AGENDA.md` (punten van het team, via git) plus `data/agenda.json` op de server
(punten die Jim via Telegram toevoegt). In Telegram: `/agenda` bekijken, `/agenda 17-12 boekhouder bellen` toevoegen,
`/afgerond 2` afvinken. Code: `ops/dashboard/agenda.py`.

## Je wallets
In het blok Kantooroverzicht staan de wallets die je zelf bijkoopt (geen abonnementen), zonder dat je iets hoeft in te vullen:
- **fal.ai**: het saldo wordt elk uur automatisch opgehaald (gratis API van fal.ai, met de bestaande `FAL_KEY`).
  Lukt dat niet (bijv. sleutel zonder leesrecht op billing), dan staat er "saldo nu niet op te halen".
- **Claude API**: Anthropic geeft het saldo niet door via de API. Daarom staat er wat het kantoor deze maand verbruikte.
