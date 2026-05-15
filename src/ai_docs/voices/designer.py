"""Voice designer for creating fresh voices per episode."""

import asyncio
from typing import List
import structlog
from ..models.voice import CharacterVoiceRequest, VoiceAssignment
from ..clients.elevenlabs import ElevenLabsClient

log = structlog.get_logger()

PREVIEW_TEXT = "Hello, this is a voice preview for the documentary podcast."


class VoiceDesigner:
    """
    Designs fresh voices for episode characters using ElevenLabs Voice Design API.
    Each episode gets unique voices — no cross-episode reuse.
    """

    def __init__(self, elevenlabs: ElevenLabsClient, episode_id: str):
        self.el = elevenlabs
        self.episode_id = episode_id

    async def design_voice(self, request: CharacterVoiceRequest) -> VoiceAssignment:
        """
        Design and publish a single voice.
        Returns VoiceAssignment with permanent voice_id.
        CRITICAL: publish step must complete before voice can be used for TTS.
        """
        log.info("voice.designing", character=request.character_name)

        # Step 1: Create preview
        generated_voice_id = await self.el.design_voice(
            voice_description=request.voice_description,
            text=PREVIEW_TEXT,
        )
        log.info("voice.preview_created", character=request.character_name, preview_id=generated_voice_id)

        # Step 2: Publish to permanent voice
        # IMPORTANT: preview IDs cannot be used for TTS — must publish first
        permanent_voice_id = await self.el.publish_voice(
            generated_voice_id=generated_voice_id,
            name=f"{self.episode_id}_{request.character_name}",
        )
        log.info("voice.published", character=request.character_name, voice_id=permanent_voice_id)

        return VoiceAssignment(
            episode_id=self.episode_id,
            character_name=request.character_name,
            voice_id=permanent_voice_id,
            provider="elevenlabs",
        )

    async def design_all(self, requests: List[CharacterVoiceRequest]) -> List[VoiceAssignment]:
        """Design all voices in parallel — each character's voice is independent."""
        tasks = [self.design_voice(req) for req in requests]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        # Filter out exceptions, log warnings for failed ones
        assignments = []
        for req, result in zip(requests, results):
            if isinstance(result, Exception):
                log.warning(
                    "voice.design_failed",
                    character=req.character_name,
                    error=str(result),
                )
            else:
                assignments.append(result)

        return assignments
