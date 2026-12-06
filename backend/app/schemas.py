"""Pydantic schemas for NammaVerse API requests and responses."""

from __future__ import annotations

from typing import Literal, Optional
from pydantic import BaseModel, Field


class CostEstimateRequest(BaseModel):
    duration_seconds: Literal[30, 60, 180, 300] = 30
    voice_mode: str = "Multiple Characters"


class CostEstimateResponse(BaseModel):
    duration_seconds: int
    clip_count: int
    clip_duration_seconds: int
    video_provider: str
    tts_provider: str
    story_model: str
    estimated_story_usd: float
    estimated_video_usd: float
    estimated_tts_usd: float
    estimated_total_usd: float
    requires_confirmation: bool
    note: str


class CreateJobRequest(BaseModel):
    prompt: str = Field(..., min_length=5, max_length=4000)
    style: Literal["Anime", "2D", "3D", "Cartoon", "Cinematic"] = "Cinematic"
    duration_seconds: Literal[30, 60, 180, 300] = 30
    language: str = "English"
    voice_mode: Literal[
        "Multiple Characters",
        "Narrator",
        "Male",
        "Female",
        "No Voice (Silent)",
    ] = "Multiple Characters"
    aspect_ratio: Literal["16:9", "9:16"] = "16:9"
    subtitles: bool = True
    music_id: Optional[str] = None
    confirmed: bool = False


class JobResponse(BaseModel):
    id: str
    prompt: str
    style: str
    duration_seconds: int
    language: str
    voice_mode: str
    aspect_ratio: str
    subtitles: bool
    video_provider: str
    tts_provider: str
    status: str
    stage: str
    progress: int
    estimated_cost_usd: float
    error_message: Optional[str] = None
    setup_hint: Optional[str] = None
    output_filename: Optional[str] = None
    video_url: Optional[str] = None
    created_at: str
    updated_at: str


# --- Stage 2: Story Planning & Audio Generation Schemas ---


class CharacterSchema(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    role: Literal["narrator", "protagonist", "supporting"] = "supporting"
    gender: Literal["male", "female", "neutral"] = "neutral"
    voice_style: str = "natural"


class DialogueLineSchema(BaseModel):
    speaker: str = Field(..., min_length=1, max_length=80)
    kind: Literal["narration", "dialogue"] = "dialogue"
    gender: Literal["male", "female", "neutral"] = "neutral"
    text: str = Field(..., min_length=1, max_length=1200)
    emotion: str = "neutral"


class ScenePlanSchema(BaseModel):
    scene_number: int = Field(..., ge=1)
    title: str = Field(..., min_length=1, max_length=160)
    visual_prompt: str = Field(..., min_length=5, max_length=2000)
    narration: str = ""
    target_duration_seconds: int = Field(..., ge=3, le=30)
    mood: str = "wonder"
    lines: list[DialogueLineSchema] = Field(..., min_length=1)


class StoryPlanSchema(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    synopsis: str = Field(..., min_length=1, max_length=1000)
    language: str = "English"
    style: str = "Cinematic"
    total_duration_seconds: int = Field(..., ge=5)
    characters: list[CharacterSchema] = Field(default_factory=list)
    scenes: list[ScenePlanSchema] = Field(..., min_length=1)
    source: Literal["gemini", "mock_fallback"] = "mock_fallback"
    notice: Optional[str] = None


class StoryPlanRequest(BaseModel):
    prompt: str = Field(..., min_length=5, max_length=4000)
    style: Literal["Anime", "2D", "3D", "Cartoon", "Cinematic"] = "Cinematic"
    duration_seconds: Literal[30, 60, 180, 300] = 30
    language: str = "English"
    voice_mode: Literal[
        "Multiple Characters",
        "Narrator",
        "Male",
        "Female",
        "No Voice (Silent)",
    ] = "Multiple Characters"
    allow_paid_api: bool = False
    use_mock: bool = False


class AudioGenerateRequest(BaseModel):
    story: StoryPlanSchema
    voice_mode: Literal[
        "Multiple Characters",
        "Narrator",
        "Male",
        "Female",
        "No Voice (Silent)",
    ] = "Multiple Characters"
    language: Optional[str] = None


class SceneAudioOutput(BaseModel):
    scene_number: int
    title: str
    filename: str
    audio_url: str
    duration_seconds: float
    line_count: int
    speakers: list[str]


class AudioGenerateResponse(BaseModel):
    session_id: str
    tts_provider: str
    language: str
    voice_mode: str
    voice_assignments: dict[str, dict[str, str]]
    scenes: list[SceneAudioOutput]
    master_audio_filename: str
    master_audio_url: str
    total_duration_seconds: float


# --- Stage 3A: Mock Video Generation Schemas ---


class MockSceneVideoInput(BaseModel):
    scene_id: str = Field(..., min_length=1, max_length=64)
    prompt: str = Field(..., min_length=3, max_length=2000)
    duration: float = Field(default=3.0)
    resolution: Optional[str] = None
    frame_rate: Optional[int] = None


class MockVideoGenerateRequest(BaseModel):
    scenes: list[MockSceneVideoInput] = Field(..., min_length=1, max_length=50)
    aspect_ratio: Literal["16:9", "9:16"] = "16:9"
    resolution: Optional[str] = None
    frame_rate: int = Field(default=24)
    output_format: str = "mp4"
    provider: str = "mock"


class VideoClipStatusSchema(BaseModel):
    scene_id: str
    prompt: str
    duration: float
    resolution: str
    frame_rate: int
    output_path: str
    clip_url: Optional[str] = None
    status: str
    provider: str
    codec: Optional[str] = None
    file_size_bytes: int = 0
    error_message: Optional[str] = None


class MockVideoJobResponse(BaseModel):
    job_id: str
    provider: str
    status: str
    stage: str
    progress: int
    total_scenes: int
    completed_scenes: int
    clips: list[VideoClipStatusSchema]
    error_message: Optional[str] = None
    created_at: str
    updated_at: str

