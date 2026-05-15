"""AI topic suggestions for new episodes."""
import json
import re
from ..clients.claude import ClaudeClient

async def suggest_topics(claude: ClaudeClient, count: int = 8, language: str = "sv") -> list[str]:
    """Return a list of suggested documentary topics."""
    system = """You are a documentary podcast producer generating topic ideas.
Topics should be: dramatic, historically significant, have human stories, be suitable for audio.
Mix: historical events, crimes, disasters, scientific discoveries, social movements, mysteries.
Respond with JSON: {"topics": ["Topic 1", "Topic 2", ...]}"""

    content, _, _ = await claude.chat(
        system=system,
        messages=[{"role": "user", "content": f"Suggest {count} compelling documentary topics. Language context: {language}"}],
        max_tokens=500,
    )
    try:
        m = re.search(r'\{.*\}', content, re.DOTALL)
        if m:
            return json.loads(m.group()).get("topics", [])
    except Exception:
        pass
    return []
