"""Research client — subprocess wrapper around research toolkit."""

import asyncio
import subprocess
from pathlib import Path
import structlog

log = structlog.get_logger()


class ResearchClient:
    """Client for running research_cli.py as a subprocess."""

    def __init__(self, script_path: str):
        """
        Initialize research client.

        Args:
            script_path: Absolute path to research_cli.py (supports ~ expansion)
        """
        # Resolve ~ in path
        self.script_path = str(Path(script_path).expanduser())

    async def run(
        self,
        query: str,
        mode: str = "hybrid",
        output_dir: str = "",
        max_queries: int = 5,
    ) -> dict:
        """
        Run research_cli.py as subprocess.

        Args:
            query: Research query
            mode: Research mode ("hybrid" | "local-summary" | "search-only")
            output_dir: Directory to write output files
            max_queries: Maximum number of search queries

        Returns:
            dict with keys: stdout (str), stderr (str), returncode (int)

        Raises:
            RuntimeError: If research_cli.py exits with non-zero code
        """
        cmd = [
            "python",
            self.script_path,
            "-q",
            query,
            "-m",
            mode,
        ]
        if output_dir:
            cmd += ["-o", output_dir]

        log.info("research.start", query=query, mode=mode)

        result = await asyncio.to_thread(
            subprocess.run,
            cmd,
            capture_output=True,
            text=True,
            timeout=300,
        )

        if result.returncode != 0:
            log.error(
                "research.failed",
                returncode=result.returncode,
                stderr=result.stderr[:500],
            )
            raise RuntimeError(
                f"research_cli.py failed (exit {result.returncode}): {result.stderr[:500]}"
            )

        log.info("research.done", returncode=result.returncode)

        # Return output — research_cli.py writes files to output_dir
        # Return paths for the pipeline to read
        return {
            "stdout": result.stdout,
            "stderr": result.stderr,
            "returncode": result.returncode,
        }
