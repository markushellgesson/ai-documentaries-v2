"""Integration tests for the full pipeline engine."""
import json
import pytest
import struct
from pathlib import Path
from unittest.mock import AsyncMock, patch, MagicMock
from datetime import datetime


@pytest.fixture
def mock_settings():
    """Mock settings for testing."""
    settings = MagicMock()
    settings.episodes_dir = "/tmp/episodes"
    settings.claude_model = "claude-sonnet-4-6"
    settings.step_model_research = "claude-sonnet-4-6"
    settings.step_model_validation = "claude-sonnet-4-6"
    settings.step_model_voices = "claude-sonnet-4-6"
    settings.step_model_music = "claude-sonnet-4-6"
    settings.narrator_voice_id = "narrator_voice_id"
    settings.char_stability = 0.5
    settings.char_similarity_boost = 0.75
    settings.char_style = 0.0
    settings.research_script = "tools/research_cli.py"
    settings.music_dir = "/tmp/music"
    settings.get_claude_cost = MagicMock(return_value=0.01)
    settings.get_elevenlabs_cost = MagicMock(return_value=0.001)
    settings.get_inworld_cost = MagicMock(return_value=0.001)
    settings.anthropic_api_key = "test-key"
    settings.elevenlabs_api_key = "test-key"
    settings.inworld_api_key = "test-key"
    settings.suno_api_key = None
    return settings


