"""Tests for data models."""
import pytest
from datetime import datetime


def test_episode_model_defaults():
    """Episode model should have sensible defaults."""
    from ai_docs.models.episode import Episode, PipelineState

    episode = Episode(topic="Test Topic")

    assert episode.id is not None  # Auto-generated UUID
    assert episode.episode_number == 0
    assert episode.language == "sv"
    assert episode.target_length_minutes == 15
    assert episode.state == PipelineState.CREATED
    assert episode.include_music is True
    assert episode.include_sfx is True
    assert episode.tts_provider == "elevenlabs"
    assert episode.elevenlabs_model == "eleven_v3"
    assert episode.is_translation is False
    assert episode.parent_episode_id is None


def test_episode_custom_values():
    """Episode model should accept custom values."""
    from ai_docs.models.episode import Episode, PipelineState

    episode = Episode(
        id="custom-id",
        topic="Custom Topic",
        language="en",
        target_length_minutes=30,
        state=PipelineState.COMPLETED,
        tts_provider="inworld",
        include_music=False,
        is_translation=True,
        parent_episode_id="parent-123",
    )

    assert episode.id == "custom-id"
    assert episode.topic == "Custom Topic"
    assert episode.language == "en"
    assert episode.target_length_minutes == 30
    assert episode.state == PipelineState.COMPLETED
    assert episode.tts_provider == "inworld"
    assert episode.include_music is False
    assert episode.is_translation is True
    assert episode.parent_episode_id == "parent-123"


def test_episode_cost_tracking():
    """Episode model should track costs from different providers."""
    from ai_docs.models.episode import Episode

    episode = Episode(
        topic="Cost Test",
        cost_claude_usd=1.50,
        cost_elevenlabs_usd=2.25,
        cost_inworld_usd=0.75,
        cost_research_usd=0.10,
        cost_music_usd=0.40,
    )

    assert episode.cost_claude_usd == 1.50
    assert episode.cost_elevenlabs_usd == 2.25
    assert episode.cost_inworld_usd == 0.75
    assert episode.cost_research_usd == 0.10
    assert episode.cost_music_usd == 0.40


def test_pipeline_state_enum():
    """PipelineState enum should have all expected states."""
    from ai_docs.models.episode import PipelineState

    # Check critical states exist
    assert PipelineState.CREATED
    assert PipelineState.RESEARCHING
    assert PipelineState.RESEARCH_DONE
    assert PipelineState.SCRIPTING
    assert PipelineState.SCRIPT_DONE
    assert PipelineState.VALIDATING
    assert PipelineState.VALIDATED
    assert PipelineState.FACT_CHECKING
    assert PipelineState.FACT_CHECKED
    assert PipelineState.GENERATING_VOICES
    assert PipelineState.VOICES_DONE
    assert PipelineState.GENERATING_TTS
    assert PipelineState.TTS_DONE
    assert PipelineState.GENERATING_SFX
    assert PipelineState.SFX_DONE
    assert PipelineState.GENERATING_MUSIC
    assert PipelineState.MUSIC_DONE
    assert PipelineState.MIXING_AUDIO
    assert PipelineState.MIX_DONE
    assert PipelineState.EXPORTING
    assert PipelineState.COMPLETED
    assert PipelineState.FAILED


def test_pipeline_state_string_values():
    """PipelineState values should be lowercase strings."""
    from ai_docs.models.episode import PipelineState

    assert PipelineState.CREATED == "created"
    assert PipelineState.COMPLETED == "completed"
    assert PipelineState.FAILED == "failed"


def test_episode_model_dump():
    """Episode should serialize to dict correctly."""
    from ai_docs.models.episode import Episode, PipelineState

    episode = Episode(
        id="test-123",
        topic="Test Topic",
        language="sv",
        state=PipelineState.CREATED,
        include_music=True,
    )

    data = episode.model_dump()

    assert isinstance(data, dict)
    assert data["id"] == "test-123"
    assert data["topic"] == "Test Topic"
    assert data["language"] == "sv"
    assert data["state"] == PipelineState.CREATED
    assert data["include_music"] is True


def test_episode_datetime_fields():
    """Episode should have created_at and updated_at timestamps."""
    from ai_docs.models.episode import Episode

    before = datetime.utcnow()
    episode = Episode(topic="Time Test")
    after = datetime.utcnow()

    assert isinstance(episode.created_at, datetime)
    assert isinstance(episode.updated_at, datetime)
    assert before <= episode.created_at <= after
    assert before <= episode.updated_at <= after


def test_episode_optional_fields():
    """Episode should handle optional fields correctly."""
    from ai_docs.models.episode import Episode

    episode = Episode(topic="Optional Test")

    # These should be None by default
    assert episode.completed_at is None
    assert episode.error_message is None
    assert episode.research_path is None
    assert episode.script_path is None
    assert episode.audio_path is None
    assert episode.transcript_path is None
    assert episode.sources_path is None
    assert episode.metadata_path is None
    assert episode.shownotes_path is None
    assert episode.chat_context is None
    assert episode.parent_episode_id is None


def test_episode_artifact_paths():
    """Episode should store artifact paths."""
    from ai_docs.models.episode import Episode

    episode = Episode(
        topic="Paths Test",
        work_dir="/tmp/episode",
        research_path="/tmp/episode/research.md",
        script_path="/tmp/episode/script.json",
        audio_path="/tmp/episode/full.wav",
        transcript_path="/tmp/episode/transcript.txt",
    )

    assert episode.work_dir == "/tmp/episode"
    assert episode.research_path == "/tmp/episode/research.md"
    assert episode.script_path == "/tmp/episode/script.json"
    assert episode.audio_path == "/tmp/episode/full.wav"
    assert episode.transcript_path == "/tmp/episode/transcript.txt"


def test_episode_format_options():
    """Episode should accept different format values."""
    from ai_docs.models.episode import Episode

    narrative = Episode(topic="Test", episode_format="narrative_dramatic")
    factual = Episode(topic="Test", episode_format="factual_educational")
    mixed = Episode(topic="Test", episode_format="mixed")

    assert narrative.episode_format == "narrative_dramatic"
    assert factual.episode_format == "factual_educational"
    assert mixed.episode_format == "mixed"


def test_episode_tts_provider_options():
    """Episode should accept different TTS providers."""
    from ai_docs.models.episode import Episode

    elevenlabs = Episode(topic="Test", tts_provider="elevenlabs")
    inworld = Episode(topic="Test", tts_provider="inworld")
    edge = Episode(topic="Test", tts_provider="edge_tts")

    assert elevenlabs.tts_provider == "elevenlabs"
    assert inworld.tts_provider == "inworld"
    assert edge.tts_provider == "edge_tts"
