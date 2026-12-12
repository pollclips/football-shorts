# Daily Shorts – één automatische YouTube Short per dag, drie weekthema's

**Eén video per dag, online om 00:00** (Brusselse tijd).

> **Sinds 12/12/2026: enkel voetbal** (op vraag van de eigenaar; town/dyk haalden nul views). Het formaat (quiz of verslag) volgt de gemeten views. De weekrotatie hieronder komt terug met `FOOTBALL_ONLY = False` in `shorts/facts.py`.

 Het thema wisselt per week volgens het
ISO-weeknummer van de publicatiedag (rest bij deling door 3):

| Rest | Thema | Inhoud |
|---|---|---|
| 1 | **Voetbal** | quiz over de topcompetities of verslag van een wereldclub (Real, Barça, City, Liverpool, Arsenal, United, Chelsea, PSG, Bayern) – Champions League krijgt voorrang |
| 2 | **In this town** | één echte plaats met iets heel ongewoons ("In this town, …"), met wereldkaart die inzoomt; elke dag een ander werelddeel |
| 0 | **Did you know** | verrassend feit (wetenschap, geschiedenis, dieren, ruimte, technologie) |

Voorbeeld: week 50 (2026) = In this town, week 51 = Did you know, week 52 = voetbal.

- Alles in het **Engels**, geen stem (enkel tekst in beeld + muziek), ±25–45 s, haak in de eerste 2 seconden.
- Feiten komen uit `content/facts.json`: **nagekeken, met bronnen**. Elk feit wordt maar één keer gebruikt.
- Beelden: zelf getekend (Natural Earth-kaart = publiek domein, Noto-emoji = OFL), geen auteursrechtproblemen.
- De video voor dag D wordt de avond ervoor gemaakt (feiten vanaf 17:00, voetbal vanaf 23:00 zodat de
  avondmatchen erin zitten) en ingepland op D 00:00. Lukt dat niet op tijd, dan komt hij zo snel mogelijk.

### Views opvolgen en automatisch bijsturen
- `shorts/stats.py` leest de publieke RSS-feed van het kanaal (views van de laatste 15 video's) → `stats.json`.
- **Alarm** als de mediaan van de 5 recentste video's die ≥ 2 dagen online staan **onder 200 views** zakt.
- Bij alarm passen de volgende video's zich automatisch aan: andere vormgeving (lettertype/achtergrond),
  bij voetbal het formaat dat het best scoorde (quiz), geen titelpatronen die slecht scoorden of net gebruikt zijn.
- Er komt (max. 1 keer per 3 dagen) een **GitHub-issue** met de cijfers en wat er aangepast is.
- Een geplande **Claude-controle** (elke dag) leest `stats.json`, vult de feitenbank aan en grijpt dieper in bij alarm.

### Werking
1. **GitHub Actions** kiest het thema en het verhaal (feitenbank of football-data.org).
2. Het maakt een Short van 1080×1920 in broadcast-stijl (kleuren per werelddeel/onderwerp/club, wipes, geluidseffecten).
3. De video komt op de tak `media` (enkel de laatste dagen) en wordt doorgestuurd naar **Make**.
4. Make zet hem op YouTube.

Kosten: €0 (GitHub publieke repo, football-data.org gratis plan, Make gratis plan).

## Eenmalige instellingen

### GitHub-secrets
Repository → **Settings → Secrets and variables → Actions → New repository secret**

| Naam | Waarde |
|---|---|
| `FOOTBALL_DATA_API_KEY` | sleutel uit de mail van football-data.org |
| `MAKE_WEBHOOK_URL` | adres van de Custom webhook in Make |

### Make-scenario
1. **Webhooks → Custom webhook** (naam `youtube-short`), adres kopiëren naar het secret hierboven.
2. In GitHub: **Actions → Daily Short → Run workflow → mode: `test`**.
   Make ontvangt dan de voorbeeldvideo en leert zo welke velden er binnenkomen.
3. Voeg na de webhook **YouTube → Upload a Video** toe en koppel je kanaal (*Sign in with Google*).
   Vul de velden zo in (de exacte namen in Make kunnen licht verschillen):

   | Veld in Make | Waarde uit de webhook |
   |---|---|
   | Video (via URL) | `video_url` |
   | Title | `title` |
   | Description | `description` |
   | Tags | `tags` |
   | Privacy status | **Private** |
   | Publish at / scheduled time | `publish_at` |
   | Category | Sports |
   | Made for kids | No |

   Vraagt de module een bestand in plaats van een URL? Zet er dan **HTTP → Get a file** tussen
   (URL = `video_url`) en geef het resultaat door aan de YouTube-module.
4. Zet het scenario **ON** met *Immediately as data arrives*.
5. Start de test nog één keer. In YouTube Studio staat de video dan als *Gepland* (00:00).
   (Staat Privacy op **Public**, dan negeert YouTube `publish_at` en gaat de video meteen online bij het uploaden.)
   Staat er *Privé (vergrendeld)*, laat het weten: dan schakelen we over op een andere uploadroute.

## Handmatig starten
**Actions → Daily Short → Run workflow**

- `theme` – `auto` (thema van de week), `football`, `town` of `dyk`
- `format` – (voetbal) `auto`, `recap` (verslag), `preview` (voorbeschouwing + poll) of `quiz`
- `auto` – nieuwe video maken en posten
- `test` – de voorbeeldvideo (Man City 7 from 7) naar Make sturen
- `dry-run` – enkel maken; de video staat dan als download onder de run (*Artifacts*)
- `preview` – maken en bewaren in `previews/` (niet posten); met `day` kies je een andere dag,
  met `samples` komen er korte stemvoorbeelden bij in `previews/voices/`
- `force` aanvinken – opnieuw maken, ook als er voor die dag al een video is

## Stem
Standaard staat de stem **uit** (enkel muziek). Wil je ze toch voor één video: vul bij *Run workflow* een stem in (bv. `am_michael`).
De voice-over komt van **Kokoro** (open-source, draait gratis in GitHub Actions; het model wordt één keer
gedownload en daarna bewaard in de cache). Andere stemmen: bv. `bm_george` (Brits) of `af_heart`.
Lukt de stem een keer niet, dan wordt de video toch gemaakt (zonder stem).

## Muziek
Zet nummers uit de gratis YouTube Audiotheek in `music/`. Leeg = zelfgemaakte rechtenvrije beat.
Met stem speelt de muziek zachter op de achtergrond.

## Mappen
- `shorts/` – de code (data, verhaal, stem, kleuren, video, muziek, verzenden)
- `previews/` – proefvideo's (enkel de laatste 6 blijven staan)
- `videos/` – oude video's (vroegere versie); nieuwe video's staan op de tak `media` (laatste 4 dagen)
- `shorts/broadcast.py` – de broadcast-vormgeving; `STYLE=classic` (repository-variabele) zet de oude stijl terug
- `history.json` – welke verhalen/feiten al gebruikt zijn (om herhaling te vermijden)
- `stats.json` – views per video en de alarmstatus (wordt automatisch bijgewerkt)
- `content/facts.json` – feitenbank voor *In this town* en *Did you know* (met bronnen)
- `assets/world.json.gz` – wereldkaart (Natural Earth, publiek domein); `assets/emoji/` – Noto Color Emoji (SIL OFL)
- `shorts/facts.py` – weekthema's en feitenvideo's; `shorts/stats.py` – views en bijsturing; `shorts/worldmap.py` – kaart
- `samples/test_short.mp4` – voorbeeldvideo voor de koppeltest
- `fonts/` – lettertypes Anton en Inter (SIL Open Font License)
