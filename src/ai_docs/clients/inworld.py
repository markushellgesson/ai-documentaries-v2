"""Inworld TTS API client."""

import base64
import httpx
import structlog

from ..retry import api_retry

log = structlog.get_logger()

_LANG_CODES = {
    "sv": "SV_SE",
    "en": "EN_US",
    "de": "DE_DE",
    "fr": "FR_FR",
    "es": "ES_ES",
    "it": "IT_IT",
    "nl": "NL_NL",
    "pl": "PL_PL",
}

_BCP47_CODES = {
    "sv": "sv-SE",
    "en": "en-US",
    "de": "de-DE",
    "fr": "fr-FR",
    "es": "es-ES",
    "it": "it-IT",
    "nl": "nl-NL",
    "pl": "pl-PL",
}

# Short preview phrase used when designing a voice — required by Inworld API.
# Should produce 1–15 s of audio in the target language.
_PREVIEW_TEXTS = {
    "sv": "Hej, det här är ett kort röstprov.",
    "en": "Hello, this is a short voice sample.",
    "de": "Hallo, dies ist eine kurze Sprachprobe.",
    "fr": "Bonjour, ceci est un court échantillon vocal.",
    "es": "Hola, esta es una breve muestra de voz.",
    "it": "Ciao, questo è un breve campione vocale.",
    "nl": "Hallo, dit is een korte spraakvoorbeeld.",
    "pl": "Cześć, to jest krótka próbka głosu.",
}


