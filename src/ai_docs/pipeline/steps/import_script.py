"""Optional step: import an external .txt script from Färdiga manus/."""
import json
import re
from pathlib import Path
import structlog
from ...models.episode import Episode

log = structlog.get_logger()


async def run_import_script(episode: Episode, scripts_dir: str = "Färdiga manus") -> dict:
    """
    Import an external .txt manuscript.
    Looks for a file matching episode.topic in scripts_dir.
    Converts plain text to script.json format.
    Returns {"script_path": str}
    """
    work_dir = Path(episode.work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)

    scripts_path = Path(scripts_dir)

    # Find matching file
    candidates = list(scripts_path.glob("*.txt")) if scripts_path.exists() else []
    match = None
    for f in candidates:
        if episode.topic.lower() in f.stem.lower() or f.stem.lower() in episode.topic.lower():
            match = f
            break

    if not match and candidates:
        match = candidates[0]

    if not match:
        raise FileNotFoundError(
            f"No .txt script found in '{scripts_dir}' for topic '{episode.topic}'"
        )

    log.info("import_script.found", path=str(match))
    text = match.read_text(encoding="utf-8")

    # Convert plain text to script.json
    script = _text_to_script(text, episode)
    script_path = work_dir / "script.json"
    script_path.write_text(json.dumps(script, indent=2, ensure_ascii=False), encoding="utf-8")

    # Also write transcript
    (work_dir / "transcript.txt").write_text(text, encoding="utf-8")

    log.info("import_script.complete", script_path=str(script_path))
    return {"script_path": str(script_path)}


def _text_to_script(text: str, episode: Episode) -> dict:
    """Convert plain text manuscript to script.json structure."""
    lines = [l.strip() for l in text.splitlines() if l.strip()]

    # Try to detect title (first non-empty line)
    title = lines[0] if lines else episode.topic

    # Split into roughly 3 acts by line count
    content_lines = lines[1:] if len(lines) > 1 else lines
    act_size = max(1, len(content_lines) // 3)

    acts = []
    act_titles = ["Akt 1", "Akt 2", "Akt 3"]
    ratios = [0.25, 0.48, 0.27]
    total_lines = len(content_lines)

    act_starts = [0]
    act_starts.append(int(total_lines * 0.25))
    act_starts.append(int(total_lines * 0.73))
    act_starts.append(total_lines)

    for i in range(3):
        chunk = content_lines[act_starts[i]:act_starts[i+1]]
        segments = []
        for j, line in enumerate(chunk):
            # Detect speaker: "NAMN: text" or just plain text (narrator)
            m = re.match(r'^([A-ZÅÄÖ][A-ZÅÄÖ ]+):\s*(.+)$', line)
            if m:
                speaker, seg_text = m.group(1).strip(), m.group(2).strip()
            else:
                speaker, seg_text = "Berättare", line

            segments.append({
                "id": f"act{i+1}_seg{j:03d}",
                "type": "speech",
                "speaker": speaker,
                "text": seg_text,
                "background_music": False,
                "song_break": False,
            })

        acts.append({"number": i + 1, "title": act_titles[i], "segments": segments})

    return {
        "episode_id": episode.id,
        "title": title,
        "language": episode.language,
        "acts": acts,
        "music_cues": [],
    }
