"""Pipeline step 7: Generate 3-6 sound effects for key narrative moments."""
import json
import re
import wave
from pathlib import Path
import structlog
from ...models.episode import Episode
from ...clients.claude import ClaudeClient
from ...clients.elevenlabs import ElevenLabsClient

log = structlog.get_logger()


async def run_soundfx(
    episode: Episode,
    claude: ClaudeClient,
    elevenlabs: ElevenLabsClient,
) -> dict:
    """
    Select 3-6 SFX moments from script, generate via ElevenLabs Sound Generation.
    Returns {"sfx_path": str, "count": int}
    """
    work_dir = Path(episode.work_dir)
    script_path = work_dir / "script.json"
    sfx_dir = work_dir / "sfx"
    sfx_dir.mkdir(exist_ok=True)

    script = json.loads(script_path.read_text(encoding="utf-8"))

    segments_summary = [
        {"id": seg["id"], "speaker": seg.get("speaker", ""), "text": seg.get("text", "")[:150]}
        for act in script.get("acts", [])
        for seg in act.get("segments", [])
        if seg.get("text") and not seg["id"].startswith("hook_")
    ]

    system = """You are selecting sound effects for a documentary podcast.
Choose 3-6 moments where ambient sound enhances the listening experience.

placement:
- "after": played sequentially after the segment ends
- "background": ambient sound mixed under a segment

Prompts should be short and descriptive (5-15 words) for ElevenLabs Sound Generation.

Respond with JSON:
{
  "effects": [
    {
      "segment_id": "...",
      "prompt": "brief sound description",
      "duration_seconds": 3.0,
      "placement": "after"
    }
  ]
}"""

    content, _, _ = await claude.chat(
        system=system,
        messages=[{"role": "user", "content": f"Script segments:\n{json.dumps(segments_summary[:40], ensure_ascii=False)}"}],
        max_tokens=1000,
    )

    effects = []
    try:
        m = re.search(r'\{.*\}', content, re.DOTALL)
        if m:
            effects = json.loads(m.group()).get("effects", [])
        else:
            log.error("soundfx.no_json_found", raw=content[:300])
            raise ValueError("Claude SFX response had no JSON object")
    except json.JSONDecodeError as e:
        log.error("soundfx.parse_failed", error=str(e), raw=content[:300])
        raise

    sfx_manifest = []
    for i, effect in enumerate(effects[:6]):
        try:
            pcm = await elevenlabs.generate_sfx(
                prompt=effect["prompt"],
                duration_seconds=float(effect.get("duration_seconds", 3.0)),
            )
            sfx_path = sfx_dir / f"sfx_{i:02d}.wav"
            with wave.open(str(sfx_path), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(44100)
                wf.writeframes(pcm)

            sfx_manifest.append({
                "id": f"sfx_{i:02d}",
                "segment_id": effect["segment_id"],
                "prompt": effect["prompt"],
                "placement": effect.get("placement", "after"),
                "file_path": str(sfx_path),
                "duration_seconds": effect.get("duration_seconds", 3.0),
            })
            log.info("soundfx.generated", id=f"sfx_{i:02d}")
        except Exception as e:
            log.error("soundfx.generate_failed", prompt=effect.get("prompt"), error=str(e))

    sfx_json_path = work_dir / "sound_effects.json"
    sfx_json_path.write_text(json.dumps(sfx_manifest, indent=2, ensure_ascii=False), encoding="utf-8")

    return {"sfx_path": str(sfx_json_path), "count": len(sfx_manifest)}
