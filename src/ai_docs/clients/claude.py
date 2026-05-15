import re
import time
import json
from typing import Any
import anthropic
from pydantic import BaseModel
import structlog

from ..retry import api_retry

log = structlog.get_logger()


class ClaudeClient:
    """Client for Claude API using anthropic SDK."""

    def __init__(self, model: str, api_key: str):
        self.model = model
        self.client = anthropic.AsyncAnthropic(api_key=api_key)
        self.total_input_tokens = 0
        self.total_output_tokens = 0

    @api_retry
    async def _call(
        self, messages: list[dict], system: str, max_tokens: int
    ) -> tuple[str, int, int]:
        """Internal method with retry logic."""
        start = time.perf_counter()

        response = await self.client.messages.create(
            model=self.model,
            system=system,
            messages=messages,
            max_tokens=max_tokens,
        )

        duration_ms = (time.perf_counter() - start) * 1000

        # Extract usage
        input_tokens = response.usage.input_tokens
        output_tokens = response.usage.output_tokens

        # Extract content
        content = response.content[0].text

        log.info(
            "claude_api_call",
            model=self.model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            duration_ms=round(duration_ms, 1),
        )

        return content, input_tokens, output_tokens

    @api_retry
    async def _call_streaming(
        self, messages: list[dict], system: str, max_tokens: int
    ) -> tuple[str, int, int]:
        """Internal streaming method with retry logic."""
        start = time.perf_counter()

        async with self.client.messages.stream(
            model=self.model,
            system=system,
            messages=messages,
            max_tokens=max_tokens,
        ) as stream:
            content = ""
            async for text in stream.text_stream:
                content += text
            final = await stream.get_final_message()
            input_tokens = final.usage.input_tokens
            output_tokens = final.usage.output_tokens

        duration_ms = (time.perf_counter() - start) * 1000

        log.info(
            "claude_api_call_streaming",
            model=self.model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            duration_ms=round(duration_ms, 1),
        )

        return content, input_tokens, output_tokens

    async def chat(
        self, system: str, messages: list[dict], max_tokens: int = 4096, stream: bool = False
    ) -> tuple[str, int, int]:
        """
        Send a chat request to Claude.

        Args:
            system: System prompt
            messages: List of message dicts with "role" and "content"
            max_tokens: Maximum tokens in response
            stream: Use streaming to keep connection alive (default: False)

        Returns:
            Tuple of (content, input_tokens, output_tokens)
        """
        if stream:
            content, input_tokens, output_tokens = await self._call_streaming(
                messages=messages, system=system, max_tokens=max_tokens
            )
        else:
            content, input_tokens, output_tokens = await self._call(
                messages=messages, system=system, max_tokens=max_tokens
            )

        # Update running counters
        self.total_input_tokens += input_tokens
        self.total_output_tokens += output_tokens

        return content, input_tokens, output_tokens

    async def chat_structured(
        self,
        system: str,
        messages: list[dict],
        response_model: type[BaseModel],
        max_tokens: int = 4096,
    ) -> tuple[BaseModel, int, int]:
        """
        Send a chat request and parse response as structured JSON.

        Args:
            system: System prompt
            messages: List of message dicts with "role" and "content"
            response_model: Pydantic model to parse response into
            max_tokens: Maximum tokens in response

        Returns:
            Tuple of (parsed_model, input_tokens, output_tokens)

        Raises:
            ValueError: If JSON parsing fails
        """
        # Get schema
        schema = response_model.model_json_schema()

        # Append JSON instruction to system prompt
        json_instruction = (
            f"\n\nYou must respond with valid JSON matching this schema:\n"
            f"```json\n{json.dumps(schema, indent=2)}\n```\n"
            f"Respond ONLY with the JSON object, no additional text."
        )
        enhanced_system = system + json_instruction

        content, input_tokens, output_tokens = await self._call(
            messages=messages, system=enhanced_system, max_tokens=max_tokens
        )

        # Update running counters
        self.total_input_tokens += input_tokens
        self.total_output_tokens += output_tokens

        # Strip markdown code fences if present
        content = re.sub(r"^```(?:json)?\s*\n?", "", content.strip(), flags=re.IGNORECASE)
        content = re.sub(r"\n?```\s*$", "", content.strip())

        # Parse JSON
        try:
            parsed = response_model.model_validate_json(content)
            return parsed, input_tokens, output_tokens
        except Exception as e:
            log.error(
                "json_parse_failed",
                error=str(e),
                raw_content=content[:500],
            )
            raise ValueError(f"Failed to parse Claude response as JSON: {e}\nRaw: {content[:500]}")
