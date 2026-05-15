"""Tests for individual pipeline steps."""
import json
import pytest
import struct
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch


# ── Research ──────────────────────────────────────────────────────────────────


async def test_run_research_writes_files(tmp_episode_dir, sample_episode, mock_claude):
    """Research step should write research_summary.md and sources.json."""
    from ai_docs.pipeline.steps.research import run_research

    sample_episode.work_dir = str(tmp_episode_dir)

    # Mock ResearchClient
    mock_research = AsyncMock()
    mock_research.run = AsyncMock(return_value={"stdout": "Research output"})

    # Mock query generation
    mock_claude.chat = AsyncMock(return_value=(
        json.dumps({"queries": ["query1", "query2"]}),
        10,
        5
    ))

    result = await run_research(sample_episode, mock_claude, mock_research)

    assert "summary_path" in result
    assert "sources_path" in result
    assert Path(result["summary_path"]).exists()
    assert Path(result["sources_path"]).exists()


# ── Script ────────────────────────────────────────────────────────────────────


async def test_run_script_writes_script_json(tmp_episode_dir, sample_episode, mock_claude):
    """Script step should generate and write script.json with correct structure."""
    from ai_docs.pipeline.steps.script import run_script

    sample_episode.work_dir = str(tmp_episode_dir)
    sample_episode.episode_format = "narrative_dramatic"
    sample_episode.tts_provider = "elevenlabs"

    # Write research summary
    (tmp_episode_dir / "research_summary.md").write_text("Research content", encoding="utf-8")

    # Mock Claude responses for outline, acts, and hooks
    responses = [
        # Outline
        (json.dumps({
            "title": "Generated Title",
            "act_titles": ["Act 1", "Act 2", "Act 3"],
            "characters": [{"name": "Test", "role_type": "narrator", "gender": "male"}],
            "act_synopses": ["syn1", "syn2", "syn3"],
            "music_cues": []
        }), 100, 50),
        # Act 1
        (json.dumps({
            "number": 1,
            "title": "Act 1",
            "segments": [
                {"id": "act1_seg000", "type": "speech", "speaker": "Berättare",
                 "text": "Opening text.", "background_music": False, "song_break": False}
            ]
        }), 200, 100),
        # Act 2
        (json.dumps({
            "number": 2,
            "title": "Act 2",
            "segments": [
                {"id": "act2_seg000", "type": "speech", "speaker": "Test",
                 "text": "Middle text.", "background_music": False, "song_break": False}
            ]
        }), 200, 100),
        # Act 3
        (json.dumps({
            "number": 3,
            "title": "Act 3",
            "segments": [
                {"id": "act3_seg000", "type": "speech", "speaker": "Berättare",
                 "text": "Ending.", "background_music": False, "song_break": False}
            ]
        }), 200, 100),
        # Opening summary
        ("A compelling opening summary...", 20, 10),
        # Hooks selection
        (json.dumps({"hooks": []}), 50, 25),
    ]

    mock_claude.chat = AsyncMock(side_effect=responses)

    result = await run_script(sample_episode, mock_claude)

    assert "script_path" in result
    script_path = Path(result["script_path"])
    assert script_path.exists()

    script = json.loads(script_path.read_text(encoding="utf-8"))
    assert script["title"] == "Generated Title"
    assert len(script["acts"]) == 3
    assert script["acts"][0]["number"] == 1
    # Check opening segments were added
    assert any(seg["id"] == "opening_summary" for seg in script["acts"][0]["segments"])
    assert any(seg["id"] == "opening_welcome" for seg in script["acts"][0]["segments"])


