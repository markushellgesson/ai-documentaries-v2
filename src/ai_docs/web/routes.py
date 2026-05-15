"""Main web routes: HTML pages + REST API endpoints."""
import asyncio
import html
import json
import re as _re
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
import aiosqlite


def _render_markdown(text: str) -> str:
    """Minimal markdown → HTML for shownotes display."""
    lines = text.split('\n')
    out: list[str] = []
    in_ul = in_ol = False

    def close_lists():
        nonlocal in_ul, in_ol
        if in_ul:
            out.append('</ul>')
            in_ul = False
        if in_ol:
            out.append('</ol>')
            in_ol = False

    def inline(s: str) -> str:
        s = html.escape(s)
        s = _re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', s)
        s = _re.sub(r'\*(.+?)\*', r'<em>\1</em>', s)
        return s

    for line in lines:
        if line.startswith('### '):
            close_lists(); out.append(f'<h3 class="text-sm font-semibold text-white mt-4 mb-1">{inline(line[4:])}</h3>')
        elif line.startswith('## '):
            close_lists(); out.append(f'<h2 class="text-base font-semibold text-white mt-5 mb-2">{inline(line[3:])}</h2>')
        elif line.startswith('# '):
            close_lists(); out.append(f'<h1 class="text-lg font-bold text-white mt-4 mb-2 pb-2 border-b border-white/10">{inline(line[2:])}</h1>')
        elif line.startswith('- ') or line.startswith('* '):
            if in_ol: out.append('</ol>'); in_ol = False
            if not in_ul: out.append('<ul class="space-y-1 my-2 ml-3">'); in_ul = True
            out.append(f'<li class="text-sm text-gray-300 flex gap-2"><span class="text-gray-600 shrink-0">•</span><span>{inline(line[2:])}</span></li>')
        elif _re.match(r'^\d+\. ', line):
            if in_ul: out.append('</ul>'); in_ul = False
            if not in_ol: out.append('<ol class="space-y-1 my-2 ml-3">'); in_ol = True
            m = _re.match(r'^(\d+)\.', line)
            num = m.group(1) if m else "1"
            content = _re.sub(r'^\d+\. ', '', line)
            out.append(f'<li class="text-sm text-gray-300 flex gap-2"><span class="text-gray-600 w-5 shrink-0">{num}.</span><span>{inline(content)}</span></li>')
        elif line.strip() == '':
            close_lists(); out.append('<div class="h-2"></div>')
        else:
            close_lists(); out.append(f'<p class="text-sm text-gray-300 my-1">{inline(line)}</p>')

    close_lists()
    return '\n'.join(out)

from fastapi import APIRouter, BackgroundTasks, Depends, Form, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from fastapi.templating import Jinja2Templates

from ..config import get_settings, reload_settings
from ..db import Database
from ..models.episode import Episode, PipelineState
from ..pipeline.engine import PipelineEngine, get_progress_queue
from ..clients.claude import ClaudeClient
from ..topics.suggestions import suggest_topics

router = APIRouter()

templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))

_running_tasks: dict[str, asyncio.Task] = {}


def get_db() -> Database:
    from ..main import get_db as _get_db
    return _get_db()


# ── HTML Pages ────────────────────────────────────────────────────────────────

_RUNNING_STATES = {
    'researching', 'scripting', 'validating', 'fact_checking',
    'generating_voices', 'generating_tts', 'generating_sfx',
    'generating_music', 'mixing_audio', 'exporting',
}
_CHECKPOINT_STATES = {
    'created', 'research_done', 'script_done', 'validated', 'fact_checked',
    'voices_done', 'tts_done', 'sfx_done', 'music_done', 'mix_done',
}
_NEXT_STEP_LABELS = {
    'created': 'Researcha',
    'research_done': 'Skriv manus',
    'script_done': 'Validera manus',
    'validated': 'Faktakontrollera',
    'fact_checked': 'Generera röster',
    'voices_done': 'Syntetisera tal',
    'tts_done': 'Generera SFX',
    'sfx_done': 'Generera musik',
    'music_done': 'Mixa ljud',
    'mix_done': 'Exportera',
}
_STATE_LABELS = {
    'created': 'Klar att starta',
    'research_done': 'Research klar',
    'script_done': 'Manus klart',
    'validated': 'Validerat',
    'fact_checked': 'Faktakontrollerat',
    'voices_done': 'Röster klara',
    'tts_done': 'TTS klar',
    'sfx_done': 'SFX klart',
    'music_done': 'Musik klar',
    'mix_done': 'Mix klar',
}


@router.get("/", response_class=HTMLResponse)
async def dashboard(request: Request):
    db = get_db()
    episodes = await db.list_episodes()
    feedback = await db.list_feedback()
    completed = [e for e in episodes if e.state == 'completed']
    in_progress = [e for e in episodes if e.state in _RUNNING_STATES]
    total_minutes = sum((e.duration_seconds or 0) for e in completed) / 60
    stats = {
        "total_episodes": len(episodes),
        "completed": len(completed),
        "in_progress": len(in_progress),
        "total_minutes_produced": round(total_minutes, 1),
        "total_cost_usd": sum(e.total_cost_usd for e in episodes),
        "total_input_tokens": sum(e.claude_input_tokens for e in episodes),
        "total_output_tokens": sum(e.claude_output_tokens for e in episodes),
        "total_el_characters": sum(e.elevenlabs_characters for e in episodes),
    }
    return templates.TemplateResponse(request, "dashboard.html", {
        "episodes": episodes, "stats": stats, "feedback": feedback,
    })


@router.get("/settings", response_class=HTMLResponse)
async def settings_page(request: Request):
    settings = get_settings()
    return templates.TemplateResponse(request, "settings.html", {"settings": settings})