class InworldClient:
    """
    Client for Inworld TTS and Voice Design APIs.

    CRITICAL: Voice Design returns preview IDs that do NOT work for TTS synthesis.
    You MUST call publish_voice() before using the voice in tts().
    """

    def __init__(self, api_key: str):
        self.api_key = api_key
        self.base_url = "https://api.inworld.ai"
        self.client = httpx.AsyncClient(
            headers={"Authorization": f"Basic {api_key}"},
            timeout=60.0,
            follow_redirects=True,
        )

    def _lang_code(self, language: str) -> str:
        """
        Convert language code to Inworld langCode format.

        Args:
            language: Two-letter language code (sv, en, de, etc.)

        Returns:
            Inworld langCode (SV_SE, EN_UK, etc.)

        Raises:
            ValueError: If language is not supported
        """
        code = _LANG_CODES.get(language)
        if not code:
            raise ValueError(
                f"Inworld: unsupported language '{language}'. "
                f"Supported: {list(_LANG_CODES.keys())}"
            )
        return code

    @api_retry
    async def design_voice(
        self, voice_description: str, language: str = "en"
    ) -> str:
        """
        Create a voice using Voice Design API.

        IMPORTANT: The returned voice ID is a PREVIEW ID and does NOT work for TTS.
        You MUST call publish_voice() before using it in tts().

        Args:
            voice_description: English description of the voice (30-250 characters)
            language: Language code (default: "en")

        Returns:
            Preview voice ID (NOT usable for TTS yet)

        Raises:
            ValueError: If description length is invalid
            httpx.HTTPStatusError: If API request fails
        """
        if not (30 <= len(voice_description) <= 250):
            raise ValueError(
                f"Voice description must be 30-250 characters, got {len(voice_description)}"
            )

        url = f"{self.base_url}/voices/v1/voices:design"
        payload = {
            "designPrompt": voice_description,
            "langCode": self._lang_code(language),
            "previewText": _PREVIEW_TEXTS.get(language, _PREVIEW_TEXTS["en"]),
            "voiceDesignConfig": {"numberOfSamples": 1},
        }

        log.info(
            "inworld_design_voice",
            description=voice_description[:50],
            language=language,
        )

        response = await self.client.post(url, json=payload)
        if response.status_code >= 400:
            log.error(
                "inworld_design_voice_failed",
                status=response.status_code,
                url=url,
                payload=payload,
                body=response.text[:1000],
            )
        response.raise_for_status()

        data = response.json()
        # Response shape: {"langCode": "...", "previewVoices": [{"voiceId": "...", ...}]}
        previews = data.get("previewVoices") or []
        voice_id = None
        if previews:
            voice_id = previews[0].get("voiceId") or previews[0].get("id")
        # Fallback for old/alternative schemas
        if not voice_id:
            voice_id = data.get("id") or data.get("voiceId")

        if not voice_id:
            # Avoid logging the full base64 audio
            safe_keys = {k: (v if k != "previewVoices" else f"<{len(v)} previews>") for k, v in data.items()}
            raise ValueError(f"No voice ID in Inworld response: {safe_keys}")

        log.info("inworld_voice_designed", voice_id=voice_id)
        return voice_id

    @api_retry
    async def publish_voice(self, voice_id: str, display_name: str, description: str = "") -> str:
        """
        Publish a preview voice to make it usable for TTS.

        This MUST be called after design_voice() and before tts().

        Args:
            voice_id: Preview voice ID from design_voice()
            display_name: Human-readable name for the published voice
            description: Optional description of the voice

        Returns:
            Published voice ID (may be same or different)

        Raises:
            httpx.HTTPStatusError: If API request fails
        """
        url = f"{self.base_url}/voices/v1/voices/{voice_id}:publish"
        payload = {
            "displayName": display_name,
            "description": description or display_name,
            "tags": [],
        }

        log.info("inworld_publish_voice", voice_id=voice_id, display_name=display_name)

        response = await self.client.post(url, json=payload)
        if response.status_code >= 400:
            log.error(
                "inworld_publish_voice_failed",
                status=response.status_code,
                url=url,
                voice_id=voice_id,
                body=response.text[:1000],
            )
        response.raise_for_status()

        data = response.json()
        published_id = data.get("id") or data.get("voiceId")
        if not published_id:
            raise ValueError(f"Inworld publish_voice returned no voice ID: {data}")

        log.info("inworld_voice_published", published_id=published_id)
        return published_id

    @api_retry
    async def delete_voice(self, voice_id: str) -> None:
        """
        Delete a voice from the account.

        Args:
            voice_id: Voice ID to delete

        Raises:
            httpx.HTTPStatusError: If API request fails
        """
        url = f"{self.base_url}/voices/v1/voices/{voice_id}"

        log.info("inworld_delete_voice", voice_id=voice_id)

        response = await self.client.delete(url)
        response.raise_for_status()

        log.info("inworld_voice_deleted", voice_id=voice_id)

    @api_retry
    async def tts(
        self,
        voice_id: str,
        text: str,
        model: str = "inworld-tts-2",
        language: str = "en",
    ) -> bytes:
        """
        Synthesize speech using Inworld TTS.

        CRITICAL: The voice_id MUST be a published voice (from publish_voice()).
        Preview voice IDs from design_voice() will return 404.

        Args:
            voice_id: Published voice ID (NOT preview ID)
            text: Text to synthesize
            model: TTS model (default: inworld-tts-2)
            language: Language code

        Returns:
            MP3 audio bytes

        Raises:
            httpx.HTTPStatusError: If API request fails (404 = unpublished voice)
        """
        url = f"{self.base_url}/tts/v1/voice"
        payload = {
            "text": text,
            "voiceId": voice_id,
            "modelId": model,
            "audioConfig": {
                "audioEncoding": "MP3",
                "sampleRateHertz": 44100,
            },
            "language": _BCP47_CODES.get(language, "en-US"),
        }

        log.info(
            "inworld_tts",
            voice_id=voice_id,
            text_length=len(text),
            model=model,
        )

        response = await self.client.post(url, json=payload)
        if response.status_code >= 400:
            log.error(
                "inworld_tts_failed",
                status=response.status_code,
                url=url,
                voice_id=voice_id,
                body=response.text[:500],
            )
        response.raise_for_status()

        data = response.json()
        audio_b64 = data.get("audioContent")
        if not audio_b64:
            raise ValueError(f"Inworld TTS returned no audioContent: {list(data.keys())}")

        audio_bytes = base64.b64decode(audio_b64)
        log.info("inworld_tts_complete", audio_size_kb=len(audio_bytes) // 1024)

        return audio_bytes

    async def close(self):
        """Close the HTTP client."""
        await self.client.aclose()
