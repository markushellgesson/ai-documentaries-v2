"""Pipeline step 6: TTS synthesis for all speech segments."""
import asyncio
import json
import wave
from pathlib import Path
import structlog
from ...models.episode import Episode
from ...config import get_settings

log = structlog.get_logger()

MAX_TTS_PARALLEL = 10


async def run_tts(
    episode: Episode,
    elevenlabs=None,
    inworld=None,
    edge_tts=None,
    resources_dir: str = "resources",
) -> dict:
    """
    Synthesize TTS for all speech segments.
    Skips hook copies and segments that already have audio_path set.
    Returns {"segments_path": str, "characters_synthesized": int}
    """
    work_dir = Path(episode.work_dir)
    script_path = work_dir / "script.json"
    directed_path = work_dir / "directed_text.json"

    script = json.loads(script_path.read_text(encoding="utf-8"))

    directed_text: dict = {}
    if directed_path.exists():
        directed_text = json.loads(directed_path.read_text(encoding="utf-8"))

    va_path = work_dir / "voice_assignments.json"
    voice_assignments: dict = {}
    if va_path.exists():
        voice_assignments = json.loads(va_path.read_text(encoding="utf-8"))

    vs_path = work_dir / "voice_settings.json"
    voice_settings: dict = {}
    if vs_path.exists():
        voice_settings = json.loads(vs_path.read_text(encoding="utf-8"))

    settings = get_settings()
    segments_dir = work_dir / "segments"
    segments_dir.mkdir(exist_ok=True)
    show_name_wav = str(Path(resources_dir) / "show_name_en.wav")

    if episode.tts_provider == "edge_tts" and edge_tts is not None:
        edge_tts.check_available()

    all_segments = [seg for act in script.get("acts", []) for seg in act.get("segments", [])]

    # Hook copies: already reference the original's audio — skip synthesis
    real_segments = [s for s in all_segments if not s["id"].startswith("hook_")]
    total_segments = len(real_segments)

    semaphore = asyncio.Semaphore(MAX_TTS_PARALLEL)
    tasks = []
    for seg in real_segments:
        audio_path = seg.get("audio_path")
        if audio_path:
            if Path(audio_path).exists():
                continue  # already synthesized
            # File missing — log and re-synthesize (fall through)
            log.warning("tts.missing_audio_file", segment_id=seg.get("id"), path=audio_path)
            seg.pop("audio_path", None)
        # Fall through to synthesis
        raw = directed_text.get(seg["id"])
        text = (raw if isinstance(raw, str) and raw.strip() and raw.strip() not in ("{}", "[]") else None) or seg.get("text", "")
        if not text or not seg.get("speaker"):
            continue
        voice_id = (
            voice_assignments.get(seg["speaker"].lower())
            or voice_assignments.get("berättare")
            or voice_assignments.get("narrator")
        )
        if not voice_id:
            log.warning("tts.no_voice_id", speaker=seg["speaker"], seg_id=seg["id"])
            continue
        tasks.append(
            _synthesize_segment(
                seg=seg,
                text=text,
                voice_id=voice_id,
                voice_settings_map=voice_settings,
                episode=episode,
                segments_dir=segments_dir,
                elevenlabs=elevenlabs,
                inworld=inworld,
                edge_tts=edge_tts,
                semaphore=semaphore,
                settings=settings,
                show_name_wav=show_name_wav,
            )
        )

    log.info("tts.segments_skipped", count=(total_segments - len(tasks)))

    results = await asyncio.gather(*tasks, return_exceptions=True)
    seg_audio_map: dict = {}
    chars_synthesized = 0
    for result in results:
        if isinstance(result, Exception):
            log.error("tts.segment_failed", error=str(result))
        elif isinstance(result, dict):
            seg_audio_map[result["seg_id"]] = result["audio_path"]
            chars_synthesized += result.get("chars", 0)

    # Write audio_path back into script (real segments + hook copies)
    for act in script["acts"]:
        for seg in act["segments"]:
            sid = seg["id"]
            if sid in seg_audio_map:
                seg["audio_path"] = seg_audio_map[sid]
            elif sid.startswith("hook_"):
                orig_id = seg.get("_original_id")
                if orig_id and orig_id in seg_audio_map:
                    seg["audio_path"] = seg_audio_map[orig_id]

    script_path.write_text(json.dumps(script, indent=2, ensure_ascii=False), encoding="utf-8")

    flat = [seg for act in script["acts"] for seg in act["segments"]]
    segments_path = work_dir / "segments.json"
    segments_path.write_text(json.dumps(flat, indent=2, ensure_ascii=False), encoding="utf-8")

    log.info("tts.complete", synthesized=len(seg_audio_map), chars=chars_synthesized)

    if tasks and len(seg_audio_map) == 0:
        raise RuntimeError(
            f"TTS completely failed: 0/{len(tasks)} segments synthesized. "
            f"Provider: {episode.tts_provider}. Check logs for errors."
        )

    return {"segments_path": str(segments_path), "characters_synthesized": chars_synthesized}