async def test_full_pipeline_elevenlabs(tmp_episode_dir, mock_db, mock_claude, mock_elevenlabs, mock_settings):
    """Full pipeline run with ElevenLabs should complete all steps."""
    from ai_docs.pipeline.engine import PipelineEngine
    from ai_docs.models.episode import Episode, PipelineState
    from ai_docs.audio.stitch import write_wav_pcm

    episode = Episode(
        id="test-full",
        topic="Test Documentary",
        language="sv",
        target_length_minutes=5,
        state=PipelineState.CREATED,
        work_dir=str(tmp_episode_dir),
        tts_provider="elevenlabs",
        elevenlabs_model="eleven_v3",
        include_music=False,
        include_sfx=False,
    )

    await mock_db.create_episode(episode)

    # Point engine to pytest temp dir so it doesn't write to /tmp/episodes on disk
    mock_settings.episodes_dir = str(tmp_episode_dir.parent)

    # Full script JSON reused for validate expand/grammar responses
    _full_script = json.dumps({
        "episode_id": "test-full",
        "title": "Test",
        "language": "sv",
        "acts": [
            {"number": 1, "title": "A1",
             "segments": [{"id": "act1_seg000", "type": "speech", "speaker": "Berättare",
                          "text": "Test text.", "background_music": False, "song_break": False}]},
            {"number": 2, "title": "A2",
             "segments": [{"id": "act2_seg000", "type": "speech", "speaker": "Berättare",
                          "text": "More text.", "background_music": False, "song_break": False}]},
            {"number": 3, "title": "A3",
             "segments": [{"id": "act3_seg000", "type": "speech", "speaker": "Berättare",
                          "text": "Final text.", "background_music": False, "song_break": False}]},
        ],
        "music_cues": [],
    })

    # Mock all Claude responses
    # Order: research(1) + outline(1) + 3 acts(3) + opening_summary(1) + hooks(1)
    #        + validate_expand(1) + validate_grammar(1) + factcheck(1) + cover_image(1)
    claude_responses = [
        # Research queries
        (json.dumps({"queries": ["q1", "q2"]}), 10, 5),
        # Script outline
        (json.dumps({
            "title": "Test", "act_titles": ["A1", "A2", "A3"],
            "characters": [], "act_synopses": ["", "", ""], "music_cues": []
        }), 100, 50),
        # Act 1
        (json.dumps({
            "number": 1, "title": "A1",
            "segments": [{"id": "act1_seg000", "type": "speech", "speaker": "Berättare",
                         "text": "Test text.", "background_music": False, "song_break": False}]
        }), 200, 100),
        # Act 2
        (json.dumps({
            "number": 2, "title": "A2",
            "segments": [{"id": "act2_seg000", "type": "speech", "speaker": "Berättare",
                         "text": "More text.", "background_music": False, "song_break": False}]
        }), 200, 100),
        # Act 3
        (json.dumps({
            "number": 3, "title": "A3",
            "segments": [{"id": "act3_seg000", "type": "speech", "speaker": "Berättare",
                         "text": "Final text.", "background_music": False, "song_break": False}]
        }), 200, 100),
        # Opening summary
        ("Opening summary here.", 20, 10),
        # Hooks
        (json.dumps({"hooks": []}), 50, 25),
        # Validate: _expand_script (word count below threshold — must return full script)
        (_full_script, 300, 150),
        # Validate: _fix_grammar (Swedish grammar pass — must return full script)
        (_full_script, 300, 150),
        # Fact-check
        (json.dumps({"errors": [], "summary": "OK"}), 50, 25),
        # Cover image
        ("A documentary about testing.", 20, 10),
    ]

    mock_claude.chat = AsyncMock(side_effect=claude_responses)

    # Mock research client
    mock_research = AsyncMock()
    mock_research.run = AsyncMock(return_value={"stdout": "Research complete"})

    # Mock music provider
    mock_music = AsyncMock()
    mock_music.generate = AsyncMock(return_value=b"mp3_data")

    with patch("ai_docs.pipeline.engine.get_settings", return_value=mock_settings), \
         patch("ai_docs.pipeline.engine.ClaudeClient", return_value=mock_claude), \
         patch("ai_docs.pipeline.engine.ElevenLabsClient", return_value=mock_elevenlabs), \
         patch("ai_docs.pipeline.engine.ResearchClient", return_value=mock_research), \
         patch("ai_docs.pipeline.engine.get_music_provider", return_value=mock_music), \
         patch("ai_docs.pipeline.engine.analyze_script_voices", return_value=[]), \
         patch("ai_docs.pipeline.engine.VoiceRegistry") as mock_registry, \
         patch("ai_docs.pipeline.engine.direct_script", return_value={}), \
         patch("ai_docs.pipeline.steps.mix.compile_episode", return_value={
             "full": str(tmp_episode_dir / "full.wav"),
             "nomix": str(tmp_episode_dir / "nomix.wav"),
             "clean": str(tmp_episode_dir / "clean.wav")
         }):

        # Mock VoiceRegistry
        mock_reg_instance = AsyncMock()
        mock_reg_instance.assign_all_voices = AsyncMock(return_value={
            "berättare": "narrator_voice_id",
            "narrator": "narrator_voice_id"
        })
        mock_registry.return_value = mock_reg_instance

        # Write empty music_tracks.json for mix step
        (tmp_episode_dir / "music_tracks.json").write_text(json.dumps({"tracks": []}), encoding="utf-8")

        engine = PipelineEngine(db=mock_db, resources_dir="resources")
        result = await engine.run(episode.id, resume=True)

        assert result.state == PipelineState.COMPLETED
        assert result.audio_path is not None


