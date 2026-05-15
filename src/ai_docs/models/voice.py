from __future__ import annotations
from typing import Optional, List
from pydantic import BaseModel

class VoiceSettings(BaseModel):
    stability: float = 0.50
    similarity_boost: float = 0.75
    style: float = 0.00
    speed: float = 1.0
    use_speaker_boost: bool = True

class CharacterVoiceRequest(BaseModel):
    character_name: str
    role_type: str  # "narrator" | "expert" | "historian" | "psychologist" | "witness" | "participant" | "journalist" | "analyst"
    voice_description: str  # English, 30-250 chars for Inworld
    gender: str  # "male" | "female"
    age_range: str  # e.g. "30-45"
    personality_traits: List[str] = []
    voice_settings: Optional[VoiceSettings] = None  # ElevenLabs only
    language: str = "sv"

class VoiceAssignment(BaseModel):
    episode_id: str
    character_name: str
    voice_id: str
    provider: str  # "elevenlabs" | "inworld" | "edge_tts"

class MusicPrompt(BaseModel):
    category: str
    prompt: str
    mood: str = ""
    duration_seconds: Optional[int] = None
    file_path: Optional[str] = None
