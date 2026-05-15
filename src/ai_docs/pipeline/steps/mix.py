"""Pipeline step 9: Mix all audio into final episode WAV files."""
import json
from pathlib import Path
import structlog
from ...models.episode import Episode
from ...audio.mixer import compile_episode

log = structlog.get_logger()


async def run_mix(episode: Episode, resources_dir: str = "resources") -> dict:
    """
    Mix speech + SFX + music into 3 simultaneous WAV output files.
    Returns {"full": str, "nomix": str, "clean": str}
    """
    work_dir = Path(episode.work_dir)
    script_path = work_dir / "script.json"

    if not script_path.exists():
        raise FileNotFoundError(f"script.json not found in {episode.work_dir}")

    script = json.loads(script_path.read_text(encoding="utf-8"))

    log.info("mix.start", episode_id=episode.id)
    paths = compile_episode(
        work_dir=str(work_dir),
        script_json=script,
        resources_dir=resources_dir,
    )
    log.info("mix.complete", **paths)
    return paths
