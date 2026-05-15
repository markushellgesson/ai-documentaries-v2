# AI Documentaries — Claude Project Context

## Vad projektet är
Helautomatiserad pipeline som producerar dokumentärpodcastavsnitt med AI — research → manus → validering → faktakontroll → röstdesign → TTS → SFX → musik → mixning → export. Webbgränssnitt med FastAPI + HTMX + Tailwind.

## Tech Stack
- Python 3.11+ (audioop-lts krävs på 3.13+)
- FastAPI + Uvicorn + Jinja2 + HTMX + TailwindCSS (CDN)
- SQLite via aiosqlite
- Pydantic v2 + pydantic-settings
- miniaudio (audio decode) + audioop (PCM mix)
- tenacity (retry), structlog (logging), typer (CLI)
- Claude API (anthropic>=0.40), ElevenLabs, Inworld, Edge TTS

## Nyckelkommandon
- Dev server: `python start.py` → http://localhost:8000
- CLI: `python -m ai_docs.cli generate --topic "Ämne"`
- Tester: `pytest tests/`
- Lint: `ruff check src/`

## Kritiska API-begränsningar — LÄS INNAN DU ÄNDRAR KLIENTKOD

### ElevenLabs v3 TTS (`eleven_v3`)
- Stöder INTE `previous_text` eller `next_text` — utelämna alltid
- Output-format: PCM 44100 Hz, 16-bit, stereo (WAV internt)
- Audio-taggar i `[hakparenteser]` tolkas fritt av modellen

### ElevenLabs Voice Design (`eleven_ttv_v3`)
- Parametern `quality` stöds INTE — ska aldrig skickas
- Returnerar `generated_voice_id` i preview — måste publiceras separat innan TTS
- Publicering: `POST /v1/text-to-voice/create-voice-from-preview`

### Inworld TTS
- Voice Design returnerar preview-IDs som INTE fungerar för TTS
- `POST /voices/v1/voices/{id}:publish` MÅSTE köras innan syntes
- Om publicering glöms: alla karaktärssegment ger 404 — bara berättarrösten hörs
- `designPrompt` måste vara engelska, 30–250 tecken
- langCode-mappning: SV_SE, EN_UK, DE_DE, FR_FR, ES_ES, IT_IT, NL_NL, PL_PL

### Edge TTS (Windows)
- Använd `asyncio.to_thread(subprocess.run, ...)` — INTE direkt await

## Kritiska implementationsregler

### Hook-deduplication i TTS
- Hook-segment (`hook_00`, `hook_01` etc.) är kopior av segment i akt 2–3
- TTS-steget KONTROLLERAR `audio_path` innan syntes — hoppar över om filen redan finns
- Aldrig generera om ett segment som redan har en `audio_path`

### audioop på Python 3.13+
- `audioop` är borttagen ur stdlib i Python 3.13
- Kräver `audioop-lts` som dependency
- `mixer.py` importerar: `try: import audioop except ImportError: import audioop_lts as audioop`

### Röstrensning
- Designade röster RADERAS från ElevenLabs/Inworld efter export
- Berättarrösten (NARRATOR_VOICE_ID) hoppas alltid över vid radering
- `voice_assignments`-tabellen används som mellanlagring — inte för cross-episode-återanvändning

### Faktakontroll auto-fix
- Om JSON-parsning av Claudes korrigerade svar misslyckas: behåll original, spara raw-utdata, STOPPA pipeline med tydligt fel

## Mappstruktur
```
src/ai_docs/
  config.py          # Pydantic Settings — alla env-variabler
  main.py            # FastAPI entry point
  cli.py             # typer CLI
  db.py              # aiosqlite repository
  retry.py           # tenacity wrappers
  api_logger.py      # API-anropsloggning → episodes/{id}/api_log.jsonl
  models/            # episode.py, script.py, voice.py
  pipeline/
    engine.py        # State machine + orchestration
    steps/           # Ett steg per fil
  clients/           # claude, elevenlabs, inworld, edge_tts, music, research
  voices/            # analyzer, designer, registry, speech_director
  audio/             # mixer.py, effects.py
  topics/            # suggestions.py
  web/               # routes.py, cowork_routes.py, templates/, static/
episodes/{id}/       # Genererade avsnitt (ej i git)
resources/           # Fasta ljudfiler (signaturmelodi etc.)
data/ai_docs.db      # SQLite
```

## Volymnivåer och konstanter (mixer.py)
```python
TARGET_RMS         = 3277   # -20 dBFS
MUSIC_BG_VOL       = 0.10
MUSIC_BG_DUCK_VOL  = 0.03
MUSIC_TRANS_VOL    = 0.12
MUSIC_SONG_VOL     = 0.80
SFX_VOL            = 0.55
SEGMENT_PAUSE_MS   = 450
WORDS_PER_MINUTE   = 150
ACT_RATIO          = (0.25, 0.48, 0.27)
MAX_TTS_PARALLEL   = 5
```

## PipelineState (komplett enum)
CREATED → RESEARCHING → RESEARCH_DONE → SCRIPTING → SCRIPT_DONE → VALIDATING → VALIDATED → FACT_CHECKING → FACT_CHECKED → GENERATING_VOICES → VOICES_DONE → GENERATING_TTS → TTS_DONE → GENERATING_SFX → SFX_DONE → GENERATING_MUSIC → MUSIC_DONE → MIXING_AUDIO → MIX_DONE → EXPORTING → COMPLETED / FAILED

## Vad Claude INTE får röra
- `.env` (API-nycklar)
- `resources/AI Documentaries - Signaturmelodi.mp3` (fast ljudfil)
- `data/ai_docs.db` direkt (använd db.py)
- `episodes/` (genererade filer — skapas av pipeline)

## Research toolkit
- Ligger på `~/.claude/research-toolkit/` — förbättringar görs ALDRIG lokalt
- Anropas som subprocess via `clients/research.py`
- Default sökväg i config: `~/.claude/research-toolkit/tools/research_cli.py`
- Kan overridas med `RESEARCH_SCRIPT` i `.env`
