# AI Documentaries — Avsnittsspecifikation

> **Syfte:** Detta dokument styr hur ett avsnitt produceras — dramaturgi, roller, musik, röstuttryck och faktaregler.
> Ändra här och be Claude Code uppdatera pipeline/prompts accordingly.

---

## 1. Varumärke och obligatorisk öppning

- Podcastserien heter **"AI Documentaries"** — översätts ALDRIG till annat språk

### Öppningssekvens (obligatorisk ordning)

1. **Signaturmelodi** — fast ljudfil spelas upp (`resources/AI Documentaries - Signaturmelodi.mp3`)
2. **Hook** — 2–4 klipp plockade från akt 2–3, lyssnaren kastas direkt in i berättelsen utan kontext eller presentation. Claude identifierar lämpliga ställen i manuset och skriver om dessa segment *på plats i akt 2–3* så att de är naturligt korta och fungerar som självständiga klipp. Samma segment används sedan i sin naturliga position i avsnittet — ingen ny TTS genereras, exakt samma ljud spelas på båda ställena.
3. **Kort sammanfattning** — fångar lyssnaren utan att avslöja slutet
4. **Välkomstfras** — talas av Berättaren, varierar mellan avsnitt

### Avslutningssekvens

1. Avsnittsspecifik outro-musik (genereras av musiksteget — kategori `outro`)
2. **Signaturmelodi (outro)** — valfri fast ljudfil (`resources/AI_Documentaries_Outro.m4a`). Saknas filen avslutas avsnittet utan signaturoutro.

### Välkomstfrasen

- Claude skapar en välkomstfras i stil med följande exempel — kan vara exakt som ett exempel eller en egen variant:
  - *"Välkommen till A-I Documentaries som idag handlar om [ämnet]."*
  - *"Det här är A-I Documentaries. Idag kommer vi att prata om [ämnet]."*
  - *"I dagens avsnitt av A-I Documentaries tittar vi närmare på [ämnet]."*
- `A-I Documentaries` uttalas alltid med bokstavering — inbäddat som `[language: english] A-I Documentaries[/language]` i TTS-texten

---

## 2. Avsnittsformat

Väljs när avsnittet skapas. Styr berättarstil, rollantal och musikkaraktär.

| Format | Kod | Beskrivning |
|--------|-----|-------------|
| **Narrativ dokumentär** | `narrative_dramatic` | Standard. Dramaturgisk, filmatisk berättelse med flera röster, vittnen och musikalisk dramaturgi. |
| **Faktabaserat/pedagogiskt** | `factual_educational` | Förklarande, strukturerat. Max en expert utöver berättaren. Inga fiktiva vittnen. Lugn musik. |
| **Blandat** | `mixed` | Berättande hook → faktaförklaring → perspektiv. Max en narrativ röst utöver berättaren. |

---

## 3. Dramaturgi

### Struktur

- **Exakt 3 akter** med tydlig dramaturgisk båge
- Akt 1: Uppbyggnad och kontext — **kortast** (~25% av totalordantalet)
- Akt 2: Konflikt och kärna — **längst** (~48% av totalordantalet)
- Akt 3: Klimax, konsekvenser och avslutning — **medellång** (~27% av totalordantalet)

- **Titel:** Kort och fängslande — max ~6 ord. Måste få plats på omslagsbilden utan radbrytning.

### Innehållskrav

- **Perifera personer** ska inkluderas — inte bara huvudpersoner. Grannar, kollegor, familj, vittnen.
- **Organisationer och länder** som påverkades ska lyftas fram — bredda perspektivet
- Täck in: vinnare, personliga tragedier och framsteg som följd av händelserna

### Hook — syfte och metod

**Syfte:** Lyssnaren kastas direkt in i berättelsen utan presentation eller kontext — *in medias res*. Effekten är att lyssnaren hör något dramatiskt, förstår ingenting ännu, och vill veta mer. Hooken är skälet till att lyssnaren stannar kvar.

**Metod:** Claude skriver alla tre akter och granskar sedan manuset i ett separat steg. Claude identifierar 2–4 ställen i akt 2–3 som lämpar sig som hook-klipp och skriver om dessa segment *på plats* så att de:

- är naturligt korta och självständiga — fungerar utan omgivande kontext
- samtidigt flödar naturligt i sitt ursprungssammanhang i akt 2–3

Segmenten markeras och kopieras som referenser till början av akt 1. Eftersom texten är identisk används samma ljudfil på båda ställena — ingen extra TTS-generering.

