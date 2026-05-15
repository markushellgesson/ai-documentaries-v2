# Röstbeskrivningar och roller — AI Documentaries

> Beskriver hur varje roll ska låta och tala. Översätts till röstdesign-prompts av `voices/analyzer.py` (svensk → ElevenLabs / engelsk → Inworld).

---

## Berättarrösten

Berättaren har en **fast** röst som inte designas per avsnitt — den är samma i alla avsnitt på samma språk.

### ElevenLabs (svenska + flerspråk via eleven_v3)

- Konfigureras via `NARRATOR_VOICE_ID` i `.env`
- Senast använda voice ID: `TwvAWYCA1Nm2aK332UtT`
- Röststil: vardagligt men utbildat och insatt; varm, ledigt auktoritativ; behaglig att lyssna på längre stunder

### Inworld (per språk)

Berättarröster designas en gång per språk och konfigureras via `INWORLD_NARRATOR_VOICE_<LANG>` i `.env`:

| Språk | Variabel |
|-------|----------|
| Svenska | `INWORLD_NARRATOR_VOICE_SV` |
| Engelska | `INWORLD_NARRATOR_VOICE_EN` |
| Tyska | `INWORLD_NARRATOR_VOICE_DE` |
| Franska | `INWORLD_NARRATOR_VOICE_FR` |
| Spanska | `INWORLD_NARRATOR_VOICE_ES` |
| Italienska | `INWORLD_NARRATOR_VOICE_IT` |
| Nederländska | `INWORLD_NARRATOR_VOICE_NL` |
| Polska | `INWORLD_NARRATOR_VOICE_PL` |

### Berättarens röstinställningar (ElevenLabs)

```
stability:        0.40
similarity_boost: 0.95
style:            0.35
speed:            1.0
use_speaker_boost: true
```

(Defaults i `config.py`, kan justeras via `.env` med `NARRATOR_*`-prefix.)

---

## Övriga roller — designas dynamiskt per avsnitt

Alla roller utom berättaren genereras färska för varje avsnitt med ElevenLabs Voice Design eller Inworld Voice Design. **Rösterna återanvänds inte mellan avsnitt** — de raderas från tjänstens bibliotek efter export.

`voices/analyzer.py` analyserar manuset och producerar `CharacterVoiceRequest`-objekt med `character_name`, `role_type`, `voice_description`, `gender`, `age_range`, `personality_traits` och (för ElevenLabs) `voice_settings`.

### Könsfördelning

Ungefär hälften av karaktärerna i ett avsnitt ska vara kvinnor. Claude ansvarar för att fördela kön balanserat när rollerna skapas — detta gäller fiktiva och konstruerade roller. Verkliga historiska personer behåller sitt faktiska kön.

### Accent och brytning

Om en karaktär talar avsnittets språk som andraspråk ska det höras. Två sätt:

1. **Röstdesign:** `voice_description` skriver *Non-native [episode language] with [native language] accent* — fungerar för alla providers.
2. **Audio-tagg (ElevenLabs v3):** Komplement eller alternativ om röstdesignen inte ger tillräcklig accent — lägg till t.ex. `[speaking with a French accent]` i TTS-texten via `directed_text`.

### Rolltyper som stöds

`role_type`-värdet styr språkstil och röstinställningar i analyzern. Gemensamt för alla: prompten inkluderar "studio quality"/"perfect audio quality" i designprompten. Accenter hanteras enligt avsnittet ovan.


| Roll | role_type | Språkstil och röstkaraktär |
|------|-----------|---------------------------|
| **Berättare** | `narrator` | Vardagligt men utbildat och insatt. Varm, ledigt auktoritativ. (fast röst — designas inte) |
| **Expert** | `expert` | Väldigt utbildat. I stil med Leif GW Persson och Joakim Passikivi. Auktoritativt, välformulerat, med tyngd. Precist ordval, lugnt men bestämt. |
| **Historiker** | `historian` | Utbildat men tillgängligt. Berättar med historisk kontext och kronologi. Metodisk, varm, lätt pedagogisk — guidar lyssnaren bakåt i tid. |
| **Psykolog** | `psychologist` | Analytiskt empatisk. Typiskt psykologspråk men förståeligt. Lugn, genomtänkt, omsorgsfull precision. |
| **Vittne / Ögonvittne** | `witness` | Vardagligt. Personligt, känsloladdat, autentiskt. Orepeterad, naturlig, kan bära emotionell vikt. |
| **Deltagare** | `participant` | Anpassat efter vem personen är — bonde, arbetare, politiker, forskare. Autentisk för rollen, inte överproducerad. |
| **Journalist** | `journalist` | Professionellt men engagerat. Skarp, konversationell, med energi och nyfikenhet. |
| **Analytiker** | `analyst` | Sakligt, distanserat, analytiskt. Precis, stabil, neutral. |

### Röstinställningar baserat på emotionellt tillstånd (ElevenLabs)

Analyzern kalibrerar `stability` och `style` efter karaktärens *faktiska känslotillstånd* — inte bara rolltypen. Två experter kan ha radikalt olika inställningar om en är lugn och en är upprörd.

**stability (emotionell kontroll):**
- 0.55–0.65: Kontrollerad, stabil — kall analytiker, sansad expert, lugn historiker
- 0.42–0.55: Balanserad — journalist, blandade känslor
- 0.28–0.42: Emotionellt variabel, intensiv — traumatiserat vittne, rasande, djupt gripen

**style (expressivitet):**
- 0.05–0.18: Saklig, neutral — analytiker, psykolog, sval expert
- 0.20–0.35: Modererad — journalist, historiker
- 0.35–0.55: Stark emotionell karaktär — sorg, bitterhet, passion, trauma

`similarity_boost` hålls alltid mellan 0.72–0.78. `use_speaker_boost: true`.

Dessa inställningar gäller för **ElevenLabs Multilingual v2**. För **ElevenLabs v3** fungerar stability/similarity_boost/style på samma sätt via API:et (0–1 float) — men audio-taggar (`[...]`) ger mer direkt och förutsägbar kontroll och bör prioriteras. För **Inworld** används `temperature` (0.7–1.5) — ta med expressivitetsbeskrivningen direkt i röstdesign-prompten.

### Inworld — begränsningar i designprompten

- `voice_description` måste vara **engelska**, 30–250 tecken
- Format: `[gender], [age range], [accent]. [vocal descriptors]. [delivery style].`
- Voice settings (stability/style) används inte — Inworld har egna inställningar
- `_LANG_CODES` mappar 10 språk till Inworld langCode
- **Inget fallback** — om ett språk saknas i listan ska pipeline krascha med tydligt felmeddelande

---

## Audio-taggar per leverantör

| Provider | Tagg-format | Speech direction-funktion |
|----------|-------------|---------------------------|
| **ElevenLabs v3** | Fria taggar i `[hakparenteser]` — `[whispers]`, `[sighs]`, `[documentary style]` m.fl. | `direct_script()` |
| **Inworld** | Fast lista, max 1 per segment, placeras först — `[happy]`, `[sad]`, `[angry]`, `[surprised]`, `[fearful]`, `[disgusted]`, `[laughing]`, `[whispering]` | `direct_script_inworld()` |
| **Edge TTS** | Inga taggar | (skippas — `directed_text.json` skrivs som `{}`) |

`tag_mode` i manusprompten väljs automatiskt: `v3_freeform` för ElevenLabs, `inworld_fixed` för Inworld, `none` för Edge TTS.
