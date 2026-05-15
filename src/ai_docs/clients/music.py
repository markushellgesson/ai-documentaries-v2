"""Music generation client with ElevenLabs and local fallback support."""

from abc import ABC, abstractmethod
from pathlib import Path
import json
import structlog
import httpx

from ..retry import api_retry

log = structlog.get_logger()


class MusicProvider(ABC):
    """Abstract base class for music generation providers."""

    @abstractmethod
    async def generate(self, prompt: str, duration_seconds: int, category: str) -> bytes:
        """
        Generate music and return audio bytes.

        Args:
            prompt: Text description of desired music
            duration_seconds: Target duration
            category: Music category (intro, background, transition, outro, song)

        Returns:
            Audio bytes (MP3 or PCM)
        """
        ...


_NO_VOCALS_SUFFIX = " Instrumental only. No vocals. No singing. No lyrics."


class ElevenLabsMusicProvider(MusicProvider):
    """ElevenLabs music generation — primary provider."""

    def __init__(self, api_key: str):
        self.api_key = api_key

    @api_retry
    async def generate(self, prompt: str, duration_seconds: int, category: str) -> bytes:
        """Generate music via ElevenLabs Sound Generation API."""
        # Ensure every prompt explicitly suppresses vocals/lyrics.
        if _NO_VOCALS_SUFFIX.strip() not in prompt:
            prompt = prompt.rstrip() + _NO_VOCALS_SUFFIX

        log.info(
            "elevenlabs_music.generate",
            prompt=prompt[:120],
            duration=duration_seconds,
            category=category,
        )

        async with httpx.AsyncClient(timeout=120.0) as client:
            resp = await client.post(
                "https://api.elevenlabs.io/v1/sound-generation",
                headers={"xi-api-key": self.api_key},
                json={
                    "text": prompt,
                    "duration_seconds": duration_seconds,
                    "output_format": "mp3_44100_128",
                },
            )
            resp.raise_for_status()

            log.info(
                "elevenlabs_music.generated",
                size_bytes=len(resp.content),
                category=category,
            )
            return resp.content


class LocalMusicLibrary(MusicProvider):
    """Offline fallback — picks nearest matching track from catalog.json."""

    def __init__(self, music_dir: str):
        self.music_dir = Path(music_dir)
        catalog_path = self.music_dir / "library" / "catalog.json"

        if catalog_path.exists():
            with open(catalog_path, encoding="utf-8") as f:
                self.catalog = json.load(f)
        else:
            self.catalog = []

        log.info("local_music.init", catalog_size=len(self.catalog))

    async def generate(self, prompt: str, duration_seconds: int, category: str) -> bytes:
        """Pick best matching track from local catalog by category."""
        # Find best matching track in catalog by category
        matches = [t for t in self.catalog if t.get("category") == category]
        if not matches:
            matches = self.catalog
        if not matches:
            raise FileNotFoundError(
                f"No tracks in local music library for category '{category}'"
            )

        track = matches[0]
        path = self.music_dir / "library" / track["file"]

        log.info(
            "local_music.selected",
            file=track["file"],
            category=category,
        )

        return path.read_bytes()


def get_music_provider(
    elevenlabs_key: str = "",
    suno_key: str = "",
    music_dir: str = "",
) -> MusicProvider:
    """
    Factory function to create appropriate music provider.

    Args:
        elevenlabs_key: ElevenLabs API key
        suno_key: Suno API key (reserved for future use)
        music_dir: Path to local music library

    Returns:
        Configured MusicProvider instance

    Raises:
        ValueError: If no provider is configured
    """
    if elevenlabs_key:
        return ElevenLabsMusicProvider(elevenlabs_key)
    if music_dir:
        return LocalMusicLibrary(music_dir)
    raise ValueError(
        "No music provider configured. Set ELEVENLABS_API_KEY or MUSIC_DIR."
    )