@router.post("/settings")
async def save_settings(request: Request):
    from dotenv import set_key
    form = await request.form()

    env_path = Path(".env")
    if not env_path.exists():
        env_path.write_text("", encoding="utf-8")

    # Map form field names → .env key names
    field_map = {
        "anthropic_api_key": "ANTHROPIC_API_KEY",
        "elevenlabs_api_key": "ELEVENLABS_API_KEY",
        "inworld_api_key": "INWORLD_API_KEY",
        "narrator_voice_id": "NARRATOR_VOICE_ID",
        "narrator_stability": "NARRATOR_STABILITY",
        "narrator_similarity_boost": "NARRATOR_SIMILARITY_BOOST",
        "narrator_style": "NARRATOR_STYLE",
        "narrator_speed": "NARRATOR_SPEED",
        "inworld_narrator_voice_sv": "INWORLD_NARRATOR_VOICE_SV",
        "inworld_narrator_voice_en": "INWORLD_NARRATOR_VOICE_EN",
        "inworld_narrator_voice_de": "INWORLD_NARRATOR_VOICE_DE",
        "inworld_narrator_voice_fr": "INWORLD_NARRATOR_VOICE_FR",
        "inworld_narrator_voice_es": "INWORLD_NARRATOR_VOICE_ES",
        "inworld_narrator_voice_it": "INWORLD_NARRATOR_VOICE_IT",
        "inworld_narrator_voice_nl": "INWORLD_NARRATOR_VOICE_NL",
        "inworld_narrator_voice_pl": "INWORLD_NARRATOR_VOICE_PL",
        "claude_model": "CLAUDE_MODEL",
        "step_model_research": "STEP_MODEL_RESEARCH",
        "step_model_script": "STEP_MODEL_SCRIPT",
        "step_model_validation": "STEP_MODEL_VALIDATION",
        "step_model_factcheck": "STEP_MODEL_FACTCHECK",
        "step_model_voices": "STEP_MODEL_VOICES",
        "step_model_sfx": "STEP_MODEL_SFX",
        "step_model_music": "STEP_MODEL_MUSIC",
        "step_model_coverimage": "STEP_MODEL_COVERIMAGE",
        "elevenlabs_model": "ELEVENLABS_MODEL",
        "inworld_model": "INWORLD_MODEL",
        "el_subscription_usd": "EL_SUBSCRIPTION_USD",
        "el_monthly_credits": "EL_MONTHLY_CREDITS",
        "el_credits_per_char_v3": "EL_CREDITS_PER_CHAR_V3",
        "el_credits_per_char_standard": "EL_CREDITS_PER_CHAR_STANDARD",
        "el_credits_per_char_turbo": "EL_CREDITS_PER_CHAR_TURBO",
        "el_overage_rate_per_1k": "EL_OVERAGE_RATE_PER_1K",
        "inworld_rate_max_per_1m": "INWORLD_RATE_MAX_PER_1M",
        "inworld_rate_mini_per_1m": "INWORLD_RATE_MINI_PER_1M",
        "default_language": "DEFAULT_LANGUAGE",
        "default_target_minutes": "DEFAULT_TARGET_MINUTES",
        "max_tts_parallel": "MAX_TTS_PARALLEL",
    }

    for form_key, env_key in field_map.items():
        value = form.get(form_key, "")
        if value is not None:
            set_key(str(env_path), env_key, str(value), quote_mode="never")

    reload_settings()

    settings = get_settings()
    return templates.TemplateResponse(
        request, "settings.html", {"settings": settings, "saved": True}
    )


@router.get("/episodes/new", response_class=HTMLResponse)
async def episode_new(request: Request):
    return templates.TemplateResponse(request, "episode_new.html", {})


@router.post("/episodes")
async def create_episode(
    request: Request,
    topic: str = Form(...),
    language: str = Form("sv"),
    target_length_minutes: int = Form(22),
    episode_format: str = Form("narrative_dramatic"),
    tts_provider: str = Form("elevenlabs"),
    elevenlabs_model: str = Form("eleven_v3"),
    inworld_model: str = Form("inworld-tts-1.5-max"),
    include_music: bool = Form(False),   # unchecked checkbox → not submitted → False
    include_sfx: bool = Form(False),
    include_songs: bool = Form(False),
    num_songs: Optional[int] = Form(None),
    run_mode: str = Form("auto"),
    chat_context: str = Form(""),
):
    # Validate run_mode
    if run_mode not in ("auto", "manual"):
        run_mode = "auto"

    db = get_db()
    settings = get_settings()
    episode = Episode(
        topic=topic,
        language=language,
        target_length_minutes=target_length_minutes,
        episode_format=episode_format,
        tts_provider=tts_provider,
        elevenlabs_model=elevenlabs_model,
        inworld_model=inworld_model,
        include_music=include_music,
        include_sfx=include_sfx,
        include_songs=include_songs,
        num_songs=num_songs,
        run_mode=run_mode,
        chat_context=chat_context or None,
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )
    await db.create_episode(episode)

    if run_mode == "auto":
        # Bug 1 fix: prevent concurrent pipeline execution
        existing = _running_tasks.get(episode.id)
        if existing and not existing.done():
            raise HTTPException(status_code=409, detail="Pipeline is already running for this episode")
        engine = PipelineEngine(db=db)
        task = asyncio.create_task(engine.run(episode.id))
        _running_tasks[episode.id] = task
        # Bug 4 fix: clean up task on completion
        task.add_done_callback(lambda t, eid=episode.id: _running_tasks.pop(eid, None))

    from fastapi.responses import RedirectResponse
    return RedirectResponse(f"/episodes/{episode.id}", status_code=303)


