# AI Documentaries — Byggplan

> Skapad: 2026-05-03  
> Status: Implementerat

---

## Bakgrund

"Second try" — helt ny kodbas. Ingen befintlig kod. Alla specifikationer finns i:
- `arkitektur_rev2.md` — komplett systemarkitektur
- `EPISODE_SPEC.md` — avsnittsformat och dramaturgi
- `PROJECT_DESCRIPTION.md` — vision och teknisk stack
- `Röstbeskrivningar och roller.md` — röstdesign och roller

---

## Faser

### Fas 0 — Projektskelett
Allt parallellt.

- [ ] `pyproject.toml` med samtliga beroenden
- [ ] `start.py` + `.env.example`
- [ ] Mappstruktur (`src/`, `tests/`, `data/`, `episodes/`, `resources/`, `Färdiga manus/`)

### Fas 1 — Kärna (modeller + DB)
Allt parallellt, beroer på Fas 0.

- [ ] `src/ai_docs/__init__.py`
- [ ] `src/ai_docs/config.py` — Pydantic Settings, alla env-variabler från Bilaga A i arkitektur_rev2.md
- [ ] `src/ai_docs/models/episode.py` — `Episode`, `PipelineState` (komplett state machine-enum)
- [ ] `src/ai_docs/models/script.py` — `Script`, `Act`, `Segment`, `MusicCue`
- [ ] `src/ai_docs/models/voice.py` — `CharacterVoiceRequest`, `VoiceAssignment`, `MusicPrompt`
- [ ] `src/ai_docs/db.py` — aiosqlite-repository (CRUD: episoder, voice_assignments, feedback, costs)
- [ ] `src/ai_docs/retry.py` — tenacity retry-wrappers (exponential backoff)
- [ ] `src/ai_docs/api_logger.py` — API-anropsloggning till `episodes/{id}/api_log.jsonl`

### Fas 2 — Externa klienter
Allt parallellt, beroer på Fas 1.

- [ ] `src/ai_docs/clients/claude.py` — structured outputs (Pydantic), kostnadsloggning, retry
- [ ] `src/ai_docs/clients/elevenlabs.py` — TTS (eleven_v3/ml_v2/turbo), Voice Design (eleven_ttv_v3), SFX, delete_voice; PCM 44100 Hz 16-bit stereo output
- [ ] `src/ai_docs/clients/inworld.py` — Voice Design + publish + TTS + langCode-mapping (SV_SE, EN_UK etc.)
- [ ] `src/ai_docs/clients/edge_tts.py` — asyncio.to_thread subprocess-wrapper (Windows-anpassat)
- [ ] `src/ai_docs/clients/music.py` — `MusicProvider`-abstraktion + `ElevenLabsMusicProvider` + `LocalMusicLibrary`
- [ ] `src/ai_docs/clients/research.py` — subprocess-wrapper mot `~/.claude/research-toolkit/tools/research_cli.py`

### Fas 3 — Röstsystem + Audio
Parallellt, beroer på Fas 2.

**Röstsystem:**
- [ ] `src/ai_docs/voices/analyzer.py` — manus → `CharacterVoiceRequest[]`; `analyze_script_voices` (EL) + `analyze_script_voices_inworld` (IW); emotionsbaserade voice settings
- [ ] `src/ai_docs/voices/designer.py` — ElevenLabs Voice Design API (eleven_ttv_v3)
- [ ] `src/ai_docs/voices/registry.py` — `VoiceRegistry.assign_all_voices()`, per-character lock, narrator skip
- [ ] `src/ai_docs/voices/speech_director.py` — `direct_script()` (EL v3 freeform tags) + `direct_script_inworld()` (fixed tag-lista)

**Audio:**
- [ ] `src/ai_docs/audio/effects.py` — normalize till -20 dBFS RMS, fade in/out
- [ ] `src/ai_docs/audio/mixer.py` — miniaudio decode, audioop PCM-mix, ducking (50ms-block), 3 simultana outputversioner

### Fas 4 — Pipeline-steg
Delvis parallellt, beroer på Fas 2–3.

**Batch 4a (parallellt):**
- [ ] `src/ai_docs/pipeline/steps/research.py` — 5 aspektbaserade Claude-frågor → subprocess → `research_summary.md` + `sources.json`
- [ ] `src/ai_docs/pipeline/steps/validate.py` — ordantal 70–130% + expansion, struktur, en/ett-korrigering
- [ ] `src/ai_docs/pipeline/steps/factcheck.py` — Claude jämför manus mot research; auto-fix JSON; `factcheck_report.md`
- [ ] `src/ai_docs/pipeline/steps/import_script.py` — importera externt `.txt`-manus från `Färdiga manus/`
- [ ] `src/ai_docs/pipeline/steps/coverimage.py` — DALL-E 3-prompt → `cover_image_prompt.md`
- [ ] `src/ai_docs/pipeline/steps/translate.py` — kulturell bearbetning vid språkbyte, namnkonventioner

