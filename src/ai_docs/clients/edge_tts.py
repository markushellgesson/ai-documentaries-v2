"""Microsoft Edge TTS client using the edge-tts Python library."""

from pathlib import Path
import structlog

log = structlog.get_logger()

# Voice mapping: language code -> Edge TTS voice name
_VOICES = {
    "sv": "sv-SE-SofieNeural",
    "en": "en-GB-SoniaNeural",
    "de": "de-DE-KatjaNeural",
    "fr": "fr-FR-DeniseNeural",
    "es": "es-ES-ElviraNeural",
    "it": "it-IT-ElsaNeural",
    "nl": "nl-NL-ColetteNeural",
    "pl": "pl-PL-AgnieszkaNeural",
}


class EdgeTTSClient:
    """
    Client for Microsoft Edge TTS (free, no API key required).
    Uses the edge-tts Python library async API — no subprocess or PATH dependency.
    Requires: pip install edge-tts  (or pip install ai-documentaries[edge-tts])
    """

    @staticmethod
    def check_available() -> None:
        """Raise RuntimeError if the edge-tts package is not installed."""
        try:
            import edge_tts  # noqa: F401
        except ImportError:
            raise RuntimeError(
                "edge-tts package not installed. "
                "Install it with: pip install edge-tts"
            )

    def get_voice(self, language: str) -> str:
        return _VOICES.get(language, "en-GB-SoniaNeural")

    async def tts(self, text: str, voice: str, output_path: str) -> None:
        """
        Synthesize speech and write MP3 to output_path.
        Uses edge_tts.Communicate — fully async, no subprocess.
        """
        import edge_tts

        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        log.info("edge_tts_start", voice=voice, text_length=len(text))

        communicate = edge_tts.Communicate(text=text, voice=voice)
        await communicate.save(output_path)

        if not Path(output_path).exists():
            raise RuntimeError(f"edge-tts did not create output file: {output_path}")

        log.info("edge_tts_complete", output_path=output_path)
