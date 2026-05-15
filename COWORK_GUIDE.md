# AI Documentaries — Guide: Automatisera produktion med Claude Cowork

Den här guiden visar hur du använder Claude Cowork för att köra hela produktionskedjan
automatiskt: från att skapa ett avsnitt till att ladda upp det på Spotify.

---

## Förutsättningar

- Claude-prenumeration: **Pro, Max, Team eller Enterprise**
- Claude desktop-appen installerad
- Projektet kör lokalt (`start.py` har startats)

---

## Del 1 — Kom igång med Cowork

### 1. Öppna Cowork i Claude-appen

Starta Claude desktop-appen. Längst upp i sidopanelen ser du tre flikar:

```
Chat   |   Code   |   Cowork
```

Klicka på **Cowork**.

### 2. Aktivera Chrome-kopplingen

För att Cowork ska kunna navigera i webbläsaren behöver du aktivera Chrome-kopplingen:

1. I Cowork-vyn — klicka på **Connectors** eller **Inställningar**
2. Aktivera **Chrome** som connector
3. Godkänn behörigheterna som visas

> **Tips:** Cowork kan nu se och styra Chrome-fönster i bakgrunden, utan att du
> behöver byta fönster manuellt.

### 3. Välj vilka mappar Cowork får komma åt

Cowork frågar vilka mappar den får arbeta med. Lägg till:

- Mappen där projektet ligger (t.ex. `AI Documentaries - first experiment`)
- Din nedladdningsmapp (för att spara cover images)

---

## Del 2 — Starta projektet

Innan du ger Cowork ett uppdrag måste servern köra.

1. Öppna en terminal i projektmappen
2. Kör: `python start.py`
3. Notera porten som visas, t.ex. `http://localhost:8000`

> Cowork-gränssnittet finns på: **`http://localhost:8000/cowork/`**

---

## Del 3 — Ge Cowork ett uppdrag

### Hur du ger instruktioner

Skriv in uppdraget i Cowork-chattfältet. Cowork visar sin plan och **väntar på ditt
godkännande** innan den tar större åtgärder. Du kan avbryta eller justera när som helst.

### Exempel-prompt för att producera ett avsnitt

Kopiera och anpassa denna prompt:

```
Jag vill att du producerar ett avsnitt av AI Documentaries-podcasten.

Gör följande steg i ordning:

1. Öppna http://localhost:8000/cowork/ i Chrome
2. Klicka på "SKAPA NYTT AVSNITT"
3. Fyll i:
   - Ämne: [SKRIV ÄMNET HÄR, t.ex. "Titanic — katastrofen 1912"]
   - Språk: Svenska
   - Mållängd: 15 minuter
   - TTS-leverantör: ElevenLabs
   - Inkludera musik: ja
4. Klicka "SKAPA AVSNITT"
5. Du hamnar på avsnittssidan. Klicka "KÖR ALLA ÅTERSTÅENDE STEG"
6. Sidan uppdateras automatiskt var 8:e sekund. Vänta tills status visar COMPLETED.
   Det tar ungefär 15–30 minuter.
7. När COMPLETED visas:
   a. Notera cover image-prompten som visas på sidan
   b. Öppna https://chatgpt.com i Chrome
   c. Klistra in cover image-prompten och be om en bild i 3000x3000px kvadratformat
   d. Spara bilden som cover_image.png i avsnittsmappen
8. Öppna https://podcasters.spotify.com och logga in
9. Ladda upp avsnittet:
   - Titel: [samma som ämnet]
   - Ljudfil: hämta från länken "LADDA NED LJUD" på avsnittssidan
   - Cover image: cover_image.png du sparade
   - Beskrivning: klistra in shownotes-texten från avsnittssidan
10. Publicera avsnittet

Meddela mig när varje steg är klart och vänta på mitt godkännande innan du fortsätter
till Spotify-uppladdningen.
```

---

## Del 4 — Vad händer under produktion

