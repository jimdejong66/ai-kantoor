# Clip-afdeling (test vanaf 12 december 2026)

De clip-afdeling maakt korte clips (9:16) uit video's van betaalde campagnes, zoals Whop Content Rewards.
Je wordt betaald per 1000 goedgekeurde views. De clips komen op een **apart YouTube-kanaal**, nooit op Made or Broke.

## Wat jij één keer regelt
Alleen jij maakt accounts aan. Het kost niets.

1. **Clipkanaal maken**: open YouTube met het kantooradres → klik op je profielfoto → *Instellingen* →
   *Een nieuw kanaal maken* (of *Kanaal toevoegen of beheren*). Kies een eigen naam, zonder "Made or Broke" erin.
2. **Clipkanaal koppelen**: stuur `/koppelclips` naar de bot. Open de link, log in en kies het **clipkanaal**.
   Je komt daarna op een pagina die niet laadt (*localhost*). Dat hoort zo. Kopieer het hele adres uit de adresbalk
   en plak het als bericht in de bot. De bot meldt "Clipkanaal ... is gekoppeld".
   - Krijg je "Toegang geblokkeerd"? Voeg het Google-account toe als testgebruiker in Google Cloud
     (*APIs en services → OAuth-toestemmingsscherm → Testgebruikers*), of zet de app op *In productie*.
3. **Content Rewards**: sinds 8 oktober 2026 draait Content Rewards op een eigen site:
   **contentrewards.com/discover** (inloggen met je Whop-account). Zoek een campagne die YouTube Shorts toestaat en doe mee.

## Een campagne starten
Stuur in de bot één bericht:

`/campagne <campagnelink> <link naar de video> <$ per 1000 views>`

Voorbeeld: `/campagne https://contentrewards.com/... https://drive.google.com/... 1,25`

- Het bedrag staat op de campagnepagina (bijv. "$1.25 / 1K views").
- Meer video's voor dezelfde campagne: `/bron <nr> <link>`. Het nummer zie je met `/clips`.
- Een Google Drive- of Dropbox-link werkt het best. YouTube blokkeert soms downloads vanaf servers.
- Regels van de campagne (verplichte hashtags, naam noemen): `/regels <nr> <tekst>`. Hashtags en @-namen komen dan
  vanzelf in de beschrijving, en de Clip-scout houdt er rekening mee.
- Vraagt de campagne om een oproep (CTA) in beeld: `/cta <nr> <tekst>`, bijv. `/cta 1 Watch full episodes on CWE Network`. Meerdere oproepen? Zet er `|` tussen; de clips wisselen ze af.
- Moet je per clip de juiste persoon taggen: zet in `/regels` na het woord `Cast:` de namen met hun @-account. De @-accounts vóór `Cast:` komen bij elke clip; uit de cast kiest het team per clip wie erin zit (bij twijfel niemand). Je ziet het in Telegram bij "Getagd".
  Die staat dan de laatste 4 seconden van elke clip in beeld en bovenaan de beschrijving.
- Heel grote bronbestanden (meer dan 8 GB) worden geweigerd, omdat de schijf van de server klein is.
- Campagne stoppen: `/campagnestop <nr>`.

## Wat er daarna vanzelf gebeurt
1. De server haalt de video op en schrijft gratis uit wat er gezegd wordt.
2. De Clip-scout (Claude) kiest de beste momenten van 10–20 seconden (reacties eerst, de grap binnen 2 seconden), met een eigen reactiezin en een inzoom op de punchline, elk met een eigen hook, titel en hashtags.
3. De Knipper maakt er 9:16-clips van in de stijl van grote clipaccounts (zie hieronder).
4. Je krijgt maximaal **5 clips per dag** in Telegram, met de knoppen **🚀 Plaatsen** en **❌ Overslaan**.
   Wachten er 2 of meer? Dan staat in het vastgepinde bericht **🚀 Alles plaatsen** (of stuur `/plaatsalles`).
5. Na 🚀 staat de clip direct online en krijg je de YouTube-link plus de Whop-link.
   **Dien hem binnen 30 minuten in bij de campagne**. Dat moet met de hand, want er is geen koppeling om dat automatisch te doen.
   Druk daarna op **✅ Ingediend**.
6. De Clip-teller haalt elk uur de views op en rekent de verwachte opbrengst uit
   (views ÷ 1000 × bedrag, min ±10% Whop-kosten). De best en slechtst lopende clips (YouTube + TikTok samen) gaan mee naar de volgende keuze.
7. Na **14 dagen** krijg je een evaluatie en pauzeert de afdeling. Met `/clipsdoor` gaat hij verder.

`/clips` toont de stand. Op het dashboard staat de afdeling "Clipping" met een eigen blok.

## Kosten
- Knippen, ondertitelen, uploaden en views tellen: gratis (op je eigen server en via de gratis YouTube-koppeling).
- Momenten kiezen door Claude: ongeveer €0,05–0,25 per bronvideo. De afdeling heeft een eigen limiet van
  **€5 per maand**, en de stop bij €90 voor het hele kantoor blijft gelden.

