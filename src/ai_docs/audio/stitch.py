"""Split-and-stitch for cross-provider show name pronunciation.

When TTS provider is not ElevenLabs, any segment containing "AI Documentaries"
is split: surrounding text → TTS, show-name → static resources/show_name_en.wav.
Silence is trimmed at each join point, then the parts are concatenated into a
single int16 PCM clip indistinguishable from a normal TTS segment.

show_name_en.wav is generated once via `ai-docs generate-assets` using the
ElevenLabs narrator voice and must be present in resources/ before the pipeline
runs with non-ElevenLabs TTS.
"""
import io
import struct
import wave
from pathlib import Path
from typing import Callable, Awaitable

SHOW_NAME_LITERAL = "AI Documentaries"
SILENCE_THRESHOLD = 0.005  # normalized float — ≈ 164 in int16
_INT16_MAX = 32767


# ── Low-level PCM helpers ─────────────────────────────────────────────────────

def _to_int16(pcm: bytes) -> list[int]:
    n = len(pcm) // 2
    return list(struct.unpack_from(f"<{n}h", pcm))


def _from_int16(samples: list[int]) -> bytes:
    if not samples:
        return b""
    return struct.pack(f"<{len(samples)}h", *samples)


# ── Public helpers ────────────────────────────────────────────────────────────

def trim_silence(pcm: bytes, threshold: float = SILENCE_THRESHOLD) -> bytes:
    """Trim leading and trailing silence from int16 PCM bytes."""
    if not pcm:
        return b""
    samples = _to_int16(pcm)
    thr = int(threshold * _INT16_MAX)

    start = None
    for i, s in enumerate(samples):
        if abs(s) > thr:
            start = i
            break

    if start is None:
        return b""

    end = len(samples)
    for i in range(len(samples) - 1, -1, -1):
        if abs(samples[i]) > thr:
            end = i + 1
            break

    return _from_int16(samples[start:end])


def read_wav_pcm(path: str | Path) -> bytes:
    """Read a 16-bit WAV file and return its raw int16 PCM bytes."""
    with wave.open(str(path), "rb") as wf:
        if wf.getsampwidth() != 2:
            raise ValueError(
                f"Expected 16-bit WAV, got {wf.getsampwidth() * 8}-bit: {path}"
            )
        return wf.readframes(wf.getnframes())


def write_wav_pcm(
    pcm: bytes,
    path: str | Path,
    sample_rate: int = 44100,
    channels: int = 1,
) -> None:
    """Write int16 PCM bytes to a WAV file."""
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm)


def decode_audio_to_pcm(audio_bytes: bytes, sample_rate: int = 44100) -> bytes:
    """Decode any audio (MP3/WAV/OGG) to int16 PCM mono at target sample rate."""
    try:
        import miniaudio
        decoded = miniaudio.decode(
            audio_bytes,
            output_format=miniaudio.SampleFormat.SIGNED16,
            nchannels=1,
            sample_rate=sample_rate,
        )
        return bytes(decoded.samples)
    except Exception as e:
        raise RuntimeError(f"Audio decode failed: {e}") from e


# ── Main stitch function ──────────────────────────────────────────────────────

async def stitch_show_name(
    text: str,
    tts_callable: Callable[[str], Awaitable[bytes]],
    show_name_wav_path: str | Path,
    sample_rate: int = 44100,
) -> bytes:
    """
    Split *text* on "AI Documentaries", synthesize surrounding parts via
    *tts_callable* (returns raw audio bytes), substitute the pre-generated
    show_name_en.wav for the show-name occurrences, trim silence at every join,
    and concatenate into a single int16 PCM clip.

    *tts_callable* receives a text fragment and must return audio bytes
    (MP3, WAV, or any format miniaudio can decode).

    Raises FileNotFoundError if show_name_wav_path does not exist — the caller
    should have run `ai-docs generate-assets` first.
    """
    show_name_wav_path = Path(show_name_wav_path)
    if not show_name_wav_path.exists():
        raise FileNotFoundError(
            f"resources/show_name_en.wav not found at {show_name_wav_path}. "
            "Run: ai-docs generate-assets"
        )

    # Whole text is just the show name — return static clip directly
    if text.strip() == SHOW_NAME_LITERAL:
        return read_wav_pcm(show_name_wav_path)

    # Split into alternating [text, show_name, text, show_name, ...]
    raw_parts = text.split(SHOW_NAME_LITERAL)
    # raw_parts has len = occurrences + 1; interleave show-name tokens
    tokens: list[tuple[bool, str]] = []  # (is_show_name, content)
    for i, part in enumerate(raw_parts):
        if part:
            tokens.append((False, part))
        if i < len(raw_parts) - 1:
            tokens.append((True, SHOW_NAME_LITERAL))

    # Load and pre-trim the static show-name clip
    show_name_pcm = trim_silence(read_wav_pcm(show_name_wav_path))

    # Synthesize and collect PCM for each token
    all_samples: list[int] = []
    for is_show_name, content in tokens:
        if is_show_name:
            chunk = show_name_pcm
        else:
            audio_bytes = await tts_callable(content)
            chunk = trim_silence(decode_audio_to_pcm(audio_bytes, sample_rate))
        if chunk:
            all_samples.extend(_to_int16(chunk))

    return _from_int16(all_samples)
