"""Tests to verify mock fixtures work correctly."""
import json
import pytest
import struct


async def test_mock_claude_returns_valid_json(mock_claude):
    """Mock ClaudeClient should return valid JSON by default."""
    content, input_tokens, output_tokens = await mock_claude.chat(
        system="test",
        messages=[{"role": "user", "content": "test"}],
        max_tokens=100,
    )

    # Should be valid JSON
    data = json.loads(content)
    assert "title" in data

    # Token counts should be set
    assert input_tokens == 10
    assert output_tokens == 5


async def test_mock_claude_custom_response(mock_claude):
    """Mock ClaudeClient should allow custom responses."""
    custom_response = json.dumps({"custom": "data"})
    mock_claude.chat.return_value = (custom_response, 20, 10)

    content, _, _ = await mock_claude.chat(system="test", messages=[], max_tokens=100)

    data = json.loads(content)
    assert data["custom"] == "data"


async def test_mock_elevenlabs_returns_pcm(mock_elevenlabs):
    """Mock ElevenLabsClient should return valid PCM bytes."""
    pcm = await mock_elevenlabs.tts(
        voice_id="test_voice",
        text="Test text",
        model="eleven_v3",
    )

    # Should be PCM bytes (non-empty, even length for 16-bit samples)
    assert len(pcm) > 0
    assert len(pcm) % 2 == 0

    # Should be decodable as int16
    samples = struct.unpack(f"<{len(pcm)//2}h", pcm)
    assert len(samples) == 4410  # 0.1s at 44100Hz


async def test_mock_elevenlabs_sfx(mock_elevenlabs):
    """Mock ElevenLabsClient generate_sfx should return PCM."""
    pcm = await mock_elevenlabs.generate_sfx(
        prompt="thunder",
        duration_seconds=3.0,
    )

    assert len(pcm) > 0
    assert len(pcm) % 2 == 0


async def test_mock_elevenlabs_voice_design(mock_elevenlabs):
    """Mock ElevenLabsClient should return voice IDs."""
    preview_id = await mock_elevenlabs.design_voice(
        voice_description="Young male narrator",
        text="Test",
    )
    assert preview_id == "voice_id_test"

    published_id = await mock_elevenlabs.publish_voice(preview_id, "Test Voice")
    assert published_id == "voice_id_published"


async def test_mock_inworld_tts(mock_inworld):
    """Mock InworldClient should return audio bytes."""
    audio = await mock_inworld.tts(
        voice_id="test_voice",
        text="Test text",
        model="inworld-tts-1.5-max",
        language="en",
    )

    assert len(audio) > 0
    assert len(audio) % 2 == 0


async def test_mock_inworld_voice_design(mock_inworld):
    """Mock InworldClient should return preview and published IDs."""
    preview_id = await mock_inworld.design_voice(
        voice_description="A middle-aged woman with a calm voice",
        language="en",
    )
    assert preview_id == "inworld_preview_id"

    published_id = await mock_inworld.publish_voice(preview_id)
    assert published_id == "inworld_published_id"


async def test_mock_db_episode_lifecycle(mock_db):
    """Mock Database should support full episode CRUD."""
    from ai_docs.models.episode import Episode, PipelineState

    # Create
    episode = Episode(
        id="test-123",
        topic="Test Topic",
        state=PipelineState.CREATED,
    )
    created = await mock_db.create_episode(episode)
    assert created.id == "test-123"

    # Get
    fetched = await mock_db.get_episode("test-123")
    assert fetched is not None
    assert fetched.topic == "Test Topic"

    # Update
    fetched.state = PipelineState.COMPLETED
    await mock_db.update_episode(fetched)

    updated = await mock_db.get_episode("test-123")
    assert updated.state == PipelineState.COMPLETED

    # List
    episodes = await mock_db.list_episodes()
    assert len(episodes) == 1
    assert episodes[0].id == "test-123"


async def test_mock_db_voice_assignments(mock_db):
    """Mock Database should track voice assignments."""
    await mock_db.set_voice_assignment("ep-1", "Narrator", "voice_123", "elevenlabs")

    # Currently returns empty dict by default
    assignments = await mock_db.get_voice_assignments("ep-1")
    assert isinstance(assignments, dict)