## Als het niet lukt
| Melding | Wat te doen |
| --- | --- |
| "YouTube blokkeert downloads vanaf de server" | Stuur een Google Drive- of Dropbox-link van de campagne met `/bron` |
| "Geüpload, maar YouTube heeft de clip op privé gezet" | Google-projecten die YouTube nog niet heeft gecontroleerd mogen alleen privé uploaden. Vraag gratis een controle aan via het formulier [YouTube API Services audit](https://support.google.com/youtube/contact/yt_api_form). Claude helpt met het invullen |
| "Het clipkanaal is nog niet gekoppeld" | `/koppelclips` |
| ⛔ Clip-afdeling gepauzeerd (budget) | Normaal. Volgende maand gaat hij vanzelf verder |

## Huisstijl clipkanaal
- Stuur `/clipstijl` in de bot: banner, beschrijving en trefwoorden komen op Clip Drop Daily, en de bot stuurt het logo.
- De profielfoto kan YouTube niet via de koppeling zetten: YouTube Studio → Aanpassen → Branding → Foto → het logo uit Telegram.
- Bestanden en het maakscript staan in `assets/brand_clips/`. Bij een nieuwe campagne de zin "Now dropping" in `description.txt` aanpassen.

## Instagram en TikTok (13 dec 2026)
- Na 🚀 plaatst de bot de clip ook op Instagram (Reel + story) en zet hem als **concept** in je TikTok-app.
  Je krijgt in Telegram de links en de tekst om bij TikTok te plakken.
- Waarom TikTok als concept: TikTok zet alles van niet-gekeurde apps op privé, en keurt tools voor je eigen account niet.
- Link-sticker in de Instagram-story en de TikTok-story met QR-code kunnen niet automatisch: die doe je zelf.
- Koppelen (eenmalig, via Telegram):
  - Instagram: `/koppelinsta <token>` (token uit het Meta-ontwikkelaarsdashboard, zie stappenplan in de chat).
  - TikTok: `/tiktokapp <client key> <client secret>`, dan `/koppeltiktok` en het adres van de lege pagina terugplakken.
  - TikTok-weergaven op het dashboard (14 dec): zet in het TikTok-ontwikkelaarsportaal bij je app onder Scopes ook `video.list` aan
    (Display API), sla op, en stuur daarna opnieuw `/koppeltiktok`. Instagram-weergaven geef je zelf door met `/weergaven instagram <aantal>`.
- Instagram haalt de video op van de server via de map `/pub/` van de dashboardpagina (zonder wachtwoord, willekeurige
  bestandsnamen, direct weer verwijderd). Die map zet `deploy/caddy_public.sh` vanzelf aan bij de automatische update.


## Groeistijl (14 dec 2026, naar voorbeeld van @liuclipper)
- **Ondertitels:** één woord tegelijk, groot geel (lettertype Anton), met een 'pop'. Uitroepen en kernwoorden zijn groter.
- **Beeld:** vult het hele scherm (ingezoomd op het midden). Zitten er veel mensen naast elkaar? `/clipbeeld breed`
  toont weer het hele beeld met een wazige achtergrond; `/clipbeeld vol` zet het terug.
- **Hook:** een korte zin zoals een fan hem zou tweeten, met hooguit één emoji, de hele clip in beeld.
- **Geluidsregels:** soms een korte regel als *LAUGHS* of *RECEIVES A CALL*, alleen als het uit de tekst blijkt.
- **Hashtags per platform:** TikTok tot 10 (campagne-hashtags eerst, dan specifiek, dan #fyp #foryou #viral);
  Instagram 5; YouTube gebruikt ze als tags.
- **TikTok-weergaven per clip** worden gekoppeld via het begin van de titel in je TikTok-tekst. Plak de tekst dus
  zoals de bot hem geeft.
- Tip voor de bio op alle platforms: "Fan clips | Not affiliated".

## YouTube blokkeert de server (cookies, 14 dec 2026)
YouTube vraagt servers in datacenters om in te loggen. Daarom stuur je één keer je YouTube-cookies:
0. Belangrijk: exporteer in een **incognitovenster** en sluit dat direct daarna. In een gewoon venster vernieuwt YouTube de cookies terwijl je surft, waardoor de kopie ongeldig wordt ("The page needs to be reloaded").
1. Installeer in Chrome de extensie [Get cookies.txt LOCALLY](https://chromewebstore.google.com/search/get%20cookies.txt%20locally).
2. Open [youtube.com](https://www.youtube.com) en log in met het **kantooraccount** (niet je eigen hoofdaccount).
3. Klik op het extensie-icoon en kies **Export**. Er komt een bestand `www.youtube.com_cookies.txt` in Downloads.
4. Sleep dat bestand in de chat met de bot en zet als bijschrift `/ytcookies`.
De bot zet geblokkeerde video's dan opnieuw in de rij. Werken ze na een paar weken niet meer, herhaal dan stap 2-4.

## Gesplitst scherm en Kick-kanalen (20 dec 2026)
- De looktest heeft een derde onderdeel: **beeld** = vol scherm of gesplitst scherm (clip boven, bewegend vulbeeld onder). De bot wisselt af en kiest na 5 gemeten clips per variant zelf de winnaar (zie /clips).
- Vulbeeld: `/vulbeeld <link>` haalt gameplay op (zonder geluid, max 20 min). Gebruik alleen beeld dat vrij te gebruiken is ("no copyright gameplay") of dat je zelf hebt opgenomen. Zonder vulbeeld gebruikt de bot eigen "satisfying" animaties (stuiterballen in een ring, slingergolf), door code gemaakt en dus gratis en zonder copyright. `/vulbeeld wis` haalt alles weg.
- `/campagne` mag nu ook alleen een kanaal krijgen, bijvoorbeeld `/campagne https://kick.com/cartier2real 1 Cartier2Real`: de bot volgt dat kanaal en pakt zelf de nieuwste afgelopen stream. Volgt de bot meerdere kanalen, dan wisselen ze om de beurt.
