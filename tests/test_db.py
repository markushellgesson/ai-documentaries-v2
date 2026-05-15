"""Tests for database module."""
import pytest
import pytest_asyncio
from pathlib import Path
from datetime import datetime


@pytest_asyncio.fixture
async def db(tmp_path):
    """Create a real Database instance for testing."""
    from ai_docs.db import Database

    db_path = tmp_path / "test.db"
    db = Database(str(db_path))
    await db.init()
    return db


async def test_create_episode(db):
    """Database should create episodes with auto-incrementing episode_number."""
    from ai_docs.models.episode import Episode, PipelineState

    ep1 = Episode(id="ep1", topic="First Episode", state=PipelineState.CREATED)
    ep2 = Episode(id="ep2", topic="Second Episode", state=PipelineState.CREATED)

    created1 = await db.create_episode(ep1)
    created2 = await db.create_episode(ep2)

    assert created1.episode_number == 1
    assert created2.episode_number == 2


async def test_get_episode(db):
    """Database should retrieve episodes by ID."""
    from ai_docs.models.episode import Episode

    episode = Episode(id="test-get", topic="Get Test")
    await db.create_episode(episode)

    fetched = await db.get_episode("test-get")
    assert fetched is not None
    assert fetched.id == "test-get"
    assert fetched.topic == "Get Test"


async def test_get_nonexistent_episode(db):
    """Database should return None for non-existent episodes."""
    result = await db.get_episode("does-not-exist")
    assert result is None


async def test_update_episode(db):
    """Database should update episode fields."""
    from ai_docs.models.episode import Episode, PipelineState

    episode = Episode(id="test-update", topic="Update Test", state=PipelineState.CREATED)
    await db.create_episode(episode)

    # Update state
    episode.state = PipelineState.COMPLETED
    episode.total_cost_usd = 5.50
    await db.update_episode(episode)

    # Fetch and verify
    updated = await db.get_episode("test-update")
    assert updated.state == PipelineState.COMPLETED
    assert updated.total_cost_usd == 5.50


async def test_list_episodes(db):
    """Database should list all episodes in reverse chronological order."""
    from ai_docs.models.episode import Episode

    ep1 = Episode(id="ep1", topic="First")
    ep2 = Episode(id="ep2", topic="Second")
    ep3 = Episode(id="ep3", topic="Third")

    await db.create_episode(ep1)
    await db.create_episode(ep2)
    await db.create_episode(ep3)

    episodes = await db.list_episodes()
    assert len(episodes) == 3
    # Most recent first
    assert episodes[0].id == "ep3"
    assert episodes[1].id == "ep2"
    assert episodes[2].id == "ep1"


async def test_list_episodes_with_limit(db):
    """Database should respect limit parameter."""
    from ai_docs.models.episode import Episode

    for i in range(10):
        await db.create_episode(Episode(id=f"ep{i}", topic=f"Episode {i}"))

    episodes = await db.list_episodes(limit=5)
    assert len(episodes) == 5


async def test_delete_episode(db):
    """Database should delete episodes and their voice assignments."""
    from ai_docs.models.episode import Episode

    episode = Episode(id="test-delete", topic="Delete Test")
    await db.create_episode(episode)

    await db.set_voice_assignment("test-delete", "Narrator", "voice_123", "elevenlabs")

    await db.delete_episode("test-delete")

    # Episode should be gone
    fetched = await db.get_episode("test-delete")
    assert fetched is None


async def test_voice_assignments(db):
    """Database should store and retrieve voice assignments."""
    from ai_docs.models.episode import Episode

    episode = Episode(id="test-voices", topic="Voice Test")
    await db.create_episode(episode)

    # Set assignments
    await db.set_voice_assignment("test-voices", "Narrator", "voice_123", "elevenlabs")
    await db.set_voice_assignment("test-voices", "Expert", "voice_456", "elevenlabs")

    # Get assignments
    assignments = await db.get_voice_assignments("test-voices")
    assert len(assignments) == 2
    assert assignments["Narrator"] == "voice_123"
    assert assignments["Expert"] == "voice_456"


