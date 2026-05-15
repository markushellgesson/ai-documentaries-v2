# AI Documentaries — Arkitektur Rev 2

> **Baserad på:** ARCHITECTURE.md (2026-03-21) + faktisk implementation
> **Reviderad:** 2026-04-29
> **Status:** Korrekt — speglar nuvarande kodbas

---

## Innehåll

0. [Designprinciper](#0-designprinciper)
1. [Systemöversikt](#1-systemöversikt)
2. [Projektstruktur](#2-projektstruktur)
3. [Datamodell](#3-datamodell)
4. [Pipeline-design](#4-pipeline-design)
5. [Röstsystem](#5-röstsystem)
6. [Musikgenerering](#6-musikgenerering)
7. [API-integrationer](#7-api-integrationer)
8. [Audio-processing](#8-audio-processing)
9. [Web-interface](#9-web-interface)
10. [Kostnadsuppskattning](#10-kostnadsuppskattning)

---

## 0. Designprinciper

Det här avsnittet listar **avsiktliga  visionsval** — sådant som ska byggas in i kodbasen även när detaljer ändras. Skiljer vision från workarounds och historiska olyckor.

### Bekräftade designval

| Val | Status |
|-----|--------|
| **10-stegs pipeline** med eget persistent state per steg | Vision |
| **ElevenLabs v3 som primär TTS** med fria audio-taggar i `[hakparenteser]` | Vision |
| **Tre likvärdiga TTS-providers:** ElevenLabs (primär), Inworld, Edge TTS — användaren väljer per avsnitt | Vision (essentiellt) |
| **ElevenLabs Music som primär** musikprovider, abstrakt `MusicProvider`-interface för framtida Suno-stöd | Vision |
| **Tre output-versioner per avsnitt:** `final_episode.wav`, `final_episode_nomix.wav`, `final_episode_clean.wav` | Vision |
| **Röster designas färska per avsnitt** och raderas från tjänstens bibliotek efter export — ingen återanvändning mellan avsnitt | Vision |
| **Faktakontroll med auto-korrigering** av `script.json` innan röststeget startar | Vision (essentiellt) |
| **Token-sparande research-pipeline** — sökning, sidnedladdning, brusrensning och förkondensering sker **utan AI**. Claude anlitas endast för slutsyntes av redan filtrerad text. 5 aspektbaserade frågor, geografi-baserat sökspråk, 1500–2000 ords syntes, web-only källor. Implementeras via **delat externt research-toolkit** (`~/.claude/research-toolkit/`) anropat som subprocess — så att samma toolkit kan återanvändas av flera projekt och förbättringar centraliseras | Vision |
| **Lossless audio internt:** PCM 44100 Hz, 16-bit, stereo. WAV-output (lossless, browser-kompatibel) | Vision |
| **Fast signaturmelodi** först i varje avsnitt (`resources/`) | Vision |
| **Cost tracking per steg** — kostnaden för varje avsnitt räknas ut exakt och loggas och visas, både per tjänst och totalt | Vision |
| **Återupptagning vid avbrott** — pipeline kan resumas från sista lyckade steg | Vision |
| **`miniaudio + audioop` för audio-stack** | Vision (medvetet val) |
| **`FastAPI + HTMX + Tailwind` för web-UI** | Vision (medvetet val) |


---

## 1. Systemöversikt

```
┌─────────────────────────────────────────────────────────────────┐
│                        WEB INTERFACE                            │
│                   (FastAPI + HTMX + Tailwind)                   │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────────┐     │
│  │Dashboard │  │Ny episod │  │ Detalj   │  │  Inställn.   │     │
│  └──────────┘  └──────────┘  └──────────┘  └──────────────┘     │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐                       │
│  │  Scripts │  │ Cowork   │  │Script Ed.│  (cowork = separat)   │
│  └──────────┘  └──────────┘  └──────────┘                       │
└───────────────────────────┬─────────────────────────────────────┘
                            │ HTTP/SSE
┌───────────────────────────▼─────────────────────────────────────┐
│                      FASTAPI BACKEND                            │
│  ┌──────────┐  ┌──────────────┐  ┌─────────────────────────┐    │
│  │ REST API │  │ Task Manager │  │ SSE Progress Broadcast  │    │
│  └──────────┘  └──────┬───────┘  └─────────────────────────┘    │
└───────────────────────┬─────────────────────────────────────────┘
                        │
┌───────────────────────▼─────────────────────────────────────────┐
│                    PIPELINE ENGINE                              │
│                                                                 │
│  Research → Script → Validate → FactCheck → Voices → TTS        │
│  → SFX → Music → Mix → Export                                   │
│                                                                 │
│  ┌────────────────────────────────────────────────────────┐     │
│  │         State Machine + Checkpoints (SQLite)           │     │
│  └────────────────────────────────────────────────────────┘     │
└─────────────────────────────────────────────────────────────────┘
                       │
┌──────────────────────▼──────────────────────────────────────────┐
│                    EXTERNA TJÄNSTER                             │
│  ┌──────────┐  ┌────────────┐  ┌──────────────┐  ┌──────────┐   │
│  │Claude API│  │ElevenLabs  │  │  Inworld TTS │  │ Edge TTS │   │
│  │          │  │TTS+Voice   │  │              │  │(Microsoft│   │
│  │          │  │Design+Music│  │              │  │  gratis) │   │
|  |          |  |+Sound FX   |  |              |  |          |   |
│  └──────────┘  └────────────┘  └──────────────┘  └──────────┘   │
│  ┌──────────────────────────┐                                   │
│  │   research_cli.py        │  (externt verktyg, subprocess)    │
│  │ (DDG internt)      │                                   │
│  └──────────────────────────┘                                   │
└─────────────────────────────────────────────────────────────────┘
```

---

## 2. Projektstruktur

```
ai-documentaries/
├── pyproject.toml
├── start.py                           # Startar web-server
├── .env
│
├── src/
│   └── ai_docs/
│       ├── __init__.py
│       ├── config.py                  # Pydantic Settings, env-variabler
│       ├── main.py                    # FastAPI app entry point
│       ├── cli.py                     # CLI entry point (typer)
│       ├── db.py                      # SQLite repository
│       ├── retry.py                   # Tenacity retry-wrappers
│       ├── api_logger.py              # API-anropsloggning
│       │
│       ├── models/
│       │   ├── episode.py             # Episode, PipelineState, RoleInfo
│       │   ├── script.py              # Script, Act, Segment, MusicCue
│       │   └── voice.py               # Role, VoiceAssignment, MusicPrompt
│       │
│       ├── pipeline/
│       │   ├── engine.py              # State machine + orchestration
│       │   └── steps/
│       │       ├── research.py        # Steg 1: Research (via research_cli.py)
│       │       ├── script.py          # Steg 2: Manusgenerering (Claude)
│       │       ├── validate.py        # Steg 3: Validering + expansion
│       │       ├── factcheck.py       # Steg 4: Faktakontroll + auto-fix (Claude)
│       │       │                      #         (Steg 5 "voices" är inline i engine.py)
│       │       ├── tts.py             # Steg 6: TTS-generering
│       │       ├── soundfx.py         # Steg 7: Ljudeffekter (EL Sound Generation)
│       │       ├── music.py           # Steg 8: Musikgenerering (intro/bg/transition/outro/song)
│       │       ├── mix.py             # Steg 9: Audio-mixning (miniaudio + audioop)
│       │       ├── import_script.py   # (opt) Importera externt manus
│       │       ├── translate.py       # (opt) Översättning till andra språk
│       │       └── coverimage.py      # (opt) Omslagsbildsprompt (DALL-E 3)
│       │
│       ├── clients/
│       │   ├── claude.py              # Claude API (Anthropic SDK)
│       │   ├── elevenlabs.py          # ElevenLabs TTS + Voice Design + SFX
│       │   ├── inworld.py             # Inworld TTS
│       │   ├── edge_tts.py            # Microsoft Edge TTS (gratis)
│       │   ├── music.py               # Musikgenerering (EL Music / Suno )
│       │   └── research.py            # Wrapper runt research_cli.py
│       │
│       ├── audio/
│       │   ├── mixer.py               # miniaudio + audioop: ducking, fade, kompilerar 3 versioner
│       │   └── effects.py             # Normalize, fade in/out, helpers
│       │
│       ├── voices/
│       │   ├── analyzer.py            # Manusanalys → röstbeskrivningar
│       │   ├── designer.py            # ElevenLabs Voice Design API
│       │   ├── registry.py            # Persistent karaktär→röst-mappning
│       │   └── speech_director.py     # Regi av röstinstruktioner per segment
│       │
│       ├── topics/
│       │   └── suggestions.py         # AI-ämnesförslag
│       │
│       └── web/
│           ├── routes.py              # FastAPI routes
│           ├── cowork_routes.py       # Cowork browser-automation routes
│           ├── templates/
│           │   ├── base.html
│           │   ├── dashboard.html
│           │   ├── episode_new.html
│           │   ├── episode_detail.html
│           │   ├── settings.html
│           │   ├── scripts.html
│           │   ├── script_editor.html
│           │   ├── cowork_dashboard.html
│           │   ├── cowork_episode.html
│           │   └── cowork_new.html
│           └── static/
│               └── favicon.svg
│
│
├── resources/                         # Fasta ljudfiler (måste följa med projektet)
│   └── AI Documentaries - Signaturmelodi.mp3   # Spelas före varje avsnitt
│
├── data/
│   └── ai_docs.db                     # SQLite databas
│
├── episodes/                          # Genererade episoder (ej i git)
│   └── {episode-id}/
│       ├── segments/                  # TTS-segment (MP3 från ElevenLabs/Inworld)
│       ├── music/                     # Genererad musik per kategori
│       ├── script.json                # Strukturerat manus (källa till sanning)
│       ├── transcript.txt             # Läsbart manus
│       ├── research_summary.md        # Faktaunderlag
│       ├── sources.json               # Källor (JSON)
│       ├── factcheck_report.md        # Faktakontrollens rapport
│       ├── voice_assignments.json     # character_name → voice_id
│       ├── voice_settings.json        # ElevenLabs per-character settings
│       ├── directed_text.json         # segment_id → text med audio-taggar
│       ├── segments.json              # TTS-segment med audio_path
│       ├── music_tracks.json          # Genererade musikspår per kategori
│       ├── sound_effects.json         # SFX-manifest (om include_sfx)
│       ├── metadata.json              # Titel, beskrivning, längd, kostnad
│       ├── shownotes.md               # Showanteckningar
│       ├── final_episode.wav          # Tal + SFX + musik (huvudversion)
│       ├── final_episode_nomix.wav    # Tal + SFX, ingen musik
│       └── final_episode_clean.wav    # Endast tal, inga effekter
│
├── Färdiga manus/                     # Kopior av färdiga manus (transcripts)
│
└── tests/
    ├── conftest.py
    ├── test_pipeline/
    ├── test_clients/
    ├── test_audio/
    └── test_web/
```

---

## 3. Datamodell

### PipelineState (komplett)

```python
class PipelineState(StrEnum):
    CREATED = "created"
    RESEARCHING = "researching"
    RESEARCH_DONE = "research_done"
    SCRIPTING = "scripting"
    SCRIPT_DONE = "script_done"
    VALIDATING = "validating"
    VALIDATED = "validated"
    FACT_CHECKING = "fact_checking"
    FACT_CHECKED = "fact_checked"
    GENERATING_VOICES = "generating_voices"
    VOICES_DONE = "voices_done"
    GENERATING_TTS = "generating_tts"
    TTS_DONE = "tts_done"
    GENERATING_SFX = "generating_sfx"
    SFX_DONE = "sfx_done"
    GENERATING_MUSIC = "generating_music"
    MUSIC_DONE = "music_done"
    MIXING_AUDIO = "mixing_audio"
    MIX_DONE = "mix_done"
    EXPORTING = "exporting"
    COMPLETED = "completed"
    FAILED = "failed"
```

### Episode (komplett)

```python
class Episode(BaseModel):
    # Identitet
    id: str
    episode_number: int = 0
    topic: str
    language: str = "sv"
    target_length_minutes: int = 15
    state: PipelineState = PipelineState.CREATED
    created_at: datetime
    updated_at: datetime
    completed_at: Optional[datetime] = None
    error_message: Optional[str] = None

    # Artefakter (fylls i under pipeline)
    work_dir: str = ""
    research_path: Optional[str] = None
    script_path: Optional[str] = None
    audio_path: Optional[str] = None
    transcript_path: Optional[str] = None
    sources_path: Optional[str] = None
    metadata_path: Optional[str] = None
    shownotes_path: Optional[str] = None

    # Kostnadsuppföljning
    cost_claude_usd: float = 0.0
    cost_elevenlabs_usd: float = 0.0
    cost_research_usd: float = 0.0
    cost_music_usd: float = 0.0
    total_cost_usd: float = 0.0
    claude_input_tokens: int = 0
    claude_output_tokens: int = 0
    elevenlabs_characters: int = 0

    # Körläge
    run_mode: str = "full"             # "full" | "step"

    # Produktionsinställningar
    include_music: bool = True
    include_sfx: bool = True
    num_songs: Optional[int] = None    # None = pipeline väljer (2-4)
    episode_format: str = "narrative_dramatic"
                                       # "narrative_dramatic" | "factual_educational" | "mixed"
    chat_context: Optional[str] = None # Brainstorming-kontext från new-formuläret
    imported_script: bool = False      # True = skip AI-expansion i validate-steg

    # TTS-provider
    tts_provider: str = "elevenlabs"   # "elevenlabs" | "edge_tts" | "inworld"
    elevenlabs_model: str = "eleven_v3"
                                       # "eleven_v3" | "eleven_multilingual_v2" | "eleven_turbo_v2_5"
    inworld_model: str = "inworld-tts-1.5-max"
                                       # "inworld-tts-1.5-max" | "inworld-tts-1.5-mini"
    inworld_language: str = "en"

    # Översättning
    is_translation: bool = False
    parent_episode_id: Optional[str] = None
```

### Script / Segment

```python
class Segment(BaseModel):
    id: str
    type: Literal["speech"]
    speaker: Optional[str]
    text: Optional[str]
    voice_id: Optional[str]
    audio_path: Optional[str]
    background_music: bool = False     # True → bakgrundsmusik spelas under detta segment 
    song_break: bool = False           # True → fristående låt spelas efter detta segment   
```

---

## 4. Pipeline-design

### State Machine

```
CREATED ──► RESEARCHING ──► RESEARCH_DONE ──► SCRIPTING ──► SCRIPT_DONE
                                                                  │
                                                                  ▼
                                                           VALIDATING
                                                                  │
                                                                  ▼
                                                            VALIDATED
                                                                  │
                                                                  ▼
                                                         FACT_CHECKING
                                                                  │
                                                                  ▼
                                                          FACT_CHECKED
                                                                  │
                                                                  ▼
                                                     GENERATING_VOICES
                                                                  │
                                                                  ▼
                                                          VOICES_DONE
                                                                  │
                                                                  ▼
                                                       GENERATING_TTS
                                                                  │
                                                                  ▼
                                                            TTS_DONE
                                                                  │
                                                                  ▼
                                                       GENERATING_SFX
                                                                  │
                                                                  ▼
                                                            SFX_DONE
                                                                  │
                                                                  ▼
                                                     GENERATING_MUSIC
                                                                  │
                                                                  ▼
                                                           MUSIC_DONE
                                                                  │
                                                                  ▼
                                                        MIXING_AUDIO
                                                                  │
                                                                  ▼
                                                            MIX_DONE
                                                                  │
                                                                  ▼
                                                           EXPORTING
                                                                  │
                                                                  ▼
                                                           COMPLETED

  FAILED ◄── (kan nås från vilket steg som helst)
```

**Auto-chain:** Om ett valfritt steg är inaktiverat (t.ex. `include_sfx=False`) hoppar engine automatiskt till nästa state utan att köra steget.

### Pipeline Engine (princip)

```python
class PipelineEngine:
    def __init__(self, db, config):
        self.steps = [
            ResearchStep, ScriptStep, ValidateStep,
            FactCheckStep, VoicesStep, TTSStep,
            SFXStep, MusicStep, MixStep, ExportStep,
        ]

    async def run(self, episode_id: str, resume: bool = True):
        # Hittar startpunkt vid resume baserat på nuvarande state
        # Kör varje steg sekventiellt
        # Sparar checkpoint efter varje lyckat steg
        # Vid fel: markera FAILED, spara felmeddelande
        # _finalize_costs() körs i finally-block oavsett utfall
```

### Manusgenerering (script.py)

Claude genererar akterna sekventiellt med systemprompt som varierar beroende på:
- `episode_format`: `narrative_dramatic` | `factual_educational` | `mixed`
- `tag_mode`: `v3_freeform` (EL v3 audio-taggar) | `inworld_fixed` | `none`
- `include_music`: styr om musikgenerering körs (`music_tracks.json` produceras) — påverkar inte manusstrukturen
- Aktlängder fördelas **25 / 48 / 27 %** av totalt ordantal (akt 1 kortast, akt 2 längst) — inte lika tredjedelar
- `song_break: bool` — Claude sätter `true` på segment efter vilket en längre musikalisk paus passar (vittnesbörd, dramatisk vändpunkt). Mixern spelar in nästa tillgängliga låt från `music_tracks.json`.
- `background_music: bool` — Claude sätter `true` sparsamt på segment där bakgrundsmusik genuint förstärker stämningen. Se EPISODE_SPEC.md avsnitt 8 för redaktionell princip.
- Könsfördelning: både manliga och kvinnliga karaktärer, hyfsat jämnt fördelat — gäller fiktiva roller, inte verkliga historiska personer

Stora akter delas upp i scener och genereras chunk-vis med full kontext för koherens.

**Hook-selektion (*in medias res*):** Efter att alla tre akter genererats granskar Claude manuset i ett separat API-anrop. Claude identifierar 2–4 segment i akt 2–3 som lämpar sig som öppningsklipp och skriver om dem *på plats i akterna* — kortare, mer självständiga, men fortfarande fungerande i sitt sammanhang. Segmenten kopieras som referenser till början av akt 1 med nya ID:n (`hook_00`, `hook_01` etc.). TTS-steget hoppar över hook-kopiorna och återanvänder originalsegmentens ljudfiler — inga dubbla genereringar.

### Validering (validate.py)

Validerar manuset efter generering. Tre kontroller körs alltid:

1. **Ordantal:** 70–130 % av målvärdet godkänt. Om manuset är för kort expanderas avsnittet automatiskt av Claude — bibehåll ungefärligt ratio mellan akterna (25/48/27 %). Om manuset är för långt loggas en varning men körningen fortsätter.
2. **Struktur:** Tre akter krävs. Berättare måste finnas bland rollerna. Inga tomma segment tillåts.
3. **Språkgranskning (svenska):** En/ett-fel i alla talsegment korrigeras automatiskt av Claude.

Output: `script.json` (uppdaterad om expansion eller korrigering skett).

### Faktakontroll (factcheck.py)

Claude jämför varje faktapåstående i manuset mot `research_summary.md`. Dramaturgisk frihet (fiktiva karaktärer, atmosfär, generella formuleringar) flaggas **inte** — bara verkliga faktafel.

**Auto-fix:** Om fel hittas skickar Claude hela `script.json` till en korrigeringsrunda och returnerar korrigerad JSON med samma schema. Engine skriver tillbaka det korrigerade manuset till `script.json` innan voices-steget startar. Om JSON-parsning av svaret misslyckas behålls originalet och ett raw-utdatafil sparas för inspektion, programmet stannar och indikerar detta misslyckande.

Output: `factcheck_report.md` (alltid), `script.json` (uppdaterad om auto-fix lyckades).

### Återkörning (Rerun)

Återkörning skapar alltid ett **nytt avsnitt med eget ID** — originalet rörs aldrig. Det nya avsnittet får `parent_episode_id` satt till originalet.

#### Initiering

`POST /api/episodes/{id}/rerun` tar emot en togglekarta och skapar en ny episodrad i databasen. Engine kopierar sedan artefakter från originalets arbetskatalog till det nya avsnittet — allt som *inte* ska regenereras.

#### Artefakter som alltid kopieras (oavsett toggles)

| Fil | Kopia |
|-----|-------|
| `research_summary.md` | Ja |
| `sources.json` | Ja |
| `script.json` | Ja (utom vid språkbyte) |
| `transcript.txt` | Ja (utom vid språkbyte) |
| `factcheck_report.md` | Ja |
| `shownotes.md` | Ja (utom vid språkbyte) |
| `cover_image_prompt.md` | Ja (utom vid språkbyte) |

#### Toggle → pipeline-steg-mappning

| Toggle | `true` (regenerera) | `false` (återanvänd) |
|--------|---------------------|----------------------|
| **Låtar** | Kör `MusicStep` (kategori: `song`) | Kopiera `song`-spåren från `music_tracks.json` |
| **Bakgrundsmusik** | Kör `MusicStep` (kategori: `intro`, `background`, `transition`, `outro`) | Kopiera övriga musikspår från `music_tracks.json` |
| **Ljudeffekter** | Kör `SFXStep` | Kopiera `sound_effects.json` |
| **TTS** | Kör `VoicesStep` + `TTSStep` | Kopiera `voice_assignments.json`, `voice_settings.json`, `directed_text.json`, `segments.json`, alla WAV-filer i `segments/` |
| **Annat språk** | Kör `TranslateStep` + alltid ny `VoicesStep` + `TTSStep` | — |

**Mix och export körs alltid** — producerar nya WAV-filer från de (kopierade eller nygenererade) ingredienserna.

#### Språkbyte — specialfall

När "Annat språk" är aktiverat:

1. `TranslateStep` körs först — manuset bearbetas kulturellt (se EPISODE_SPEC.md sektion 11), ny `script.json` skrivs
2. `VoicesStep` + `TTSStep` körs alltid — talat ljud kan inte återanvändas på annat språk
3. Låtar och bakgrundsmusik följer sina egna toggles — kan återanvändas om producenten väljer det
4. Shownotes, metadata och omslagsbildsprompt regenereras alltid — innehållet är språkberoende

#### Engine-logik (princip)

```python
async def rerun(original_id, new_episode_id, toggles):
    original = await db.get_episode(original_id)
    new_ep = await db.create_episode(parent_episode_id=original_id, ...)

    # Kopiera artefakter som inte ska regenereras
    await copy_artifacts(original.work_dir, new_ep.work_dir, toggles)

    # Fastställ startpunkt i state machine
    start_state = determine_start_state(toggles)
    await db.set_state(new_ep.id, start_state)

    # Kör pipeline från startpunkten
    await run(new_ep.id)
```

`determine_start_state()` väljer det tidigaste state som behöver köras — om bara mix/export behövs startas direkt från `MIX_DONE`.

---

## 5. Röstsystem

### Tre lager

```
1. Berättaren   → fast voice_id per språk, konfigureras i .env
2. Karaktärer   → Voice Design skapar ny röst per avsnitt från prompt
                  Rösten raderas från tjänstens bibliotek efter export (frigör röstplatser)
                  voice_assignments-tabell används bara inom pågående avsnitt, rensas vid cleanup
3. Fallback     → om Voice Design misslyckas så görs några få försök till. Om misslyckandet är persistent så stoppas programmet och misslyckandet indikeras.
```

### Filer

| Fil | Ansvar |
|-----|--------|
| `voices/analyzer.py` | Manusanalys → `CharacterVoiceRequest[]` (`analyze_script_voices` för EL, `analyze_script_voices_inworld` för IW) |
| `voices/designer.py` | Skapar ElevenLabs-röster (eleven_ttv_v3) |
| `voices/registry.py` | `VoiceRegistry.assign_all_voices()` för ElevenLabs — alltid färska röster + per-character lock |
| `voices/speech_director.py` | Regi per segment: `direct_script()` (EL v3) eller `direct_script_inworld()` (Inworld-taggar) |

**Inworld:** Voice design + publish + speech direction sker direkt i `engine._step_voices_inworld()` — använder inte `VoiceRegistry`.

### tag_mode per TTS-provider

| Provider | tag_mode | Taggar |
|----------|----------|--------|
| ElevenLabs v3 | `v3_freeform` | `[laugh]`, `[sigh]`, `[emphasis]` m.fl. fria taggar i hakparenteser |
| Inworld | `inworld_fixed` | Fast tagg-set specifikt för Inworld |
| Edge TTS | `none` | Inga taggar |

### ElevenLabs Voice Design — viktiga begränsningar

- Modell: `eleven_ttv_v3` (ej v2)
- Parametern `quality` stöds **inte** i v3 — ska utelämnas
- Previews returneras med `generated_voice_id` → måste publiceras separat innan TTS-syntes

### Inworld Voice Design — viktiga begränsningar

- `designPrompt` måste vara på engelska, 30–250 tecken
- Returnerar **preview-IDs** som inte fungerar för TTS
- `POST /voices/v1/voices/{id}:publish` krävs innan syntes
- Symptom om publicering glöms: alla karaktärssegment får 404, bara berättarrösten hörs

### Röstrensning efter avsnitt (`_cleanup_episode_voices`)

Körs sist i export-steget. Hindrar att tjänsternas röstbibliotek fylls upp.

**ElevenLabs:**
1. Läser `voice_assignments.json`
2. Hoppar över narrator (delad fast röst)
3. Anropar `elevenlabs.delete_voice(voice_id)`
4. Vid lyckad radering: `DELETE FROM voice_assignments WHERE character_name = ?`

**Inworld:**
1. Läser `voice_assignments.json`
2. Hoppar över narrator
3. Anropar `inworld.delete_voice(voice_id)` på alla övriga
4. Vid lyckad radering: `DELETE FROM voice_assignments`

`voice_assignments`-tabellen i SQLite används alltså **inte** för cross-episode-återanvändning — den används som mellanlagring under produktion och rensas sist.

---

## 6. Musikgenerering

### Provider-hierarki (`clients/music.py`)

ElevenLabs Music är primär och enda fungerande provider idag. Abstraktionen `MusicProvider` finns för att Suno-stöd ska kunna läggas till i framtiden utan att resten av pipelinen påverkas.

```python
def get_music_provider(elevenlabs_key, suno_key, music_dir):
    if elevenlabs_key:   return ElevenLabsMusicProvider(elevenlabs_key)  # primär — enda fungerande
    if suno_key:         return SunoProvider(suno_key)                  # planerad — implementeras vid behov
    if music_dir:        return LocalMusicLibrary(music_dir)            # fallback (lokala spår)
    raise ValueError("Ingen musikprovider konfigurerad")
```

`LocalMusicLibrary` plockar närmast matchande spår från `music/library/catalog.json` baserat på `category` och `mood`. Används som offline-fallback och för utveckling utan API-nyckel.

### Musikkategorier som genereras per avsnitt

`plan_music()` ber Claude skapa följande kategorier (instrumental, no vocals):

| Kategori | Längd | Användning i mix |
|----------|-------|------------------|
| `intro` | ~45 s | Avsnittsspecifik öppning, spelas efter signaturmelodin |
| `background` | loopas | Bakgrundsmusik under tal med automatisk ducking |
| `transition` | 5–15 s | Mellan akter |
| `outro` | ~30 s | Avsnittsspecifik avslutning, spelas före signaturoutro |
| `song` | ≤135 s | Fristående låtar mellan akter (`num_songs`-styrt; 2–4 om AI väljer) |

**Cross-language reuse:** För översatta avsnitt återanvänds moderavsnittets `music_tracks.json` automatiskt — inga nya musikspår genereras.

---

## 7. API-integrationer

### Claude API

```python
class ClaudeClient:
    # Structured outputs (Pydantic-validering mot JSON)
    # Retry med tenacity (exponential backoff)
    # max_tokens = target_words * 5, capped till modellgräns
    # Kostnadsloggning: input_tokens, output_tokens → episode.cost_claude_usd
```

### ElevenLabs

```python
class ElevenLabsClient:
    # TTS: POST /v1/text-to-speech/{voice_id}
    # Standard: eleven_v3 — stöder audio-taggar, ej previous_text/next_text
    # Voice Design: POST /v1/text-to-voice/create-previews (eleven_ttv_v3)
    # Voice Design: POST /v1/text-to-voice/create-voice-from-preview (publicera)
    # SFX: POST /v1/sound-generation
    # Output: PCM 44100 Hz 16-bit stereo (WAV-format, ej MP3)
```

**Viktigt:** ElevenLabs v3 TTS stöder **inte** `previous_text`/`next_text`. Voice Design v3 stöder **inte** `quality`-parametern.

### Inworld TTS

```python
class InworldClient:
    # Modeller: inworld-tts-1.5-max (hög kvalitet), inworld-tts-1.5-mini (snabb)
    # Voice Design: returnerar preview-IDs
    # Publish: POST /{id}:publish krävs innan TTS-syntes
    # langCode: SV_SE, EN_UK, DE_DE, FR_FR, ES_ES, IT_IT, NL_NL, PL_PL
    #           (no, da → faller tillbaka till EN_US)
    # Berättarröst per språk: separata voice_id i .env (inworld_narrator_voice_<lang>)
```

### Edge TTS (Microsoft)

```python
# Gratis, offline-vänlig, ingen API-nyckel
# Används via asyncio.to_thread(subprocess.run, ...) på Windows
# Lägre expressivitet än ElevenLabs/Inworld
```

### Research (delat toolkit, token-sparande)

Research-logiken ligger i ett **separat delat toolkit** på `~/.claude/research-toolkit/` som AI Documentaries anropar som subprocess via `clients/research.py`. Toolkitet underhålls centralt och kan återanvändas av andra projekt + Claude Code-agenter. **Förbättringar görs i centralen — aldrig i en project-lokal kopia.**

Centralt designprincip: **håll Claude utanför så länge som möjligt** för att spara tokens. Claude anlitas endast för det första (frågegenerering) och sista (slutsyntes) steget — allt däremellan är ren Python.

**Path-konfiguration:** `RESEARCH_SCRIPT` env-variabel pekar på `tools/research_cli.py` i toolkitet. Default i `config.py`: `~/.claude/research-toolkit/tools/research_cli.py`.

**Flöde:**

1. **Frågegenerering (Claude):** Claude genererar 5 aspektbaserade sökfrågor för ämnet:
   - Fakta/kronologi
   - Nyckelpersoner och perifera aktörer
   - Kontext (politisk, social, kulturell bakgrund)
   - Kontroverser och efterspel
   - Mänskliga öden och personliga berättelser
   - **Sökspråk:** baseras på *var händelsen utspelade sig*, inte produktionsspråket. Ett avsnitt om Tjernobyl på svenska söker primärt på ukrainska/ryska. Oavsett var händelsen ägde rum så söks alltid OCKSÅ på engelska. 

2. **Webbsökning (ingen AI):** DuckDuckGo Lite. Returnerar lista av URL:er med titlar.

3. **Sidhämtning (ingen AI):** Hämta varje URL med `requests`. Lokal cache (24h TTL) undviker upprepade nedladdningar för samma URL mellan körningar.

4. **Brusrensning + extraktion (ingen AI):** BeautifulSoup tar bort `nav`, `header`, `footer`, `aside`, `script`, `style`, `noscript`, `iframe`, `form`, `button`, cookie-bannrar. Prioriterar `<article>` eller `<main>` om de finns. Resultat: rå brödtext, tomma rader bortrensade.

5. **Förkondensering (ingen AI, valfritt steg):** Heuristisk extraktiv sammanfattning per källa — meningar poängsätts på sökordsträffar + position (tidiga meningar viktas högre), top-N meningar behålls i originalordning. Skär bort en stor del av tokenmängden innan Claude ser texten.

6. **Syntes (Claude):** Claude syntetiserar de kondenserade källorna till ett strukturerat faktaunderlag på 3000-4000 ord med åtta sektioner:
   - Sammanfattning
   - Bakgrund och kontext
   - Kronologi
   - Nyckelpersoner
   - Perifera aktörer och ögonvittnen
   - Organisationer och länder
   - Kontroverser och skuldfrågor
   - Långsiktiga konsekvenser och dramaturgiska detaljer

7. **Källor:** **Enbart webbkällor.** Claude bidrar inte med träningsdata — risken för hallucination är för stor i fakta­kontext.

**Output:** `research_summary.md` (faktaunderlaget) och `sources.json` (källförteckning).

**Tre körlägen** (bevaras från nuvarande `research_cli.py`):

| Läge | Beskrivning | Användning |
|------|-------------|------------|
| `search-only` | Steg 2–3, ingen syntes | När man bara vill ha källor att läsa själv |
| `local-summary` | Steg 2–5, ingen Claude alls | Snabb översikt utan tokenkostnad |
| `hybrid` | Hela flödet 1–6 (default i pipeline) | Standardläget för avsnittsproduktion |

---

## 8. Audio-processing

### Stack

- **Decoding:** `miniaudio` (MP3, WAV, FLAC, OGG) → `ffmpeg` fallback (M4A, AAC)
- **Mixing:** Python `audioop` (built-in i Python <3.13, `audioop-lts` på 3.13+)
- **Internt arbetsformat:** PCM 44100 Hz, 16-bit, stereo
- **Slutprodukt:** WAV (3 versioner per avsnitt — lossless, browser-kompatibel)

```python
# audio/mixer.py — inga externa beroenden för själva mixningen:
# miniaudio.decode_file(...) → bytes (PCM)
# audioop.add / audioop.mul / audioop.rms — sample-level operationer
# wave.open(... "wb") — skriver WAV
```

### Tre output-versioner per avsnitt

`compile_episode()` producerar tre samtidiga mixar:

| Fil | Innehåll |
|-----|----------|
| `final_episode.wav` | Signaturmelodi + intro-musik + tal med bakgrundsmusik & SFX & låtar mellan akter + outro-musik |
| `final_episode_nomix.wav` | Signaturmelodi + tal + SFX + (ingen musik) |
| `final_episode_clean.wav` | Signaturmelodi + endast tal + (inga effekter, inga SFX) |

### Mix-flöde (`audio/mixer.py`)

```
1. Samla alla speech-segment i ordning, normalisera var och en till -20 dBFS RMS
2. Infoga 450 ms tystnad mellan segment, lägg till SFX: "after"-placerade spelas sekventiellt efter segmentet, "background"-placerade mixas under segmentet med SFX_VOL
3. Mixa bakgrundsmusik under valda segment med ducking (styrs av background_music-fältet i manuset):
   - 50 ms-block: RMS > 150 → tal detekterat → sänk musik till MUSIC_BG_DUCK_VOL (0.03)
   - Annars: musik vid MUSIC_BG_VOL (0.10)
   - 4 s fade-out-svans läggs till efter sista segment med background_music: true
4. Klipp in fristående låtar (MUSIC_SONG_VOL = 0.80) efter segment där `song_break: true`
5. Klipp in övergångsmusik (MUSIC_TRANS_VOL = 0.12) vid varje akt-gräns
6. Wrappa med avsnittsspecifik intro/outro-musik (per-avsnitt genererad)
7. Wrappa med fast signaturmelodi (intro) och valfri signaturoutro
8. Exportera som WAV (44100 Hz, 16-bit, stereo)
```

### Fasta signaturfiler (`resources/`)

Måste följa med projektet vid flytt. `mix_episode()` läser dem från `resources/`:

| Fil | Roll | Krav |
|-----|------|------|
| `AI Documentaries - Signaturmelodi.mp3` | Spelas före varje avsnitts innehåll | Obligatorisk — saknas filen loggas error |
| `AI_Documentaries_Outro.m4a` | Spelas efter varje avsnitt | Optional — avsnittet avslutas utan signaturoutro om filen saknas |

### Volymnivåer (definierade i `mixer.py`)

```python
TARGET_RMS         = 3277   # -20 dBFS RMS för normalisering
MUSIC_BG_VOL       = 0.10   # bakgrundsmusik under tal
MUSIC_BG_DUCK_VOL  = 0.03   # bakgrundsmusik ducked under aktivt tal
MUSIC_TRANS_VOL    = 0.12   # övergångsmusik
MUSIC_SONG_VOL     = 0.80   # fristående låtar mellan akter
SFX_VOL            = 0.55   # ljudeffekter
SEGMENT_PAUSE_MS   = 450    # tystnad mellan talsegment
```

---

## 9. Web-interface

### HTML-sidor

| Route | Funktion |
|-------|----------|
| `GET /` | Dashboard — lista alla episoder med status |
| `GET /settings` | Systeminställningar (API-nycklar, modellval m.m.) |
| `POST /settings` | Spara inställningar |
| `GET /episodes/new` | Formulär: ämne, format, TTS-provider, musik-inställningar m.m. |
| `POST /episodes` | Skapa ny episod → redirect till detalj |
| `GET /episodes/{id}` | Episoddetalj + realtidsstatus via SSE |
| `GET /episodes/{id}/edit-script` | Visa/redigera manus |
| `POST /episodes/{id}/save-script` | Spara redigerat manus |
| `GET /episodes/{id}/audio` | Streama avsnittsljud |
| `POST /episodes/{id}/delete` | Ta bort avsnitt |
| `POST /episodes/{id}/spotify` | Markera Spotify-status |
| `POST /episodes/{id}/import-script` | Importera externt manus |
| `POST /episodes/{id}/set-state` | Manuell state-ändring (admin) |
| `GET /scripts` | Lista alla utkast och färdiga manus |

### API-endpoints

| Route | Funktion |
|-------|----------|
| `POST /api/episodes/{id}/run-next` | Kör nästa pipeline-steg |
| `POST /api/episodes/{id}/run-all` | Kör alla återstående steg |
| `POST /api/episodes/{id}/rerun` | Skapa nytt avsnitt med valfria steg omkörda (toggles: musik, sfx, tts, språk) |
| `POST /api/episodes/{id}/translate` | Skapa språkversion (skapar nytt avsnitt) |
| `GET  /api/episodes/{id}/progress` | SSE-endpoint för pipeline-progress |
| `POST /api/chat` | Brainstorming-chatt med AI |
| `POST /api/chat/summarize` | Sammanfatta chatt → produktionsbeskrivning |
| `GET  /api/topics/suggest` | AI-ämnesförslag |
| `GET  /api/script-title` | Slå upp titel från slug |
| `GET  /api/draft-scripts` | Lista utkast |
| `POST /api/scripts/fact-check` | Faktagranska manus inline |
| `POST /api/scripts/polish` | Putsa manus inline |
| `POST /api/scripts/save` | Spara manus |
| `POST /api/scripts/finalize` | Flytta utkast → "Färdiga manus/" |
| `GET  /api/costs` | Sammanlagd kostnadsöversikt |
| `POST /api/feedback` | Skapa feedback-post |
| `POST /api/feedback/{id}/status` | Uppdatera feedback-status |
| `DELETE /api/feedback/{id}` | Ta bort feedback |

### Cowork-routes

`/cowork/*` — separat router (`web/cowork_routes.py`) för Cowork-desktop-appen som driver browser-automation (t.ex. Spotify-uppladdning). Cowork startas oberoende av huvudservern.

### Cowork-integration

Cowork är en separat desktop-app för browser-automation (t.ex. Spotify-uppladdning). Den kommunicerar med web-servern via HTTP. Startas oberoende av huvud-servern. Routes i `web/cowork_routes.py`.

### SSE Progress

```python
@app.get("/api/episodes/{id}/progress")
async def episode_progress(id: str):
    async def event_stream():
        async for event in pipeline_events(id):
            yield f"data: {event.model_dump_json()}\n\n"
    return StreamingResponse(event_stream(), media_type="text/event-stream")
```

---

## 10. Kostnader

Priser konfigureras på inställningssidan och sparas som miljövariabler — behöver uppdateras när tjänsternas priser ändras.

**ElevenLabs** (abonnemangsbaserat — kostnad beräknas utifrån kreditförbrukning):
- Månadsavgift och ingående krediter/månad
- Krediter per tecken: Standard v2 (1.0), Turbo v2.5 (0.5), v3 (1.0)
- Överskottspris per 1 000 krediter (USD)
- Krediter per musikgenerering och per ljudeffekt

**Inworld** (per tecken):
- USD per 1M tecken — tts-1.5-max (default: $10)
- USD per 1M tecken — tts-1.5-mini (default: $5)

**Claude** (per token — hårdkodat i `clients/claude.py`):
- Opus: $15 input / $75 output per M tokens
- Sonnet: $3 / $15
- Haiku: $0.80 / $4

**Kostnadsoptimering:**
- Claude Batch API: 50% rabatt (resultat inom 24h) — halverar Claude-kostnaden
- Prompt caching: ~90% besparing på upprepade systemprompts

---

## Bilaga A: Miljövariabler

```env
# ── Obligatoriska ────────────────────────────────────────────────────
ANTHROPIC_API_KEY=sk-ant-...
ELEVENLABS_API_KEY=...

# ── ElevenLabs berättarröst-parametrar (har defaults) ────────────────
NARRATOR_VOICE_ID=...                     # Fast ElevenLabs-röst för berättaren
NARRATOR_STABILITY=0.40
NARRATOR_SIMILARITY_BOOST=0.95
NARRATOR_STYLE=0.35
NARRATOR_SPEED=1.0
NARRATOR_USE_SPEAKER_BOOST=true

# ── ElevenLabs default karaktärsröst-parametrar ──────────────────────
CHAR_STABILITY=0.50
CHAR_SIMILARITY_BOOST=0.75
CHAR_STYLE=0.00
CHAR_USE_SPEAKER_BOOST=true

# ── Modellval ────────────────────────────────────────────────────────
CLAUDE_MODEL=claude-sonnet-4-6
ELEVENLABS_MODEL=eleven_v3                # eleven_v3 | eleven_multilingual_v2 | eleven_turbo_v2_5

# Smart model routing per pipeline-steg (default = claude_model)
STEP_MODEL_RESEARCH=claude-haiku-4-5-20251001
STEP_MODEL_VALIDATION=claude-haiku-4-5-20251001
STEP_MODEL_VOICES=claude-haiku-4-5-20251001
STEP_MODEL_MUSIC=claude-haiku-4-5-20251001

# ── Inworld TTS (valfritt) ───────────────────────────────────────────
INWORLD_API_KEY=...
INWORLD_MODEL=inworld-tts-1.5-max         # eller inworld-tts-1.5-mini
# Berättarröst per språk — designas en gång och återanvänds
INWORLD_NARRATOR_VOICE_SV=...
INWORLD_NARRATOR_VOICE_EN=...
INWORLD_NARRATOR_VOICE_DE=...
INWORLD_NARRATOR_VOICE_FR=...
INWORLD_NARRATOR_VOICE_ES=...
INWORLD_NARRATOR_VOICE_IT=...
INWORLD_NARRATOR_VOICE_NL=...
INWORLD_NARRATOR_VOICE_PL=...

# ── Research ─────────────────────────────────────────────────────────
RESEARCH_SCRIPT=~/.claude/research-toolkit/tools/research_cli.py  # Default — kan överridas

# ── Musik (valfritt — ElevenLabs används om ELEVENLABS_API_KEY finns)
SUNO_API_KEY=...
MUSIC_DIR=music/                          # Lokal fallback (music/library/)

# ── Övrigt ──────────────────────────────────────────────────────────
LOG_LEVEL=INFO
DB_PATH=data/ai_docs.db
EPISODES_DIR=episodes/
DEFAULT_LANGUAGE=sv
DEFAULT_TARGET_MINUTES=15
MAX_TTS_PARALLEL=5
MAX_RESEARCH_QUERIES=5
```
# ── Prissättning ElevenLabs ─────────────────────────────────────────
EL_SUBSCRIPTION_USD=22.00              # Månadsavgift
EL_MONTHLY_CREDITS=100000             # Ingående krediter/månad (Creator: 100 000)
EL_CREDITS_PER_CHAR_STANDARD=1.0      # Krediter/tecken — Multilingual v2
EL_CREDITS_PER_CHAR_TURBO=0.5        # Krediter/tecken — Turbo v2.5
EL_CREDITS_PER_CHAR_V3=1.0           # Krediter/tecken — v3 (verifiera i dashboard)
EL_OVERAGE_RATE_PER_1K=0.30          # USD per 1 000 överskottskrediter
EL_CREDITS_PER_MUSIC=0               # Krediter per musikgenerering (0 = ej spårat)
EL_CREDITS_PER_SFX=0                 # Krediter per ljudeffekt (0 = ej spårat)

# ── Prissättning Inworld ─────────────────────────────────────────────
INWORLD_RATE_MAX_PER_1M=10.0         # USD per 1M tecken — tts-1.5-max
INWORLD_RATE_MINI_PER_1M=5.0        # USD per 1M tecken — tts-1.5-mini

---

## Bilaga B: Dependencies (faktiska)

```toml
[project]
requires-python = ">=3.11"
dependencies = [
    "anthropic>=0.40",                                # Claude API
    "httpx>=0.27",                                    # Async HTTP
    "miniaudio>=1.57",                                # Audio decoding (mp3/wav/flac/ogg)
    "audioop-lts>=0.2.1; python_version>='3.13'",     # PCM ops på Python 3.13+ (audioop borttagen ur stdlib)
    "pydantic>=2.0",                                  # Datamodellvalidering
    "pydantic-settings>=2.0",                         # Konfigvia .env
    "fastapi>=0.115",                                 # Web-backend
    "uvicorn>=0.30",                                  # ASGI-server
    "jinja2>=3.1",                                    # HTML-templates
    "python-multipart>=0.0.9",                        # Form-uppladdning
    "aiosqlite>=0.20",                                # Async SQLite
    "tenacity>=9.0",                                  # Retry med exponential backoff
    "typer>=0.12",                                    # CLI
    "structlog>=24.0",                                # Strukturerad loggning
    "python-dotenv>=1.0",                             # .env-laddning
    "requests>=2.31",                                 # Synkrona HTTP-anrop (research_cli.py)
    "beautifulsoup4>=4.12",                           # HTML-parsning (research_cli.py)
    "lxml>=4.9",                                      # XML/HTML-backend för bs4
]

[project.optional-dependencies]
dev = ["pytest>=8.0", "pytest-asyncio>=0.24", "ruff>=0.6"]

[project.scripts]
ai-docs = "ai_docs.cli:app"
```

### Externa systemberoenden

| Verktyg | Användning | Krav |
|---------|------------|------|
| `ffmpeg` | Audio-fallback för M4A/AAC i `mixer.py` | Optional — krävs bara om signaturoutro är M4A |
| `edge-tts` (Python-paket) | Microsoft Edge TTS-provider | **Inte i pyproject** — installeras separat om man vill använda `tts_provider="edge_tts"` |
| Python 3.11+ | Runtime | Obligatorisk |
