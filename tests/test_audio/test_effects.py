"""Tests for audio effects."""
import pytest


def test_silence_length():
    from ai_docs.audio.effects import silence
    pcm = silence(duration_ms=100, sample_rate=44100, channels=2, sample_width=2)
    expected = int(44100 * 0.1) * 2 * 2
    assert len(pcm) == expected


def test_silence_is_zeros():
    from ai_docs.audio.effects import silence
    pcm = silence(100)
    assert all(b == 0 for b in pcm)


def test_normalize_nonzero():
    from ai_docs.audio.effects import normalize_pcm, TARGET_RMS
    try:
        import audioop
    except ImportError:
        import audioop_lts as audioop
    import struct
    # Use samples loud enough to not hit the 10x amplification cap (cap triggers below ~328)
    samples = [1000] * 1000
    pcm = struct.pack(f"<{len(samples)}h", *samples)
    normalized = normalize_pcm(pcm)
    rms = audioop.rms(normalized, 2)
    assert abs(rms - TARGET_RMS) < TARGET_RMS * 0.15


def test_normalize_silence():
    from ai_docs.audio.effects import normalize_pcm
    pcm = b'\x00' * 100
    result = normalize_pcm(pcm)
    assert result == pcm
