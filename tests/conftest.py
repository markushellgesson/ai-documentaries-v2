"""Shared test fixtures."""
import asyncio
import json
import pytest
import pytest_asyncio
import struct
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock
from datetime import datetime


@pytest.fixture(scope="session")
def event_loop():
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


@pytest.fixture
def tmp_work_dir(tmp_path):
    (tmp_path / "segments").mkdir()
    return tmp_path


@pytest.fixture
def tmp_episode_dir(tmp_path):
    """Complete episode directory with all required JSON files."""
    from ai_docs.models.episode import Episode, PipelineState

    episode_id = "test-episode-001"
    work_dir = tmp_path / episode_id
    work_dir.mkdir()
    (work_dir / "segments").mkdir()

    # Minimal valid script
    script = {
        "episode_id": episode_id,
        "title": "Test Documentary",
        "language": "sv",
        "acts": [
            {
                "number": 1,
                "title": "Inledning",
                "segments": [
                    {"id": "act1_seg000", "type": "speech", "speaker": "Berättare",
                     "text": "Det var en gång ett test.", "background_music": False, "song_break": False},
                    {"id": "act1_seg001", "type": "speech", "speaker": "Expert",
                     "text": "Testet är viktigt.", "background_music": False, "song_break": False},
                ],
            },
            {
                "number": 2,
                "title": "Kärna",
                "segments": [
                    {"id": "act2_seg000", "type": "speech", "speaker": "Berättare",
                     "text": "Mitten av historien.", "background_music": True, "song_break": False},
                ],
            },
            {
                "number": 3,
                "title": "Avslutning",
                "segments": [
                    {"id": "act3_seg000", "type": "speech", "speaker": "Berättare",
                     "text": "Och så slutade det.", "background_music": False, "song_break": False},
                ],
            },
        ],
        "music_cues": [],
    }
    (work_dir / "script.json").write_text(json.dumps(script, ensure_ascii=False), encoding="utf-8")

    # Segments JSON (flat list)
    segments = [seg for act in script["acts"] for seg in act["segments"]]
    (work_dir / "segments.json").write_text(json.dumps(segments, ensure_ascii=False), encoding="utf-8")

    # Voice assignments
    voice_assignments = {
        "berättare": "narrator_voice_id",
        "narrator": "narrator_voice_id",
        "expert": "expert_voice_id"
    }
    (work_dir / "voice_assignments.json").write_text(json.dumps(voice_assignments), encoding="utf-8")

    # Directed text (empty for now)
    (work_dir / "directed_text.json").write_text("{}", encoding="utf-8")

    # Roles
    roles = {
        "berättare": "narrator",
        "narrator": "narrator",
        "expert": "expert"
    }
    (work_dir / "roles.json").write_text(json.dumps(roles), encoding="utf-8")

    return work_dir


@pytest.fixture
def sample_episode(tmp_work_dir):
    from ai_docs.models.episode import Episode, PipelineState
    return Episode(
        id="test-episode-001",
        topic="Test Topic",
        language="sv",
        target_length_minutes=5,
        state=PipelineState.CREATED,
        work_dir=str(tmp_work_dir),
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )


@pytest.fixture
def sample_script():
    return {
        "episode_id": "test-episode-001",
        "title": "Test Documentary",
        "language": "sv",
        "acts": [
            {
                "number": 1,
                "title": "Inledning",
                "segments": [
                    {"id": "act1_seg000", "type": "speech", "speaker": "Berättare",
                     "text": "Det var en gång ett test.", "background_music": False, "song_break": False},
                    {"id": "act1_seg001", "type": "speech", "speaker": "Expert",
                     "text": "Testet är viktigt.", "background_music": False, "song_break": False},
                ],
            },
            {
                "number": 2,
                "title": "Kärna",
                "segments": [
                    {"id": "act2_seg000", "type": "speech", "speaker": "Berättare",
                     "text": "Mitten av historien.", "background_music": True, "song_break": False},
                ],
            },
            {
                "number": 3,
                "title": "Avslutning",
                "segments": [
                    {"id": "act3_seg000", "type": "speech", "speaker": "Berättare",
                     "text": "Och så slutade det.", "background_music": False, "song_break": False},
                ],
            },
        ],
        "music_cues": [],
    }


@pytest.fixture
def mock_claude():
    """AsyncMock of ClaudeClient with configurable chat() response."""
    mock = AsyncMock()
    # Default response: valid JSON script outline
    default_response = json.dumps({
        "title": "Test Episode",
        "act_titles": ["Act 1", "Act 2", "Act 3"],
        "characters": [],
        "act_synopses": ["", "", ""],
        "music_cues": []
    })
    mock.chat = AsyncMock(return_value=(default_response, 10, 5))
    mock.model = "claude-sonnet-4-6"
    mock.total_input_tokens = 0
    mock.total_output_tokens = 0
    return mock


@pytest.fixture
def mock_elevenlabs():
    """AsyncMock of ElevenLabsClient with minimal WAV PCM returns."""
    # Generate 0.1 seconds of silence at 44100Hz, 16-bit mono
    # 44100 Hz * 0.1s = 4410 samples * 2 bytes = 8820 bytes
    silence_pcm = struct.pack("<h", 0) * 4410

    mock = AsyncMock()
    mock.tts = AsyncMock(return_value=silence_pcm)
    mock.generate_sfx = AsyncMock(return_value=silence_pcm)
    mock.design_voice = AsyncMock(return_value="voice_id_test")
    mock.publish_voice = AsyncMock(return_value="voice_id_published")
    mock.delete_voice = AsyncMock()
    mock.generate_music = AsyncMock(return_value=silence_pcm)
    return mock


@pytest.fixture
def mock_inworld():
    """AsyncMock of InworldClient."""
    silence_pcm = struct.pack("<h", 0) * 4410

    mock = AsyncMock()
    mock.tts = AsyncMock(return_value=silence_pcm)
    mock.design_voice = AsyncMock(return_value="inworld_preview_id")
    mock.publish_voice = AsyncMock(return_value="inworld_published_id")
    mock.delete_voice = AsyncMock()
    return mock


@pytest_asyncio.fixture
async def mock_db(tmp_path):
    """AsyncMock of Database with working get_episode/update_episode."""
    from ai_docs.models.episode import Episode, PipelineState

    episodes = {}

    async def get_episode(episode_id: str):
        return episodes.get(episode_id)

    async def update_episode(episode: Episode):
        episodes[episode.id] = episode

    async def create_episode(episode: Episode):
        episodes[episode.id] = episode
        return episode

    async def list_episodes(limit=100):
        return list(episodes.values())[:limit]

    mock = AsyncMock()
    mock.get_episode = AsyncMock(side_effect=get_episode)
    mock.update_episode = AsyncMock(side_effect=update_episode)
    mock.create_episode = AsyncMock(side_effect=create_episode)
    mock.list_episodes = AsyncMock(side_effect=list_episodes)
    mock.set_voice_assignment = AsyncMock()
    mock.get_voice_assignments = AsyncMock(return_value={})
    mock.delete_voice_assignment = AsyncMock()
    mock.clear_voice_assignments = AsyncMock()
    return mock