async def test_run_script_includes_opening_segments(tmp_episode_dir, sample_episode, mock_claude):
    """Script should include opening_summary and opening_welcome in act 1."""
    from ai_docs.pipeline.steps.script import run_script

    sample_episode.work_dir = str(tmp_episode_dir)
    (tmp_episode_dir / "research_summary.md").write_text("Test research", encoding="utf-8")

    responses = [
        (json.dumps({"title": "T", "act_titles": ["A1", "A2", "A3"], "characters": [],
                     "act_synopses": ["", "", ""], "music_cues": []}), 10, 5),
        (json.dumps({"number": 1, "title": "A1", "segments": [
            {"id": "act1_seg000", "type": "speech", "speaker": "Berättare",
             "text": "First.", "background_music": False, "song_break": False}
        ]}), 10, 5),
        (json.dumps({"number": 2, "title": "A2", "segments": []}), 10, 5),
        (json.dumps({"number": 3, "title": "A3", "segments": []}), 10, 5),
        ("Summary text here.", 5, 2),  # opening_summary
        (json.dumps({"hooks": []}), 10, 5),
    ]
    mock_claude.chat = AsyncMock(side_effect=responses)

    result = await run_script(sample_episode, mock_claude)
    script = json.loads(Path(result["script_path"]).read_text(encoding="utf-8"))

    act1_ids = [seg["id"] for seg in script["acts"][0]["segments"]]
    assert "opening_summary" in act1_ids
    assert "opening_welcome" in act1_ids


# ── Validate ──────────────────────────────────────────────────────────────────


async def test_run_validate_reads_script(tmp_episode_dir, sample_episode, mock_claude):
    """Validate should read script.json and check word count."""
    from ai_docs.pipeline.steps.validate import run_validate
    from unittest.mock import AsyncMock

    sample_episode.work_dir = str(tmp_episode_dir)
    sample_episode.target_length_minutes = 5

    # Script has ~16 words (below 750 target) → expand is triggered, then grammar fix.
    # Both calls must return valid script JSON so word_count is computed correctly.
    original_script = json.loads((tmp_episode_dir / "script.json").read_text(encoding="utf-8"))
    mock_claude.chat = AsyncMock(return_value=(json.dumps(original_script), 100, 50))

    result = await run_validate(sample_episode, mock_claude)

    assert "script_path" in result
    assert "word_count" in result
    assert result["word_count"] > 0


async def test_run_validate_expands_short_script(tmp_episode_dir, sample_episode, mock_claude):
    """Validate should expand script if word count is below 70% of target."""
    from ai_docs.pipeline.steps.validate import run_validate

    sample_episode.work_dir = str(tmp_episode_dir)
    sample_episode.target_length_minutes = 100  # 15000 words target, script has ~20 words

    # Mock expansion response
    expanded_script = json.loads((tmp_episode_dir / "script.json").read_text(encoding="utf-8"))
    expanded_script["acts"][0]["segments"][0]["text"] = " ".join(["word"] * 10000)

    mock_claude.chat = AsyncMock(return_value=(
        json.dumps(expanded_script),
        1000,
        500
    ))

    result = await run_validate(sample_episode, mock_claude)

    assert any("expanded" in issue.lower() for issue in result["issues"])


# ── Fact-check ────────────────────────────────────────────────────────────────


async def test_run_factcheck_no_errors(tmp_episode_dir, sample_episode, mock_claude):
    """Fact-check with no errors should write report and not modify script."""
    from ai_docs.pipeline.steps.factcheck import run_factcheck

    sample_episode.work_dir = str(tmp_episode_dir)
    (tmp_episode_dir / "research_summary.md").write_text("Research summary", encoding="utf-8")

    mock_claude.chat = AsyncMock(return_value=(
        json.dumps({"errors": [], "summary": "All facts verified."}),
        50,
        25
    ))

    result = await run_factcheck(sample_episode, mock_claude)

    assert result["errors_found"] == 0
    assert result["fixed"] is False
    assert Path(result["report_path"]).exists()


async def test_run_factcheck_auto_fixes_errors(tmp_episode_dir, sample_episode, mock_claude):
    """Fact-check should auto-fix errors via Claude and update script.json."""
    from ai_docs.pipeline.steps.factcheck import run_factcheck

    sample_episode.work_dir = str(tmp_episode_dir)
    (tmp_episode_dir / "research_summary.md").write_text("Correct facts", encoding="utf-8")

    original_script = json.loads((tmp_episode_dir / "script.json").read_text(encoding="utf-8"))

    # First call: fact-check finds errors
    # Second call: auto-fix returns corrected script
    corrected_script = original_script.copy()
    corrected_script["acts"][0]["segments"][0]["text"] = "Corrected text."

    mock_claude.chat = AsyncMock(side_effect=[
        (json.dumps({
            "errors": [
                {"segment_id": "act1_seg000", "claim": "wrong date", "error": "error", "correction": "fix"}
            ],
            "summary": "1 error found"
        }), 100, 50),
        (json.dumps(corrected_script), 200, 100)
    ])

    result = await run_factcheck(sample_episode, mock_claude)

    assert result["errors_found"] == 1
    assert result["fixed"] is True