**Urvalsprinciper:**

1. **Föredra vittnen och deltagare** som upplever något just nu — inte analytiker som förklarar i efterhand
2. **Dramatisk ordning**, inte kronologisk — starkaste klippet först
3. **Helst olika talare** bland de valda segmenten
4. Segmentet måste fungera **både** som standalone-klipp och i sin ursprungskontext — Claude balanserar båda rollerna vid omskrivningen

---

## 4. Längd och tempo

| Parameter | Värde |
|-----------|-------|
| Talhastighet | **150 ord/minut** |
| Standardlängd | **22 minuter** |
| Förinställda längder | 15, 22, 30, 45 min — eller manuell inmatning |
| Ordmål | `målminuter × 150` — fördelat 25/48/27% på akt 1/2/3 |

---

## 5. Roller

Berättaren är alltid med. Övriga roller väljs av AI baserat på ämne och research-underlag.

**Berättarrösten är fast** — den konfigureras via `NARRATOR_VOICE_ID` i `.env` och är densamma i alla avsnitt på samma språk. Den designas inte per avsnitt. Alla övriga roller designas färska varje gång.

### Fasta roller

| Roll | Kod | Språkstil |
|------|-----|-----------|
| **Berättare** | `narrator` | Vardagligt men utbildat och insatt. Som en erfaren radiodokumentärproducent. Neutral, auktoritativ. |
| **Expert** | `expert` | Väldigt utbildat och raffinerat. Tyngd och precision. I stil med **Leif GW Persson** och **Joakim Passikivi**. |
| **Historiker** | `historian` | Utbildat men tillgängligt. Berättande, kronologiskt. Ger historisk kontext. |
| **Psykolog** | `psychologist` | Analytiskt empatisk. Typiskt psykologspråk men förståeligt. Reflekterande. |

### Dynamiska roller (per avsnitt)

| Roll | Kod | Språkstil |
|------|-----|-----------|
| **Vittne / Ögonvittne** | `witness` | Vardagligt. Personligt, känsloladdat, autentiskt. |
| **Deltagare** | `participant` | Anpassat efter vem personen är — bonde, arbetare, politiker, officer talar olika. |
| **Journalist** | `journalist` | Professionellt men engagerat. Ställer frågor, sammanfattar. |
| **Analytiker** | `analyst` | Sakligt, distanserat, analytiskt. |

### Könsfördelning

Det ska finnas både manliga och kvinnliga karaktärer. Fördelningan kan variera mellan avsnitten, men ska vara hyfsat jämnt fördelad. Gäller fiktiva och konstruerade roller — verkliga historiska personer behåller sitt faktiska kön.

### Antal roller

- Minimum: 1 (enbart Berättare, tillåtet för `factual_educational`)
- Maximum: 7
- `narrative_dramatic`: 2–7 roller
- `factual_educational`: 1–3 roller (Berättare + ev. Expert/Historiker/Psykolog)
- `mixed`: 2–4 roller

---

## 6. Musik

### Musiktyper per avsnitt

| Typ | Tid | Placering |
|-----|-----|-----------|
| Intro-musik | ~45 sek | Direkt efter signaturmelodin — per-avsnitt genererad |
| Bakgrundsmusik | Varierar | Under valda talsegment (`background_music: true`) — se avsnitt 8 |
| Övergångsmusik | 5–15 sek | Automatiskt vid varje aktgräns — kort och subtil |
| Låt (instrumental) | 1–3 min | Där Claude sätter `song_break: true` — kan vara var som helst i avsnittet |
| Outro | 20–30 sek | Episodens avslutning — per-avsnitt genererad |

Övergångsmusik och låtar fyller olika roller och kan förekomma i samma avsnitt. Övergångsmusik placeras automatiskt — Claude behöver inte göra något. Låtar placeras där Claude sätter `song_break: true` på ett segment, vilket signalerar att en längre musikalisk paus passar efter det segmentet.


**Låtar** är fristående instrumentala spår — inga röster, inga ord. Genre, tempo och känsla väljs utifrån episodens ämne och var i berättandet vi befinner oss: ett tungt dramatiskt stycke efter ett avslöjande, ett lugnare motiv inför upplösningen. Musiken ska avspegla stämningen, inte illustrera handling eller replikera textinnehåll. Beskriv alltid låten i termer av känslor, tempo, instrument och atmosfär — aldrig i termer av text eller budskap.

