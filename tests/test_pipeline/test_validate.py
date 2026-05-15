"""Tests for pipeline validate step."""
import json
import pytest
from unittest.mock import AsyncMock, MagicMock
from pathlib import Path


@pytest.mark.asyncio
async def test_validate_word_count(tmp_work_dir, sample_episode, sample_script):
    sample_episode.work_dir = str(tmp_work_dir)
    script_path = tmp_work_dir / "script.json"
    script_path.write_text(json.dumps(sample_script), encoding="utf-8")

    from ai_docs.pipeline.steps.validate import _count_words
    count = _count_words(sample_script)
    assert count > 0


@pytest.mark.asyncio
async def test_validate_structure(sample_script):
    acts = sample_script["acts"]
    assert len(acts) == 3
    speakers = {
        seg["speaker"].lower()
        for act in acts for seg in act["segments"]
    }
    assert any(s in ("berättare", "narrator") for s in speakers)
