import json
import aiosqlite
import structlog
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, List
from .models.episode import Episode, PipelineState

log = structlog.get_logger()

CREATE_EPISODES = """
CREATE TABLE IF NOT EXISTS episodes (
    id TEXT PRIMARY KEY,
    episode_number INTEGER DEFAULT 0,
    topic TEXT NOT NULL,
    language TEXT DEFAULT 'sv',
    target_length_minutes INTEGER DEFAULT 15,
    state TEXT DEFAULT 'created',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    completed_at TEXT,
    error_message TEXT,
    work_dir TEXT DEFAULT '',
    research_path TEXT,
    script_path TEXT,
    audio_path TEXT,
    transcript_path TEXT,
    sources_path TEXT,
    metadata_path TEXT,
    shownotes_path TEXT,
    cost_claude_usd REAL DEFAULT 0.0,
    cost_elevenlabs_usd REAL DEFAULT 0.0,
    cost_inworld_usd REAL DEFAULT 0.0,
    cost_research_usd REAL DEFAULT 0.0,
    cost_music_usd REAL DEFAULT 0.0,
    total_cost_usd REAL DEFAULT 0.0,
    claude_input_tokens INTEGER DEFAULT 0,
    claude_output_tokens INTEGER DEFAULT 0,
    elevenlabs_characters INTEGER DEFAULT 0,
    run_mode TEXT DEFAULT 'auto',
    include_music INTEGER DEFAULT 1,
    include_sfx INTEGER DEFAULT 1,
    include_songs INTEGER DEFAULT 1,
    num_songs INTEGER,
    episode_format TEXT DEFAULT 'narrative_dramatic',
    chat_context TEXT,
    imported_script INTEGER DEFAULT 0,
    tts_provider TEXT DEFAULT 'elevenlabs',
    elevenlabs_model TEXT DEFAULT 'eleven_v3',
    inworld_model TEXT DEFAULT 'inworld-tts-1.5-max',
    inworld_language TEXT DEFAULT 'en',
    is_translation INTEGER DEFAULT 0,
    parent_episode_id TEXT
)
"""

CREATE_VOICE_ASSIGNMENTS = """
CREATE TABLE IF NOT EXISTS voice_assignments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    episode_id TEXT NOT NULL,
    character_name TEXT NOT NULL,
    voice_id TEXT NOT NULL,
    provider TEXT NOT NULL,
    UNIQUE(episode_id, character_name)
)
"""

CREATE_FEEDBACK = """
CREATE TABLE IF NOT EXISTS feedback (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    episode_id TEXT,
    content TEXT NOT NULL,
    status TEXT DEFAULT 'open',
    created_at TEXT NOT NULL
)
"""

CREATE_PIPELINE_STEPS = """
CREATE TABLE IF NOT EXISTS pipeline_steps (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    episode_id TEXT NOT NULL,
    step TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'running',
    started_at TEXT NOT NULL,
    completed_at TEXT,
    duration_seconds REAL,
    message TEXT,
    cost_claude_usd REAL DEFAULT 0.0,
    cost_elevenlabs_usd REAL DEFAULT 0.0,
    cost_inworld_usd REAL DEFAULT 0.0,
    cost_music_usd REAL DEFAULT 0.0
)
"""

CREATE_MUSIC_TRACKS = """
CREATE TABLE IF NOT EXISTS music_tracks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    episode_id TEXT NOT NULL,
    track_index INTEGER NOT NULL,
    category TEXT NOT NULL,
    prompt TEXT NOT NULL,
    duration_seconds REAL,
    file_path TEXT,
    UNIQUE(episode_id, track_index)
)
"""

CREATE_SOUND_EFFECTS = """
CREATE TABLE IF NOT EXISTS sound_effects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    episode_id TEXT NOT NULL,
    sfx_index INTEGER NOT NULL,
    sfx_id TEXT,
    segment_id TEXT,
    prompt TEXT NOT NULL,
    placement TEXT,
    duration_seconds REAL,
    file_path TEXT,
    UNIQUE(episode_id, sfx_index)
)
"""


def _row_to_episode(row: dict) -> Episode:
    data = dict(row)
    for bool_field in ("include_music", "include_sfx", "include_songs", "imported_script", "is_translation"):
        if data.get(bool_field) is not None:
            data[bool_field] = bool(data[bool_field])
    # Coerce NULL float fields from pre-migration rows to their defaults
    for float_field in ("cost_claude_usd", "cost_elevenlabs_usd", "cost_inworld_usd",
                        "cost_research_usd", "cost_music_usd", "total_cost_usd"):
        if data.get(float_field) is None:
            data[float_field] = 0.0
    # Deserialize JSON fields
    if data.get("step_timings"):
        try:
            data["step_timings"] = json.loads(data["step_timings"])
        except Exception as e:
            log.warning("db.step_timings_deserialize_failed", error=str(e), raw=str(data.get("step_timings"))[:200])
            data["step_timings"] = {}
    else:
        data["step_timings"] = {}
    return Episode(**data)


