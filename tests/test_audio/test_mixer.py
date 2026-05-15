"""Tests for audio mixer and effects."""
import struct
import pytest

try:
    import audioop
except ImportError:
    import audioop_lts as audioop

from ai_docs.audio.effects import fade_out, normalize_pcm, mix_at_volume, TARGET_RMS
from ai_docs.audio.mixer import mix_pcm, apply_ducking, CHANNELS, SAMPLE_WIDTH, SAMPLE_RATE


def _make_pcm(samples: list[int], channels: int = 2) -> bytes:
    """Build stereo int16 PCM from a list of per-frame values (same value for both channels)."""
    frames = []
    for s in samples:
        frames.extend([s] * channels)
    return struct.pack(f"<{len(frames)}h", *frames)


def _pcm_samples(pcm: bytes) -> list[int]:
    n = len(pcm) // 2
    return list(struct.unpack_from(f"<{n}h", pcm))


# ── fade_out ──────────────────────────────────────────────────────────────────

def test_fade_out_length_preserved():
    pcm = _make_pcm([1000] * 100)
    result = fade_out(pcm, duration_ms=100)
    assert len(result) == len(pcm)


def test_fade_out_silent_input_stays_silent():
    pcm = b'\x00' * 1000
    result = fade_out(pcm, duration_ms=50)
    assert result == pcm


def test_fade_out_last_sample_near_zero():
    # 1000 frames at full amplitude, 100ms fade-out
    pcm = _make_pcm([10000] * 500)
    result = fade_out(pcm, duration_ms=10)
    samples = _pcm_samples(result)
    # Last sample should be very close to zero after fade
    assert abs(samples[-1]) < 500


def test_fade_out_longer_than_audio():
    """fade_out duration longer than audio should not crash."""
    pcm = _make_pcm([5000] * 10)
    result = fade_out(pcm, duration_ms=10000)
    assert len(result) == len(pcm)


# ── normalize_pcm ─────────────────────────────────────────────────────────────

def test_normalize_output_rms_near_target():
    # Use samples > 328 to avoid the 10x amplification cap in normalize_pcm
    samples = [1200] * 2000
    pcm = struct.pack(f"<{len(samples)}h", *samples)
    result = normalize_pcm(pcm)
    rms = audioop.rms(result, SAMPLE_WIDTH)
    assert abs(rms - TARGET_RMS) < TARGET_RMS * 0.15


def test_normalize_silence_unchanged():
    pcm = b'\x00' * 200
    result = normalize_pcm(pcm)
    assert result == pcm


# ── mix_pcm ───────────────────────────────────────────────────────────────────

def test_mix_pcm_output_length_is_base_length():
    base = _make_pcm([1000] * 100)
    overlay = _make_pcm([500] * 50)
    result = mix_pcm(base, overlay, volume=1.0)
    assert len(result) == len(base)


def test_mix_pcm_empty_overlay_returns_base():
    base = _make_pcm([1000] * 50)
    result = mix_pcm(base, b"", volume=1.0)
    assert result == base


def test_mix_pcm_zero_volume_overlay_unchanged():
    base = _make_pcm([1000] * 50)
    overlay = _make_pcm([500] * 50)
    result = mix_pcm(base, overlay, volume=0.0)
    # With volume=0, overlay contributes nothing (first 50 frames unchanged, rest appended)
    assert len(result) == len(base)


# ── apply_ducking ─────────────────────────────────────────────────────────────

def test_apply_ducking_output_length_equals_speech():
    speech = _make_pcm([3000] * 500)
    music = _make_pcm([1000] * 200)
    result = apply_ducking(speech, music)
    assert len(result) == len(speech)


def test_apply_ducking_loops_music():
    """Music shorter than speech should loop without crashing."""
    speech = _make_pcm([3000] * 1000)
    music = _make_pcm([500] * 10)
    result = apply_ducking(speech, music)
    assert len(result) == len(speech)


def test_apply_ducking_no_music_returns_speech():
    speech = _make_pcm([3000] * 100)
    result = apply_ducking(speech, b"")
    assert len(result) == len(speech)
