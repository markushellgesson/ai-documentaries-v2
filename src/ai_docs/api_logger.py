import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional
import structlog

log = structlog.get_logger()

def log_api_call(
    episode_id: str,
    episodes_dir: str,
    service: str,           # "claude" | "elevenlabs" | "inworld" | "edge_tts"
    operation: str,         # e.g. "tts", "voice_design", "chat"
    status: str,            # "ok" | "error"
    duration_ms: float,
    input_chars: Optional[int] = None,
    output_chars: Optional[int] = None,
    input_tokens: Optional[int] = None,
    output_tokens: Optional[int] = None,
    cost_usd: Optional[float] = None,
    error: Optional[str] = None,
    extra: Optional[dict] = None,
) -> None:
    entry = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "service": service,
        "operation": operation,
        "status": status,
        "duration_ms": round(duration_ms, 1),
    }
    if input_chars is not None:
        entry["input_chars"] = input_chars
    if output_chars is not None:
        entry["output_chars"] = output_chars
    if input_tokens is not None:
        entry["input_tokens"] = input_tokens
    if output_tokens is not None:
        entry["output_tokens"] = output_tokens
    if cost_usd is not None:
        entry["cost_usd"] = round(cost_usd, 6)
    if error:
        entry["error"] = error
    if extra:
        entry.update(extra)

    work_dir = Path(episodes_dir) / episode_id
    work_dir.mkdir(parents=True, exist_ok=True)
    log_path = work_dir / "api_log.jsonl"
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
