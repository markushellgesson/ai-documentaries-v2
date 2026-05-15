"""Voice analysis for script characters."""

import json
from typing import List
from pydantic import BaseModel
import structlog
from ..models.voice import CharacterVoiceRequest, VoiceSettings
from ..clients.claude import ClaudeClient

log = structlog.get_logger()


class VoiceAnalysisResult(BaseModel):
    characters: List[CharacterVoiceRequest]


async def analyze_script_voices(
    script: dict,
    claude: ClaudeClient,
    language: str = "sv",
) -> List[CharacterVoiceRequest]:
    """
    Analyze script and generate ElevenLabs voice requests.
    Skips the narrator (uses fixed voice).
    Returns CharacterVoiceRequest for each non-narrator character.
    """
    # Extract unique non-narrator speakers from script
    speakers = set()
    for act in script.get("acts", []):
        for seg in act.get("segments", []):
            sp = seg.get("speaker")
            if sp and sp.lower() != "narrator" and sp.lower() != "berättare":
                speakers.add(sp)

    if not speakers:
        return []

    speakers_list = sorted(speakers)

    system = """You are a voice casting director for a podcast documentary.
For each character, create an ElevenLabs voice design request.

RULES:
- voice_description must be in English, suitable for ElevenLabs voice design
- Include gender, age, vocal quality, and emotional character
- Calibrate voice_settings based on the character's emotional state IN THE SCRIPT:
  - stability: calm/controlled (0.55-0.65), balanced (0.42-0.55), emotional/variable (0.28-0.42)
  - style: neutral (0.05-0.18), moderate (0.20-0.35), strong emotion (0.35-0.55)
  - similarity_boost: always between 0.72-0.78
  - use_speaker_boost: always true
- Include "studio quality" in voice_description
- Maintain roughly equal gender distribution across characters
- role_type must be one of: expert, historian, psychologist, witness, participant, journalist, analyst

Respond with valid JSON matching this schema:
{
  "characters": [
    {
      "character_name": "...",
      "role_type": "...",
      "voice_description": "...",
      "gender": "male" or "female",
      "age_range": "...",
      "personality_traits": [...],
      "voice_settings": {
        "stability": 0.0,
        "similarity_boost": 0.0,
        "style": 0.0,
        "speed": 1.0,
        "use_speaker_boost": true
      },
      "language": "...",
    }
  ]
}"""

    script_summary = f"Language: {language}\nCharacters to analyze: {speakers_list}\n\nScript excerpt (first act):\n"
    acts = script.get("acts", [])
    if acts:
        for seg in acts[0].get("segments", [])[:10]:
            if seg.get("speaker") and seg.get("text"):
                script_summary += f"{seg['speaker']}: {seg['text'][:100]}\n"

    messages = [{"role": "user", "content": f"Analyze these characters and create voice requests:\n{script_summary}"}]

    result, _, _ = await claude.chat_structured(
        system=system,
        messages=messages,
        response_model=VoiceAnalysisResult,
        max_tokens=2000,
    )

    for char in result.characters:
        char.language = language

    log.info("voices.analyzed", count=len(result.characters), language=language)
    return result.characters


async def analyze_script_voices_inworld(
    script: dict,
    claude: ClaudeClient,
    language: str = "sv",
) -> List[CharacterVoiceRequest]:
    """
    Analyze script and generate Inworld voice requests.
    voice_description must be English, 30-250 chars.
    Format: [gender], [age range], [accent]. [vocal descriptors]. [delivery style].
    No VoiceSettings (Inworld uses its own settings).
    """
    speakers = set()
    for act in script.get("acts", []):
        for seg in act.get("segments", []):
            sp = seg.get("speaker")
            if sp and sp.lower() != "narrator" and sp.lower() != "berättare":
                speakers.add(sp)

    if not speakers:
        return []

    speakers_list = sorted(speakers)

    system = """You are a voice casting director for a podcast documentary, designing voices for Inworld TTS.

RULES:
- voice_description MUST be in English, between 30 and 250 characters
- Format: [gender], [age range], [accent]. [vocal descriptors]. [delivery style].
- Example: "Female, mid-40s, slight Swedish accent. Warm, measured tone. Calm expert delivery with natural gravitas."
- NO voice_settings field (Inworld uses its own)
- role_type: expert, historian, psychologist, witness, participant, journalist, analyst
- Maintain balanced gender distribution

Respond with valid JSON:
{
  "characters": [
    {
      "character_name": "...",
      "role_type": "...",
      "voice_description": "...",
      "gender": "male" or "female",
      "age_range": "...",
      "personality_traits": [...],
      "language": "..."
    }
  ]
}"""

    script_summary = f"Language: {language}\nCharacters: {speakers_list}\n"
    acts = script.get("acts", [])
    if acts:
        for seg in acts[0].get("segments", [])[:8]:
            if seg.get("speaker") and seg.get("text"):
                script_summary += f"{seg['speaker']}: {seg['text'][:80]}\n"

    messages = [{"role": "user", "content": f"Create Inworld voice descriptions:\n{script_summary}"}]

    result, _, _ = await claude.chat_structured(
        system=system,
        messages=messages,
        response_model=VoiceAnalysisResult,
        max_tokens=2000,
    )

    for char in result.characters:
        char.language = language
        char.voice_settings = None  # Inworld doesn't use VoiceSettings

    return result.characters
