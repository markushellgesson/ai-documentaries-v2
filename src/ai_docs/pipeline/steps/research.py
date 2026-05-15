"""Pipeline step 1: Research via research_cli.py subprocess."""

import json
import re
from pathlib import Path
import structlog

from ...models.episode import Episode
from ...clients.claude import ClaudeClient
from ...clients.research import ResearchClient

log = structlog.get_logger()


async def run_research(
    episode: Episode,
    claude: ClaudeClient,
    research: ResearchClient,
) -> dict:
    """
    Generate search queries, run research_cli.py, save results.

    Args:
        episode: Episode object with topic and language
        claude: Claude API client for query generation
        research: Research client wrapper for research_cli.py

    Returns:
        dict with keys: summary_path (str), sources_path (str)
    """
    work_dir = Path(episode.work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)

    # Step 1: Generate 5 aspect-based queries with Claude
    queries = await _generate_queries(episode.topic, episode.language, claude)
    log.info("research.queries_generated", count=len(queries), topic=episode.topic)

    # Step 2: Run research with hybrid mode
    # Primary query is the full topic
    primary_query = episode.topic

    result = await research.run(
        query=primary_query,
        mode="hybrid",
        output_dir=str(work_dir),
    )

    # The research_cli.py writes files to output_dir
    # Look for research_summary.md and sources.json
    summary_path = work_dir / "research_summary.md"
    sources_path = work_dir / "sources.json"

    if not summary_path.exists():
        # Write whatever came from stdout as the summary
        summary_path.write_text(
            result.get("stdout", "Research completed but no summary file was generated."),
            encoding="utf-8",
        )

    if not sources_path.exists():
        sources_path.write_text("[]", encoding="utf-8")

    log.info("research.complete", summary=str(summary_path), sources=str(sources_path))
    return {"summary_path": str(summary_path), "sources_path": str(sources_path)}


async def _generate_queries(topic: str, language: str, claude: ClaudeClient) -> list[str]:
    """Generate 5 aspect-based search queries for a topic."""
    system = """Generate 5 search queries for researching a documentary topic.
Aspects: facts/timeline, key people, context (political/social/cultural), controversies/aftermath, human stories.
Search language: base on WHERE the event happened (e.g. Chernobyl → Ukrainian/Russian + English).
Always include English queries.
Respond with JSON: {"queries": ["query1", "query2", ...]}"""

    messages = [{"role": "user", "content": f"Topic: {topic}\nLanguage context: {language}"}]
    content, _, _ = await claude.chat(system=system, messages=messages, max_tokens=500)

    try:
        m = re.search(r'\{.*\}', content, re.DOTALL)
        if m:
            data = json.loads(m.group())
            return data.get("queries", [topic])
    except Exception:
        pass

    return [topic]
