"""
Audio mixer: assembles speech, SFX, and music into final episode audio.
Produces three simultaneous outputs: full mix, no-music, clean speech.
"""
import wave
import io
import json
from pathlib import Path
from typing import Optional
import miniaudio
import structlog

try:
    import audioop
except ImportError:
    import audioop_lts as audioop

from .effects import normalize_pcm, silence, mix_at_volume, fade_out

log = structlog.get_logger()

# Volume constants
TARGET_RMS = 3277          # -20 dBFS
MUSIC_BG_VOL = 0.10        # background music under speech
MUSIC_BG_DUCK_VOL = 0.03   # background music ducked under active speech
MUSIC_TRANS_VOL = 0.12     # act transition music
MUSIC_SONG_VOL = 0.80      # standalone song breaks
SFX_VOL = 0.55             # sound effects
SEGMENT_PAUSE_MS = 450     # silence between segments

DUCK_BLOCK_SAMPLES = int(44100 * 0.050)  # 50ms blocks for ducking detection
DUCK_RMS_THRESHOLD = 150                  # RMS above this = speech detected
BG_MUSIC_FADEOUT_MS = 4000               # 4s fade-out after last bg_music segment
MUSIC_FADE_OUT_MS = 1500                 # fade-out applied to music layer at end of each bg-music segment

SAMPLE_RATE = 44100
CHANNELS = 2
SAMPLE_WIDTH = 2  # 16-bit


def decode_audio(path: str) -> bytes:
    """Decode any audio file to PCM 44100 Hz 16-bit stereo bytes."""
    try:
        decoded = miniaudio.decode_file(path, output_format=miniaudio.SampleFormat.SIGNED16,
                                        nchannels=CHANNELS, sample_rate=SAMPLE_RATE)
        return bytes(decoded.samples)
    except Exception as e:
        log.warning("miniaudio.decode_failed", path=path, error=str(e))
        # Fallback: try ffmpeg for M4A/AAC
        import subprocess, tempfile, os
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            tmp_path = tmp.name
        try:
            subprocess.run(
                ["ffmpeg", "-i", path, "-ar", "44100", "-ac", "2", "-f", "s16le", tmp_path, "-y"],
                check=True, capture_output=True,
            )
            with open(tmp_path, "rb") as f:
                return f.read()
        finally:
            os.unlink(tmp_path)


def mix_pcm(base: bytes, overlay: bytes, volume: float = 1.0) -> bytes:
    """Mix overlay into base at given volume. Lengths may differ — use shorter."""
    if not overlay:
        return base
    if not base:
        return audioop.mul(overlay, SAMPLE_WIDTH, volume)
    overlay_scaled = audioop.mul(overlay, SAMPLE_WIDTH, volume)
    length = min(len(base), len(overlay_scaled))
    return audioop.add(base[:length], overlay_scaled[:length], SAMPLE_WIDTH) + base[length:]


def apply_ducking(speech_pcm: bytes, music_pcm: bytes) -> bytes:
    """
    Mix background music under speech with ducking.
    Uses 50ms block analysis: if speech RMS > threshold, duck music to DUCK_VOL.
    A fade-out is applied to the music layer over the last MUSIC_FADE_OUT_MS
    milliseconds so the music does not cut off abruptly at the end of the segment.
    """
    block_bytes = DUCK_BLOCK_SAMPLES * CHANNELS * SAMPLE_WIDTH
    speech_len = len(speech_pcm)

    # Build a music track that is exactly as long as the speech by looping the
    # source, then apply a fade-out to its tail before block-level mixing.
    if music_pcm:
        if len(music_pcm) < speech_len:
            repeats = (speech_len // len(music_pcm)) + 1
            music_looped = (music_pcm * repeats)[:speech_len]
        else:
            music_looped = music_pcm[:speech_len]

        # Fade out the music layer over the last MUSIC_FADE_OUT_MS milliseconds.
        fade_bytes = int(SAMPLE_RATE * MUSIC_FADE_OUT_MS / 1000) * CHANNELS * SAMPLE_WIDTH
        fade_bytes = min(fade_bytes, speech_len)
        fade_start = speech_len - fade_bytes

        music_faded = bytearray(music_looped[:fade_start])
        for i in range(0, fade_bytes, CHANNELS * SAMPLE_WIDTH):
            progress = 1.0 - (i / fade_bytes)  # 1.0 → 0.0
            chunk = music_looped[fade_start + i : fade_start + i + CHANNELS * SAMPLE_WIDTH]
            music_faded.extend(audioop.mul(chunk, SAMPLE_WIDTH, progress))
        music_faded_bytes = bytes(music_faded)
    else:
        music_faded_bytes = b""

    result = bytearray()
    music_pos = 0

    for i in range(0, speech_len, block_bytes):
        speech_block = speech_pcm[i : i + block_bytes]
        rms = audioop.rms(speech_block, SAMPLE_WIDTH)
        vol = MUSIC_BG_DUCK_VOL if rms > DUCK_RMS_THRESHOLD else MUSIC_BG_VOL

        if music_faded_bytes and music_pos < len(music_faded_bytes):
            music_block = music_faded_bytes[music_pos : music_pos + len(speech_block)]
            music_block = music_block.ljust(len(speech_block), b'\x00')
            music_pos += len(music_block)
            mixed_block = audioop.add(
                speech_block,
                audioop.mul(music_block[:len(speech_block)], SAMPLE_WIDTH, vol),
                SAMPLE_WIDTH,
            )
        else:
            mixed_block = speech_block
        result.extend(mixed_block)

    return bytes(result)


def write_wav(pcm: bytes, path: str) -> None:
    """Write raw PCM bytes to a WAV file."""
    with wave.open(path, "wb") as wf:
        wf.setnchannels(CHANNELS)
        wf.setsampwidth(SAMPLE_WIDTH)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm)