### Musikkaraktär per format

- `narrative_dramatic`: dramatisk, varierande, stämningsskapande
- `factual_educational`: lugn, diskret, icke-distraherande
- `mixed`: blandad — öppning narrativ, mitten lugn

---

## 7. Röstuttryckstaggar

Taggformat och tillåtna taggar beror på vald TTS-tjänst. Väljs per avsnitt.

### ElevenLabs v3 — fritt AI-tolkat format

Taggar i `[hakparenteser]` tolkas fritt av v3-modellen. **Bara röstens och talarens ljud** — omgivningsljud hanteras av SFX-steget (se nedan).

| Kategori | Exempel |
|----------|---------|
| Ton och leverans | `[documentary style]`, `[calm]`, `[sad]`, `[dramatic]`, `[nervous]`, `[excited]` |
| Icke-verbalt röstljud | `[sighs]`, `[laughs softly]`, `[clears throat]`, `[breathes deeply]` |
| Scenljud (när det förstärker berättelsen) | `[gunshot]`, `[thunder in background]`, `[door slams]`, `[explosion in distance]` |

**Pauser:** Använd `...` (ellips) — ALDRIG `[pause]`-taggar.
**Placering:** Var som helst i texten.

### Inworld AI — fast taggista

Endast taggar från denna lista tillåts. Andra filtreras bort automatiskt av pipeline.

| Kategori | Taggar | Placering |
|----------|--------|-----------|
| Emotioner | `[happy]`, `[sad]`, `[angry]`, `[surprised]`, `[fearful]`, `[disgusted]`, `[laughing]`, `[whispering]` | Först i segmentet, max EN per segment, bara engelska |
| Icke-verbala ljud | `[breathe]`, `[clear_throat]`, `[cough]`, `[laugh]`, `[sigh]`, `[yawn]` | Var som helst i texten |

**Pauser:** Använd `<break time="1s" />` eller `<break time="500ms" />` — inte ellips.

### Utan taggar (Multilingual v2, Turbo v2.5, Edge TTS)

Inga taggar — ren text. Pauser och betoning styrs via `...` (ellips) och interpunktion.

---

## 8. Ljudeffekter — routinglogik

ElevenLabs v3-taggar och SFX-steget är **kompletterande**, inte antingen/eller.

| Situation | Metod | Placement |
|-----------|-------|-----------|
| Ljud tätt knutet till talarens kropp — suck, harkla, skratt | Inline TTS-tagg (`[sighs]`) | — |
| Scenljud som enkelt realiseras inline — skott, åska, dörr | Inline TTS-tagg (`[gunshot]`) med ElevenLabs v3 | — |
| Scenljud som kräver exakt timing, volym eller återanvänds | ElevenLabs Sound Generation API via SFX-steget | `"after"` |
| Stämningsljud — fotsteg, arkivbrus, folksorl | ElevenLabs Sound Generation API via SFX-steget | `"background"` |

SFX-steget (`pipeline/steps/soundfx.py`) analyserar manuset, väljer ut 3–6 moment, och genererar ljud via ElevenLabs Sound Generation API. Dessa mixas in separat.
SFX-manifestet (sound_effects.json) innehåller "placement": "after" | "background" per effekt. Segmentfältet background_music: bool i manuset styr om bakgrundsmusik spelas under just det talsegmentet — Claude sätter detta i manuset.

**Viktig begränsning:** Inline scenljud (`[gunshot]` etc.) fungerar **bara med ElevenLabs v3**. Med Inworld eller andra tjänster används bara de godkända rösttaggarna.

### Bakgrundsmusik — redaktionell princip

En välproducerad radiodokumentär har **inte** bakgrundsmusik hela tiden. Tystnad är ett aktivt verktyg — när talet bär sin egen tyngd ska ingenting konkurrera med det.

Claude avgör i manuset vilka segment som ska ha bakgrundsmusik genom fältet `background_music: true`. Principen:

- **Sparsam användning** — max 2–3 segment per akt. Inte fler.
- **Bara där det genuint tillför något** — lång atmosfärisk narration, reflektiva passager, scensättande beskrivningar där musiken förstärker känslan.
- **Aldrig under faktadialog eller analys** — expert som förklarar, vittne som berättar ett dramatiskt skeende. Musiken distraherar och minskar trovärdigheten.
- **Kontrasten är poängen** — det är just att det är tyst *ibland* som gör att musiken slår till när den väl kommer.