async def _synthesize_segment(
    seg, text, voice_id, voice_settings_map, episode, segments_dir,
    elevenlabs, inworld, edge_tts, semaphore, settings, show_name_wav: str = "",
) -> dict:
    from ...audio.stitch import stitch_show_name, write_wav_pcm
    SHOW_NAME = "AI Documentaries"

    async with semaphore:
        seg_id = seg["id"]
        provider = episode.tts_provider

        if provider == "elevenlabs":
            # ElevenLabs v3 handles "AI Documentaries" via [language: english] tag — no stitch needed
            vs = voice_settings_map.get(seg.get("speaker", ""), {})
            pcm = await elevenlabs.tts(
                voice_id=voice_id,
                text=text,
                model=episode.elevenlabs_model,
                stability=vs.get("stability", settings.char_stability),
                similarity_boost=vs.get("similarity_boost", settings.char_similarity_boost),
                style=vs.get("style", settings.char_style),
                speed=vs.get("speed", 1.0),
                use_speaker_boost=vs.get("use_speaker_boost", True),
            )
            out_path = segments_dir / f"{seg_id}.wav"
            with wave.open(str(out_path), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(44100)
                wf.writeframes(pcm)

        elif provider == "inworld":
            if SHOW_NAME in text:
                async def _iw_tts(part: str) -> bytes:
                    return await inworld.tts(
                        voice_id=voice_id,
                        text=part,
                        model=episode.inworld_model,
                        language=episode.inworld_language,
                    )
                pcm = await stitch_show_name(text, _iw_tts, show_name_wav)
                out_path = segments_dir / f"{seg_id}.wav"
                write_wav_pcm(pcm, out_path)
            else:
                mp3_bytes = await inworld.tts(
                    voice_id=voice_id,
                    text=text,
                    model=episode.inworld_model,
                    language=episode.inworld_language,
                )
                out_path = segments_dir / f"{seg_id}.mp3"
                out_path.write_bytes(mp3_bytes)

        elif provider == "edge_tts":
            if SHOW_NAME in text:
                import os as _os
                import tempfile
                voice = edge_tts.get_voice(episode.language)

                async def _edge_tts(part: str) -> bytes:
                    with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as f:
                        tmp = f.name
                    try:
                        await edge_tts.tts(text=part, voice=voice, output_path=tmp)
                        return Path(tmp).read_bytes()
                    finally:
                        _os.unlink(tmp)

                pcm = await stitch_show_name(text, _edge_tts, show_name_wav)
                out_path = segments_dir / f"{seg_id}.wav"
                write_wav_pcm(pcm, out_path)
            else:
                out_path = segments_dir / f"{seg_id}.mp3"
                await edge_tts.tts(
                    text=text,
                    voice=edge_tts.get_voice(episode.language),
                    output_path=str(out_path),
                )
        else:
            raise ValueError(f"Unknown TTS provider: {provider}")

        log.info("tts.segment_done", seg_id=seg_id, provider=provider)
        return {"seg_id": seg_id, "audio_path": str(out_path), "chars": len(text)}
