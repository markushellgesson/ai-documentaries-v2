"""Pipeline engine: state machine, orchestration, checkpoint, resume."""
import asyncio
import json
import re as _re
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
import structlog
import wave as _wave

from ..models.episode import Episode, PipelineState
from ..config import get_settings
from ..db import Database
from ..clients.claude import ClaudeClient
from ..clients.elevenlabs import ElevenLabsClient
from ..clients.inworld import InworldClient
from ..clients.edge_tts import EdgeTTSClient
from ..clients.music import get_music_provider
from ..clients.research import ResearchClient
from .steps.research import run_research
from .steps.script import run_script
from .steps.validate import run_validate
from .steps.factcheck import run_factcheck
from .steps.tts import run_tts
from .steps.soundfx import run_soundfx
from .steps.music import run_music
from .steps.mix import run_mix
from .steps.coverimage import run_coverimage
from .steps.translate import run_translate
from .steps.import_script import run_import_script
from ..voices.analyzer import analyze_script_voices, analyze_script_voices_inworld
from ..voices.registry import VoiceRegistry
from ..voices.speech_director import direct_script, direct_script_inworld, direct_script_edge_tts

log = structlog.get_logger()

# SSE event queue for progress broadcast — populated by engine, consumed by web layer
_progress_queues: dict[str, asyncio.Queue] = {}

_RUNNING_STATES: dict[PipelineState, str] = {
    PipelineState.RESEARCHING: "research",
    PipelineState.SCRIPTING: "script",
    PipelineState.VALIDATING: "validate",
    PipelineState.FACT_CHECKING: "factcheck",
    PipelineState.GENERATING_VOICES: "voices",
    PipelineState.GENERATING_TTS: "tts",
    PipelineState.GENERATING_SFX: "sfx",
    PipelineState.GENERATING_MUSIC: "music",
    PipelineState.MIXING_AUDIO: "mix",
    PipelineState.EXPORTING: "export",
}

_CHECKPOINT_STATES: dict[PipelineState, str] = {
    PipelineState.RESEARCH_DONE: "research",
    PipelineState.SCRIPT_DONE: "script",
    PipelineState.VALIDATED: "validate",
    PipelineState.FACT_CHECKED: "factcheck",
    PipelineState.VOICES_DONE: "voices",
    PipelineState.TTS_DONE: "tts",
    PipelineState.SFX_DONE: "sfx",
    PipelineState.MUSIC_DONE: "music",
    PipelineState.MIX_DONE: "mix",
    PipelineState.COMPLETED: "export",
}


def get_progress_queue(episode_id: str) -> asyncio.Queue:
    if episode_id not in _progress_queues:
        _progress_queues[episode_id] = asyncio.Queue()
    return _progress_queues[episode_id]


def _sanitize_topic_slug(topic: str, max_length: int = 40) -> str:
    """
    Convert topic to filesystem-safe slug: lowercase, spaces→hyphens, strip special chars.
    Prevent path traversal by removing '.', '/', '\\'.
    """
    slug = topic.lower()
    # Remove path traversal characters
    slug = slug.replace(".", "").replace("/", "").replace("\\", "")
    # Replace spaces and non-alphanumeric (except hyphens) with hyphens
    slug = _re.sub(r"[^\w\s-]", "", slug)
    slug = _re.sub(r"[-\s]+", "-", slug)
    # Trim to max length and strip trailing hyphens
    slug = slug[:max_length].strip("-")
    return slug or "episode"


async def _emit(episode_id: str, state: str, message: str = "") -> None:
    q = get_progress_queue(episode_id)
    await q.put({"state": state, "message": message, "ts": datetime.now(timezone.utc).isoformat()})