@router.get("/episodes/{episode_id}", response_class=HTMLResponse)
async def episode_detail(request: Request, episode_id: str):
    db = get_db()
    episode = await db.get_episode(episode_id)
    if not episode:
        raise HTTPException(404, "Episode not found")

    work_dir = Path(episode.work_dir) if episode.work_dir else None

    script = None
    if work_dir and (work_dir / "script.json").exists():
        script = json.loads((work_dir / "script.json").read_text(encoding="utf-8"))

    research_summary = None
    if work_dir and (work_dir / "research_summary.md").exists():
        research_summary = (work_dir / "research_summary.md").read_text(encoding="utf-8")

    shownotes = None
    shownotes_html = None
    if episode.shownotes_path and Path(episode.shownotes_path).exists():
        shownotes = Path(episode.shownotes_path).read_text(encoding="utf-8")
        shownotes_html = _render_markdown(shownotes)

    steps = await db.list_steps(episode_id)
    music_tracks = await db.list_music_tracks(episode_id)
    sound_effects = await db.list_sound_effects(episode_id)

    # Load TTS segments (available after tts_done)
    tts_segments: list[dict] = []
    _post_tts_states = {
        "tts_done", "generating_sfx", "sfx_done", "generating_music",
        "music_done", "mixing_audio", "mix_done", "exporting", "completed",
    }
    if work_dir and episode.state in _post_tts_states:
        seg_path = work_dir / "segments.json"
        if seg_path.exists():
            tts_segments = [
                s for s in json.loads(seg_path.read_text(encoding="utf-8"))
                if s.get("type") == "speech"
            ]

    # Build mix timeline from script
    mix_timeline: list[dict] = []
    if script:
        music_cues_by_seg: dict[str, str] = {}
        for cue in script.get("music_cues", []):
            if not isinstance(cue, str) or ":" not in cue:
                continue
            sid, desc = cue.split(":", 1)
            music_cues_by_seg[sid.strip()] = desc.strip()
        sfx_by_seg: dict[str, dict] = {
            fx["segment_id"]: fx for fx in sound_effects if fx.get("segment_id")
        }
        for act in script.get("acts", []):
            mix_timeline.append({"type": "act", "label": f"Akt {act['number']}: {act.get('title', '')}"})
            for seg in act.get("segments", []):
                mix_timeline.append({
                    "type": "segment",
                    "id": seg.get("id", ""),
                    "speaker": seg.get("speaker", ""),
                    "text": (seg.get("text") or "")[:120],
                    "has_bg_music": str(seg.get("background_music", "")).lower() == "true",
                    "is_song_break": str(seg.get("song_break", "")).lower() == "true",
                    "music_cue": music_cues_by_seg.get(seg.get("id", "")),
                    "sfx": sfx_by_seg.get(seg.get("id", "")),
                })

    is_running = episode.state in _RUNNING_STATES
    can_advance = episode.state in _CHECKPOINT_STATES and episode.run_mode == "manual"

    response = templates.TemplateResponse(
        request, "episode_detail.html", {
            "episode": episode,
            "episode_id": episode_id,
            "script": script,
            "research_summary": research_summary,
            "shownotes": shownotes,
            "shownotes_html": shownotes_html,
            "steps": steps,
            "music_tracks": music_tracks,
            "sound_effects": sound_effects,
            "mix_timeline": mix_timeline,
            "tts_segments": tts_segments,
            "is_running": is_running,
            "can_advance": can_advance,
            "step_label": _STATE_LABELS.get(episode.state, episode.state),
            "next_step_label": _NEXT_STEP_LABELS.get(episode.state, "Nästa steg"),
        }
    )
    response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    response.headers["Pragma"] = "no-cache"
    return response


@router.get("/episodes/{episode_id}/edit-script", response_class=HTMLResponse)
async def edit_script(request: Request, episode_id: str):
    db = get_db()
    episode = await db.get_episode(episode_id)
    if not episode:
        raise HTTPException(404, "Episode not found")
    script_text = ""
    if episode.script_path and Path(episode.script_path).exists():
        script_text = Path(episode.script_path).read_text(encoding="utf-8")
    return templates.TemplateResponse(
        request, "script_editor.html", {"episode": episode, "script_text": script_text}
    )


@router.post("/episodes/{episode_id}/save-script")
async def save_script_route(episode_id: str, script_text: str = Form(...)):
    db = get_db()
    episode = await db.get_episode(episode_id)
    if not episode:
        raise HTTPException(404)
    if episode.script_path:
        Path(episode.script_path).write_text(script_text, encoding="utf-8")
    from fastapi.responses import RedirectResponse
    return RedirectResponse(f"/episodes/{episode_id}", status_code=303)


@router.get("/episodes/{episode_id}/audio")
async def stream_audio(episode_id: str):
    db = get_db()
    episode = await db.get_episode(episode_id)
    if not episode or not episode.audio_path:
        raise HTTPException(404)
    return FileResponse(episode.audio_path, media_type="audio/wav")


def _music_tracks_complete(work_dir: Path) -> bool:
    music_path = work_dir / "music_tracks.json"
    if not music_path.exists():
        return False
    try:
        data = json.loads(music_path.read_text(encoding="utf-8"))
        tracks = data.get("tracks", data) if isinstance(data, dict) else data
        cats = {t.get("category") for t in tracks if t.get("file_path")}
        return {"intro", "background", "transition", "outro"}.issubset(cats)
    except Exception:
        return False


@router.post("/episodes/{episode_id}/retry")
async def retry_episode(episode_id: str):
    db = get_db()
    episode = await db.get_episode(episode_id)
    if not episode:
        raise HTTPException(404)

    work_dir = Path(episode.work_dir) if episode.work_dir else None

    if work_dir and _music_tracks_complete(work_dir):
        resume_state = PipelineState.MUSIC_DONE
    elif work_dir and (
        (work_dir / "sound_effects.json").exists()
        or (work_dir / "music_tracks.json").exists()
    ):
        resume_state = PipelineState.SFX_DONE
    elif work_dir and (work_dir / "segments").is_dir() and any((work_dir / "segments").glob("*.mp3")):
        resume_state = PipelineState.TTS_DONE
    elif work_dir and (work_dir / "voice_assignments.json").exists():
        resume_state = PipelineState.VOICES_DONE
    elif work_dir and (work_dir / "factcheck_report.md").exists():
        resume_state = PipelineState.FACT_CHECKED
    elif work_dir and (work_dir / "script.json").exists():
        resume_state = PipelineState.SCRIPT_DONE
    elif work_dir and (work_dir / "research_summary.md").exists():
        resume_state = PipelineState.RESEARCH_DONE
    else:
        resume_state = PipelineState.CREATED

    episode.retry_count += 1
    episode.state = resume_state
    episode.error_message = None
    await db.update_episode(episode)

    # Bug 1 fix: prevent concurrent pipeline execution
    existing = _running_tasks.get(episode_id)
    if existing and not existing.done():
        raise HTTPException(status_code=409, detail="Pipeline is already running for this episode")

    engine = PipelineEngine(db=db)
    task = asyncio.create_task(engine.run(episode_id))
    _running_tasks[episode_id] = task
    # Bug 4 fix: clean up task on completion
    task.add_done_callback(lambda t, eid=episode_id: _running_tasks.pop(eid, None))

    from fastapi.responses import RedirectResponse
    return RedirectResponse(f"/episodes/{episode_id}", status_code=303)


@router.post("/episodes/{episode_id}/delete")
async def delete_episode(episode_id: str):
    db = get_db()
    await db.delete_episode(episode_id)
    from fastapi.responses import RedirectResponse
    return RedirectResponse("/", status_code=303)


