"""Tests for Claude client."""
import pytest
from unittest.mock import AsyncMock, MagicMock, patch


@pytest.mark.asyncio
async def test_claude_client_init():
    from ai_docs.clients.claude import ClaudeClient
    client = ClaudeClient(model="claude-sonnet-4-6", api_key="test-key")
    assert client.model == "claude-sonnet-4-6"
    assert client.total_input_tokens == 0
    assert client.total_output_tokens == 0


@pytest.mark.asyncio
async def test_chat_structured_invalid_json():
    from ai_docs.clients.claude import ClaudeClient
    from pydantic import BaseModel

    class TestModel(BaseModel):
        value: str

    client = ClaudeClient(model="claude-sonnet-4-6", api_key="test-key")

    with patch.object(client, '_call', new_callable=AsyncMock) as mock_call:
        mock_resp = MagicMock()
        mock_resp.content = [MagicMock(text="not json at all")]
        mock_resp.usage.input_tokens = 10
        mock_resp.usage.output_tokens = 5
        mock_call.return_value = mock_resp

        with pytest.raises(ValueError):
            await client.chat_structured(
                system="test",
                messages=[{"role": "user", "content": "test"}],
                response_model=TestModel,
            )
