"""Tests for web routes."""
import json
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from datetime import datetime
from httpx import AsyncClient, ASGITransport
from fastapi import FastAPI


@pytest.fixture
def app(mock_db):
    """Create a minimal FastAPI app for testing routes."""
    from ai_docs.web.routes import router
    from ai_docs.config import get_settings

    app = FastAPI()
    app.include_router(router)

    # Attach mock DB to app state
    app.state.db = mock_db

    # Mock get_settings
    settings = MagicMock()
    settings.anthropic_api_key = "test-key"
    settings.elevenlabs_api_key = "test-key"
    settings.claude_model = "claude-sonnet-4-6"
    settings.step_model_research = "claude-sonnet-4-6"
    app.state.settings = settings

    # Patch get_db to return our mock
    def mock_get_db():
        return mock_db

    with patch("ai_docs.web.routes.get_db", mock_get_db), \
         patch("ai_docs.web.routes.get_settings", return_value=settings):
        yield app


async def test_create_episode_redirects(app, mock_db):
    """POST /episodes should create episode and redirect to detail page."""
    from ai_docs.models.episode import Episode, PipelineState

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            "/episodes",
            data={
                "topic": "Test Topic",
                "language": "sv",
                "target_length_minutes": "15",
                "episode_format": "narrative_dramatic",
                "tts_provider": "elevenlabs",
                "elevenlabs_model": "eleven_v3",
                "include_music": "true",
                "include_sfx": "true",
                "run_mode": "step",  # Don't auto-run
                "chat_context": "",
            },
            follow_redirects=False,
        )

    assert response.status_code == 303
    assert response.headers["location"].startswith("/episodes/")

    # Verify episode was created
    episodes = await mock_db.list_episodes()
    assert len(episodes) == 1
    assert episodes[0].topic == "Test Topic"
    assert episodes[0].state == PipelineState.CREATED


async def test_episode_progress_sse(app, mock_db):
    """GET /api/episodes/{id}/progress should return text/event-stream."""
    from ai_docs.models.episode import Episode, PipelineState
    from ai_docs.pipeline.engine import get_progress_queue
    import asyncio

    episode = Episode(
        id="test-sse",
        topic="SSE Test",
        language="sv",
        target_length_minutes=5,
        state=PipelineState.CREATED,
    )
    await mock_db.create_episode(episode)

    # Put a message in the queue
    queue = get_progress_queue(episode.id)
    await queue.put({"state": "completed", "message": "Done", "ts": datetime.utcnow().isoformat()})

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        async with client.stream("GET", f"/api/episodes/{episode.id}/progress") as response:
            assert response.status_code == 200
            assert response.headers["content-type"] == "text/event-stream; charset=utf-8"

            # Read first event
            chunks = []
            async for chunk in response.aiter_text():
                chunks.append(chunk)
                if "completed" in chunk:
                    break

            event_data = "".join(chunks)
            assert "data:" in event_data
            assert "completed" in event_data


async def test_get_costs(app, mock_db):
    """GET /api/costs should return total cost across all episodes."""
    from ai_docs.models.episode import Episode

    ep1 = Episode(id="ep1", topic="Test 1", total_cost_usd=1.50)
    ep2 = Episode(id="ep2", topic="Test 2", total_cost_usd=2.75)
    await mock_db.create_episode(ep1)
    await mock_db.create_episode(ep2)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/costs")

    assert response.status_code == 200
    data = response.json()
    assert "total_usd" in data
    assert data["total_usd"] == 4.25
    assert len(data["by_episode"]) == 2


async def test_chat_endpoint(app):
    """POST /api/chat should call ClaudeClient and return response."""
    mock_claude = AsyncMock()
    mock_claude.chat = AsyncMock(return_value=("Great idea!", 10, 5))

    with patch("ai_docs.web.routes.ClaudeClient", return_value=mock_claude):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                "/api/chat",
                json={"messages": [{"role": "user", "content": "Suggest a topic"}]},
            )

    assert response.status_code == 200
    data = response.json()
    assert data["content"] == "Great idea!"


async def test_topics_suggest(app):
    """GET /api/topics/suggest should return suggested topics."""
    mock_topics = ["Topic 1", "Topic 2", "Topic 3"]

    with patch("ai_docs.web.routes.suggest_topics", return_value=mock_topics):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get("/api/topics/suggest?language=sv&count=3")

    assert response.status_code == 200
    data = response.json()
    assert data["topics"] == mock_topics


async def test_run_next_step(app, mock_db):
    """POST /api/episodes/{id}/run-next should start pipeline task."""
    from ai_docs.models.episode import Episode, PipelineState

    episode = Episode(
        id="test-run",
        topic="Run Test",
        state=PipelineState.CREATED,
    )
    await mock_db.create_episode(episode)

    with patch("ai_docs.web.routes.PipelineEngine") as mock_engine_cls:
        mock_engine = AsyncMock()
        mock_engine.run = AsyncMock()
        mock_engine_cls.return_value = mock_engine

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(f"/api/episodes/{episode.id}/run-next")

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "started"
    assert data["episode_id"] == episode.id


async def test_translate_episode(app, mock_db):
    """POST /api/episodes/{id}/translate should create translation episode."""
    from ai_docs.models.episode import Episode, PipelineState

    source_episode = Episode(
        id="source",
        topic="Original Topic",
        language="sv",
        state=PipelineState.COMPLETED,
    )
    await mock_db.create_episode(source_episode)

    with patch("ai_docs.web.routes.PipelineEngine") as mock_engine_cls:
        mock_engine = AsyncMock()
        mock_engine.run = AsyncMock()
        mock_engine_cls.return_value = mock_engine

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                f"/api/episodes/{source_episode.id}/translate",
                data={"language": "en"},
            )

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "started"
    assert "new_episode_id" in data

    # Verify translation episode was created
    episodes = await mock_db.list_episodes()
    translation = [e for e in episodes if e.is_translation][0]
    assert translation.language == "en"
    assert translation.parent_episode_id == source_episode.id


async def test_delete_episode(app, mock_db):
    """POST /episodes/{id}/delete should delete episode and redirect."""
    from ai_docs.models.episode import Episode

    episode = Episode(id="to-delete", topic="Delete Me")
    await mock_db.create_episode(episode)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(f"/episodes/{episode.id}/delete", follow_redirects=False)

    assert response.status_code == 303
    assert response.headers["location"] == "/"

    # Verify episode was deleted
    mock_db.delete_episode.assert_called_once_with(episode.id)


async def test_set_state(app, mock_db):
    """POST /episodes/{id}/set-state should update episode state."""
    from ai_docs.models.episode import Episode, PipelineState

    episode = Episode(id="test-state", topic="State Test", state=PipelineState.CREATED)
    await mock_db.create_episode(episode)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            f"/episodes/{episode.id}/set-state",
            data={"state": "script_done"},
            follow_redirects=False,
        )

    assert response.status_code == 303

    # Verify state was updated
    updated = await mock_db.get_episode(episode.id)
    assert updated.state == PipelineState.SCRIPT_DONE


async def test_episode_not_found(app, mock_db):
    """Requesting non-existent episode should return 404."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/episodes/nonexistent")

    assert response.status_code == 404