@router.post("/episodes/{episode_id}/import-script")
async def import_script_route(episode_id: str):
    db = get_db()
    episode = await db.get_episode(episode_id)
    if not episode:
        raise HTTPException(404)
    from ..pipeline.steps.import_script import run_import_script
    result = await run_import_script(episode)
    episode.script_path = result["script_path"]
    episode.imported_script = True
    episode.state = PipelineState.SCRIPT_DONE
    await db.update_episode(episode)
    from fastapi.responses import RedirectResponse
    return RedirectResponse(f"/episodes/{episode_id}", status_code=303)


@router.post("/episodes/{episode_id}/set-state")
async def set_state(episode_id: str, state: str = Form(...)):
    db = get_db()
    episode = await db.get_episode(episode_id)
    if not episode:
        raise HTTPException(404)
    try:
        episode.state = PipelineState(state)
    except ValueError:
        raise HTTPException(400, f"Invalid state: {state}")
    await db.update_episode(episode)
    from fastapi.responses import RedirectResponse
    return RedirectResponse(f"/episodes/{episode_id}", status_code=303)


@router.get("/scripts", response_class=HTMLResponse)
async def scripts_page(request: Request):
    db = get_db()
    episodes = await db.list_episodes()
    with_scripts = [e for e in episodes if e.script_path and Path(e.script_path).exists()]
    return templates.TemplateResponse(request, "scripts.html", {"episodes": with_scripts})


# ── API Endpoints ─────────────────────────────────────────────────────────────

@router.post("/api/episodes/{episode_id}/run-next")
async def run_next_step(episode_id: str):
    db = get_db()
    episode = await db.get_episode(episode_id)
    if not episode:
        raise HTTPException(404)
    # Bug 1 fix: prevent concurrent pipeline execution
    existing = _running_tasks.get(episode_id)
    if existing and not existing.done():
        raise HTTPException(status_code=409, detail="Pipeline is already running for this episode")
    engine = PipelineEngine(db=db)
    task = asyncio.create_task(engine.run(episode_id))
    _running_tasks[episode_id] = task
    # Bug 4 fix: clean up task on completion
    task.add_done_callback(lambda t, eid=episode_id: _running_tasks.pop(eid, None))
    return {"status": "started", "episode_id": episode_id}


@router.post("/api/episodes/{episode_id}/run-all")
async def run_all(episode_id: str):
    return await run_next_step(episode_id)


@router.post("/api/episodes/{episode_id}/translate")
async def translate_episode(episode_id: str, language: str = Form(...)):
    db = get_db()
    source = await db.get_episode(episode_id)
    if not source:
        raise HTTPException(404)
    new_ep = Episode(
        topic=source.topic,
        language=language,
        target_length_minutes=source.target_length_minutes,
        episode_format=source.episode_format,
        tts_provider=source.tts_provider,
        elevenlabs_model=source.elevenlabs_model,
        include_music=source.include_music,
        include_sfx=source.include_sfx,
        include_songs=source.include_songs,
        is_translation=True,
        parent_episode_id=episode_id,
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )
    await db.create_episode(new_ep)
    # Bug 1 fix: prevent concurrent pipeline execution
    existing = _running_tasks.get(new_ep.id)
    if existing and not existing.done():
        raise HTTPException(status_code=409, detail="Pipeline is already running for this episode")
    engine = PipelineEngine(db=db)
    task = asyncio.create_task(engine.run(new_ep.id))
    _running_tasks[new_ep.id] = task
    # Bug 4 fix: clean up task on completion
    task.add_done_callback(lambda t, eid=new_ep.id: _running_tasks.pop(eid, None))
    return {"status": "started", "new_episode_id": new_ep.id}


_BGMUSIC_CATEGORIES = {"intro", "background", "transition", "outro"}
_SONG_CATEGORY = "song"


