"""Optional step: generate DALL-E 3 cover image prompt."""
import json
from pathlib import Path
import structlog
from ...models.episode import Episode
from ...clients.claude import ClaudeClient

log = structlog.get_logger()


async def run_coverimage(episode: Episode, claude: ClaudeClient) -> dict:
    """
    Generate a DALL-E 3 prompt for the episode cover image.
    Saves cover_image_prompt.md. Returns {"prompt_path": str}
    """
    work_dir = Path(episode.work_dir)
    script_path = work_dir / "script.json"

    title = episode.topic
    hook_text = ""

    if script_path.exists():
        script = json.loads(script_path.read_text(encoding="utf-8"))
        title = script.get("title", episode.topic)
        # Get hook segments (first act, first few segments)
        acts = script.get("acts", [])
        if acts:
            hook_segs = acts[0].get("segments", [])[:3]
            hook_text = " ".join(s.get("text", "") for s in hook_segs)[:300]

    system = """You are creating a DALL-E 3 prompt for a documentary podcast cover image.

REQUIREMENTS:
- Size: 3000x3000px square
- Style: Cinematic documentary photography, photorealistic
- NO people, NO faces
- The episode TITLE must be integrated visually into the image composition
- Atmospheric, evocative — matches the topic's tone and era
- Include: exact title text, visual style, composition, lighting, color palette

Format: Write a single detailed paragraph prompt for DALL-E 3.
Start directly with the visual description, ending with the title integration."""

    user_content = f"Title: {title}\nHook preview: {hook_text}"
    content, _, _ = await claude.chat(system=system, messages=[{"role": "user", "content": user_content}], max_tokens=500)

    prompt_md = f"# Cover Image Prompt\n\n## Episode: {title}\n\n## DALL-E 3 Prompt\n\n{content.strip()}\n\n## Specifications\n\n- Size: 3000 × 3000 px\n- Format: JPG, sRGB\n- Max: 500 KB\n- No people, no faces\n"

    prompt_path = work_dir / "cover_image_prompt.md"
    prompt_path.write_text(prompt_md, encoding="utf-8")

    # Issue #9: Save the prompt to the episode model
    episode.image_prompt = content.strip()

    log.info("coverimage.complete", path=str(prompt_path))
    return {"prompt_path": str(prompt_path)}
