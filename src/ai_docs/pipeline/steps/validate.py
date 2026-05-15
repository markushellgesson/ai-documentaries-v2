"""Pipeline step 3: Validate and optionally expand script."""

import json
import re
from pathlib import Path
import structlog

from ...models.episode import Episode
from ...clients.claude import ClaudeClient

log = structlog.get_logger()

WORDS_PER_MINUTE = 150
MIN_RATIO = 0.70
MAX_RATIO = 1.30


def _count_words(script: dict) -> int:
    """Count total words in all speech segments."""
    total = 0
    for act in script.get("acts", []):
        for seg in act.get("segments", []):
            text = seg.get("text", "")
            if text:
                total += len(text.split())
    return total


async def run_validate(
    episode: Episode,
    claude: ClaudeClient,
) -> dict:
    """
    Validate script: word count, structure, Swedish grammar.

    Args:
        episode: Episode object with work_dir and target_length_minutes
        claude: Claude API client for expansion and grammar fixes

    Returns:
        dict with keys: script_path (str), word_count (int), issues (list)

    Raises:
        FileNotFoundError: If script.json not found in work_dir
    """
    script_path = Path(episode.work_dir) / "script.json"
    if not script_path.exists():
        raise FileNotFoundError(f"script.json not found in {episode.work_dir}")

    script = json.loads(script_path.read_text(encoding="utf-8"))
    issues = []

    # 1. Word count check
    target_words = episode.target_length_minutes * WORDS_PER_MINUTE
    word_count = _count_words(script)
    ratio = word_count / target_words if target_words > 0 else 1.0

    log.info("validate.word_count", words=word_count, target=target_words, ratio=round(ratio, 2))

    if ratio < MIN_RATIO:
        log.info("validate.expanding", words=word_count, target=target_words)
        script = await _expand_script(script, target_words, episode, claude)
        script_path.write_text(json.dumps(script, indent=2, ensure_ascii=False), encoding="utf-8")
        word_count = _count_words(script)
        issues.append(f"Script was short ({ratio:.0%} of target) — expanded by Claude")
    elif ratio > MAX_RATIO:
        issues.append(f"Script is long ({ratio:.0%} of target) — continuing anyway")
        log.warning("validate.too_long", ratio=round(ratio, 2))

    # 2. Structure check
    acts = script.get("acts", [])
    if len(acts) != 3:
        issues.append(f"Expected 3 acts, found {len(acts)}")

    has_narrator = any(
        seg.get("speaker", "").lower() in ("narrator", "berättare")
        for act in acts for seg in act.get("segments", [])
    )
    if not has_narrator:
        issues.append("No narrator found in script")

    empty_segments = sum(
        1 for act in acts for seg in act.get("segments", [])
        if not seg.get("text", "").strip()
    )
    if empty_segments:
        issues.append(f"{empty_segments} empty segments found")

    # 3. Swedish grammar check (en/ett corrections)
    if episode.language == "sv":
        script = await _fix_grammar(script, claude)
        script_path.write_text(json.dumps(script, indent=2, ensure_ascii=False), encoding="utf-8")

    return {"script_path": str(script_path), "word_count": word_count, "issues": issues}


async def _expand_script(script: dict, target_words: int, episode: Episode, claude: ClaudeClient) -> dict:
    """Expand script to target word count using Claude."""
    system = f"""You are expanding a documentary podcast script to reach {target_words} words.
Maintain the exact same JSON structure. Expand segments in each act proportionally (25/48/27% ratio).
Add depth, context, and details — do not pad with filler.
Return the complete updated script.json as JSON."""

    messages = [{"role": "user", "content": f"Expand this script to ~{target_words} words:\n{json.dumps(script, ensure_ascii=False)}"}]
    content, _, _ = await claude.chat(system=system, messages=messages, max_tokens=8192)

    try:
        m = re.search(r'\{.*\}', content, re.DOTALL)
        if m:
            return json.loads(m.group())
    except Exception as e:
        log.error("validate.expand_parse_failed", error=str(e))
        try:
            # Write raw content for debugging
            work_dir = Path(script.get("work_dir", "."))  # fall back to cwd
            (work_dir / "expand_raw.txt").write_text(content, encoding="utf-8")
        except Exception:
            pass
        raise


async def _fix_grammar(script: dict, claude: ClaudeClient) -> dict:
    """Fix Swedish en/ett errors — targeted corrections only, not full script rewrite."""
    seg_index: dict = {}
    segments_text: list[str] = []
    for act in script.get("acts", []):
        for seg in act.get("segments", []):
            if seg.get("text") and seg.get("id"):
                seg_index[seg["id"]] = seg
                segments_text.append(f"[{seg['id']}] {seg.get('speaker', '')}: {seg['text']}")

    if not segments_text:
        return script

    system = """You are checking a Swedish podcast script for en/ett grammatical gender errors.
Find segments with en/ett mistakes. Return ONLY segments that need correction.

Respond with JSON:
{"corrections": [{"segment_id": "...", "corrected_text": "..."}]}
If no errors found: {"corrections": []}"""

    content, _, _ = await claude.chat(
        system=system,
        messages=[{"role": "user", "content": "\n".join(segments_text)}],
        max_tokens=2000,
    )

    try:
        m = re.search(r'\{.*\}', content, re.DOTALL)
        if m:
            corrections = json.loads(m.group()).get("corrections", [])
            for corr in corrections:
                seg_id = corr.get("segment_id")
                corrected = corr.get("corrected_text", "")
                if seg_id in seg_index and corrected:
                    seg_index[seg_id]["text"] = corrected
                    log.info("validate.grammar_fixed", segment_id=seg_id)
    except Exception as e:
        log.warning("validate.grammar_parse_failed", error=str(e))

    return script
