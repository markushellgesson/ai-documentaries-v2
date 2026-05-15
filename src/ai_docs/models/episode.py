from __future__ import annotations
from datetime import datetime, timezone
from enum import StrEnum
from typing import Optional
from pydantic import BaseModel, Field
import uuid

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

class Episode(BaseModel):
    # Identity
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    episode_number: int = 0
    topic: str
    language: str = "sv"
    target_length_minutes: int = 15
    state: PipelineState = PipelineState.CREATED
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    completed_at: Optional[datetime] = None
    error_message: Optional[str] = None

    # Artifacts
    work_dir: str = ""
    research_path: Optional[str] = None
    script_path: Optional[str] = None
    audio_path: Optional[str] = None
    transcript_path: Optional[str] = None
    sources_path: Optional[str] = None
    metadata_path: Optional[str] = None
    shownotes_path: Optional[str] = None

    # Cost tracking
    cost_claude_usd: float = 0.0
    cost_elevenlabs_usd: float = 0.0
    cost_inworld_usd: float = 0.0
    cost_research_usd: float = 0.0
    cost_music_usd: float = 0.0
    total_cost_usd: float = 0.0
    claude_input_tokens: int = 0
    claude_output_tokens: int = 0
    elevenlabs_characters: int = 0

    # Run mode (Issue #11)
    run_mode: str = "auto"  # "auto" | "manual"

    # Production settings
    include_music: bool = True
    include_sfx: bool = True
    include_songs: bool = True
    num_songs: Optional[int] = None
    episode_format: str = "narrative_dramatic"
    chat_context: Optional[str] = None
    imported_script: bool = False

    # TTS provider
    tts_provider: str = "elevenlabs"  # "elevenlabs" | "edge_tts" | "inworld"
    elevenlabs_model: str = "eleven_v3"
    inworld_model: str = "inworld-tts-1.5-max"
    inworld_language: str = "en"

    # Translation
    is_translation: bool = False
    parent_episode_id: Optional[str] = None

    # Script metadata
    script_title: Optional[str] = None
    word_count: int = 0
    act_count: int = 0
    segment_count: int = 0
    speaker_count: int = 0
    factcheck_issues: int = 0

    # Audio metadata
    duration_seconds: float = 0.0

    # Retry tracking
    retry_count: int = 0

    # Timing instrumentation (Issue #8)
    production_started_at: Optional[datetime] = None
    production_finished_at: Optional[datetime] = None
    step_timings: dict = Field(default_factory=dict)  # {step_name: {"started_at": str, "finished_at": str, "duration_seconds": float}}

    # Image generation (Issue #9)
    image_prompt: Optional[str] = None
