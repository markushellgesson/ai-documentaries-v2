from __future__ import annotations
from typing import Literal, Optional, List
from pydantic import BaseModel

class Segment(BaseModel):
    id: str
    type: Literal["speech"] = "speech"
    speaker: Optional[str] = None
    text: Optional[str] = None
    voice_id: Optional[str] = None
    audio_path: Optional[str] = None
    background_music: bool = False
    song_break: bool = False

class Act(BaseModel):
    number: int  # 1, 2, or 3
    title: str = ""
    segments: List[Segment] = []

class MusicCue(BaseModel):
    category: str  # "intro" | "background" | "transition" | "outro" | "song"
    prompt: str
    mood: str = ""
    duration_seconds: Optional[int] = None

class Script(BaseModel):
    episode_id: str
    title: str
    language: str = "sv"
    acts: List[Act] = []
    music_cues: List[MusicCue] = []

    def all_segments(self) -> List[Segment]:
        """Return all segments across all acts in order."""
        return [seg for act in self.acts for seg in act.segments]

    def get_segment(self, segment_id: str) -> Optional[Segment]:
        for seg in self.all_segments():
            if seg.id == segment_id:
                return seg
        return None

    def word_count(self) -> int:
        total = 0
        for seg in self.all_segments():
            if seg.text:
                total += len(seg.text.split())
        return total
