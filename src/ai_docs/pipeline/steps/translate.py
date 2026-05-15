"""Optional step: cultural adaptation for language versions."""
import json
import re
from pathlib import Path
import structlog
from ...models.episode import Episode
from ...clients.claude import ClaudeClient

log = structlog.get_logger()


async def run_translate(
    episode: Episode,
    source_script: dict,
    target_language: str,
    claude: ClaudeClient,
) -> dict:
    """
    Culturally adapt a script to a new language.
    NOT a literal translation — rewrites for natural target-language delivery.
    Returns {"script_path": str}
    """
    work_dir = Path(episode.work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)

    lang_names = {
        "sv": "Swedish", "en": "English", "de": "German",
        "fr": "French", "es": "Spanish", "it": "Italian",
        "nl": "Dutch", "pl": "Polish",
    }
    target_name = lang_names.get(target_language, target_language)

    system = f"""You are adapting a documentary podcast script to {target_name}.

RULES:
- Write as if it was ORIGINALLY created in {target_name} — not a translation
- Adapt sentence rhythm and structure to {target_name}'s natural storytelling style
- Replace idioms with natural {target_name} equivalents
- Text must sound great when spoken aloud
- Preserve emotional tone: bitter stays bitter, frightened stays frightened
- Fictional/constructed character NAMES should follow {target_name} naming conventions
- Real historical people and place names: keep original names
- Maintain ALL JSON structure exactly — same segment IDs, same fields
- Translate title and act titles too
- Keep `background_music`, `song_break` booleans unchanged

Return the complete adapted script as valid JSON."""

    messages = [{"role": "user", "content": f"Adapt this script to {target_name}:\n{json.dumps(source_script, ensure_ascii=False)}"}]
    content, _, _ = await claude.chat(system=system, messages=messages, max_tokens=16000)

    try:
        m = re.search(r'\{.*\}', content, re.DOTALL)
        if m:
            adapted = json.loads(m.group())
            adapted["language"] = target_language
            adapted["episode_id"] = episode.id

            script_path = work_dir / "script.json"
            script_path.write_text(json.dumps(adapted, indent=2, ensure_ascii=False), encoding="utf-8")

            # Write transcript
            transcript_lines = []
            for act in adapted.get("acts", []):
                transcript_lines.append(f"\n== {act.get('title', '')} ==\n")
                for seg in act.get("segments", []):
                    transcript_lines.append(f"{seg.get('speaker','')}: {seg.get('text','')}\n")
            (work_dir / "transcript.txt").write_text("\n".join(transcript_lines), encoding="utf-8")

            log.info("translate.complete", language=target_language, episode_id=episode.id)
            return {"script_path": str(script_path)}
    except Exception as e:
        log.error("translate.parse_failed", error=str(e))
        raise RuntimeError(f"Translation failed: could not parse Claude's JSON response. Error: {e}")

    raise RuntimeError("Translation failed: no JSON found in response")
