"""ElevenLabs API client for TTS, voice design, and sound generation."""

import httpx
import structlog
from typing import Optional

from ..retry import api_retry

log = structlog.get_logger()


class ElevenLabsClient:
    """Async client for ElevenLabs API using httpx.AsyncClient."""

    BASE_URL = "https://api.elevenlabs.io"

    def __init__(self, api_key: str):
        self.api_key = api_key
        self._client = httpx.AsyncClient(
            base_url=self.BASE_URL,
            headers={"xi-api-key": self.api_key},
            timeout=60.0,
        )

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self._client.aclose()

    @api_retry
    async def tts(
        self,
        voice_id: str,
        text: str,
        model: str = "eleven_v3",
        stability: float = 0.5,
        similarity_boost: float = 0.75,
        style: float = 0.0,
        speed: float = 1.0,
        use_speaker_boost: bool = True,
    ) -> bytes:
        """
        Text-to-speech using ElevenLabs API.

        Args:
            voice_id: ElevenLabs voice ID
            text: Text to synthesize
            model: TTS model (default: eleven_v3)
            stability: Voice stability 0-1
            similarity_boost: Similarity boost 0-1
            style: Style exaggeration 0-1
            speed: Speech speed multiplier
            use_speaker_boost: Enable speaker boost

        Returns:
            Raw PCM bytes (44100 Hz, 16-bit, mono)

        Raises:
            httpx.HTTPStatusError: On API error
        """
        log.info(
            "elevenlabs.tts",
            voice_id=voice_id,
            model=model,
            text_len=len(text),
        )

        payload = {
            "text": text,
            "model_id": model,
            "output_format": "pcm_44100",
            "voice_settings": {
                "stability": stability,
                "similarity_boost": similarity_boost,
                "style": style,
                "speed": speed,
                "use_speaker_boost": use_speaker_boost,
            },
        }

        response = await self._client.post(
            f"/v1/text-to-speech/{voice_id}",
            json=payload,
        )
        response.raise_for_status()

        pcm_data = response.content
        log.info("elevenlabs.tts.complete", bytes_received=len(pcm_data))
        return pcm_data

    @api_retry
    async def design_voice(
        self,
        voice_description: str,
        text: str = "Hello, this is a test.",
    ) -> str:
        """
        Design a voice using text description.

        Args:
            voice_description: Natural language voice description
            text: Sample text for preview generation

        Returns:
            generated_voice_id for preview (temporary, use publish_voice to save)

        Raises:
            httpx.HTTPStatusError: On API error
        """
        log.info("elevenlabs.design_voice", description=voice_description[:100])

        payload = {
            "voice_description": voice_description,
            "text": text,
            "model_id": "eleven_ttv_v3",
        }

        response = await self._client.post(
            "/v1/text-to-voice/create-previews",
            json=payload,
        )
        response.raise_for_status()

        data = response.json()
        previews = data.get("previews") or []
        if not previews:
            raise ValueError(f"ElevenLabs voice design returned no previews: {data}")
        generated_voice_id = previews[0]["generated_voice_id"]

        log.info("elevenlabs.design_voice.complete", generated_voice_id=generated_voice_id)
        return generated_voice_id

    @api_retry
    async def publish_voice(self, generated_voice_id: str, name: str) -> str:
        """
        Convert a preview voice to a permanent voice.

        Args:
            generated_voice_id: Temporary voice ID from design_voice
            name: Permanent name for the voice

        Returns:
            Permanent voice_id

        Raises:
            httpx.HTTPStatusError: On API error
        """
        log.info("elevenlabs.publish_voice", generated_voice_id=generated_voice_id, name=name)

        payload = {
            "voice_name": name,
            "voice_description": "",
            "generated_voice_id": generated_voice_id,
        }

        response = await self._client.post(
            "/v1/text-to-voice/create-voice-from-preview",
            json=payload,
        )
        response.raise_for_status()

        data = response.json()
        voice_id = data["voice_id"]

        log.info("elevenlabs.publish_voice.complete", voice_id=voice_id)
        return voice_id

    @api_retry
    async def delete_voice(self, voice_id: str) -> None:
        """
        Delete a voice from your account.

        Args:
            voice_id: Voice ID to delete

        Raises:
            httpx.HTTPStatusError: On API error
        """
        log.info("elevenlabs.delete_voice", voice_id=voice_id)

        response = await self._client.delete(f"/v1/voices/{voice_id}")
        response.raise_for_status()

        log.info("elevenlabs.delete_voice.complete", voice_id=voice_id)

    @api_retry
    async def generate_sfx(
        self,
        prompt: str,
        duration_seconds: float = 5.0,
    ) -> bytes:
        """
        Generate sound effects from text prompt.

        Args:
            prompt: Description of sound effect
            duration_seconds: Duration in seconds

        Returns:
            Raw PCM bytes (44100 Hz, 16-bit, mono)

        Raises:
            httpx.HTTPStatusError: On API error
        """
        log.info("elevenlabs.generate_sfx", prompt=prompt[:100], duration=duration_seconds)

        payload = {
            "text": prompt,
            "duration_seconds": duration_seconds,
            "output_format": "pcm_44100",
        }

        response = await self._client.post(
            "/v1/sound-generation",
            json=payload,
        )
        response.raise_for_status()

        pcm_data = response.content
        log.info("elevenlabs.generate_sfx.complete", bytes_received=len(pcm_data))
        return pcm_data

    @api_retry
    async def generate_music(
        self,
        prompt: str,
        duration_seconds: int = 30,
    ) -> bytes:
        """
        Generate music from text prompt.

        Args:
            prompt: Description of music
            duration_seconds: Duration in seconds

        Returns:
            Raw PCM bytes (44100 Hz, 16-bit, mono)

        Raises:
            httpx.HTTPStatusError: On API error
        """
        log.info("elevenlabs.generate_music", prompt=prompt[:100], duration=duration_seconds)

        payload = {
            "text": prompt,
            "duration_seconds": duration_seconds,
            "output_format": "pcm_44100",
        }

        response = await self._client.post(
            "/v1/sound-generation",
            json=payload,
        )
        response.raise_for_status()

        pcm_data = response.content
        log.info("elevenlabs.generate_music.complete", bytes_received=len(pcm_data))
        return pcm_data