Claude ska inför varje segment aktivt fråga sig: *tillför musik här, eller är tystnad starkare?* Defaultsvaret är tystnad.
---

## 9. Faktaregler

- **Hitta ALDRIG på fakta, årtal, namn, platser eller händelser**
- Skriv BARA det som stöds av research-underlaget
- Fiktiva vittnen och karaktärer **måste markeras** som dramaturgiska konstruktioner i manuset
- Vid tveksamhet: **utelämna påståendet** hellre än att riskera felaktigheter
- Research-underlaget är källan — inte AI:ns träningsdata

---

## 10. Körlägen

Väljs när avsnittet skapas. Styr hur mycket av pipelinen som körs automatiskt.

| Läge | Beskrivning |
|------|-------------|
| **Kör allt** | Hela pipelinen i ett svep — ingen manuell inblandning |
| **Steg för steg** | Pipelinen pausar efter varje steg. Producenten kan granska och sedan trycka "Nästa steg" |
| **Importera manus** | Hoppar över Research och Manus. Läser in ett godkänt manus från `Färdiga manus/`-mappen och startar från Röstdesign |

---

## 11. Återkörning

Återkörning skapar alltid ett nytt självständigt avsnitt med eget ID — originalet bevaras orört. Producenten väljer via toggles exakt vad som ska regenereras; allt annat kopieras från originalet. Mix och export körs alltid automatiskt.

| Toggle | Ja | Nej |
|--------|-----|-----|
| **Kör om låtar** | Ny generering av fristående låtar | Återanvänd originalets `song`-spår |
| **Kör om bakgrundsmusik** | Ny generering av intro, bakgrund, övergång och outro | Återanvänd originalets övriga musikspår |
| **Kör om ljudeffekter** | Ny SFX-generering | Återanvänd originalets `sound_effects.json` |
| **Kör om TTS** | Ny röstdesign + TTS — välj tjänst och modell | Återanvänd originalets ljudfiler |
| **Annat språk** | Manuset bearbetas kulturellt, ny röstdesign + TTS — välj språk | — |

**Obs:** "Annat språk" kräver alltid ny TTS oavsett TTS-togglen — talat ljud kan inte återanvändas på ett annat språk.
Vid språkbyte översätts även avsnittstitel och shownotes till målspråket.
Omslagsbildsprompt regenereras alltid vid språkbyte — titeln i bilden är på originalspråket och kan inte återanvändas.


### Kulturell bearbetning vid språkbyte


Det räcker inte att översätta mening för mening. Manuset skrivs om så att det låter som om det ursprungligen skapades på målspråket:
- Meningsbyggnad och rytm anpassas till målspråkets naturliga berättarstil
- Idiom och fraser ersätts med naturliga ekvivalenter — inte ordagranna översättningar
- Texten ska låta bra när den talas högt (flöde, paus, betoning)
- Karaktärernas emotionella röst bevaras — bitter förblir bitter, rädd förblir rädd
- Karaktärsnamn anpassas till målspråket och målspråkets namnkonventioner för fiktiva/konstruerade roller — men verkliga personer kopplade till händelsen (vittnen, deltagare, historiska figurer) behåller alltid sina ursprungliga namn

### TTS-val för språkversion

Väljs fritt, oberoende av moderavsnittet. Röstuttryckstaggar anpassas automatiskt till vald tjänst (se Sektion 7).

---

## 12. Brainstorming och manusimport

### Brainstorming-chatt

Innan ett avsnitt skapas kan producenten bolla idéer med AI i en inbyggd chatt. AI:n hjälper till med:
- Dramaturgiska vinklar och berättarperspektiv
- Rollförslag och karaktärsdynamik
- Vad som gör ämnet till en stark dokumentär

Chatten kan sammanfattas till en **produktionsbeskrivning** som bifogas avsnittet och påverkar hur manus genereras (outline, rollval, berättarvinkel).

### Importera godkänt manus

Manus som skrivits eller bearbetats manuellt sparas i `Färdiga manus/`-mappen som `.txt`-filer. Vid körläge "Importera manus" laddas filen in och pipelinen startar från Röstdesign — research och manusgeneration hoppas över.

### Skripthantering (Skript-sidan)

På Skript-sidan kan man:
- Bläddra bland utkast och färdiga manus
- Redigera manus inline med AI-stöd (polish, faktakoll)
- Flytta utkast till `Färdiga manus/` (finalisera)

---

## 13. Omslagsbild