@router.post("/api/episodes/{episode_id}/rerun")
async def rerun_episode(
    episode_id: str,
    rerun_tts: bool = Form(True),
    new_tts_provider: str = Form(""),
    rerun_sfx: bool = Form(False),
    rerun_songs: bool = Form(False),
    rerun_bgmusic: bool = Form(False),
    new_language: str = Form(""),
):
    """
    Skapar nytt självständigt avsnitt. Varje toggle styr om steget regenereras eller
    om originalets filer återanvänds. Mix + export körs alltid. Spec: EPISODE_SPEC.md §11.

    Musik är splittad i två separata toggles:
      rerun_songs   — fristående låtar (song_break-segment)
      rerun_bgmusic — intro, bakgrundsmusik, övergång, outro
    """
    import shutil
    db = get_db()
    source = await db.get_episode(episode_id)
    if not source:
        raise HTTPException(404)

    settings = get_settings()
    tts_provider = new_tts_provider or source.tts_provider
    language = new_language or source.language
    is_translation = bool(new_language and new_language != source.language)

    # Språkbyte kräver alltid ny TTS; musik + SFX återanvänds alltid (spec §14)
    effective_rerun_tts = rerun_tts or is_translation
    effective_rerun_sfx = rerun_sfx and not is_translation
    effective_rerun_songs = rerun_songs and not is_translation
    effective_rerun_bgmusic = rerun_bgmusic and not is_translation
    any_music_rerun = effective_rerun_songs or effective_rerun_bgmusic

    _inworld_lang_map = {
        "sv": "SV_SE", "en": "EN_UK", "de": "DE_DE",
        "fr": "FR_FR", "es": "ES_ES", "it": "IT_IT",
        "nl": "NL_NL", "pl": "PL_PL",
    }
    inworld_language = _inworld_lang_map.get(language, "EN_UK") if tts_provider == "inworld" else source.inworld_language

    # include_music / include_songs: True om respektive kategori ska regenereras
    # False hoppar engine:t, mixer hittar kopierade filer
    new_include_music = any_music_rerun if source.include_music else source.include_music
    new_include_songs = effective_rerun_songs if source.include_songs else source.include_songs
    new_include_sfx = effective_rerun_sfx if source.include_sfx else source.include_sfx

    new_ep = Episode(
        topic=source.topic,
        language=language,
        target_length_minutes=source.target_length_minutes,
        episode_format=source.episode_format,
        tts_provider=tts_provider,
        elevenlabs_model=source.elevenlabs_model,
        inworld_model=source.inworld_model,
        inworld_language=inworld_language,
        include_music=new_include_music,
        include_sfx=new_include_sfx,
        include_songs=new_include_songs,
        num_songs=source.num_songs,
        is_translation=is_translation,
        parent_episode_id=episode_id,
        chat_context=source.chat_context,
        run_mode=source.run_mode,
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )
    await db.create_episode(new_ep)

    source_dir = Path(settings.episodes_dir) / episode_id
    new_dir = Path(settings.episodes_dir) / new_ep.id
    new_dir.mkdir(parents=True, exist_ok=True)

    def _repath(text: str) -> str:
        return text.replace(str(source_dir), str(new_dir))

    def _copy_music_subset(categories_to_copy: set) -> list:
        """Kopiera musikfiler för valda kategorier, returnera tracks med uppdaterade sökvägar."""
        src_music = source_dir / "music_tracks.json"
        if not src_music.exists():
            return []
        try:
            raw = json.loads(src_music.read_text(encoding="utf-8"))
            all_tracks = raw.get("tracks", raw) if isinstance(raw, dict) else raw
            copied = []
            for track in all_tracks:
                if track.get("category") not in categories_to_copy:
                    continue
                fp = track.get("file_path")
                if fp:
                    old_path = Path(fp)
                    if old_path.exists():
                        try:
                            rel = old_path.relative_to(source_dir)
                            new_fp = new_dir / rel
                            new_fp.parent.mkdir(parents=True, exist_ok=True)
                            shutil.copy2(old_path, new_fp)
                            track = dict(track, file_path=str(new_fp))
                        except ValueError:
                            pass
                copied.append(track)
            return copied
        except Exception:
            return []

    # Kopiera alltid manus + research
    for fname in ["script.json", "transcript.txt", "research_summary.md", "sources.json", "factcheck_report.md"]:
        src = source_dir / fname
        if src.exists():
            shutil.copy2(src, new_dir / fname)

    new_ep.work_dir = str(new_dir)

    script_file = new_dir / "script.json"
    if script_file.exists():
        new_ep.script_path = str(script_file)
        try:
            script_data = json.loads(script_file.read_text(encoding="utf-8"))
            new_ep.script_title = script_data.get("title") or source.topic
            acts = script_data.get("acts", [])
            segs = [s for a in acts for s in a.get("segments", [])]
            new_ep.act_count = len(acts)
            new_ep.segment_count = len(segs)
            new_ep.speaker_count = len({s.get("speaker", "") for s in segs if s.get("speaker")})
            new_ep.word_count = sum(len(s.get("text", "").split()) for s in segs)
        except Exception:
            pass
    if (new_dir / "research_summary.md").exists():
        new_ep.research_path = str(new_dir / "research_summary.md")
    if (new_dir / "sources.json").exists():
        new_ep.sources_path = str(new_dir / "sources.json")
    if (new_dir / "transcript.txt").exists():
        new_ep.transcript_path = str(new_dir / "transcript.txt")

    # ── Återanvänd TTS-segment ───────────────────────────────────────────────
    if not effective_rerun_tts:
        src_seg_dir = source_dir / "segments"
        if src_seg_dir.exists():
            shutil.copytree(src_seg_dir, new_dir / "segments", dirs_exist_ok=True)
        for fname in ["directed_text.json", "voice_assignments.json", "voice_settings.json", "segments.json"]:
            src_f = source_dir / fname
            if src_f.exists():
                shutil.copy2(src_f, new_dir / fname)
        if script_file.exists():
            try:
                script_file.write_text(_repath(script_file.read_text(encoding="utf-8")), encoding="utf-8")
            except Exception:
                pass
        segs_file = new_dir / "segments.json"
        if segs_file.exists():
            try:
                segs_file.write_text(_repath(segs_file.read_text(encoding="utf-8")), encoding="utf-8")
            except Exception:
                pass

    # ── Återanvänd SFX ──────────────────────────────────────────────────────
    if not effective_rerun_sfx and source.include_sfx:
        src_sfx = source_dir / "sound_effects.json"
        if src_sfx.exists():
            try:
                sfx_data = json.loads(src_sfx.read_text(encoding="utf-8"))
                for fx in sfx_data:
                    fp = fx.get("file_path")
                    if fp:
                        old_path = Path(fp)
                        if old_path.exists():
                            try:
                                rel = old_path.relative_to(source_dir)
                                new_fp = new_dir / rel
                                new_fp.parent.mkdir(parents=True, exist_ok=True)
                                shutil.copy2(old_path, new_fp)
                                fx["file_path"] = str(new_fp)
                            except ValueError:
                                pass
                (new_dir / "sound_effects.json").write_text(json.dumps(sfx_data, indent=2), encoding="utf-8")
                await db.upsert_sound_effects(new_ep.id, sfx_data)
            except Exception:
                pass

    # ── Musik: kopiera de kategorier som INTE ska regenereras ───────────────
    # run_music läser befintlig music_tracks.json och hoppar över dessa kategorier.
    if (source.include_music or source.include_songs) and not is_translation:
        reuse_cats: set = set()
        if not effective_rerun_songs:
            reuse_cats.add(_SONG_CATEGORY)
        if not effective_rerun_bgmusic:
            reuse_cats |= _BGMUSIC_CATEGORIES

        if reuse_cats:
            preset = _copy_music_subset(reuse_cats)
            if preset:
                preset_json = {"tracks": preset}
                (new_dir / "music_tracks.json").write_text(json.dumps(preset_json, indent=2), encoding="utf-8")
                # Om ingen musikgenerering behövs: upserta och låt engine hoppa (include_music=False)
                if not any_music_rerun:
                    await db.upsert_music_tracks(new_ep.id, preset)
                # Annars: run_music läser filen och kompletterar med saknade kategorier

    # ── Startläge ────────────────────────────────────────────────────────────
    # Mixer läser sound_effects.json och music_tracks.json direkt — kopierade filer används.
    if is_translation:
        new_ep.state = PipelineState.CREATED          # translate → voices → tts → mix
    elif effective_rerun_tts:
        new_ep.state = PipelineState.FACT_CHECKED     # voices → tts → (sfx?) → (music?) → mix
    elif effective_rerun_sfx:
        new_ep.state = PipelineState.TTS_DONE         # sfx → (music?) → mix
    elif any_music_rerun:
        new_ep.state = PipelineState.SFX_DONE         # music (partial) → mix
    else:
        new_ep.state = PipelineState.MUSIC_DONE       # bara mix + export

    await db.update_episode(new_ep)

    # Bug 1 fix: prevent concurrent pipeline execution
    existing = _running_tasks.get(new_ep.id)
    if existing and not existing.done():
        raise HTTPException(status_code=409, detail="Pipeline is already running for this episode")

    engine = PipelineEngine(db=db)
    task = asyncio.create_task(engine.run(new_ep.id))
    _running_tasks[new_ep.id] = task
    # Bug 4 fix: clean up task on completion
    task.add_done_callback(lambda t, eid=new_ep.id: _running_tasks.pop(eid, None))
    return {"status": "started", "new_episode_id": new_ep.id}


