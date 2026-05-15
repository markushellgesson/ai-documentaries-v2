"""Voice registry for managing voice assignments per episode."""

import asyncio
import json
from pathlib import Path
from typing import List, Optional
import structlog
from ..models.voice import CharacterVoiceRequest, VoiceAssignment
from ..clients.elevenlabs import ElevenLabsClient
from ..db import Database
from .designer import VoiceDesigner

log = structlog.get_logger()


class VoiceRegistry:
    """
    Manages voice assignments for an episode.
    - Designs fresh voices per episode (no cross-episode reuse)
    - Persists to DB and voice_assignments.json
    - Skips narrator (uses fixed voice from config)
    """

    def __init__(
        self, db: Database, elevenlabs: ElevenLabsClient, episode_id: str, work_dir: str
    ):
        self.db = db
        self.el = elevenlabs
        self.episode_id = episode_id
        self.work_dir = Path(work_dir)
        self._designer = VoiceDesigner(elevenlabs=elevenlabs, episode_id=episode_id)

    async def assign_all_voices(
        self,
        requests: List[CharacterVoiceRequest],
        narrator_voice_id: str,
    ) -> dict[str, str]:
        """
        Design and assign voices for all characters.
        Returns mapping: character_name -> voice_id
        narrator gets the fixed narrator_voice_id.
        """
        assignments: dict[str, str] = {}

        # Set narrator first
        assignments["narrator"] = narrator_voice_id
        assignments["berättare"] = narrator_voice_id

        # Design character voices
        non_narrator = [r for r in requests if r.role_type != "narrator"]
        designed = await self._designer.design_all(non_narrator)

        for assignment in designed:
            assignments[assignment.character_name.lower()] = assignment.voice_id
            await self.db.set_voice_assignment(
                self.episode_id,
                assignment.character_name,
                assignment.voice_id,
                "elevenlabs",
            )

        # Save voice_assignments.json
        va_path = self.work_dir / "voice_assignments.json"
        va_path.write_text(
            json.dumps(assignments, indent=2, ensure_ascii=False), encoding="utf-8"
        )

        log.info(
            "registry.assigned", count=len(assignments), episode_id=self.episode_id
        )
        return assignments

    async def get_voice_id(
        self, character_name: str, narrator_voice_id: str
    ) -> Optional[str]:
        """Look up voice_id for a character. Falls back to narrator."""
        if character_name.lower() in ("narrator", "berättare"):
            return narrator_voice_id
        assignments = await self.db.get_voice_assignments(self.episode_id)
        return assignments.get(character_name)
