"""Audio effects: normalize, fade in/out."""
try:
    import audioop
except ImportError:
    import audioop_lts as audioop

TARGET_RMS = 3277  # -20 dBFS

def normalize_pcm(pcm: bytes, sample_width: int = 2) -> bytes:
    """Normalize PCM audio to TARGET_RMS (-20 dBFS)."""
    rms = audioop.rms(pcm, sample_width)
    if rms == 0:
        return pcm
    factor = TARGET_RMS / rms
    factor = min(factor, 10.0)  # cap to avoid clipping on near-silence
    return audioop.mul(pcm, sample_width, factor)

def fade_in(pcm: bytes, duration_ms: int, sample_rate: int = 44100, channels: int = 2, sample_width: int = 2) -> bytes:
    """Apply linear fade-in over duration_ms milliseconds."""
    fade_samples = int(sample_rate * duration_ms / 1000) * channels
    frame_size = sample_width
    n_fade_bytes = fade_samples * frame_size
    n_fade_bytes = min(n_fade_bytes, len(pcm))

    result = bytearray()
    for i in range(0, n_fade_bytes, frame_size * channels):
        progress = i / n_fade_bytes
        chunk = pcm[i : i + frame_size * channels]
        faded = audioop.mul(chunk, frame_size, progress)
        result.extend(faded)
    result.extend(pcm[n_fade_bytes:])
    return bytes(result)

def fade_out(pcm: bytes, duration_ms: int, sample_rate: int = 44100, channels: int = 2, sample_width: int = 2) -> bytes:
    """Apply linear fade-out over duration_ms milliseconds at end of audio."""
    fade_samples = int(sample_rate * duration_ms / 1000) * channels
    frame_size = sample_width
    n_fade_bytes = fade_samples * frame_size
    n_fade_bytes = min(n_fade_bytes, len(pcm))

    start_fade = len(pcm) - n_fade_bytes
    result = bytearray(pcm[:start_fade])
    for i in range(0, n_fade_bytes, frame_size * channels):
        progress = 1.0 - (i / n_fade_bytes)
        idx = start_fade + i
        chunk = pcm[idx : idx + frame_size * channels]
        faded = audioop.mul(chunk, frame_size, progress)
        result.extend(faded)
    return bytes(result)

def silence(duration_ms: int, sample_rate: int = 44100, channels: int = 2, sample_width: int = 2) -> bytes:
    """Generate silence PCM bytes."""
    n_samples = int(sample_rate * duration_ms / 1000) * channels
    return b'\x00' * (n_samples * sample_width)

def mix_at_volume(pcm: bytes, volume: float, sample_width: int = 2) -> bytes:
    """Scale PCM volume by factor (0.0-1.0)."""
    return audioop.mul(pcm, sample_width, volume)
