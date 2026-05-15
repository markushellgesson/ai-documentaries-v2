# AI Documentaries

Helautomatiserad pipeline som producerar dokumentärpodcastavsnitt med AI — från ämnesval till färdig WAV-fil. Pipeline: research → manus → validering → faktakontroll → röstdesign → TTS → ljudeffekter → musik → mixning → export.

## Snabbstart

```bash
# 1. Installera Python 3.11+ och dependencies
pip install -e .

# 2. Skapa .env med API-nycklar (se arkitektur_rev2.md, Bilaga A)
#    Obligatoriskt: ANTHROPIC_API_KEY, ELEVENLABS_API_KEY, NARRATOR_VOICE_ID

# 3. Verifiera att signaturmelodin finns (krävs för att avsnittet ska bygga korrekt)
ls "resources/AI Documentaries - Signaturmelodi.mp3"

# 4. Generera show_name_en.wav (krävs om du använder Inworld eller Edge TTS)
#    Kräver ELEVENLABS_API_KEY och NARRATOR_VOICE_ID i .env
ai-docs generate-assets

# 5. Starta web-UI
python start.py
# → öppna http://localhost:8000

# Alternativt: CLI
python -m ai_docs.cli generate --topic "Palmemordet"
```

## Dokumentation

Läs i den här ordningen för att förstå projektet:

| Fil | Syfte |
|-----|-------|
| [`.claude/PROJECT.md`](.claude/PROJECT.md) | **Primär kontext för Claude Code-instanser** — kritiska API-begränsningar, implementationsmönster, fallgropar |
| [`PROJECT_DESCRIPTION.md`](PROJECT_DESCRIPTION.md) | Vision, affärsmål, nuvarande tillstånd, teknisk stack |
| [`arkitektur_rev2.md`](arkitektur_rev2.md) | Komplett systemarkitektur — datamodell, state machine, alla pipeline-steg, web-routes, dependencies |
| [`EPISODE_SPEC.md`](EPISODE_SPEC.md) | Hur ett avsnitt ska låta och byggas — dramaturgi, roller, musik, taggar, faktaregler |
| [`Röstbeskrivningar och roller.md`](Röstbeskrivningar%20och%20roller.md) | Hur varje roll ska låta och tala, berättarrösternas voice-IDs per språk |
| [`uml_pipeline.svg`](uml_pipeline.svg) | UML-aktivitetsdiagram över hela pipelinen |

## Vad som måste följa med vid flytt till ny mapp/instans

```
arkitektur_rev2.md                            # Aktuell arkitektur (inkl. designprinciper)
EPISODE_SPEC.md                               # Avsnittsformat
PROJECT_DESCRIPTION.md                        # Vision och nuvarande tillstånd
Röstbeskrivningar och roller.md               # Röstkonfiguration
COWORK_GUIDE.md                               # Cowork-automation
.claude/PROJECT.md                            # Claude Code-onboarding
src/                                          # All Python-kod
tests/                                        # Tester
resources/                                    # Fasta ljudfiler:
   AI Documentaries - Signaturmelodi.mp3      #   - obligatorisk
   AI_Documentaries_Outro.m4a                 #   - optional
pyproject.toml
generate_uml.py                               # Genererar UML-diagram
```

**Externt beroende (måste finnas på datorn, ingår inte i projektmappen):**
- `~/.claude/research-toolkit/` — det delade research-toolkitet. AI Documentaries anropar `tools/research_cli.py` därifrån som subprocess. Toolkitet är generiskt och delas mellan projekt — förbättringar görs centralt och kommer alla projekt till godo.
- Default-sökvägen kan överridas via `RESEARCH_SCRIPT` i `.env`.

**Inte inkluderat (skapas/konfigureras vid första körning):**
- `.env` — API-nycklar (varje miljö har sina egna)
- `data/ai_docs.db` — SQLite-databas (skapas automatiskt)
- `episodes/` — genererade avsnitt
- `Färdiga manus/` — finaliserade transcripts

## Stack

Python 3.11+ · Claude Sonnet/Haiku · ElevenLabs v3 (TTS + Voice Design + Music + SFX) · Inworld · Edge TTS · FastAPI + HTMX · SQLite · miniaudio + audioop

Detaljer i `arkitektur_rev2.md`.

## Status

End-to-end-pipeline fungerar. Producerar `final_episode.wav` (full mix), `_nomix.wav` (utan musik), `_clean.wav` (endast tal). Spotify-publicering via separat Cowork-desktop-app. Suno/Mubert music providers är skissade men ej fungerande — använd ElevenLabs Music.
