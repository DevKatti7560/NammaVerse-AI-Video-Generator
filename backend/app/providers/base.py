"""Abstract provider interfaces so AI story, video, and voice backends stay swappable."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional


@dataclass
class CharacterProfile:
    name: str
    role: str = "supporting"
    gender: str = "neutral"
    voice_style: str = "natural"


@dataclass
class DialogueLine:
    speaker: str
    gender: str
    text: str
    kind: str = "dialogue"
    emotion: str = "neutral"


@dataclass
class ScenePlan:
    scene_number: int
    title: str
    visual_prompt: str
    narration: str
    target_duration_seconds: int
    mood: str
    lines: list[DialogueLine] = field(default_factory=list)


@dataclass
class StoryPlan:
    title: str
    synopsis: str
    language: str
    style: str
    total_duration_seconds: int
    characters: list[CharacterProfile]
    scenes: list[ScenePlan]
    source: str = "mock_fallback"
    notice: Optional[str] = None


@dataclass
class VideoClipRequest:
    scene_id: str
    prompt: str
    duration_seconds: float
    resolution: str
    frame_rate: int
    output_path: Path


@dataclass
class VideoClipResult:
    scene_id: str
    prompt: str
    duration_seconds: float
    resolution: str
    frame_rate: int
    output_path: str
    status: str
    provider: str
    codec: Optional[str] = None
    file_size_bytes: int = 0
    error_message: Optional[str] = None


CancelCheck = Callable[[], bool]


class StoryPlanner(ABC):
    """Plans a multi-scene animated story, characters, narration, and dialogue."""

    @abstractmethod
    async def plan_story(
        self,
        prompt: str,
        style: str,
        duration_seconds: int,
        language: str,
        voice_mode: str,
        allow_paid_api: bool = False,
        use_mock: bool = False,
    ) -> StoryPlan:
        """Return a structured multi-scene story plan."""


class VideoProvider(ABC):
    """Generates animated video clips from scene prompts."""

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Unique identifier for this video provider."""

    @abstractmethod
    async def generate_clip(
        self,
        request: VideoClipRequest,
        is_cancelled: Optional[CancelCheck] = None,
        on_poll: Optional[Callable[[str], None]] = None,
    ) -> VideoClipResult:
        """Generate a single video clip according to request and return VideoClipResult."""


class TTSProvider(ABC):
    """Synthesizes speech audio files for narration and character dialogue."""

    @abstractmethod
    def assign_voices(
        self,
        characters: list[CharacterProfile],
        lines: list[DialogueLine],
        language: str,
        voice_mode: str,
    ) -> dict[str, dict[str, str]]:
        """Map speaker names to voice IDs and speaking modifiers."""

    @abstractmethod
    async def synthesize_line(
        self,
        text: str,
        language: str,
        speaker: str,
        gender: str,
        voice_mode: str,
        output_path: Path,
        voice_override: Optional[dict[str, str]] = None,
    ) -> Path:
        """Generate speech audio for one dialogue/narration line."""