I exportsteget genererar Claude en bildprompt för DALL-E 3 baserad på avsnittstitel, hook och akter. Bilden genereras **manuellt** av producenten via OpenAI:s API eller webbgränssnitt.
Titeln på avsnittet ska ingå i bilden på ett visuellt tilltalande sätt — inbyggd i kompositionen, inte en eftertanke. Prompten måste innehålla den exakta titeln och instruera DALL-E att integrera den i bilden.


### Specifikationer (Spotify)

| Parameter | Värde |
|-----------|-------|
| Storlek | 3000 × 3000 px |
| Format | JPG, sRGB |
| Max filstorlek | 500 KB |
| Innehåll | Inga personer, inga ansikten |
| Stil | Cinematic documentary photography, photorealistic |

Prompten sparas som `cover_image_prompt.md` i avsnittskataloogen.

---

## 14. Produktionskedjan

### Standardflödet

```
Research  →  Manus (outline + 3 akter)  →  Validering  →  Faktakoll
→  Röstdesign  →  TTS  →  Ljudeffekter  →  Musik  →  Mixning  →  Export
```

### Språkversionsflödet (hoppar över grå steg)

```
[Hämtar moderavsnitts manus]  →  Manusbearbetning  →  Röstdesign
→  TTS  →  [Återanvänder musik + SFX]  →  Mixning  →  Export
```

### Output-filer per avsnitt

| Fil | Beskrivning |
|-----|-------------|
| `script.json` | Strukturerat manus (internt format — källa till sanning) |
| `transcript.txt` | Läsbart manus |
| `research_summary.md` | Faktaunderlag från research-steget |
| `sources.json` | Källförteckning från research (strukturerad JSON) |
| `factcheck_report.md` | Faktakontrollens rapport (alltid skapad efter faktakontroll) |
| `voice_assignments.json` | character_name → voice_id |
| `voice_settings.json` | ElevenLabs per-character settings |
| `directed_text.json` | segment_id → text med audio-taggar |
| `segments.json` | TTS-segment med audio_path |
| `music_tracks.json` | Genererade musikspår per kategori |
| `sound_effects.json` | SFX-manifest (om include_sfx) |
| `final_episode.wav` | Färdig episod med musik och SFX |
| `final_episode_nomix.wav` | Tal + SFX, ingen musik |
| `final_episode_clean.wav` | Rent tal, ingen musik, inga SFX |
| `metadata.json` | Titel, beskrivning, taggar, längd, kostnad |
| `shownotes.md` | Titel, sammanfattning, kapitel, röster |
| `cover_image_prompt.md` | Bildprompt för DALL-E 3 (körs manuellt) |

### Shownotes — innehåll

`shownotes.md` genereras automatiskt i exportsteget och innehåller:

1. **Titel** — avsnittstitel
2. **Sammanfattning** — hookens text
3. **Kapitel** — akternas titlar numrerade (1. Aktitel, 2. Aktitel, 3. Aktitel)
4. **Röster** — rollnamn och rolltyp för varje medverkande

Rubrikerna skrivs på avsnitttets språk. Vid språkversion genereras nya shownotes på målspråket.

---

## 15. Snabbreferens — vad styr vad

| Vill du ändra... | Ändra i... |
|------------------|------------|
| Dramaturgi, rollantal, hook-stil | Sektion 3 + 5 ovan → `pipeline/steps/script.py` (SYSTEM_PROMPT) |
| Roller och deras språkstil | Sektion 5 ovan → `pipeline/steps/script.py` (SYSTEM_PROMPT) |
| Musikkrav och cue-typer | Sektion 6 ovan → `pipeline/steps/script.py` + `pipeline/steps/music.py` |
| Röstuttryckstaggar | Sektion 7 ovan → `pipeline/steps/script.py` |
| Faktaregler | Sektion 9 ovan → `pipeline/steps/script.py` (FAKTAREGLER) |
| Längdmål / ord per minut | Sektion 4 ovan → `pipeline/steps/script.py` (words_per_minute) |
| Obligatorisk öppning | Sektion 1 ovan → `pipeline/steps/script.py` |
| Kulturell bearbetning vid översättning | Sektion 11 ovan → `pipeline/steps/translate.py` |
| Omslagsbildsprompt | Sektion 13 ovan → `pipeline/steps/coverimage.py` |
| Omslagsbildsprompt vid språkbyte | Sektion 13 ovan → `pipeline/steps/coverimage.py` |
