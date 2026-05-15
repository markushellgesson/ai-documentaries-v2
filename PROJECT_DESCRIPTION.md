# AI Documentaries — Projektbeskrivning

> **Status:** Detta dokument beskriver vision, mål och nuvarande tillstånd för projektet. Reviderad 2026-04-29.
> Tekniska detaljer finns i `arkitektur_rev2.md`. Avsnittsformatet beskrivs i `EPISODE_SPEC.md`.

---

## 1. Vision och affärsmål

### Vad är projektet?

**AI Documentaries** är en helautomatiserad pipeline som producerar dokumentärpodcastavsnitt med AI — från ämnesval till publicerad MP3. Systemet skapar faktabaserade, dramaturgiskt engagerande dokumentärer om historiska händelser och vetenskapliga genombrott utan manuellt ingripande utöver ämnesval och kvalitetskontroll.

### Målbild

- Producera dokumentärer i **AI Documentaries**-format (kvalitet likvärdig med stora framgångsrika radiodokumentärer / dokumentärpoddar som referens)
- **15–45 minuters** lyssning per avsnitt
- Publiceras som podcast på **Spotify** via Spotify for Creators
- **10 målspråk:** svenska, engelska, finska, tyska, franska, arabiska, spanska, italienska, rumänska, ukrainska
- **Inkomstmodell:** lyssnarstöd och/eller sponsrade segment via podcastplattformar - inte aktuellt för tillfället, möjligen i framtiden
- Separata RSS-feeds och kanalnamn per språk (t.ex. "AI Documentaries — Svenska")

### Innehållsfokus

Historiska händelser och vetenskapliga genombrott med tyngdpunkt på:

- **Sveriges historia:** Palmemordet, ubåtskrisen, Tjernobyl-effekten på Sverige, Geijeraffären, Hormoslyrskandalen
- **Internationell historia:** Able Archer 83, Apollo 11, Enigma/Turing, Förintelsen, Raoul Wallenberg, ozonskiktets återhämtning
- **Vetenskapliga genombrott:** DNA-strukturen, Voyager 1, Tunguska-smällen, Stanislav Petrov

---

## 2. Nuvarande tillstånd (2026-04)

### Vad som är implementerat

- **10-stegs pipeline:** research → script → validate → factcheck → voices → tts → sfx → music → mix → export — fungerar end-to-end
- **3 TTS-providers:** ElevenLabs v3 (primär), Inworld AI, Microsoft Edge TTS (gratis)
- **Cross-language:** svenska som primärspråk, automatisk översättning till andra språk via Claude med kulturell bearbetning
- **Web-UI:** FastAPI + HTMX + TailwindCSS — dashboard, ny episod, detaljvy, manusredigering, brainstorming-chatt, inställningar, kostnadsspårning, SSE-progress
- **Faktakontroll med auto-fix:** Claude jämför manus mot research, korrigerar faktafel automatiskt
- **Voice cleanup:** Designade röster raderas från tjänsternas bibliotek efter export — inga röster återanvänds mellan avsnitt
- **Tre output-versioner:** `final_episode.wav` (full mix), `_nomix` (utan musik), `_clean` (endast tal)
- **Fast signaturmelodi:** spelas före och efter varje avsnitt
- **Cowork-integration:** desktop-app för browser-automation (t.ex. Spotify-uppladdning)
- **Återkörning (rerun):** byte av TTS-leverantör skapar nytt självständigt avsnitt
- **Manusimport:** externa godkända manus kan importeras och starta från röstdesign

### Vad som inte är klart

- **Spotify-publicering:** statusspårning finns men automatisk uppladdning sker via Cowork-desktop-appen, inte via API
- **Suno music provider:** skissade men `poll_status()`/`download()` ej implementerat — endast ElevenLabs Music fungerar end-to-end
- **Omslagsbild:** Claude genererar en DALL-E-prompt, men bilden måste skapas manuellt av producenten

### Kvarstående arbete (prioriterad ordning)

