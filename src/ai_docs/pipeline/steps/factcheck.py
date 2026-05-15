"""Pipeline step 4: Fact-check script against research summary. Auto-fix if errors found."""
import asyncio
import json
import re
from pathlib import Path
import structlog
from ...models.episode import Episode
from ...clients.claude import ClaudeClient

log = structlog.get_logger()


async def run_factcheck(episode: Episode, claude: ClaudeClient) -> dict:
    """
    Compare script facts against research_summary.md.
    Flags both contradictions AND specific claims not covered by the research.
    If errors found: auto-fix via targeted corrections (not full script rewrite).
    Always writes factcheck_report.md.
    Returns {"report_path": str, "fixed": bool, "errors_found": int}
    """
    work_dir = Path(episode.work_dir)
    script_path = work_dir / "script.json"
    research_path = work_dir / "research_summary.md"
    report_path = work_dir / "factcheck_report.md"

    if not script_path.exists():
        raise FileNotFoundError(f"script.json not found in {episode.work_dir}")

    script = json.loads(script_path.read_text(encoding="utf-8"))
    research = research_path.read_text(encoding="utf-8") if research_path.exists() else ""

    system = """You are a fact-checker for a documentary podcast.
Your job is to ensure every specific factual claim in the script is accurate and verifiable.

WHAT TO FLAG — use these two categories:
1. "contradicted": The research explicitly states something different (wrong date, name, number, place, event)
2. "unverified": A specific factual claim (date, number, name, statistic, quote) that does NOT appear in the research and cannot be verified from it — this could be a hallucination

WHAT NOT TO FLAG:
- Dramatized scenes, emotional descriptions, atmosphere, pacing language
- General statements that are common knowledge and not disputed by the research
- Things that are clearly framed as speculation or opinion in the script

Be strict: if a specific number, date, or name appears in the script but not in the research, flag it as unverified.

Respond with JSON:
{
  "errors": [
    {
      "segment_id": "...",
      "claim": "the exact claim from the script",
      "type": "contradicted|unverified",
      "error": "what is wrong or why it cannot be verified",
      "correction": "the correct information (for contradicted), or 'Remove or verify: [suggestion]' (for unverified)"
    }
  ],
  "summary": "Brief summary of findings"
}"""

    segments_text = []
    for act in script.get("acts", []):
        for seg in act.get("segments", []):
            if seg.get("text"):
                segments_text.append(f"[{seg['id']}] {seg.get('speaker', '')}: {seg['text']}")

    user_content = f"""RESEARCH SUMMARY:
{research[:12000]}

SCRIPT SEGMENTS:
{chr(10).join(segments_text[:80])}"""

    content, _, _ = await claude.chat(
        system=system,
        messages=[{"role": "user", "content": user_content}],
        max_tokens=4000,
    )

    errors = []
    summary = "Fact check completed."
    try:
        m = re.search(r'\{.*\}', content, re.DOTALL)
        if m:
            result = json.loads(m.group())
            errors = result.get("errors", [])
            summary = result.get("summary", summary)
    except Exception as e:
        log.error("factcheck.parse_failed", error=str(e))
        (work_dir / "factcheck_raw.txt").write_text(content, encoding="utf-8")
        raise

    report_lines = [
        f"# Faktakontrollrapport\n",
        f"**Sammanfattning:** {summary}\n",
        f"**Fel hittade:** {len(errors)}\n",
    ]
    for err in errors:
        report_lines.append(f"\n## [{err.get('type','?').upper()}] {err.get('segment_id', 'unknown')}")
        report_lines.append(f"- **Påstående:** {err.get('claim', '')}")
        report_lines.append(f"- **Problem:** {err.get('error', '')}")
        report_lines.append(f"- **Korrigering:** {err.get('correction', '')}")
    report_path.write_text("\n".join(report_lines), encoding="utf-8")

    fixed = False
    if errors:
        log.warning("fact_check_issues_found", summary="\n".join(report_lines[:10]))
        log.info("fact_check_auto_fixing")
        fixed = await _auto_fix(script, errors, script_path, claude)
        if fixed:
            log.info("factcheck.fixed")
        else:
            log.warning("factcheck.fix_failed", count=len(errors))

    return {"report_path": str(report_path), "fixed": fixed, "errors_found": len(errors)}