**Batch 4b (beroer på analyzer + speech_director):**
- [ ] `src/ai_docs/pipeline/steps/script.py` — outline → 3 akter chunk-vis → hook-selektion (separat API-anrop); systemprompt per `episode_format` + `tag_mode`; aktlängder 25/48/27%
- [ ] `src/ai_docs/pipeline/steps/tts.py` — paralleliserad syntes (MAX_TTS_PARALLEL=5); hook-dedup (återanvänder audio_path)
- [ ] `src/ai_docs/pipeline/steps/soundfx.py` — välj 3–6 SFX-moment ur manuset → Sound Generation API → `sound_effects.json`
- [ ] `src/ai_docs/pipeline/steps/music.py` — `plan_music()` → ElevenLabs Music per kategori (intro/background/transition/outro/song) → `music_tracks.json`
- [ ] `src/ai_docs/pipeline/steps/mix.py` — sammansätter alla lager → 3 WAV-versioner

### Fas 5 — Pipeline Engine
Beroer på alla steg (Fas 4).

- [ ] `src/ai_docs/pipeline/engine.py` — state machine, sekventiell körning, checkpoint, resume, cost finalization; `_step_voices_inworld()` inline; `_cleanup_episode_voices()`

### Fas 6 — Topics + CLI
Parallellt, beroer på Fas 1.

- [ ] `src/ai_docs/topics/suggestions.py` — AI-ämnesförslag
- [ ] `src/ai_docs/cli.py` — typer CLI (`ai-docs generate --topic ...`)

### Fas 7 — Webbgränssnitt
Beroer på Fas 5.

- [ ] `src/ai_docs/main.py` — FastAPI app, startup-händelser, SSE broadcast
- [ ] `src/ai_docs/web/routes.py` — alla HTML-routes + API-endpoints (se arkitektur_rev2.md §9)
- [ ] `src/ai_docs/web/cowork_routes.py` — Cowork-router
- [ ] Templates (Jinja2, TailwindCSS via CDN, glassmorphism):
  - [ ] `base.html`
  - [ ] `dashboard.html`
  - [ ] `episode_new.html`
  - [ ] `episode_detail.html`
  - [ ] `settings.html`
  - [ ] `scripts.html`
  - [ ] `script_editor.html`
  - [ ] `cowork_dashboard.html`
  - [ ] `cowork_episode.html`
  - [ ] `cowork_new.html`
- [ ] `src/ai_docs/web/static/favicon.svg`

### Fas 8 — Tester
Byggs löpande, slutförs sist.

- [ ] `tests/conftest.py`
- [ ] `tests/test_pipeline/` — steg-för-steg-tester
- [ ] `tests/test_clients/` — mock-baserade klienttester
- [ ] `tests/test_audio/` — mixer + effects
- [ ] `tests/test_web/` — route-tester

---

## Parallelliseringsstrategi

```
Fas 0 (parallellt)
  ↓
Fas 1 (parallellt)
  ↓
Fas 2 (6 agents parallellt)  +  Fas 3 audio (parallellt med Fas 2)
  ↓
Fas 3 röstsystem (beroer på elevenlabs-client)
  ↓
Fas 4 batch 4a (6 agents parallellt)
  ↓
Fas 4 batch 4b (5 agents parallellt)
  ↓
Fas 5 engine (1 agent)
  ↓
Fas 6 + Fas 7 (parallellt)
  ↓
Fas 8 tester
```

---

## Kritiska implementationsrisker

| Risk | Konsekvens | Hantering |
|------|-----------|-----------|
| ElevenLabs v3 saknar `quality`-param i Voice Design | Crash vid API-anrop | Utelämna parametern i `designer.py` |
| ElevenLabs v3 TTS saknar `previous_text/next_text` | Försämrad prosodi | Accepterat — dokumenteras |
| Inworld: publicering glöms → 404 på alla karaktärssegment | Tyst avsnitt | Publicering direkt efter design i engine |
| Hook-kopior genereras om i TTS | Dubbla API-kostnader | TTS-steget kollar `audio_path` innan syntes |
| `audioop` borttagen i Python 3.13+ | ImportError | `audioop-lts` i pyproject + platform-check |
| Windows subprocess för edge-tts | Hänger på await | `asyncio.to_thread(subprocess.run, ...)` |

---

## Nyckelkonstanter (från arkitektur_rev2.md)

```python
TARGET_RMS         = 3277    # -20 dBFS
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