@router.get("/api/episodes/{episode_id}/progress")
async def episode_progress(episode_id: str):
    async def event_stream():
        q = get_progress_queue(episode_id)
        while True:
            try:
                event = await asyncio.wait_for(q.get(), timeout=30.0)
                yield f"data: {json.dumps(event)}\n\n"
                if event.get("state") in (PipelineState.COMPLETED, PipelineState.FAILED):
                    break
            except asyncio.TimeoutError:
                yield "data: {\"ping\": true}\n\n"
    return StreamingResponse(event_stream(), media_type="text/event-stream")


@router.get("/api/episodes/{episode_id}/audio-file")
async def serve_audio_file(episode_id: str, path: str):
    """Serve an audio file from the episode directory (music or SFX)."""
    db = get_db()
    episode = await db.get_episode(episode_id)
    if not episode:
        raise HTTPException(404, "Episode not found")

    from pathlib import Path as P
    settings = get_settings()
    episodes_dir = P(settings.episodes_dir)

    # Reject literal traversal in input
    if ".." in path.replace("\\", "/").split("/"):
        raise HTTPException(status_code=403, detail="Path traversal not allowed")

    # Always resolve first, then verify containment
    episodes_root = episodes_dir.resolve()
    if P(path).is_absolute():
        resolved = P(path).resolve()
    else:
        resolved = (episodes_root / path).resolve()
    try:
        resolved.relative_to(episodes_root)
    except ValueError:
        raise HTTPException(status_code=403, detail="Path outside episodes directory")
    if not resolved.exists():
        raise HTTPException(status_code=404, detail="File not found")

    file_path = resolved

    # Determine media type based on file extension
    suffix = file_path.suffix.lower()
    media_type = {
        ".mp3": "audio/mpeg",
        ".wav": "audio/wav",
        ".ogg": "audio/ogg",
        ".m4a": "audio/mp4",
    }.get(suffix, "audio/mpeg")

    return FileResponse(str(file_path), media_type=media_type)


@router.post("/api/episodes/{episode_id}/music/{track_id}/rerun")
async def rerun_music_track(episode_id: str, track_id: int, request: Request, prompt: str = Form(...)):
    """Regenerate a single music track with a new prompt."""
    db = get_db()
    episode = await db.get_episode(episode_id)
    if not episode:
        raise HTTPException(404, "Episode not found")

    # Load the track from DB
    tracks = await db.list_music_tracks(episode_id)
    track = next((t for t in tracks if t["id"] == track_id), None)
    if not track:
        raise HTTPException(404, "Track not found")

    # Update prompt in DB
    async with aiosqlite.connect(db.db_path) as conn:
        await conn.execute(
            "UPDATE music_tracks SET prompt = ? WHERE id = ?",
            (prompt, track_id)
        )
        await conn.commit()

    track["prompt"] = prompt

    # Generate the new music
    from ..clients.music import get_music_provider
    settings = get_settings()
    music_provider = get_music_provider(
        elevenlabs_key=settings.elevenlabs_api_key,
        music_dir=getattr(settings, 'music_dir', '')
    )

    work_dir = Path(episode.work_dir)
    music_dir = work_dir / "music"
    music_dir.mkdir(exist_ok=True)

    category = track.get("category", "background")
    duration = int(track.get("duration_seconds") or 30)

    try:
        mp3_bytes = await music_provider.generate(
            prompt=prompt,
            duration_seconds=duration,
            category=category,
        )

        # Determine file path
        idx = track.get("track_index", 0)
        out_path = music_dir / f"{category}_{idx:02d}.mp3"
        out_path.write_bytes(mp3_bytes)

        # Update DB with new file path
        async with aiosqlite.connect(db.db_path) as conn:
            await conn.execute(
                "UPDATE music_tracks SET file_path = ? WHERE id = ?",
                (str(out_path), track_id)
            )
            await conn.commit()

        track["file_path"] = str(out_path)

    except Exception as e:
        # On error, still return the partial with error message
        import structlog
        log = structlog.get_logger()
        log.error("music.rerun_failed", track_id=track_id, error=str(e))
        track["file_path"] = None

    # Return rendered partial
    return templates.TemplateResponse(
        request,
        "partials/music_track.html",
        {"track": track, "episode_id": episode_id}
    )