def compile_episode(
    work_dir: str,
    script_json: dict,
    resources_dir: str = "resources",
) -> dict[str, str]:
    """
    Assemble final episode audio in 3 versions.
    Returns dict with paths: {"full": ..., "nomix": ..., "clean": ...}

    Reads from work_dir:
    - segments.json (segment audio_path values)
    - sound_effects.json (optional)
    - music_tracks.json (optional)

    Returns:
    - final_episode.wav       — full mix (speech + sfx + music)
    - final_episode_nomix.wav — speech + sfx, no music
    - final_episode_clean.wav — speech only
    """
    work = Path(work_dir)
    resources = Path(resources_dir)

    # Load manifests
    segments_data = json.loads((work / "segments.json").read_text(encoding="utf-8"))
    sfx_data = []
    sfx_path = work / "sound_effects.json"
    if sfx_path.exists():
        sfx_data = json.loads(sfx_path.read_text(encoding="utf-8"))

    music_data = {}
    music_path = work / "music_tracks.json"
    if music_path.exists():
        music_data = json.loads(music_path.read_text(encoding="utf-8"))

    # Separate signature files
    sig_intro_path = resources / "AI Documentaries - Signaturmelodi.mp3"
    sig_outro_path = resources / "AI_Documentaries_Outro.m4a"

    sig_intro_pcm = b""
    if sig_intro_path.exists():
        sig_intro_pcm = decode_audio(str(sig_intro_path))
        log.info("mixer.signature_intro_loaded")
    else:
        log.error("mixer.signature_intro_missing", path=str(sig_intro_path))

    sig_outro_pcm = b""
    if sig_outro_path.exists():
        sig_outro_pcm = decode_audio(str(sig_outro_path))

    # Load per-episode music tracks
    intro_music = b""
    outro_music = b""
    bg_music = b""
    trans_music = b""
    song_tracks: list[bytes] = []

    for track in music_data.get("tracks", []):
        if not track.get("file_path"):
            continue
        try:
            pcm = decode_audio(track["file_path"])
        except Exception as e:
            log.warning("mixer.music_load_failed", track=track, error=str(e))
            continue
        cat = track.get("category", "")
        if cat == "intro":
            intro_music = pcm
        elif cat == "outro":
            outro_music = pcm
        elif cat == "background":
            bg_music = pcm
        elif cat == "transition":
            trans_music = pcm
        elif cat == "song":
            song_tracks.append(pcm)

    song_iter = iter(song_tracks)

    # Build segment groups by act (detect act boundaries from script_json)
    # acts is list of {number, segments: [{id, speaker, ...}]}
    acts = script_json.get("acts", [])
    sfx_by_segment: dict[str, list] = {}
    for effect in sfx_data:
        seg_id = effect.get("segment_id", "")
        sfx_by_segment.setdefault(seg_id, []).append(effect)

    seg_pcm_map: dict[str, bytes] = {}
    for seg in segments_data:
        ap = seg.get("audio_path")
        if ap and Path(ap).exists():
            try:
                pcm = decode_audio(ap)
                pcm = normalize_pcm(pcm)
                seg_pcm_map[seg["id"]] = pcm
            except Exception as e:
                log.warning("mixer.segment_load_failed", seg_id=seg["id"], error=str(e))

    # Accumulate PCM for three versions simultaneously
    full_parts: list[bytes] = []
    nomix_parts: list[bytes] = []
    clean_parts: list[bytes] = []
    pause_pcm = silence(SEGMENT_PAUSE_MS)

    # Signature intro goes first in all versions
    if sig_intro_pcm:
        full_parts.append(sig_intro_pcm)
        nomix_parts.append(sig_intro_pcm)
        clean_parts.append(sig_intro_pcm)

    # Episode intro music (full only)
    if intro_music:
        full_parts.append(intro_music)

    last_bg_music_index = -1  # track where bg_music last occurred in full_parts

    for act_idx, act in enumerate(acts):
        for seg in act.get("segments", []):
            seg_id = seg["id"]
            seg_pcm = seg_pcm_map.get(seg_id, b"")
            if not seg_pcm:
                continue

            # SFX for this segment
            seg_sfx_after: list[bytes] = []
            seg_sfx_bg: list[bytes] = []
            for effect in sfx_by_segment.get(seg_id, []):
                fp = effect.get("file_path")
                if fp and Path(fp).exists():
                    try:
                        sfx_pcm = decode_audio(fp)
                    except Exception:
                        continue
                    if effect.get("placement") == "background":
                        seg_sfx_bg.append(sfx_pcm)
                    else:
                        seg_sfx_after.append(sfx_pcm)

            # Apply background music ducking (full version)
            if seg.get("background_music") and bg_music:
                speech_with_bg = apply_ducking(seg_pcm, bg_music)
                last_bg_music_index = len(full_parts)
            else:
                speech_with_bg = seg_pcm

            # Apply background SFX to full and nomix
            seg_with_sfx = seg_pcm
            speech_with_bg_and_sfx = speech_with_bg
            for sfx in seg_sfx_bg:
                seg_with_sfx = mix_pcm(seg_with_sfx, sfx, SFX_VOL)
                speech_with_bg_and_sfx = mix_pcm(speech_with_bg_and_sfx, sfx, SFX_VOL)

            full_parts.append(speech_with_bg_and_sfx)
            nomix_parts.append(seg_with_sfx)
            clean_parts.append(seg_pcm)

            # After-segment SFX
            for sfx in seg_sfx_after:
                sfx_at_vol = mix_at_volume(sfx, SFX_VOL)
                full_parts.append(sfx_at_vol)
                nomix_parts.append(sfx_at_vol)

            # Song break
            if seg.get("song_break"):
                try:
                    song = next(song_iter)
                    full_parts.append(mix_at_volume(song, MUSIC_SONG_VOL))
                except StopIteration:
                    pass

            full_parts.append(pause_pcm)
            nomix_parts.append(pause_pcm)
            clean_parts.append(pause_pcm)

        # Act transition music (between acts, not after last)
        if act_idx < len(acts) - 1 and trans_music:
            trans = mix_at_volume(trans_music, MUSIC_TRANS_VOL)
            full_parts.append(trans)

    # 4s bg_music fade-out tail after last background_music segment
    if last_bg_music_index >= 0 and bg_music:
        fade_bytes = int(SAMPLE_RATE * BG_MUSIC_FADEOUT_MS / 1000) * CHANNELS * SAMPLE_WIDTH
        if len(bg_music) >= fade_bytes:
            tail = bg_music[:fade_bytes]
        else:
            repeats = (fade_bytes // len(bg_music)) + 1
            tail = (bg_music * repeats)[:fade_bytes]
        full_parts.append(fade_out(audioop.mul(tail, SAMPLE_WIDTH, MUSIC_BG_VOL), BG_MUSIC_FADEOUT_MS))

    # Outro music
    if outro_music:
        full_parts.append(outro_music)

    # Signature outro
    if sig_outro_pcm:
        for lst in (full_parts, nomix_parts, clean_parts):
            lst.append(sig_outro_pcm)

    # Concatenate
    full_pcm = b"".join(full_parts)
    nomix_pcm = b"".join(nomix_parts)
    clean_pcm = b"".join(clean_parts)

    # Write WAVs
    out_full = str(work / "final_episode.wav")
    out_nomix = str(work / "final_episode_nomix.wav")
    out_clean = str(work / "final_episode_clean.wav")

    write_wav(full_pcm, out_full)
    write_wav(nomix_pcm, out_nomix)
    write_wav(clean_pcm, out_clean)

    log.info("mixer.complete", full=out_full, nomix=out_nomix, clean=out_clean)
    return {"full": out_full, "nomix": out_nomix, "clean": out_clean}