async def test_voice_assignment_update(db):
    """Database should update existing voice assignments (upsert)."""
    from ai_docs.models.episode import Episode

    episode = Episode(id="test-upsert", topic="Upsert Test")
    await db.create_episode(episode)

    await db.set_voice_assignment("test-upsert", "Narrator", "voice_old", "elevenlabs")
    await db.set_voice_assignment("test-upsert", "Narrator", "voice_new", "elevenlabs")

    assignments = await db.get_voice_assignments("test-upsert")
    assert assignments["Narrator"] == "voice_new"


async def test_delete_voice_assignment(db):
    """Database should delete individual voice assignments."""
    from ai_docs.models.episode import Episode

    episode = Episode(id="test-del-voice", topic="Del Voice Test")
    await db.create_episode(episode)

    await db.set_voice_assignment("test-del-voice", "Narrator", "voice_123", "elevenlabs")
    await db.set_voice_assignment("test-del-voice", "Expert", "voice_456", "elevenlabs")

    await db.delete_voice_assignment("test-del-voice", "Expert")

    assignments = await db.get_voice_assignments("test-del-voice")
    assert "Narrator" in assignments
    assert "Expert" not in assignments


async def test_clear_voice_assignments(db):
    """Database should clear all voice assignments for an episode."""
    from ai_docs.models.episode import Episode

    episode = Episode(id="test-clear", topic="Clear Test")
    await db.create_episode(episode)

    await db.set_voice_assignment("test-clear", "Narrator", "voice_1", "elevenlabs")
    await db.set_voice_assignment("test-clear", "Expert", "voice_2", "elevenlabs")

    await db.clear_voice_assignments("test-clear")

    assignments = await db.get_voice_assignments("test-clear")
    assert len(assignments) == 0


async def test_feedback_crud(db):
    """Database should support feedback operations."""
    # Create feedback
    feedback_id = await db.create_feedback(episode_id="ep1", content="Great episode!")
    assert feedback_id > 0

    # List feedback
    all_feedback = await db.list_feedback()
    assert len(all_feedback) == 1
    assert all_feedback[0]["content"] == "Great episode!"
    assert all_feedback[0]["status"] == "open"

    # Update status
    await db.update_feedback_status(feedback_id, "resolved")
    updated = await db.list_feedback()
    assert updated[0]["status"] == "resolved"

    # Delete
    await db.delete_feedback(feedback_id)
    after_delete = await db.list_feedback()
    assert len(after_delete) == 0


async def test_episode_boolean_fields(db):
    """Database should correctly handle boolean fields."""
    from ai_docs.models.episode import Episode

    episode = Episode(
        id="test-bool",
        topic="Bool Test",
        include_music=False,
        include_sfx=True,
        imported_script=True,
        is_translation=False,
    )

    await db.create_episode(episode)
    fetched = await db.get_episode("test-bool")

    assert fetched.include_music is False
    assert fetched.include_sfx is True
    assert fetched.imported_script is True
    assert fetched.is_translation is False


async def test_episode_cost_fields(db):
    """Database should handle cost fields correctly."""
    from ai_docs.models.episode import Episode

    episode = Episode(
        id="test-costs",
        topic="Cost Test",
        cost_claude_usd=1.23,
        cost_elevenlabs_usd=4.56,
        cost_inworld_usd=0.78,
        total_cost_usd=6.57,
    )

    await db.create_episode(episode)
    fetched = await db.get_episode("test-costs")

    assert fetched.cost_claude_usd == 1.23
    assert fetched.cost_elevenlabs_usd == 4.56
    assert fetched.cost_inworld_usd == 0.78
    assert fetched.total_cost_usd == 6.57