class PipelineEngine:
    def __init__(self, db: Database, resources_dir: str = "resources"):
        self.db = db
        self.resources_dir = resources_dir
        self.settings = get_settings()
        self._step_id: Optional[int] = None
        self._cost_snapshot: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)

    def _make_claude(self, model: str = None) -> ClaudeClient:
        return ClaudeClient(
            model=model or self.settings.claude_model,
            api_key=self.settings.anthropic_api_key,
        )

    def _make_elevenlabs(self) -> ElevenLabsClient:
        return ElevenLabsClient(api_key=self.settings.elevenlabs_api_key)

    def _make_inworld(self) -> InworldClient:
        return InworldClient(api_key=self.settings.inworld_api_key)

    def _make_edge_tts(self) -> EdgeTTSClient:
        return EdgeTTSClient()

    async def run(self, episode_id: str, resume: bool = True) -> Episode:
        """Run pipeline to completion. Resumes from last successful state if resume=True."""
        episode = await self.db.get_episode(episode_id)
        if not episode:
            raise ValueError(f"Episode {episode_id} not found")

        # Set up work directory (Issue #2: use NNN-topic-slug format for new episodes)
        if not episode.work_dir:
            topic_slug = _sanitize_topic_slug(episode.topic, max_length=40)
            folder_name = f"{episode.episode_number:03d}-{topic_slug}"
            work_dir = Path(self.settings.episodes_dir) / folder_name
            work_dir.mkdir(parents=True, exist_ok=True)
            episode.work_dir = str(work_dir)
        else:
            work_dir = Path(episode.work_dir)
            work_dir.mkdir(parents=True, exist_ok=True)

        # Issue #8: Start production timer
        if episode.production_started_at is None:
            episode.production_started_at = datetime.now(timezone.utc)

        await self.db.update_episode(episode)

        log.info("engine.start", episode_id=episode_id, state=episode.state, resume=resume)

        try:
            await self._run_pipeline(episode)
            # Issue #8: Record production finish time on success
            episode.production_finished_at = datetime.now(timezone.utc)
            await self.db.update_episode(episode)
        except Exception as e:
            log.error("engine.failed", episode_id=episode_id, error=str(e))
            if self._step_id is not None:
                await self.db.record_step_end(self._step_id, "failed", str(e))
                self._step_id = None
            episode.state = PipelineState.FAILED
            episode.error_message = str(e)
            # Issue #8: Record production finish time on failure
            episode.production_finished_at = datetime.now(timezone.utc)
            await self.db.update_episode(episode)
            await _emit(episode_id, PipelineState.FAILED, str(e))
            raise
        finally:
            await self._finalize_costs(episode)

        return episode

    async def _transition(self, episode: Episode, new_state: PipelineState, message: str = "") -> None:
        # End the current step when reaching a checkpoint (Issue #8: record timing)
        if new_state in _CHECKPOINT_STATES and self._step_id is not None:
            c0, e0, i0, m0 = self._cost_snapshot
            step_name = _CHECKPOINT_STATES[new_state]

            # Record step timing
            if step_name in episode.step_timings:
                timing = episode.step_timings[step_name]
                timing["finished_at"] = datetime.now(timezone.utc).isoformat()
                try:
                    started = datetime.fromisoformat(timing["started_at"])
                    finished = datetime.fromisoformat(timing["finished_at"])
                    timing["duration_seconds"] = (finished - started).total_seconds()
                except Exception:
                    timing["duration_seconds"] = 0.0

            await self.db.record_step_end(
                self._step_id, "completed", message,
                cost_claude=max(0.0, episode.cost_claude_usd - c0),
                cost_elevenlabs=max(0.0, episode.cost_elevenlabs_usd - e0),
                cost_inworld=max(0.0, episode.cost_inworld_usd - i0),
                cost_music=max(0.0, episode.cost_music_usd - m0),
            )
            self._step_id = None

        episode.state = new_state
        if new_state == PipelineState.COMPLETED:
            episode.completed_at = datetime.now(timezone.utc)
        await self.db.update_episode(episode)
        await _emit(episode.id, new_state, message)
        log.info("engine.state", episode_id=episode.id, state=new_state)

        # Start tracking the new step when entering a running state (Issue #8: record timing)
        if new_state in _RUNNING_STATES:
            self._cost_snapshot = (
                episode.cost_claude_usd,
                episode.cost_elevenlabs_usd,
                episode.cost_inworld_usd,
                episode.cost_music_usd,
            )
            step_name = _RUNNING_STATES[new_state]
            episode.step_timings[step_name] = {
                "started_at": datetime.now(timezone.utc).isoformat(),
                "finished_at": None,
                "duration_seconds": 0.0,
            }
            self._step_id = await self.db.record_step_start(episode.id, step_name)

        # Populate artifact metadata after checkpoints
        await self._populate_checkpoint_artifacts(episode, new_state)

    async def _populate_checkpoint_artifacts(self, episode: Episode, state: PipelineState) -> None:
        """Populate extra DB metadata after checkpoint transitions."""
        if not episode.work_dir:
            return
        work_dir = Path(episode.work_dir)

        if state == PipelineState.SCRIPT_DONE:
            script_path = work_dir / "script.json"
            if script_path.exists():
                try:
                    script = json.loads(script_path.read_text(encoding="utf-8"))
                    episode.script_title = script.get("title") or episode.topic
                    acts = script.get("acts", [])
                    segs = [s for a in acts for s in a.get("segments", [])]
                    episode.act_count = len(acts)
                    episode.segment_count = len(segs)
                    episode.speaker_count = len({s.get("speaker", "") for s in segs if s.get("speaker")})
                    episode.word_count = sum(len(s.get("text", "").split()) for s in segs)
                    await self.db.update_episode(episode)
                except Exception:
                    pass

        elif state == PipelineState.SFX_DONE:
            sfx_path = work_dir / "sound_effects.json"
            if sfx_path.exists():
                try:
                    effects = json.loads(sfx_path.read_text(encoding="utf-8"))
                    await self.db.upsert_sound_effects(episode.id, effects)
                except Exception:
                    pass

        elif state == PipelineState.MUSIC_DONE:
            music_path = work_dir / "music_tracks.json"
            if music_path.exists():
                try:
                    data = json.loads(music_path.read_text(encoding="utf-8"))
                    tracks = data.get("tracks", [])
                    await self.db.upsert_music_tracks(episode.id, tracks)
                except Exception:
                    pass

        elif state == PipelineState.MIX_DONE:
            if episode.audio_path and Path(episode.audio_path).exists():
                try:
                    with _wave.open(episode.audio_path, "rb") as wf:
                        episode.duration_seconds = wf.getnframes() / wf.getframerate()
                    await self.db.update_episode(episode)
                except Exception:
                    pass

    async def _run_pipeline(self, episode: Episode) -> None:
        s = episode.state
        eid = episode.id

        # ── Step 1: Research ─────────────────────────────────────────────────
        if s in (PipelineState.CREATED,):
            if not episode.imported_script and not episode.is_translation:
                await self._transition(episode, PipelineState.RESEARCHING, "Starting research...")
                claude = self._make_claude(self.settings.step_model_research)
                research = ResearchClient(self.settings.research_script)
                result = await run_research(episode, claude, research)
                episode.cost_claude_usd += self.settings.get_claude_cost(
                    claude.model, claude.total_input_tokens, claude.total_output_tokens
                )
                episode.claude_input_tokens += claude.total_input_tokens
                episode.claude_output_tokens += claude.total_output_tokens
                episode.research_path = result["summary_path"]
                episode.sources_path = result["sources_path"]
            await self._transition(episode, PipelineState.RESEARCH_DONE)
            s = episode.state
            if episode.run_mode == "manual":
                return

        # ── Step 2: Script ───────────────────────────────────────────────────
        if s == PipelineState.RESEARCH_DONE:
            await self._transition(episode, PipelineState.SCRIPTING, "Generating script...")
            if episode.imported_script:
                result = await run_import_script(episode)
            elif episode.is_translation and episode.parent_episode_id:
                parent_script_path = Path(self.settings.episodes_dir) / episode.parent_episode_id / "script.json"
                if not parent_script_path.exists():
                    raise FileNotFoundError(f"Parent script not found: {parent_script_path}")
                parent_script = json.loads(parent_script_path.read_text(encoding="utf-8"))
                claude = self._make_claude(self.settings.step_model_script)
                result = await run_translate(episode, parent_script, episode.language, claude)
                episode.cost_claude_usd += self.settings.get_claude_cost(
                    claude.model, claude.total_input_tokens, claude.total_output_tokens
                )
                episode.claude_input_tokens += claude.total_input_tokens
                episode.claude_output_tokens += claude.total_output_tokens
            else:
                claude = self._make_claude(self.settings.step_model_script)
                result = await run_script(episode, claude)
                episode.cost_claude_usd += self.settings.get_claude_cost(
                    claude.model, claude.total_input_tokens, claude.total_output_tokens
                )
                episode.claude_input_tokens += claude.total_input_tokens
                episode.claude_output_tokens += claude.total_output_tokens
            episode.script_path = result["script_path"]
            episode.transcript_path = result.get("transcript_path")
            await self._transition(episode, PipelineState.SCRIPT_DONE)
            s = episode.state
            if episode.run_mode == "manual":
                return

        # ── Step 3: Validate ─────────────────────────────────────────────────
        if s == PipelineState.SCRIPT_DONE:
            await self._transition(episode, PipelineState.VALIDATING, "Validating script...")
            if not episode.imported_script and not episode.is_translation:
                claude = self._make_claude(self.settings.step_model_validation)
                await run_validate(episode, claude)
                episode.cost_claude_usd += self.settings.get_claude_cost(
                    claude.model, claude.total_input_tokens, claude.total_output_tokens
                )
                episode.claude_input_tokens += claude.total_input_tokens
                episode.claude_output_tokens += claude.total_output_tokens
            await self._transition(episode, PipelineState.VALIDATED)
            s = episode.state
            if episode.run_mode == "manual":
                return

        # ── Step 4: Fact-check ───────────────────────────────────────────────
        if s == PipelineState.VALIDATED:
            await self._transition(episode, PipelineState.FACT_CHECKING, "Fact-checking script...")
            if not episode.imported_script and not episode.is_translation:
                claude = self._make_claude(self.settings.step_model_factcheck)
                await run_factcheck(episode, claude)
                episode.cost_claude_usd += self.settings.get_claude_cost(
                    claude.model, claude.total_input_tokens, claude.total_output_tokens
                )
                episode.claude_input_tokens += claude.total_input_tokens
                episode.claude_output_tokens += claude.total_output_tokens
            await self._transition(episode, PipelineState.FACT_CHECKED)
            s = episode.state
            if episode.run_mode == "manual":
                return

        # ── Step 5: Voices ───────────────────────────────────────────────────
        if s == PipelineState.FACT_CHECKED:
            await self._transition(episode, PipelineState.GENERATING_VOICES, "Designing voices...")
            if episode.tts_provider == "inworld":
                await self._step_voices_inworld(episode)
            elif episode.tts_provider == "elevenlabs":
                await self._step_voices_elevenlabs(episode)
            else:
                # Edge TTS — no voice design needed, write empty voice_assignments
                va = {"narrator": "edge_narrator", "berättare": "edge_narrator"}
                va_path = Path(episode.work_dir) / "voice_assignments.json"
                va_path.write_text(json.dumps(va, indent=2), encoding="utf-8")
            await self._transition(episode, PipelineState.VOICES_DONE)
            s = episode.state
            if episode.run_mode == "manual":
                return

        # ── Step 6: TTS ──────────────────────────────────────────────────────
        if s == PipelineState.VOICES_DONE:
            await self._transition(episode, PipelineState.GENERATING_TTS, "Synthesizing speech...")
            await self._step_tts(episode)
            await self._transition(episode, PipelineState.TTS_DONE)
            s = episode.state
            if episode.run_mode == "manual":
                return

        # ── Step 7: SFX ──────────────────────────────────────────────────────
        if s == PipelineState.TTS_DONE:
            if episode.include_sfx:
                await self._transition(episode, PipelineState.GENERATING_SFX, "Generating sound effects...")
                claude = self._make_claude(self.settings.step_model_sfx)
                el = self._make_elevenlabs()
                await run_soundfx(episode, claude, el)
                episode.cost_claude_usd += self.settings.get_claude_cost(
                    claude.model, claude.total_input_tokens, claude.total_output_tokens
                )
                episode.claude_input_tokens += claude.total_input_tokens
                episode.claude_output_tokens += claude.total_output_tokens
            await self._transition(episode, PipelineState.SFX_DONE)
            s = episode.state
            if episode.run_mode == "manual":
                return

        # ── Step 8: Music ────────────────────────────────────────────────────
        if s == PipelineState.SFX_DONE:
            if episode.include_music or episode.include_songs:
                await self._transition(episode, PipelineState.GENERATING_MUSIC, "Generating music...")
                await self._step_music(episode)
            await self._transition(episode, PipelineState.MUSIC_DONE)
            s = episode.state
            if episode.run_mode == "manual":
                return

        # ── Step 9: Mix ──────────────────────────────────────────────────────
        if s == PipelineState.MUSIC_DONE:
            await self._transition(episode, PipelineState.MIXING_AUDIO, "Mixing audio...")
            paths = await run_mix(episode, self.resources_dir)
            episode.audio_path = paths["full"]
            await self._transition(episode, PipelineState.MIX_DONE)
            s = episode.state
            if episode.run_mode == "manual":
                return

        # ── Step 10: Export ──────────────────────────────────────────────────
        if s == PipelineState.MIX_DONE:
            await self._transition(episode, PipelineState.EXPORTING, "Exporting...")
            await self._step_export(episode)
            await self._cleanup_episode_voices(episode)
            await self._transition(episode, PipelineState.COMPLETED, "Episode complete!")

    # ── Voice steps ──────────────────────────────────────────────────────────

    async def _step_voices_elevenlabs(self, episode: Episode) -> None:
        """Design ElevenLabs voices for episode."""
        work_dir = Path(episode.work_dir)
        script = json.loads((work_dir / "script.json").read_text(encoding="utf-8"))

        claude = self._make_claude(self.settings.step_model_voices)
        el = self._make_elevenlabs()

        requests = await analyze_script_voices(script, claude, episode.language)

        registry = VoiceRegistry(
            db=self.db,
            elevenlabs=el,
            episode_id=episode.id,
            work_dir=episode.work_dir,
        )
        voice_assignments = await registry.assign_all_voices(
            requests=requests,
            narrator_voice_id=self.settings.narrator_voice_id,
        )

        # Save voice settings
        vs = {}
        roles = {"narrator": "narrator", "berättare": "narrator"}
        for req in requests:
            if req.voice_settings:
                vs[req.character_name] = req.voice_settings.model_dump()
            roles[req.character_name.lower()] = req.role_type
        (work_dir / "voice_settings.json").write_text(json.dumps(vs, indent=2), encoding="utf-8")
        (work_dir / "roles.json").write_text(json.dumps(roles, indent=2, ensure_ascii=False), encoding="utf-8")

        # Speech direction
        directed = await direct_script(
            script=script,
            voice_assignments=voice_assignments,
            claude=claude,
            episode_id=episode.id,
            work_dir=episode.work_dir,
            language=episode.language,
        )

        episode.cost_claude_usd += self.settings.get_claude_cost(
            claude.model, claude.total_input_tokens, claude.total_output_tokens
        )
        episode.claude_input_tokens += claude.total_input_tokens
        episode.claude_output_tokens += claude.total_output_tokens

    async def _step_voices_inworld(self, episode: Episode) -> None:
        """
        Design Inworld voices inline (no VoiceRegistry).
        CRITICAL: publish each voice before TTS synthesis.
        """
        work_dir = Path(episode.work_dir)
        script = json.loads((work_dir / "script.json").read_text(encoding="utf-8"))

        claude = self._make_claude(self.settings.step_model_voices)
        iw = self._make_inworld()

        requests = await analyze_script_voices_inworld(script, claude, episode.language)

        voice_assignments = {}
        roles = {"narrator": "narrator", "berättare": "narrator"}
        narrator_lang = episode.inworld_language or episode.language
        try:
            voice_assignments["narrator"] = self.settings.get_inworld_narrator_voice(narrator_lang)
            voice_assignments["berättare"] = voice_assignments["narrator"]
        except ValueError as e:
            log.warning("engine.inworld_narrator_missing", error=str(e))

        for req in requests:
            try:
                preview_id = await iw.design_voice(req.voice_description, episode.language)
                # MUST publish before TTS — unpublished previews return 404
                published_id = await iw.publish_voice(preview_id, req.character_name, req.voice_description)
                voice_assignments[req.character_name.lower()] = published_id
                roles[req.character_name.lower()] = req.role_type
                await self.db.set_voice_assignment(episode.id, req.character_name, published_id, "inworld")
                log.info("engine.inworld_voice_published", character=req.character_name)
            except Exception as e:
                log.error("engine.inworld_voice_failed", character=req.character_name, error=str(e))
                raise

        (work_dir / "voice_assignments.json").write_text(
            json.dumps(voice_assignments, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        (work_dir / "roles.json").write_text(json.dumps(roles, indent=2, ensure_ascii=False), encoding="utf-8")

        episode.cost_claude_usd += self.settings.get_claude_cost(
            claude.model, claude.total_input_tokens, claude.total_output_tokens
        )
        episode.claude_input_tokens += claude.total_input_tokens
        episode.claude_output_tokens += claude.total_output_tokens

        await direct_script_inworld(script, episode.work_dir, claude=claude)

    # ── TTS step ─────────────────────────────────────────────────────────────

    async def _step_tts(self, episode: Episode) -> None:
        el = self._make_elevenlabs() if episode.tts_provider == "elevenlabs" else None
        iw = self._make_inworld() if episode.tts_provider == "inworld" else None
        edge = self._make_edge_tts() if episode.tts_provider == "edge_tts" else None

        if episode.tts_provider == "edge_tts":
            script = json.loads((Path(episode.work_dir) / "script.json").read_text(encoding="utf-8"))
            await direct_script_edge_tts(script, episode.work_dir)

        result = await run_tts(episode, elevenlabs=el, inworld=iw, edge_tts=edge, resources_dir=self.resources_dir)
        chars = result.get("characters_synthesized", 0)
        if episode.tts_provider == "elevenlabs":
            episode.elevenlabs_characters += chars
            episode.cost_elevenlabs_usd += self.settings.get_elevenlabs_cost(chars, episode.elevenlabs_model)
        elif episode.tts_provider == "inworld":
            episode.cost_inworld_usd += self.settings.get_inworld_cost(chars, episode.inworld_model)

    # ── Music step ───────────────────────────────────────────────────────────

    async def _step_music(self, episode: Episode) -> None:
        claude = self._make_claude(self.settings.step_model_music)
        provider = get_music_provider(
            elevenlabs_key=self.settings.elevenlabs_api_key,
            suno_key=self.settings.suno_api_key,
            music_dir=self.settings.music_dir,
        )
        source_tracks = None
        if episode.is_translation and episode.parent_episode_id:
            parent_music = Path(self.settings.episodes_dir) / episode.parent_episode_id / "music_tracks.json"
            if parent_music.exists():
                source_tracks = json.loads(parent_music.read_text(encoding="utf-8"))

        num_songs_override = 0 if not episode.include_songs else None
        await run_music(
            episode, claude, provider,
            source_music_tracks=source_tracks,
            include_bgmusic=episode.include_music,
            num_songs_override=num_songs_override,
        )
        episode.cost_claude_usd += self.settings.get_claude_cost(
            claude.model, claude.total_input_tokens, claude.total_output_tokens
        )
        episode.claude_input_tokens += claude.total_input_tokens
        episode.claude_output_tokens += claude.total_output_tokens

    # ── Export step ──────────────────────────────────────────────────────────

    async def _step_export(self, episode: Episode) -> None:
        work_dir = Path(episode.work_dir)
        script_path = work_dir / "script.json"
        script = json.loads(script_path.read_text(encoding="utf-8"))

        # Cover image prompt (Issue #9: saves image_prompt to episode)
        claude = self._make_claude(self.settings.step_model_coverimage)
        await run_coverimage(episode, claude)
        episode.cost_claude_usd += self.settings.get_claude_cost(
            claude.model, claude.total_input_tokens, claude.total_output_tokens
        )
        episode.claude_input_tokens += claude.total_input_tokens
        episode.claude_output_tokens += claude.total_output_tokens
        # Persist episode after coverimage to save image_prompt
        await self.db.update_episode(episode)

        # Generate shownotes
        shownotes = _build_shownotes(script, episode)
        shownotes_path = work_dir / "shownotes.md"
        shownotes_path.write_text(shownotes, encoding="utf-8")
        episode.shownotes_path = str(shownotes_path)

        # Generate metadata
        word_count = sum(
            len(seg.get("text", "").split())
            for act in script.get("acts", [])
            for seg in act.get("segments", [])
        )
        duration_minutes = round(word_count / 150, 1)
        metadata = {
            "title": script.get("title", episode.topic),
            "topic": episode.topic,
            "language": episode.language,
            "duration_minutes": duration_minutes,
            "word_count": word_count,
            "format": episode.episode_format,
            "tts_provider": episode.tts_provider,
            "total_cost_usd": episode.total_cost_usd,
            "created_at": episode.created_at.isoformat(),
            "completed_at": datetime.now(timezone.utc).isoformat(),
        }
        metadata_path = work_dir / "metadata.json"
        metadata_path.write_text(json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8")
        episode.metadata_path = str(metadata_path)

        await self.db.update_episode(episode)

    # ── Cleanup ──────────────────────────────────────────────────────────────

    async def _cleanup_episode_voices(self, episode: Episode) -> None:
        """Delete designed voices from ElevenLabs/Inworld after export."""
        work_dir = Path(episode.work_dir)
        va_path = work_dir / "voice_assignments.json"
        if not va_path.exists():
            return

        voice_assignments = json.loads(va_path.read_text(encoding="utf-8"))
        narrator_id = self.settings.narrator_voice_id

        if episode.tts_provider == "elevenlabs":
            el = self._make_elevenlabs()
            for char, voice_id in voice_assignments.items():
                if voice_id == narrator_id:
                    continue
                if char.lower() in ("narrator", "berättare"):
                    continue
                try:
                    await el.delete_voice(voice_id)
                    await self.db.delete_voice_assignment(episode.id, char)
                    log.info("cleanup.voice_deleted", character=char, voice_id=voice_id)
                except Exception as e:
                    log.warning("cleanup.delete_failed", character=char, error=str(e))

        elif episode.tts_provider == "inworld":
            iw = self._make_inworld()
            inworld_narrator = ""
            try:
                inworld_narrator = self.settings.get_inworld_narrator_voice(episode.language)
            except ValueError:
                pass
            for char, voice_id in voice_assignments.items():
                if voice_id == inworld_narrator or char.lower() in ("narrator", "berättare"):
                    continue
                try:
                    await iw.delete_voice(voice_id)
                    log.info("cleanup.inworld_voice_deleted", character=char)
                except Exception as e:
                    log.warning("cleanup.inworld_delete_failed", character=char, error=str(e))
            await self.db.clear_voice_assignments(episode.id)

    # ── Cost tracking ────────────────────────────────────────────────────────

    async def _finalize_costs(self, episode: Episode) -> None:
        episode.total_cost_usd = (
            episode.cost_claude_usd
            + episode.cost_elevenlabs_usd
            + episode.cost_inworld_usd
            + episode.cost_research_usd
            + episode.cost_music_usd
        )
        await self.db.update_episode(episode)


# ── Helpers ──────────────────────────────────────────────────────────────────

def _build_shownotes(script: dict, episode: Episode) -> str:
    title = script.get("title", episode.topic)
    acts = script.get("acts", [])

    roles: dict = {}
    roles_path = Path(episode.work_dir) / "roles.json"
    if roles_path.exists():
        roles = json.loads(roles_path.read_text(encoding="utf-8"))

    # Fix 1: Extract narrative summary from opening_summary segment
    summary = ""
    if acts and acts[0].get("segments"):
        for seg in acts[0]["segments"]:
            if seg.get("id") == "opening_summary":
                summary = seg.get("text", "")
                break

    # Fallback chain: first hook → first non-opening segment → episode topic
    if not summary and acts and acts[0].get("segments"):
        for seg in acts[0]["segments"]:
            seg_id = seg.get("id", "")
            if seg_id.startswith("hook_") and seg.get("text"):
                summary = seg["text"]
                break

    if not summary and acts and acts[0].get("segments"):
        for seg in acts[0]["segments"]:
            seg_id = seg.get("id", "")
            if not seg_id.startswith(("hook_", "opening_")) and seg.get("text"):
                summary = seg["text"]
                break

    if not summary:
        summary = episode.topic

    # Chapters
    chapters = "\n".join(
        f"{i+1}. {act.get('title', f'Akt {i+1}')}"
        for i, act in enumerate(acts)
    )

    # Fix 2: Filter out song_break_marker and music segments
    speakers = {
        seg.get("speaker", "")
        for act in acts
        for seg in act.get("segments", [])
        if (
            seg.get("speaker")
            and seg.get("speaker") != "song_break_marker"
            and seg.get("type") not in ("song_break", "music")
            and not seg["id"].startswith("hook_")
        )
    }

    # Fix 3: Proper role descriptions
    _role_map = {
        "narrator": "Berättare",
        "berättare": "Berättare",
        "expert": "Expert",
        "historian": "Historiker",
        "psychologist": "Psykolog",
        "witness": "Vittne",
        "participant": "Deltagare",
        "journalist": "Journalist",
        "analyst": "Analytiker",
    }

    voice_lines = []
    for s in sorted(speakers):
        if s:
            role_type = roles.get(s.lower(), "")
            if role_type:
                role_label = _role_map.get(role_type.lower(), role_type.capitalize())
                voice_lines.append(f"- **{s}** — {role_label}")
            else:
                voice_lines.append(f"- **{s}**")

    _labels = {
        "sv": ("Sammanfattning", "Avsnitt", "Medverkande röster"),
        "en": ("Summary", "Chapters", "Voices"),
        "de": ("Zusammenfassung", "Kapitel", "Stimmen"),
        "fr": ("Résumé", "Chapitres", "Voix"),
        "es": ("Resumen", "Capítulos", "Voces"),
        "it": ("Sommario", "Capitoli", "Voci"),
        "nl": ("Samenvatting", "Hoofdstukken", "Stemmen"),
        "pl": ("Podsumowanie", "Rozdziały", "Głosy"),
    }
    lbl_summary, lbl_chapters, lbl_voices = _labels.get(episode.language, _labels["sv"])

    lines = [
        f"# {title}\n",
        f"## {lbl_summary}\n\n{summary}\n",
        f"## {lbl_chapters}\n\n{chapters}\n",
        f"## {lbl_voices}\n\n" + "\n".join(voice_lines),
    ]
    return "\n".join(lines)
