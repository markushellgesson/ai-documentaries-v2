"""Tests for audio stitching module."""
import pytest
import struct
import wave
from pathlib import Path
from unittest.mock import AsyncMock


def test_trim_silence_empty():
    from ai_docs.audio.stitch import trim_silence
    result = trim_silence(b"")
    assert result == b""


def test_trim_silence_removes_leading_and_trailing():
    from ai_docs.audio.stitch import trim_silence
    # Create PCM with silent start, loud middle, silent end
    # int16: 0=silence, 1000=loud
    samples = [0] * 100 + [1000] * 50 + [0] * 100
    pcm = struct.pack(f"<{len(samples)}h", *samples)

    result = trim_silence(pcm)
    result_samples = list(struct.unpack(f"<{len(result)//2}h", result))

    # Should only contain the loud middle part
    assert len(result_samples) == 50
    assert all(s == 1000 for s in result_samples)


def test_trim_silence_all_silent():
    from ai_docs.audio.stitch import trim_silence
    # All samples below threshold
    samples = [10] * 100
    pcm = struct.pack(f"<{len(samples)}h", *samples)
    result = trim_silence(pcm)
    assert result == b""


def test_read_wav_pcm_write_wav_pcm_roundtrip(tmp_path):
    from ai_docs.audio.stitch import read_wav_pcm, write_wav_pcm
    # Create test PCM data
    samples = [100, 200, -300, 400, -500]
    pcm = struct.pack(f"<{len(samples)}h", *samples)

    # Write then read
    wav_path = tmp_path / "test.wav"
    write_wav_pcm(pcm, wav_path, sample_rate=44100, channels=1)
    result = read_wav_pcm(wav_path)

    assert result == pcm


def test_read_wav_pcm_wrong_bit_depth(tmp_path):
    from ai_docs.audio.stitch import read_wav_pcm
    # Create 8-bit WAV file
    wav_path = tmp_path / "8bit.wav"
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(1)  # 8-bit
        wf.setframerate(44100)
        wf.writeframes(b'\x00' * 100)

    with pytest.raises(ValueError, match="Expected 16-bit WAV"):
        read_wav_pcm(wav_path)


def test_decode_audio_to_pcm_wav():
    from ai_docs.audio.stitch import decode_audio_to_pcm
    # Create minimal valid 16-bit mono WAV in memory
    import io
    wav_bytes = io.BytesIO()
    with wave.open(wav_bytes, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(44100)
        # 1 second of silence
        wf.writeframes(b'\x00' * (44100 * 2))

    audio_bytes = wav_bytes.getvalue()
    result = decode_audio_to_pcm(audio_bytes, sample_rate=44100)

    # Should return PCM bytes
    assert isinstance(result, bytes)
    assert len(result) > 0
    # Should be approximately 1 second at 44100 Hz mono 16-bit
    assert abs(len(result) - 44100 * 2) < 1000


@pytest.mark.asyncio
async def test_stitch_show_name_missing_wav():
    from ai_docs.audio.stitch import stitch_show_name

    fake_path = Path("/nonexistent/show_name_en.wav")
    tts_mock = AsyncMock(return_value=b"fake audio")

    with pytest.raises(FileNotFoundError, match="resources/show_name_en.wav not found"):
        await stitch_show_name(
            text="Hello AI Documentaries",
            tts_callable=tts_mock,
            show_name_wav_path=fake_path,
        )


@pytest.mark.asyncio
async def test_stitch_show_name_exact_match_no_tts_call(tmp_path):
    from ai_docs.audio.stitch import stitch_show_name, write_wav_pcm

    # Create a pre-generated show name WAV
    show_name_samples = [1000, 2000, 3000, 4000]
    show_name_pcm = struct.pack(f"<{len(show_name_samples)}h", *show_name_samples)
    show_name_path = tmp_path / "show_name_en.wav"
    write_wav_pcm(show_name_pcm, show_name_path)

    # Mock TTS callable that should NOT be called
    tts_mock = AsyncMock()

    result = await stitch_show_name(
        text="AI Documentaries",  # Exact match
        tts_callable=tts_mock,
        show_name_wav_path=show_name_path,
    )

    # Should return the pre-generated clip directly
    assert result == show_name_pcm
    # TTS should not have been called
    tts_mock.assert_not_called()


@pytest.mark.asyncio
async def test_stitch_show_name_splits_and_calls_tts(tmp_path):
    from ai_docs.audio.stitch import stitch_show_name, write_wav_pcm
    import io

    # Create pre-generated show name WAV
    show_name_samples = [500] * 100
    show_name_pcm = struct.pack(f"<{len(show_name_samples)}h", *show_name_samples)
    show_name_path = tmp_path / "show_name_en.wav"
    write_wav_pcm(show_name_pcm, show_name_path)

    # Mock TTS callable that returns minimal WAV
    def make_tts_wav(samples):
        wav_bytes = io.BytesIO()
        with wave.open(wav_bytes, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(44100)
            pcm = struct.pack(f"<{len(samples)}h", *samples)
            wf.writeframes(pcm)
        return wav_bytes.getvalue()

    async def mock_tts(text: str) -> bytes:
        # Return different patterns for different text
        if "Welcome to" in text:
            return make_tts_wav([100] * 50)
        elif "podcast" in text:
            return make_tts_wav([200] * 50)
        return make_tts_wav([300] * 50)

    result = await stitch_show_name(
        text="Welcome to AI Documentaries podcast",
        tts_callable=mock_tts,
        show_name_wav_path=show_name_path,
    )

    # Should return concatenated PCM
    assert isinstance(result, bytes)
    assert len(result) > 0
    # Should contain parts from both TTS calls and show_name clip
    # Exact length depends on silence trimming, but should be substantial
    assert len(result) > 100


@pytest.mark.asyncio
async def test_stitch_show_name_multiple_occurrences(tmp_path):
    from ai_docs.audio.stitch import stitch_show_name, write_wav_pcm
    import io

    # Create pre-generated show name WAV
    show_name_samples = [1000] * 20
    show_name_pcm = struct.pack(f"<{len(show_name_samples)}h", *show_name_samples)
    show_name_path = tmp_path / "show_name_en.wav"
    write_wav_pcm(show_name_pcm, show_name_path)

    call_count = 0

    async def mock_tts(text: str) -> bytes:
        nonlocal call_count
        call_count += 1
        # Return minimal WAV
        wav_bytes = io.BytesIO()
        with wave.open(wav_bytes, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(44100)
            wf.writeframes(struct.pack("<10h", *[100 * call_count] * 10))
        return wav_bytes.getvalue()

    result = await stitch_show_name(
        text="Listen to AI Documentaries and AI Documentaries again",
        tts_callable=mock_tts,
        show_name_wav_path=show_name_path,
    )

    # Should have called TTS 3 times: "Listen to ", " and ", " again"
    assert call_count == 3
    assert isinstance(result, bytes)
    assert len(result) > 0