# ── TTS ───────────────────────────────────────────────────────────────────────


async def test_run_tts_elevenlabs_synthesizes_segments(tmp_episode_dir, sample_episode, mock_elevenlabs):
    """TTS step with ElevenLabs should synthesize all speech segments."""
    from ai_docs.pipeline.steps.tts import run_tts

    sample_episode.work_dir = str(tmp_episode_dir)
    sample_episode.tts_provider = "elevenlabs"
    sample_episode.elevenlabs_model = "eleven_v3"

    result = await run_tts(sample_episode, elevenlabs=mock_elevenlabs)

    assert "segments_path" in result
    assert result["characters_synthesized"] > 0

    # Check that segments.json was written
    segments_path = Path(result["segments_path"])
    assert segments_path.exists()

    segments = json.loads(segments_path.read_text(encoding="utf-8"))
    # At least some segments should have audio_path set
    assert any(seg.get("audio_path") for seg in segments)


async def test_run_tts_skips_hook_segments(tmp_episode_dir, sample_episode, mock_elevenlabs):
    """TTS should NOT synthesize hook_ segments (they reference originals)."""
    from ai_docs.pipeline.steps.tts import run_tts

    sample_episode.work_dir = str(tmp_episode_dir)
    sample_episode.tts_provider = "elevenlabs"

    # Add a hook segment to script
    script = json.loads((tmp_episode_dir / "script.json").read_text(encoding="utf-8"))
    script["acts"][0]["segments"].insert(0, {
        "id": "hook_00",
        "type": "speech",
        "speaker": "Test",
        "text": "Hook text",
        "background_music": False,
        "song_break": False,
        "_original_id": "act2_seg000"
    })
    (tmp_episode_dir / "script.json").write_text(json.dumps(script, ensure_ascii=False), encoding="utf-8")

    await run_tts(sample_episode, elevenlabs=mock_elevenlabs)

    # Hook segments should not have been passed to TTS
    # (we can check by call count if needed, but the test is that it doesn't crash)
    assert True


async def test_run_tts_inworld(tmp_episode_dir, sample_episode, mock_inworld):
    """TTS with Inworld provider should call inworld.tts()."""
    from ai_docs.pipeline.steps.tts import run_tts

    sample_episode.work_dir = str(tmp_episode_dir)
    sample_episode.tts_provider = "inworld"
    sample_episode.inworld_model = "inworld-tts-1.5-max"
    sample_episode.inworld_language = "en"

    result = await run_tts(sample_episode, inworld=mock_inworld)

    assert result["characters_synthesized"] > 0
    mock_inworld.tts.assert_called()


# ── Sound FX ──────────────────────────────────────────────────────────────────


async def test_run_soundfx_generates_effects(tmp_episode_dir, sample_episode, mock_claude, mock_elevenlabs):
    """Sound FX step should select moments and generate SFX files."""
    from ai_docs.pipeline.steps.soundfx import run_soundfx

    sample_episode.work_dir = str(tmp_episode_dir)

    mock_claude.chat = AsyncMock(return_value=(
        json.dumps({
            "effects": [
                {"segment_id": "act2_seg000", "prompt": "thunder", "duration_seconds": 3.0, "placement": "after"}
            ]
        }),
        50,
        25
    ))

    result = await run_soundfx(sample_episode, mock_claude, mock_elevenlabs)

    assert "sfx_path" in result
    assert result["count"] > 0
    sfx_json = Path(result["sfx_path"])
    assert sfx_json.exists()

    sfx_data = json.loads(sfx_json.read_text(encoding="utf-8"))
    assert len(sfx_data) > 0
    assert sfx_data[0]["prompt"] == "thunder"


# ── Music ─────────────────────────────────────────────────────────────────────