1. Validera kvalitet på fler språk än svenska och engelska (ljudtest, faktakontroll) - manuellt arbete
2. Mer grundlig automatisering av Spotify-publicering - inte aktuellt i nuläget. 
3. Eventuellt eget musikbibliotek som komplement till ElevenLabs Music  - inte aktuellt i nuläget.

---

## 3. Teknisk stack (faktisk implementation)

| Komponent | Val | Notering |
|-----------|-----|----------|
| **AI/LLM** | Claude Sonnet 4.6 (default) + Haiku 4.5 (per-step routing) | Strukturerade outputs via Pydantic |
| **TTS** | ElevenLabs v3 (primär) + Inworld + Edge TTS | Per-avsnitt val |
| **Voice Design** | ElevenLabs v3 (`eleven_ttv_v3`) + Inworld | Färska röster per avsnitt — raderas efter export |
| **Musik** | ElevenLabs Music API (primär) + lokal fallback | Suno skissad men ej fungerande |
| **Research** | Delat toolkit på `~/.claude/research-toolkit/` (subprocess-anrop) | DuckDuckGo Lite |
| **Audio decode** | `miniaudio` + `ffmpeg`-fallback (M4A/AAC) | Lossless WAV internt |
| **Audio mix** | Python `audioop` (built-in, `audioop-lts` på 3.13+) | Inga externa beroenden för själva mixningen |
| **Backend** | FastAPI + Uvicorn | Async-first |
| **Frontend** | HTMX + TailwindCSS | Glassmorphism-design |
| **DB** | SQLite via `aiosqlite` | Episoder, kostnader, voice_assignments, feedback |
| **Config** | `.env` + Pydantic Settings | Inga hårdkodade nycklar |
| **Loggning** | `structlog` | Strukturerad JSON-loggning |
| **Retry** | `tenacity` | Exponential backoff på alla externa API-anrop |
| **CLI** | `typer` | `python -m ai_docs.cli generate ...` |

### Arkitekturmönster

- **Async-first** — all I/O är asynkron
- **Structured outputs** — Pydantic-validering på alla LLM-svar
- **State machine** — varje avsnitt har persistent state, kan resumas vid avbrott
- **Modulär per-steg** — varje pipeline-steg är en oberoende modul med definierat in/ut via filer i `episodes/{id}/`
- **Cost tracking** — Claude/ElevenLabs/Inworld-kostnader loggas per steg, finaliseras i `finally`-block
- **Per-avsnitts API-loggning** — alla API-anrop loggas till `episodes/{id}/api_log.jsonl`

---

## 4. Constraints och krav

- **API-nycklar:** alltid via miljövariabler, aldrig hårdkodade
- **Kostnadskontroll:** beräknad kostnad per avsnitt loggas och visas i dashboard
- **Felhantering:** alla API-fel hanteras gracefully, kraschar aldrig utan tydligt felmeddelande
- **Återupptagning:** avbruten körning kan återupptas från sista lyckade steg
- **Plattform:** Windows-primär (utvecklingsmiljö), Unix-portabel kod
- **Python:** 3.11+ (med `audioop-lts` på 3.13+)

---

## 5. Avsnittsbibliotek

Tidigare projekt skapade ~80 ämnesfolders med utkastmanus. Färdiga manus i nuvarande projekt sparas i `Färdiga manus/` med filnamnsmönster `{episode_number:04d}_{slug}_{episode_id_prefix}.txt` och kan importeras igen via "Importera manus"-läget.

Aktuella prioriterade ämnen (svenska):
- Mordet på Olof Palme
- Ubåtskrisen 1980-talet
- Tjernobylolyckan och Sverige
- Geijeraffären
- Hormoslyrskandalen

Internationella ämnen:
- Able Archer 83 (kärnvapenskräcken 1983)
- Apollo 11
- Alan Turing och Enigma
- DNA-strukturens upptäckt
- Stanislav Petrov
- Raoul Wallenberg
- Hedy Lamarr
- London-smogen 1952
- Tunguska-smällen