Produktionen körs i dessa steg (tar totalt ~15–30 min beroende på ämne):

| Steg | Vad som händer | Tid |
|---|---|---|
| Research | Claude söker fakta om ämnet | 2–4 min |
| Manusskrivning | Manus på ~7 000 ord genereras | 3–5 min |
| Validering | Manuset kontrolleras och korrigeras | 1–2 min |
| Faktakontroll | Faktapåståenden granskas | 1–2 min |
| Röstdesign | AI-röster designas per karaktär | 2–4 min |
| Talsyntes | Alla repliker genereras som ljud | 4–8 min |
| Ljudeffekter | Subtila bakgrundsljud skapas | 1–2 min |
| Musik | Bakgrundsmusik genereras | 2–3 min |
| Mixning | Allt ljud blandas ihop | 1 min |
| Export | Metadata och shownotes skapas | 1 min |

Cowork kan lämna Chrome i bakgrunden under hela den här tiden — du behöver inte
bevaka det.

---

## Del 5 — Tips och vanliga situationer

### Om ett steg misslyckas

Avsnittssidan visar `STATUS: FAILED` med ett felmeddelande. Be Cowork:

```
Steget misslyckades. Öppna http://localhost:8000/cowork/episode/[ID] och kontrollera
felmeddelandet. Klicka sedan "KÖR NÄSTA STEG" för att försöka igen.
```

### Om du vill köra steg för steg istället

Ändra prompten: be Cowork klicka "KÖR NÄSTA STEG" och vänta på ditt godkännande
mellan varje steg. Praktiskt om du vill granska manuset innan TTS körs.

Exempel:
```
Kör bara ett steg i taget och vänta på mitt godkännande innan du fortsätter.
```

### Kontrollera status utan att öppna webbläsaren

Cowork kan hämta JSON-status direkt:

```
Kontrollera status för avsnitt [ID] via:
http://localhost:8000/cowork/api/status/[ID]
```

Svaret innehåller: `id`, `episode_number`, `topic`, `state`, `is_running`,
`is_completed`, `is_failed`, `next_step`, `language`, `total_cost_usd`,
`audio_url`, `cover_image_prompt`, `error_message`.

### Cover image utan ChatGPT Plus

Om du inte har ChatGPT Plus (som krävs för DALL-E 4) kan Cowork använda:
- **Ideogram.ai** — gratis, bra på text i bilder
- **Adobe Firefly** — gratis krediter, kräver Adobe-konto
- **Bing Image Creator** — gratis, baserat på DALL-E

Be Cowork använda ett av dessa alternativ istället.

### Spotify-uppladdning kräver inloggning

Cowork behöver ett aktivt Chrome-fönster där du redan är inloggad på
`podcasters.spotify.com`. Logga in manuellt innan du kör uppdraget.

---

## Del 6 — Snabb-referens för Cowork

### Viktiga URLer

| Sida | URL |
|---|---|
| Cowork-dashboard | `http://localhost:8000/cowork/` |
| Skapa nytt avsnitt | `http://localhost:8000/cowork/new` |
| Avsnittssida | `http://localhost:8000/cowork/episode/[ID]` |
| JSON-status | `http://localhost:8000/cowork/api/status/[ID]` |
| Ladda ned ljud | `http://localhost:8000/episodes/[ID]/audio` |

### Viktiga ID:n på sidan (för Cowork att hitta element)

| Element | HTML-ID |
|---|---|
| Skapa avsnitt-knapp | `btn-create-new-episode` |
| Formulär för nytt avsnitt | `form-create-episode` |
| Ämnesfält | `topic` |
| Kör nästa steg-knapp | `btn-run-next-step` |
| Kör alla steg-knapp | `btn-run-all-steps` |
| Statustextfält | `episode-status` |
| Cover image-prompt | `cover-image-prompt` |
| Shownotes-förhandsvisning | `shownotes-preview` |
| Ljudlänk | `link-download-audio` |

---

*Senast uppdaterad: 2026-04-29*
