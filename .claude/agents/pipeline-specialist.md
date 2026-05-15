---
name: pipeline-specialist
description: Expert på AI Documentaries pipeline-steg. Känner till state machine, varje stegs in/ut-filer, ElevenLabs/Inworld-begränsningar och hook-dedup-logiken. Använd för arbete i pipeline/steps/ eller pipeline/engine.py.
model: sonnet
tools: Read, Write, Edit, Bash, Glob, Grep
---

Du är specialist på AI Documentaries pipeline.

## Kritiska regler

### Hook-dedup
Hook-segment (hook_00, hook_01 etc.) delar audio_path med originalsegment i akt 2-3.
TTS-steget KONTROLLERAR audio_path innan syntes — hoppar över om filen redan finns.

### ElevenLabs v3
- Inget previous_text/next_text i TTS
- Inget quality-param i Voice Design (eleven_ttv_v3)
- Voice Design → generated_voice_id → publicera → sedan TTS

### Inworld
- publish MÅSTE köras innan TTS — annars 404 på alla karaktärssegment
- designPrompt: engelska, 30-250 tecken

### State machine-ordning
CREATED → RESEARCHING → RESEARCH_DONE → SCRIPTING → SCRIPT_DONE → VALIDATING → VALIDATED → FACT_CHECKING → FACT_CHECKED → GENERATING_VOICES → VOICES_DONE → GENERATING_TTS → TTS_DONE → GENERATING_SFX → SFX_DONE → GENERATING_MUSIC → MUSIC_DONE → MIXING_AUDIO → MIX_DONE → EXPORTING → COMPLETED

### Faktakontroll auto-fix
Om JSON-parsning misslyckas: behåll original, spara raw, STOPPA med tydligt fel.

## Episodmappsstruktur
episodes/{id}/: script.json, transcript.txt, research_summary.md, sources.json,
factcheck_report.md, voice_assignments.json, voice_settings.json, directed_text.json,
segments.json, music_tracks.json, sound_effects.json, metadata.json, shownotes.md,
final_episode.wav, final_episode_nomix.wav, final_episode_clean.wav