async def _auto_fix(script: dict, errors: list, script_path: Path, claude: ClaudeClient) -> bool:
    """
    Fix each error with a targeted Claude call on the affected segment + neighbors.
    - "contradicted": rewrite with correct information
    - "unverified": rewrite to remove or soften the unverifiable claim
    Neighboring segments are passed as context so the rewrite fits naturally.
    Returns True if at least one fix was applied.
    """
    flat: list[dict] = [seg for act in script.get("acts", []) for seg in act.get("segments", [])]
    seg_positions: dict[str, int] = {seg["id"]: i for i, seg in enumerate(flat) if seg.get("id")}

    # Build all the context blocks and instructions first (no awaits)
    tasks = []
    task_metadata = []

    for err in errors:
        seg_id = err.get("segment_id")
        if seg_id not in seg_positions:
            continue

        idx = seg_positions[seg_id]
        seg = flat[idx]
        original_text = seg.get("text", "")
        err_type = err.get("type", "")
        claim = err.get("claim", "")
        correction = err.get("correction", "")

        # Build neighbor context (prev + next segment)
        context_parts = []
        if idx > 0 and flat[idx - 1].get("text"):
            prev = flat[idx - 1]
            context_parts.append(f"[Previous — {prev.get('speaker', '')}]: {prev['text']}")
        context_parts.append(f"[THIS SEGMENT — {seg.get('speaker', '')}]: {original_text}")
        if idx < len(flat) - 1 and flat[idx + 1].get("text"):
            nxt = flat[idx + 1]
            context_parts.append(f"[Next — {nxt.get('speaker', '')}]: {nxt['text']}")
        context_block = "\n".join(context_parts)

        if err_type == "contradicted":
            instruction = (
                f"The claim \"{claim}\" is factually wrong.\n"
                f"Correct information: {correction}\n"
                f"Rewrite THIS SEGMENT to use the correct information. "
                f"It must flow naturally with the surrounding segments."
            )
        elif err_type == "unverified":
            instruction = (
                f"The claim \"{claim}\" cannot be verified from the research.\n"
                f"Rewrite THIS SEGMENT to remove or soften this specific claim "
                f"(use general language or omit the claim). "
                f"It must flow naturally with the surrounding segments."
            )
        else:
            continue

        # Create coroutine for this fix
        tasks.append(claude.chat(
            system="You are editing a single segment of a documentary podcast script.",
            messages=[{"role": "user", "content": (
                f"{instruction}\n\n"
                f"Context:\n{context_block}\n\n"
                f"IMPORTANT: Return ONLY the actual new text content as plain text. "
                f"Do NOT include any prefix like '[THIS SEGMENT]', '[Previous]', or '[Next]'. "
                f"Do NOT include the speaker name. Do NOT include quotes around the response. "
                f"Just the rewritten sentence(s)."
            )}],
            max_tokens=500,
        ))
        task_metadata.append({"seg_id": seg_id, "seg": seg, "err_type": err_type})

    # Run all Claude calls in parallel
    results = await asyncio.gather(*tasks, return_exceptions=True)

    # Apply results
    applied = 0
    for result, metadata in zip(results, task_metadata):
        seg_id = metadata["seg_id"]
        seg = metadata["seg"]
        err_type = metadata["err_type"]

        if isinstance(result, Exception):
            log.warning("factcheck.fix_segment_failed", segment_id=seg_id, error=str(result))
            continue

        rewritten, _, _ = result
        rewritten = rewritten.strip().strip('"').strip("'")

        # Remove context prefix that Claude sometimes echoes back
        rewritten = re.sub(r'^\s*\[(?:THIS SEGMENT|Previous|Next)[^\]]*\]\s*:\s*', '', rewritten, flags=re.IGNORECASE).strip()

        # Remove speaker name prefix if it matches this segment's speaker
        speaker = seg.get('speaker', '').strip()
        if speaker and rewritten.lower().startswith(speaker.lower() + ':'):
            rewritten = rewritten[len(speaker)+1:].strip()

        # Also handle narrator/berättare prefix regardless
        rewritten = re.sub(r'^\s*(?:berättare|narrator)\s*:\s*', '', rewritten, flags=re.IGNORECASE).strip()

        if rewritten:
            seg["text"] = rewritten
            applied += 1
            log.info("factcheck.segment_fixed", segment_id=seg_id, type=err_type)

    if applied:
        script_path.write_text(json.dumps(script, indent=2, ensure_ascii=False), encoding="utf-8")

    return applied > 0