class Database:
    def __init__(self, db_path: str):
        self.db_path = db_path

    async def init(self) -> None:
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            await db.execute(CREATE_EPISODES)
            await db.execute(CREATE_VOICE_ASSIGNMENTS)
            await db.execute(CREATE_FEEDBACK)
            await db.execute(CREATE_PIPELINE_STEPS)
            await db.execute(CREATE_MUSIC_TRACKS)
            await db.execute(CREATE_SOUND_EFFECTS)
            # Migrate existing databases — add columns added after initial schema
            for col_sql in [
                "ALTER TABLE episodes ADD COLUMN cost_inworld_usd REAL DEFAULT 0.0",
                "ALTER TABLE episodes ADD COLUMN script_title TEXT",
                "ALTER TABLE episodes ADD COLUMN word_count INTEGER DEFAULT 0",
                "ALTER TABLE episodes ADD COLUMN act_count INTEGER DEFAULT 0",
                "ALTER TABLE episodes ADD COLUMN segment_count INTEGER DEFAULT 0",
                "ALTER TABLE episodes ADD COLUMN speaker_count INTEGER DEFAULT 0",
                "ALTER TABLE episodes ADD COLUMN factcheck_issues INTEGER DEFAULT 0",
                "ALTER TABLE episodes ADD COLUMN duration_seconds REAL DEFAULT 0.0",
                "ALTER TABLE episodes ADD COLUMN retry_count INTEGER DEFAULT 0",
                "ALTER TABLE episodes ADD COLUMN include_songs INTEGER DEFAULT 1",
                "ALTER TABLE feedback ADD COLUMN category TEXT DEFAULT 'idea'",
                "ALTER TABLE episodes ADD COLUMN production_started_at TEXT",
                "ALTER TABLE episodes ADD COLUMN production_finished_at TEXT",
                "ALTER TABLE episodes ADD COLUMN step_timings TEXT",
                "ALTER TABLE episodes ADD COLUMN image_prompt TEXT",
            ]:
                try:
                    await db.execute(col_sql)
                except Exception:
                    pass  # column already exists
            # Add indexes for episode_id columns (idempotent)
            for idx_sql in [
                "CREATE INDEX IF NOT EXISTS idx_voice_assignments_episode ON voice_assignments(episode_id)",
                "CREATE INDEX IF NOT EXISTS idx_music_tracks_episode ON music_tracks(episode_id)",
                "CREATE INDEX IF NOT EXISTS idx_sound_effects_episode ON sound_effects(episode_id)",
                "CREATE INDEX IF NOT EXISTS idx_pipeline_steps_episode ON pipeline_steps(episode_id)",
            ]:
                try:
                    await db.execute(idx_sql)
                except Exception:
                    pass  # index already exists
            await db.commit()

    async def create_episode(self, episode: Episode) -> Episode:
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute("SELECT COALESCE(MAX(episode_number), 0) FROM episodes") as cur:
                row = await cur.fetchone()
                episode.episode_number = (row[0] or 0) + 1
            d = episode.model_dump()
            for k in ("created_at", "updated_at", "completed_at", "production_started_at", "production_finished_at"):
                if d[k] is not None:
                    d[k] = d[k].isoformat()
            for bool_field in ("include_music", "include_sfx", "include_songs", "imported_script", "is_translation"):
                d[bool_field] = int(d[bool_field])
            # Serialize dict fields to JSON
            if "step_timings" in d:
                d["step_timings"] = json.dumps(d["step_timings"])
            cols = ", ".join(d.keys())
            placeholders = ", ".join("?" * len(d))
            await db.execute(
                f"INSERT INTO episodes ({cols}) VALUES ({placeholders})",
                list(d.values()),
            )
            await db.commit()
        return episode

    async def get_episode(self, episode_id: str) -> Optional[Episode]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("SELECT * FROM episodes WHERE id = ?", (episode_id,)) as cur:
                row = await cur.fetchone()
        if row is None:
            return None
        return _row_to_episode(row)

    async def list_episodes(self, limit: int = 100) -> List[Episode]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM episodes ORDER BY created_at DESC LIMIT ?", (limit,)
            ) as cur:
                rows = await cur.fetchall()
        return [_row_to_episode(r) for r in rows]

    async def update_episode(self, episode: Episode) -> None:
        episode.updated_at = datetime.now(timezone.utc)
        d = episode.model_dump()
        for k in ("created_at", "updated_at", "completed_at", "production_started_at", "production_finished_at"):
            if d[k] is not None:
                d[k] = d[k].isoformat()
        for bool_field in ("include_music", "include_sfx", "include_songs", "imported_script", "is_translation"):
            d[bool_field] = int(d[bool_field])
        # Serialize dict fields to JSON
        if "step_timings" in d:
            d["step_timings"] = json.dumps(d["step_timings"])
        fields = ", ".join(f"{k} = ?" for k in d if k != "id")
        values = [v for k, v in d.items() if k != "id"] + [episode.id]
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(f"UPDATE episodes SET {fields} WHERE id = ?", values)
            await db.commit()

    async def delete_episode(self, episode_id: str) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("DELETE FROM episodes WHERE id = ?", (episode_id,))
            await db.execute("DELETE FROM voice_assignments WHERE episode_id = ?", (episode_id,))
            await db.commit()

    async def set_voice_assignment(
        self, episode_id: str, character_name: str, voice_id: str, provider: str
    ) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """INSERT INTO voice_assignments (episode_id, character_name, voice_id, provider)
                   VALUES (?, ?, ?, ?)
                   ON CONFLICT(episode_id, character_name) DO UPDATE SET voice_id=excluded.voice_id, provider=excluded.provider""",
                (episode_id, character_name, voice_id, provider),
            )
            await db.commit()

    async def get_voice_assignments(self, episode_id: str) -> dict[str, str]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT character_name, voice_id FROM voice_assignments WHERE episode_id = ?",
                (episode_id,),
            ) as cur:
                rows = await cur.fetchall()
        return {r["character_name"]: r["voice_id"] for r in rows}

    async def delete_voice_assignment(self, episode_id: str, character_name: str) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "DELETE FROM voice_assignments WHERE episode_id = ? AND character_name = ?",
                (episode_id, character_name),
            )
            await db.commit()

    async def clear_voice_assignments(self, episode_id: str) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "DELETE FROM voice_assignments WHERE episode_id = ?", (episode_id,)
            )
            await db.commit()

    async def create_feedback(self, episode_id: Optional[str], content: str, category: str = "idea") -> int:
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute(
                "INSERT INTO feedback (episode_id, content, category, created_at) VALUES (?, ?, ?, ?)",
                (episode_id, content, category, datetime.now(timezone.utc).isoformat()),
            )
            await db.commit()
            return cur.lastrowid

    async def update_feedback_status(self, feedback_id: int, status: str) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "UPDATE feedback SET status = ? WHERE id = ?", (status, feedback_id)
            )
            await db.commit()

    async def delete_feedback(self, feedback_id: int) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("DELETE FROM feedback WHERE id = ?", (feedback_id,))
            await db.commit()

    async def list_feedback(self) -> list:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("SELECT * FROM feedback ORDER BY created_at DESC") as cur:
                return [dict(r) for r in await cur.fetchall()]

    async def record_step_start(self, episode_id: str, step: str) -> int:
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute(
                "INSERT INTO pipeline_steps (episode_id, step, status, started_at) VALUES (?, ?, 'running', ?)",
                (episode_id, step, datetime.now(timezone.utc).isoformat()),
            )
            await db.commit()
            return cur.lastrowid

    async def record_step_end(
        self,
        step_id: int,
        status: str,
        message: str = "",
        cost_claude: float = 0.0,
        cost_elevenlabs: float = 0.0,
        cost_inworld: float = 0.0,
        cost_music: float = 0.0,
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """UPDATE pipeline_steps SET
                   status=?, completed_at=?, message=?,
                   cost_claude_usd=?, cost_elevenlabs_usd=?, cost_inworld_usd=?, cost_music_usd=?,
                   duration_seconds=(julianday(?) - julianday(started_at)) * 86400
                   WHERE id=?""",
                (status, now, message or None,
                 cost_claude, cost_elevenlabs, cost_inworld, cost_music,
                 now, step_id),
            )
            await db.commit()

    async def list_steps(self, episode_id: str) -> list[dict]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM pipeline_steps WHERE episode_id = ? ORDER BY id ASC",
                (episode_id,),
            ) as cur:
                rows = await cur.fetchall()
        return [dict(r) for r in rows]

    async def upsert_music_tracks(self, episode_id: str, tracks: list) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("DELETE FROM music_tracks WHERE episode_id = ?", (episode_id,))
            for i, t in enumerate(tracks):
                await db.execute(
                    """INSERT INTO music_tracks
                       (episode_id, track_index, category, prompt, duration_seconds, file_path)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (episode_id, i, t.get("category", ""), t.get("prompt", ""),
                     t.get("duration_seconds"), t.get("file_path")),
                )
            await db.commit()

    async def list_music_tracks(self, episode_id: str) -> list[dict]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM music_tracks WHERE episode_id = ? ORDER BY track_index",
                (episode_id,),
            ) as cur:
                rows = await cur.fetchall()
        return [dict(r) for r in rows]

    async def upsert_sound_effects(self, episode_id: str, effects: list) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("DELETE FROM sound_effects WHERE episode_id = ?", (episode_id,))
            for i, fx in enumerate(effects):
                await db.execute(
                    """INSERT INTO sound_effects
                       (episode_id, sfx_index, sfx_id, segment_id, prompt, placement, duration_seconds, file_path)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (episode_id, i, fx.get("id"), fx.get("segment_id"),
                     fx.get("prompt", ""), fx.get("placement", "after"),
                     fx.get("duration_seconds"), fx.get("file_path")),
                )
            await db.commit()

    async def list_sound_effects(self, episode_id: str) -> list[dict]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM sound_effects WHERE episode_id = ? ORDER BY sfx_index",
                (episode_id,),
            ) as cur:
                rows = await cur.fetchall()
        return [dict(r) for r in rows]