@router.post("/api/episodes/{episode_id}/sfx/{track_id}/rerun")
async def rerun_sfx_track(episode_id: str, track_id: int, request: Request, prompt: str = Form(...)):
    """Regenerate a single SFX with a new prompt."""
    db = get_db()
    episode = await db.get_episode(episode_id)
    if not episode:
        raise HTTPException(404, "Episode not found")

    # Load the track from DB
    tracks = await db.list_sound_effects(episode_id)
    track = next((t for t in tracks if t["id"] == track_id), None)
    if not track:
        raise HTTPException(404, "SFX not found")

    # Update prompt in DB
    async with aiosqlite.connect(db.db_path) as conn:
        await conn.execute(
            "UPDATE sound_effects SET prompt = ? WHERE id = ?",
            (prompt, track_id)
        )
        await conn.commit()

    track["prompt"] = prompt

    # Generate the new SFX
    from ..clients.elevenlabs import ElevenLabsClient
    settings = get_settings()
    elevenlabs = ElevenLabsClient(api_key=settings.elevenlabs_api_key)

    work_dir = Path(episode.work_dir)
    sfx_dir = work_dir / "sfx"
    sfx_dir.mkdir(exist_ok=True)

    duration = float(track.get("duration_seconds") or 3.0)
    idx = track.get("sfx_index", 0)

    try:
        import wave
        pcm = await elevenlabs.generate_sfx(
            prompt=prompt,
            duration_seconds=duration,
        )

        sfx_path = sfx_dir / f"sfx_{idx:02d}.wav"
        with wave.open(str(sfx_path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(44100)
            wf.writeframes(pcm)

        # Update DB with new file path
        async with aiosqlite.connect(db.db_path) as conn:
            await conn.execute(
                "UPDATE sound_effects SET file_path = ? WHERE id = ?",
                (str(sfx_path), track_id)
            )
            await conn.commit()

        track["file_path"] = str(sfx_path)

    except Exception as e:
        import structlog
        log = structlog.get_logger()
        log.error("sfx.rerun_failed", track_id=track_id, error=str(e))
        track["file_path"] = None

    # Return rendered partial
    return templates.TemplateResponse(
        request,
        "partials/sfx_track.html",
        {"track": track, "episode_id": episode_id}
    )


@router.post("/api/episodes/{episode_id}/segments/{seg_id}/regenerate")
async def regenerate_tts_segment(episode_id: str, seg_id: str, request: Request):
    """Re-synthesize a single TTS segment and update segments.json."""
    import structlog as _sl
    import wave
    _log = _sl.get_logger()

    db = get_db()
    episode = await db.get_episode(episode_id)
    if not episode:
        raise HTTPException(404, "Episode not found")
    # hooks share audio with original — allow regenerating independently

    work_dir = Path(episode.work_dir)
    seg_path = work_dir / "segments.json"
    if not seg_path.exists():
        raise HTTPException(404, "segments.json not found")

    all_segs = json.loads(seg_path.read_text(encoding="utf-8"))
    seg = next((s for s in all_segs if s.get("id") == seg_id), None)
    if not seg:
        raise HTTPException(404, f"Segment {seg_id} not found")

    # Resolve text: prefer directed_text, fall back to seg.text
    directed_text: dict = {}
    dt_path = work_dir / "directed_text.json"
    if dt_path.exists():
        directed_text = json.loads(dt_path.read_text(encoding="utf-8"))
    raw = directed_text.get(seg_id)
    text = (raw if isinstance(raw, str) and raw.strip() and raw.strip() not in ("{}", "[]") else None) or seg.get("text", "")

    # Resolve voice_id
    va: dict = {}
    va_path = work_dir / "voice_assignments.json"
    if va_path.exists():
        va = json.loads(va_path.read_text(encoding="utf-8"))
    speaker = (seg.get("speaker") or "").lower()
    voice_id = va.get(speaker) or va.get("berättare") or va.get("narrator")

    settings = get_settings()
    segments_dir = work_dir / "segments"
    segments_dir.mkdir(exist_ok=True)

    error_msg = None
    try:
        provider = episode.tts_provider
        if provider == "elevenlabs":
            from ..clients.elevenlabs import ElevenLabsClient
            vs: dict = {}
            vs_path = work_dir / "voice_settings.json"
            if vs_path.exists():
                vs_all = json.loads(vs_path.read_text(encoding="utf-8"))
                vs = vs_all.get(seg.get("speaker", ""), {})
            el = ElevenLabsClient(api_key=settings.elevenlabs_api_key)
            pcm = await el.tts(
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
            from ..clients.inworld import InworldClient
            iw = InworldClient(api_key=settings.inworld_api_key)
            mp3_bytes = await iw.tts(
                voice_id=voice_id,
                text=text,
                model=episode.inworld_model,
                language=episode.inworld_language,
            )
            out_path = segments_dir / f"{seg_id}.mp3"
            out_path.write_bytes(mp3_bytes)
            await iw.close()

        elif provider == "edge_tts":
            from ..clients.edge_tts import EdgeTTSClient
            edge = EdgeTTSClient()
            pcm = await edge.tts(voice_id=voice_id, text=text)
            out_path = segments_dir / f"{seg_id}.wav"
            with wave.open(str(out_path), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(44100)
                wf.writeframes(pcm)
        else:
            raise ValueError(f"Unknown TTS provider: {provider}")

        # Update segments.json with new audio_path
        seg["audio_path"] = str(out_path)
        for s in all_segs:
            if s.get("id") == seg_id:
                s["audio_path"] = str(out_path)
        seg_path.write_text(json.dumps(all_segs, indent=2, ensure_ascii=False), encoding="utf-8")

        # Also update script.json so mixer picks up new path
        script_path = work_dir / "script.json"
        if script_path.exists():
            script = json.loads(script_path.read_text(encoding="utf-8"))
            for act in script.get("acts", []):
                for s in act.get("segments", []):
                    if s.get("id") == seg_id:
                        s["audio_path"] = str(out_path)
            script_path.write_text(json.dumps(script, indent=2, ensure_ascii=False), encoding="utf-8")

        _log.info("segment.regenerated", seg_id=seg_id, provider=provider)

    except Exception as e:
        _log.error("segment.regenerate_failed", seg_id=seg_id, error=str(e))
        error_msg = str(e)

    return templates.TemplateResponse(
        request,
        "partials/tts_segment.html",
        {"seg": seg, "episode_id": episode_id, "error": error_msg},
    )


@router.post("/api/chat")
async def chat(request: Request):
    body = await request.json()
    # Accept either {message, history} (new) or {messages} (legacy)
    history = body.get("history", body.get("messages", []))
    message = body.get("message", "")
    if message:
        history = history + [{"role": "user", "content": message}]
    settings = get_settings()
    claude = ClaudeClient(model=settings.claude_model, api_key=settings.anthropic_api_key)
    system = (
        "You are a creative documentary podcast producer helping brainstorm episode ideas. "
        "Be concise and inspiring. Suggest dramatic angles, interesting characters, and story hooks. "
        "Respond in the same language as the user."
    )
    content, input_tok, output_tok = await claude.chat(system=system, messages=history, max_tokens=500)
    cost_usd = (input_tok * 3.0 + output_tok * 15.0) / 1_000_000
    return {"response": content, "cost_usd": round(cost_usd, 6)}


@router.post("/api/chat/summarize")
async def chat_summarize(request: Request):
    body = await request.json()
    history = body.get("history", body.get("messages", []))
    settings = get_settings()
    claude = ClaudeClient(model=settings.claude_model, api_key=settings.anthropic_api_key)
    system = (
        "Summarize this brainstorming conversation into a concise production brief (3-5 sentences) "
        "for a documentary podcast episode. Also extract the main topic. "
        "Return JSON: {\"brief\": \"...\", \"topic\": \"...\"}"
    )
    messages = history + [{"role": "user", "content": "Please summarize our discussion into a production brief."}]
    content, _, _ = await claude.chat(system=system, messages=messages, max_tokens=400)
    import re as _re
    m = _re.search(r'\{.*\}', content, _re.DOTALL)
    if m:
        try:
            data = json.loads(m.group())
            return {"brief": data.get("brief", content), "topic": data.get("topic", "")}
        except Exception:
            pass
    return {"brief": content, "topic": ""}


@router.get("/api/topics/suggest")
async def topics_suggest(language: str = "sv", count: int = 8):
    settings = get_settings()
    claude = ClaudeClient(model=settings.step_model_research, api_key=settings.anthropic_api_key)
    topics = await suggest_topics(claude, count=count, language=language)
    return topics  # return list directly


@router.get("/api/costs")
async def get_costs():
    db = get_db()
    episodes = await db.list_episodes()
    total = sum(e.total_cost_usd for e in episodes)
    return {
        "total_usd": round(total, 4),
        "by_episode": [{"id": e.id, "topic": e.topic, "cost": e.total_cost_usd} for e in episodes],
    }


@router.post("/api/feedback")
async def create_feedback(request: Request):
    body = await request.json()
    db = get_db()
    fid = await db.create_feedback(
        body.get("episode_id"),
        body.get("content", ""),
        body.get("category", "idea"),
    )
    return {"id": fid}


@router.post("/api/feedback/{feedback_id}/status")
async def update_feedback_status(feedback_id: int, request: Request):
    body = await request.json()
    db = get_db()
    await db.update_feedback_status(feedback_id, body.get("status", "open"))
    return {"ok": True}


@router.delete("/api/feedback/{feedback_id}")
async def delete_feedback(feedback_id: int):
    db = get_db()
    await db.delete_feedback(feedback_id)
    return {"ok": True}


@router.post("/episodes/{episode_id}/spotify")
async def mark_spotify(episode_id: str, status: str = Form("uploaded")):
    return JSONResponse({"ok": True, "status": status})


# ── Scripts page API ──────────────────────────────────────────────────────────

@router.get("/api/script-title")
async def script_title(episode_id: str):
    db = get_db()
    episode = await db.get_episode(episode_id)
    if not episode or not episode.script_path:
        raise HTTPException(404)
    script = json.loads(Path(episode.script_path).read_text(encoding="utf-8"))
    return {"title": script.get("title", episode.topic), "episode_id": episode_id}


@router.get("/api/draft-scripts")
async def draft_scripts():
    db = get_db()
    episodes = await db.list_episodes()
    result = [
        {
            "episode_id": e.id,
            "episode_number": e.episode_number,
            "topic": e.topic,
            "language": e.language,
            "state": e.state,
            "script_path": e.script_path,
            "created_at": e.created_at.isoformat(),
        }
        for e in episodes
        if e.script_path and Path(e.script_path).exists()
    ]
    return {"scripts": result}


@router.post("/api/scripts/fact-check")
async def scripts_factcheck(request: Request):
    body = await request.json()
    episode_id = body.get("episode_id")
    if not episode_id:
        raise HTTPException(400, "episode_id required")
    db = get_db()
    episode = await db.get_episode(episode_id)
    if not episode:
        raise HTTPException(404)
    from ..pipeline.steps.factcheck import run_factcheck
    settings = get_settings()
    claude = ClaudeClient(model=settings.claude_model, api_key=settings.anthropic_api_key)
    await run_factcheck(episode, claude)
    report_path = Path(episode.work_dir) / "factcheck_report.md"
    report = report_path.read_text(encoding="utf-8") if report_path.exists() else ""
    return {"report": report}


@router.post("/api/scripts/polish")
async def scripts_polish(request: Request):
    import re as _re
    body = await request.json()
    episode_id = body.get("episode_id")
    if not episode_id:
        raise HTTPException(400, "episode_id required")
    db = get_db()
    episode = await db.get_episode(episode_id)
    if not episode or not episode.script_path:
        raise HTTPException(404)
    script_path = Path(episode.script_path)
    script = json.loads(script_path.read_text(encoding="utf-8"))
    settings = get_settings()
    claude = ClaudeClient(model=settings.claude_model, api_key=settings.anthropic_api_key)
    for act in script.get("acts", []):
        segs = [s for s in act.get("segments", []) if not s["id"].startswith("hook_") and s.get("text")]
        if not segs:
            continue
        seg_text = "\n".join(f'{s["id"]} [{s.get("speaker","")}]: {s["text"]}' for s in segs)
        prompt = (
            f"Polish the following {episode.language.upper()} podcast script segments for natural spoken delivery. "
            f"Improve prose, rhythm and flow. Keep the same meaning, speaker, and structure. "
            f"Return JSON: {{\"segments\": [{{\"id\": \"...\", \"text\": \"...\"}}]}}\n\n{seg_text}"
        )
        content, _, _ = await claude.chat(
            system="You are a documentary podcast script editor.",
            messages=[{"role": "user", "content": prompt}],
            max_tokens=4000,
        )
        try:
            m = _re.search(r"\{.*\}", content, _re.DOTALL)
            if m:
                seg_map = {s["id"]: s for s in act["segments"]}
                for item in json.loads(m.group()).get("segments", []):
                    if item["id"] in seg_map and item.get("text"):
                        seg_map[item["id"]]["text"] = item["text"]
        except Exception:
            pass
    script_path.write_text(json.dumps(script, indent=2, ensure_ascii=False), encoding="utf-8")
    return {"ok": True}


@router.post("/api/scripts/save")
async def scripts_save(request: Request):
    body = await request.json()
    episode_id = body.get("episode_id")
    script_data = body.get("script")
    if not episode_id or script_data is None:
        raise HTTPException(400, "episode_id and script required")
    db = get_db()
    episode = await db.get_episode(episode_id)
    if not episode or not episode.script_path:
        raise HTTPException(404)
    Path(episode.script_path).write_text(
        json.dumps(script_data, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return {"ok": True}


@router.post("/api/scripts/finalize")
async def scripts_finalize(request: Request):
    import re as _re
    body = await request.json()
    episode_id = body.get("episode_id")
    if not episode_id:
        raise HTTPException(400, "episode_id required")
    db = get_db()
    episode = await db.get_episode(episode_id)
    if not episode or not episode.transcript_path:
        raise HTTPException(404, "No transcript found")
    src = Path(episode.transcript_path)
    if not src.exists():
        raise HTTPException(404, "Transcript file not found")
    slug = _re.sub(r"[^\w-]", "-", episode.topic.lower()[:30]).strip("-")
    id_prefix = episode.id[:8]
    filename = f"{episode.episode_number:04d}_{slug}_{id_prefix}.txt"
    final_dir = Path("Färdiga manus")
    final_dir.mkdir(exist_ok=True)
    dst = final_dir / filename
    dst.write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
    return {"ok": True, "path": str(dst), "filename": filename}