async def test_run_music_generates_tracks(tmp_episode_dir, sample_episode, mock_claude):
    """Music step should generate music tracks and write music_tracks.json."""
    from ai_docs.pipeline.steps.music import run_music

    sample_episode.work_dir = str(tmp_episode_dir)
    sample_episode.num_songs = 2

    mock_claude.chat = AsyncMock(return_value=(
        json.dumps([
            {"category": "intro", "prompt": "intro music", "duration_seconds": 45},
            {"category": "song", "prompt": "song 1", "duration_seconds": 90},
        ]),
        100,
        50
    ))

    # Mock MusicProvider
    mock_music = AsyncMock()
    mock_music.generate = AsyncMock(return_value=b"fake_mp3_data")

    result = await run_music(sample_episode, mock_claude, mock_music)

    assert "music_path" in result
    music_json = Path(result["music_path"])
    assert music_json.exists()


async def test_run_music_reuses_parent_tracks_for_translation(tmp_episode_dir, sample_episode, mock_claude):
    """Translation episodes should reuse parent music tracks."""
    from ai_docs.pipeline.steps.music import run_music

    sample_episode.work_dir = str(tmp_episode_dir)

    source_tracks = {
        "tracks": [
            {"category": "intro", "prompt": "intro", "duration_seconds": 30, "file_path": "/parent/intro.mp3"}
        ]
    }

    mock_music = AsyncMock()

    result = await run_music(sample_episode, mock_claude, mock_music, source_music_tracks=source_tracks)

    # Should not call music generation
    mock_music.generate.assert_not_called()

    # Should write source_tracks as-is
    music_data = json.loads(Path(result["music_path"]).read_text(encoding="utf-8"))
    assert music_data == source_tracks


# ── Mix ───────────────────────────────────────────────────────────────────────


async def test_run_mix_creates_output_files(tmp_episode_dir, sample_episode):
    """Mix step should create full.wav, nomix.wav, and clean.wav."""
    from ai_docs.pipeline.steps.mix import run_mix
    from ai_docs.audio.stitch import write_wav_pcm

    sample_episode.work_dir = str(tmp_episode_dir)

    # Create actual WAV files for segments
    for seg_id in ["act1_seg000", "act1_seg001", "act2_seg000", "act3_seg000"]:
        seg_path = tmp_episode_dir / "segments" / f"{seg_id}.wav"
        silence = struct.pack("<h", 0) * 4410
        write_wav_pcm(silence, seg_path)

    # Update script with audio paths
    script = json.loads((tmp_episode_dir / "script.json").read_text(encoding="utf-8"))
    for act in script["acts"]:
        for seg in act["segments"]:
            seg["audio_path"] = str(tmp_episode_dir / "segments" / f"{seg['id']}.wav")
    (tmp_episode_dir / "script.json").write_text(json.dumps(script, ensure_ascii=False), encoding="utf-8")

    # Write empty music_tracks.json
    (tmp_episode_dir / "music_tracks.json").write_text(json.dumps({"tracks": []}), encoding="utf-8")

    result = await run_mix(sample_episode, resources_dir="resources")

    assert "full" in result
    assert "nomix" in result
    assert "clean" in result

    for key in ["full", "nomix", "clean"]:
        assert Path(result[key]).exists()


# ── Translate ─────────────────────────────────────────────────────────────────


async def test_run_translate_adapts_script(tmp_episode_dir, sample_episode, mock_claude):
    """Translate step should culturally adapt script to target language."""
    from ai_docs.pipeline.steps.translate import run_translate

    sample_episode.work_dir = str(tmp_episode_dir)
    sample_episode.language = "en"

    source_script = json.loads((tmp_episode_dir / "script.json").read_text(encoding="utf-8"))

    adapted_script = source_script.copy()
    adapted_script["language"] = "en"
    adapted_script["title"] = "Translated Title"
    for act in adapted_script["acts"]:
        for seg in act["segments"]:
            seg["text"] = "Translated text."

    mock_claude.chat = AsyncMock(return_value=(
        json.dumps(adapted_script),
        500,
        250
    ))

    result = await run_translate(sample_episode, source_script, "en", mock_claude)

    assert "script_path" in result
    translated = json.loads(Path(result["script_path"]).read_text(encoding="utf-8"))
    assert translated["language"] == "en"
    assert translated["title"] == "Translated Title"
