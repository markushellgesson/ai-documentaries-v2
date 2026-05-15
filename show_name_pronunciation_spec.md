# Spec: Cross-provider show name pronunciation

## Syfte
Säkerställa att "AI Documentaries" alltid uttalas på engelska, oavsett TTS-provider och avsnittsspråk.

---

## Statisk asset: `resources/show_name_en.wav`

Genereras en gång via ElevenLabs v3 med narratorrösten (`NARRATOR_VOICE_ID`) och texten `"AI Documentaries"` på engelska. Lagras i `resources/` och checkas in i git. Regenereras endast om narratorrösten byts — via CLI-kommandot `ai_docs generate-assets`.

Clippen rensas direkt vid generering: inledande och avslutande tystnad trimmas bort med amplitudtröskel (peak < 0.005 i normaliserad float) innan den sparas. Klippen ska lagras trimmad — inte råformatet från API:t.

---

## När logiken aktiveras

I `pipeline/steps/tts.py`: om provider är `elevenlabs`, lämnas texten orörd (hanteras redan via `[language: english]`-taggen). För alla andra providers (inworld, edge_tts, framtida) aktiveras split-and-stitch om "AI Documentaries" förekommer i segmenttexten.

---

## Split-and-stitch-algoritm

### Steg 1 — Dela texten

Hitta alla förekomster av `"AI Documentaries"` (skiftlägeskänsligt) och dela strängen i alternerade bitar: `[text_före, "AI Documentaries", text_efter, ...]`. Tomma strängar (om namnet är i början eller slutet) hoppas över — skickar inte tomma strängar till TTS-API:t.

### Steg 2 — Syntetisera textbitarna

Varje textbit syntetiseras separat med Inworld (eller aktiv provider). Resulterar i en lista WAV-filer, t.ex.: `[seg_a.wav, show_name_en.wav, seg_b.wav]`.

### Steg 3 — Trimma vid fogarna

Innan konkatenering, trimma:
- **Avslutande tystnad** från varje Inworld-genererad clip
- **Inledande tystnad** från `show_name_en.wav` (om inte redan trimmad vid generering)
- **Avslutande tystnad** från `show_name_en.wav`
- **Inledande tystnad** från nästföljande Inworld-clip

Trimmingen görs på sampelnivå: läs WAV som float32-array, hitta sista/första sample med `abs(sample) > 0.005`, klipp där. Ingen crossfade — ren klipp. Naturligt tal slutar och börjar nära nollpunkten vilket eliminerar klick.

### Steg 4 — Konkatenera

Sätt ihop float32-arrayerna i ordning, konvertera tillbaka till int16 WAV med samma samplingshastighet (44 100 Hz). Resultatet är ett enda segment-WAV identiskt med vad ett normalt TTS-anrop hade producerat.

---

## Kantfall

| Situation | Hantering |
|-----------|-----------|
| "AI Documentaries" är hela texten | Returnera `show_name_en.wav` direkt, ingen split |
| Texten innehåller flera förekomster | Algoritmen hanterar det naturligt — listan har fler alternerade bitar |
| Texten avslutas med "AI Documentaries" | Sista biten är clippen — ingen efterföljande Inworld-syntes |
| `show_name_en.wav` saknas vid körning | Pipeline kraschar med tydligt felmeddelande och instruktion att köra `ai_docs generate-assets` |

---

## Placering i kodbasen

| Fil | Ansvar |
|-----|--------|
| `pipeline/steps/tts.py` | Anropar split-and-stitch per segment om provider != elevenlabs |
| `audio/mixer.py` (eller ny `audio/stitch.py`) | `trim_silence()` och `concat_wavs()` som återanvändbara funktioner |
| `cli.py` | `generate-assets`-kommando som genererar och trimmar `show_name_en.wav` |
| `resources/show_name_en.wav` | Trimmad statisk clip, incheckad i git |