async def test_translate_pipeline_skips_research_validate_factcheck(tmp_episode_dir, mock_db, mock_claude, mock_elevenlabs, mock_settings):
    """Translation episode should skip research, validate, and factcheck steps."""
    from ai_docs.pipeline.engine import PipelineEngine
    from ai_docs.models.episode import Episode, PipelineState
    from ai_docs.audio.stitch import write_wav_pcm

    # Create parent episode with script
    parent_dir = tmp_episode_dir.parent / "parent-episode"
    parent_dir.mkdir()
    parent_script = {
        "episode_id": "parent",
        "title": "Parent Episode",
        "language": "sv",
        "acts": [
            {
                "number": 1, "title": "Act 1",
                "segments": [{"id": "act1_seg000", "type": "speech", "speaker": "Berättare",
                             "text": "Swedish text.", "background_music": False, "song_break": False}]
            },
            {
                "number": 2, "title": "Act 2",
                "segments": [{"id": "act2_seg000", "type": "speech", "speaker": "Berättare",
                             "text": "More Swedish.", "background_music": False, "song_break": False}]
            },
            {
                "number": 3, "title": "Act 3",
                "segments": [{"id": "act3_seg000", "type": "speech", "speaker": "Berättare",
                             "text": "End.", "background_music": False, "song_break": False}]
            }
        ],
        "music_cues": []
    }
    (parent_dir / "script.json").write_text(json.dumps(parent_script, ensure_ascii=False), encoding="utf-8")

    # Create translation episode
    episode = Episode(
        id="test-translation",
        topic="Translated Documentary",
        language="en",
        target_length_minutes=5,
        state=PipelineState.CREATED,
        work_dir=str(tmp_episode_dir),
        tts_provider="elevenlabs",
        is_translation=True,
        parent_episode_id="parent-episode",
        include_music=False,
        include_sfx=False,
    )

    await mock_db.create_episode(episode)

    # Mock settings to point to correct episodes dir
    mock_settings.episodes_dir = str(tmp_episode_dir.parent)

    # Only translation and post-translation responses needed
    claude_responses = [
        # Translation
        (json.dumps({
            "episode_id": "test-translation",
            "title": "Translated Title",
            "language": "en",
            "acts": [
                {
                    "number": 1, "title": "Act 1",
                    "segments": [{"id": "act1_seg000", "type": "speech", "speaker": "Narrator",
                                 "text": "English text.", "background_music": False, "song_break": False}]
                },
                {
                    "number": 2, "title": "Act 2",
                    "segments": [{"id": "act2_seg000", "type": "speech", "speaker": "Narrator",
                                 "text": "More English.", "background_music": False, "song_break": False}]
                },
                {
                    "number": 3, "title": "Act 3",
                    "segments": [{"id": "act3_seg000", "type": "speech", "speaker": "Narrator",
                                 "text": "End.", "background_music": False, "song_break": False}]
                }
            ],
            "music_cues": []
        }), 500, 250),
        # Voice analysis (empty)
        (json.dumps({"voices": []}), 50, 25),
        # Speech direction (empty)
        (json.dumps({"directed": {}}), 50, 25),
        # Cover image
        ("Translated documentary.", 20, 10),
    ]

    mock_claude.chat = AsyncMock(side_effect=claude_responses)

    # Create WAV files
    segments_dir = tmp_episode_dir / "segments"
    segments_dir.mkdir(exist_ok=True)
    silence = struct.pack("<h", 0) * 4410
    for seg_id in ["act1_seg000", "act2_seg000", "act3_seg000"]:
        write_wav_pcm(silence, segments_dir / f"{seg_id}.wav")

    mock_research = AsyncMock()
    mock_music = AsyncMock()

    with patch("ai_docs.pipeline.engine.get_settings", return_value=mock_settings), \
         patch("ai_docs.pipeline.engine.ClaudeClient", return_value=mock_claude), \
         patch("ai_docs.pipeline.engine.ElevenLabsClient", return_value=mock_elevenlabs), \
         patch("ai_docs.pipeline.engine.ResearchClient", return_value=mock_research), \
         patch("ai_docs.pipeline.engine.get_music_provider", return_value=mock_music), \
         patch("ai_docs.pipeline.engine.analyze_script_voices", return_value=[]), \
         patch("ai_docs.pipeline.engine.VoiceRegistry") as mock_registry, \
         patch("ai_docs.pipeline.engine.direct_script", return_value={}), \
         patch("ai_docs.pipeline.steps.mix.compile_episode", return_value={
             "full": str(tmp_episode_dir / "full.wav"),
             "nomix": str(tmp_episode_dir / "nomix.wav"),
             "clean": str(tmp_episode_dir / "clean.wav")
         }):

        mock_reg_instance = AsyncMock()
        mock_reg_instance.assign_all_voices = AsyncMock(return_value={
            "narrator": "narrator_voice_id"
        })
        mock_registry.return_value = mock_reg_instance

        (tmp_episode_dir / "music_tracks.json").write_text(json.dumps({"tracks": []}), encoding="utf-8")

        engine = PipelineEngine(db=mock_db, resources_dir="resources")
        result = await engine.run(episode.id, resume=True)

        # Should complete without running research/validate/factcheck
        assert result.state == PipelineState.COMPLETED
        # Research should NOT have been called
        mock_research.run.assert_not_called()


