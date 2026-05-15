"""Pipeline step 8: Generate music tracks (intro, background, transition, outro, songs)."""
import json
import re
from pathlib import Path
import structlog
from ...models.episode import Episode
from ...clients.claude import ClaudeClient
from ...clients.music import MusicProvider

log = structlog.get_logger()


async def run_music(
    episode: Episode,
    claude: ClaudeClient,
    music_provider: MusicProvider,
    source_music_tracks: dict = None,
    include_bgmusic: bool = True,
    num_songs_override: int = None,
) -> dict:
    """
    Generate music tracks. Pass source_music_tracks to reuse from parent (translation).
    Returns {"music_path": str, "tracks_generated": int}
    """
    work_dir = Path(episode.work_dir)
    music_dir = work_dir / "music"
    music_dir.mkdir(exist_ok=True)
    music_path = work_dir / "music_tracks.json"

    if source_music_tracks is not None:
        music_path.write_text(json.dumps(source_music_tracks, indent=2, ensure_ascii=False), encoding="utf-8")
        log.info("music.reused_from_parent")
        return {"music_path": str(music_path), "tracks_generated": 0}

    # Partial reuse: detect tracks pre-written by rerun route and skip their categories
    preset_tracks: list = []
    preset_categories: set = set()
    if music_path.exists():
        try:
            raw = json.loads(music_path.read_text(encoding="utf-8"))
            preset_tracks = raw.get("tracks", raw) if isinstance(raw, dict) else raw
            preset_categories = {t.get("category", "") for t in preset_tracks if t.get("file_path")}
            if preset_categories:
                log.info("music.partial_reuse", reuse_categories=sorted(preset_categories))
        except Exception:
            pass

    script_title = episode.topic
    synopsis = ""
    script_path = work_dir / "script.json"
    if script_path.exists():
        script = json.loads(script_path.read_text(encoding="utf-8"))
        script_title = script.get("title", episode.topic)
        acts = script.get("acts", [])
        if acts:
            synopsis = " ".join(s.get("text", "")[:100] for s in acts[0].get("segments", [])[:3])

    num_songs = num_songs_override if num_songs_override is not None else (episode.num_songs if episode.num_songs is not None else 2)
    plan = await _plan_music(episode, script_title, synopsis, num_songs, claude, include_bgmusic=include_bgmusic)
    # Exclude categories already present from partial reuse
    plan = [p for p in plan if p.get("category", "") not in preset_categories]

    tracks = list(preset_tracks)  # start with pre-existing tracks
    for track_plan in plan:
        cat = track_plan.get("category", "background")
        prompt = track_plan.get("prompt", "")
        duration = int(track_plan.get("duration_seconds", 30))
        idx = len([t for t in tracks if t["category"] == cat])
        try:
            mp3_bytes = await music_provider.generate(
                prompt=prompt,
                duration_seconds=duration,
                category=cat,
            )
            out_path = music_dir / f"{cat}_{idx:02d}.mp3"
            out_path.write_bytes(mp3_bytes)
            tracks.append({"category": cat, "prompt": prompt, "duration_seconds": duration, "file_path": str(out_path)})
            log.info("music.generated", category=cat)
        except Exception as e:
            log.error("music.generate_failed", category=cat, error=str(e))

    result = {"tracks": tracks}
    music_path.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    return {"music_path": str(music_path), "tracks_generated": len(tracks) - len(preset_tracks)}


async def _plan_music(episode, title, synopsis, num_songs, claude, include_bgmusic: bool = True) -> list:
    style = {
        "narrative_dramatic": "dramatic, emotionally varied, atmospheric",
        "factual_educational": "calm, subtle, non-distracting",
        "mixed": "starts narrative, transitions to calm",
    }.get(episode.episode_format, "atmospheric")

    system = f"""Plan music tracks for a documentary podcast. Style: {style}
All music must be INSTRUMENTAL — no vocals, no words.
Describe in terms of: emotions, instruments, tempo, atmosphere.

Return a JSON list:
[
  {{"category": "intro", "prompt": "...", "duration_seconds": 45}},
  {{"category": "background", "prompt": "...", "duration_seconds": 60}},
  {{"category": "transition", "prompt": "...", "duration_seconds": 10}},
  {{"category": "outro", "prompt": "...", "duration_seconds": 30}},
  {{"category": "song", "prompt": "...", "duration_seconds": 90}}
]
Include {num_songs} song entries."""

    content, _, _ = await claude.chat(
        system=system,
        messages=[{"role": "user", "content": f"Episode: {title}\nSynopsis: {synopsis[:300]}\nNum songs: {num_songs}"}],
        max_tokens=1000,
    )
    _bgmusic_cats = {"intro", "background", "transition", "outro"}
    try:
        m = re.search(r'\[.*\]', content, re.DOTALL)
        if m:
            plan = json.loads(m.group())
            if not include_bgmusic:
                plan = [p for p in plan if p.get("category") not in _bgmusic_cats]
            return plan
    except Exception as e:
        log.error("music.plan_parse_failed", error=str(e))

    fallback = []
    if include_bgmusic:
        fallback += [
            {"category": "intro", "prompt": f"Atmospheric documentary opening for: {title}", "duration_seconds": 45},
            {"category": "background", "prompt": "Subtle ambient background for documentary narration", "duration_seconds": 60},
            {"category": "transition", "prompt": "Brief orchestral transition", "duration_seconds": 10},
            {"category": "outro", "prompt": f"Reflective closing for documentary: {title}", "duration_seconds": 30},
        ]
    fallback += [{"category": "song", "prompt": f"Instrumental documentary piece for: {title}", "duration_seconds": 90}] * num_songs
    return fallback
