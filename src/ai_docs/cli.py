"""CLI entry point for AI Documentaries."""
import asyncio
from datetime import datetime, timezone
from typing import Optional
import typer
import structlog
from .config import get_settings
from .db import Database
from .models.episode import Episode, PipelineState
from .pipeline.engine import PipelineEngine

app = typer.Typer(help="AI Documentaries — automated podcast documentary pipeline")
log = structlog.get_logger()


def _run(coro):
    return asyncio.get_event_loop().run_until_complete(coro)


@app.command()
def generate(
    topic: str = typer.Argument(..., help="Documentary topic"),
    language: str = typer.Option("sv", help="Language code (sv, en, de, ...)"),
    minutes: int = typer.Option(22, help="Target length in minutes"),
    format: str = typer.Option("narrative_dramatic", help="Episode format"),
    tts: str = typer.Option("elevenlabs", help="TTS provider (elevenlabs, inworld, edge_tts)"),
    no_music: bool = typer.Option(False, help="Skip music generation"),
    no_sfx: bool = typer.Option(False, help="Skip sound effects"),
    step: bool = typer.Option(False, help="Step-by-step mode (pause after each step)"),
):
    """Generate a full documentary episode."""
    settings = get_settings()

    async def _go():
        db = Database(settings.db_path)
        await db.init()

        episode = Episode(
            topic=topic,
            language=language,
            target_length_minutes=minutes,
            episode_format=format,
            tts_provider=tts,
            include_music=not no_music,
            include_sfx=not no_sfx,
            run_mode="manual" if step else "auto",
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )
        await db.create_episode(episode)
        typer.echo(f"Created episode {episode.id}: {topic}")

        engine = PipelineEngine(db=db)
        await engine.run(episode.id)
        typer.echo(f"Done! Audio: {episode.audio_path}")

    _run(_go())


@app.command("generate-assets")
def generate_assets():
    """Generate static audio assets (resources/show_name_en.wav).

    Uses the configured ElevenLabs narrator voice to record "AI Documentaries"
    in English. The resulting clip is trimmed and stored in resources/.
    Re-run whenever NARRATOR_VOICE_ID changes.
    """
    from pathlib import Path
    from .clients.elevenlabs import ElevenLabsClient
    from .audio.stitch import trim_silence, write_wav_pcm

    settings = get_settings()
    if not settings.elevenlabs_api_key:
        typer.echo("Error: ELEVENLABS_API_KEY is not set in .env", err=True)
        raise typer.Exit(1)
    if not settings.narrator_voice_id:
        typer.echo("Error: NARRATOR_VOICE_ID is not set in .env", err=True)
        raise typer.Exit(1)

    async def _go():
        el = ElevenLabsClient(api_key=settings.elevenlabs_api_key)
        typer.echo(f"Generating show_name_en.wav (voice {settings.narrator_voice_id})...")
        pcm = await el.tts(
            voice_id=settings.narrator_voice_id,
            text="AI Documentaries",
            model="eleven_v3",
            stability=settings.narrator_stability,
            similarity_boost=settings.narrator_similarity_boost,
            style=settings.narrator_style,
            speed=settings.narrator_speed,
            use_speaker_boost=settings.narrator_use_speaker_boost,
        )
        trimmed = trim_silence(pcm)
        out_path = Path("resources") / "show_name_en.wav"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        write_wav_pcm(trimmed, out_path)
        duration = len(trimmed) / 2 / 44100
        typer.echo(f"Written: {out_path}  ({duration:.2f}s)")

    _run(_go())


@app.command()
def list_episodes():
    """List all episodes."""
    settings = get_settings()

    async def _go():
        db = Database(settings.db_path)
        await db.init()
        episodes = await db.list_episodes()
        for ep in episodes:
            typer.echo(f"{ep.id[:8]}  {ep.state:20}  {ep.topic}")

    _run(_go())


if __name__ == "__main__":
    app()