async def test_resume_from_checkpoint(tmp_episode_dir, mock_db, mock_claude, mock_elevenlabs, mock_settings):
    """Episode starting at VOICES_DONE should resume from TTS step."""
    from ai_docs.pipeline.engine import PipelineEngine
    from ai_docs.models.episode import Episode, PipelineState
    from ai_docs.audio.stitch import write_wav_pcm

    # Use "test-episode-001" to match the conftest tmp_episode_dir name,
    # so the engine's computed work_dir (episodes_dir/episode_id) == tmp_episode_dir
    mock_settings.episodes_dir = str(tmp_episode_dir.parent)

    episode = Episode(
        id="test-episode-001",
        topic="Resume Test",
        language="sv",
        target_length_minutes=5,
        state=PipelineState.VOICES_DONE,  # Start from voices already done
        work_dir=str(tmp_episode_dir),
        tts_provider="elevenlabs",
        include_music=False,
        include_sfx=False,
    )

    await mock_db.create_episode(episode)

    # Write voice assignments (required for TTS)
    (tmp_episode_dir / "voice_assignments.json").write_text(json.dumps({
        "berättare": "narrator_voice_id",
        "narrator": "narrator_voice_id"
    }), encoding="utf-8")

    # Only post-TTS responses needed
    claude_responses = [
        # Cover image
        ("Documentary about resume.", 20, 10),
    ]

    mock_claude.chat = AsyncMock(side_effect=claude_responses)

    # Create WAV files
    segments_dir = tmp_episode_dir / "segments"
    segments_dir.mkdir(exist_ok=True)
    silence = struct.pack("<h", 0) * 4410
    for seg_id in ["act1_seg000", "act1_seg001", "act2_seg000", "act3_seg000"]:
        write_wav_pcm(silence, segments_dir / f"{seg_id}.wav")

    mock_research = AsyncMock()
    mock_music = AsyncMock()

    with patch("ai_docs.pipeline.engine.get_settings", return_value=mock_settings), \
         patch("ai_docs.pipeline.engine.ClaudeClient", return_value=mock_claude), \
         patch("ai_docs.pipeline.engine.ElevenLabsClient", return_value=mock_elevenlabs), \
         patch("ai_docs.pipeline.engine.ResearchClient", return_value=mock_research), \
         patch("ai_docs.pipeline.engine.get_music_provider", return_value=mock_music), \
         patch("ai_docs.pipeline.steps.mix.compile_episode", return_value={
             "full": str(tmp_episode_dir / "full.wav"),
             "nomix": str(tmp_episode_dir / "nomix.wav"),
             "clean": str(tmp_episode_dir / "clean.wav")
         }):

        (tmp_episode_dir / "music_tracks.json").write_text(json.dumps({"tracks": []}), encoding="utf-8")

        engine = PipelineEngine(db=mock_db, resources_dir="resources")
        result = await engine.run(episode.id, resume=True)

        # Should complete without running earlier steps
        assert result.state == PipelineState.COMPLETED
        # Research should NOT have been called
        mock_research.run.assert_not_called()
        # Script generation should NOT have been called (no script outline response)
        assert mock_claude.chat.call_count == 1  # Only cover image
