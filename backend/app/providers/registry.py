"""Provider registry for modular story, TTS, and video backends."""

from __future__ import annotations

from app.config import settings
from app.providers.base import StoryPlanner, TTSProvider, VideoProvider
from app.providers.story_gemini import GeminiStoryPlanner
from app.providers.tts_edge import EdgeTTSProvider
from app.providers.video_local_animated import LocalAnimatedVideoProvider
from app.providers.video_mock import MockVideoProvider


def get_story_planner() -> StoryPlanner:
    """Return the configured story planner adapter."""
    return GeminiStoryPlanner()


def get_tts_provider(provider_name: str | None = None) -> TTSProvider:
    """Return the configured TTS adapter."""
    name = (provider_name or settings.tts_provider).strip().lower()
    if name == "edge_tts":
        return EdgeTTSProvider()
    raise ValueError(
        f"Unsupported TTS provider '{name}'. Currently supported: 'edge_tts'."
    )


def get_video_provider(
    provider_name: str | None = None,
    style: str = "Cinematic",
    allowed_root=None,
) -> VideoProvider:
    """Return the configured video generation adapter."""
    name = (provider_name or settings.video_provider).strip().lower()
    if name == "local_animated":
        return LocalAnimatedVideoProvider(style=style, allowed_root=allowed_root)
    if name == "mock":
        return MockVideoProvider(allowed_root=allowed_root)
    if name == "veo":
        raise ValueError(
            "Real Veo video provider is disabled in FREE MODE to prevent paid API calls. "
            "Use 'local_animated' or 'mock'."
        )
    raise ValueError(
        f"Unsupported video provider '{name}'. Supported in FREE MODE: 'local_animated', 'mock'."
    )
