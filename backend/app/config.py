"""Configuration, dependency checks, and cost estimation for NammaVerse."""

from __future__ import annotations

import math
import os
import shutil
from pathlib import Path
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parents[2]
BACKEND_DIR = Path(__file__).resolve().parents[1]
GENERATED_VIDEOS_DIR = ROOT_DIR / "generated_videos"
DB_PATH = BACKEND_DIR / "nammaverse.db"

load_dotenv(ROOT_DIR / ".env")


class Settings:
    """Application settings loaded from environment variables."""

    @property
    def free_mode(self) -> bool:
        mode = os.getenv("APP_MODE", "free").strip().lower()
        return mode != "paid"

    @property
    def gemini_api_key(self) -> str:
        return os.getenv("GEMINI_API_KEY", "").strip()

    @property
    def gemini_story_model(self) -> str:
        return os.getenv("GEMINI_STORY_MODEL", "gemini-2.5-flash").strip()

    @property
    def veo_model(self) -> str:
        return os.getenv("VEO_MODEL", "veo-3.1-fast-generate-001").strip()

    @property
    def video_provider(self) -> str:
        default_provider = "local_animated" if self.free_mode else "veo"
        return os.getenv("VIDEO_PROVIDER", default_provider).strip().lower()

    @property
    def tts_provider(self) -> str:
        return os.getenv("TTS_PROVIDER", "edge_tts").strip().lower()

    @property
    def ffmpeg_path(self) -> str:
        return os.getenv("FFMPEG_PATH", "ffmpeg").strip()

    @property
    def ffprobe_path(self) -> str:
        return os.getenv("FFPROBE_PATH", "ffprobe").strip()

    @property
    def max_concurrent_jobs(self) -> int:
        try:
            return max(1, int(os.getenv("MAX_CONCURRENT_JOBS", "1")))
        except ValueError:
            return 1


settings = Settings()

ANIMATION_STYLES = ["Anime", "2D", "3D", "Cartoon", "Cinematic"]
DURATION_OPTIONS = [
    {"label": "30 seconds", "seconds": 30},
    {"label": "1 minute", "seconds": 60},
    {"label": "3 minutes", "seconds": 180},
    {"label": "5 minutes", "seconds": 300},
]
LANGUAGE_OPTIONS = [
    "English",
    "Kannada",
    "Hindi",
    "Tamil",
    "Telugu",
    "Malayalam",
    "Marathi",
    "Bengali",
    "Spanish",
    "French",
    "Japanese",
]
VOICE_OPTIONS = [
    "Multiple Characters",
    "Narrator",
    "Male",
    "Female",
    "No Voice (Silent)",
]
ASPECT_RATIOS = ["16:9", "9:16"]

# Approximate per-second rates (USD) used for pre-execution cost confirmation.
VEO_RATES_PER_SEC = {
    "veo-3.1-lite-generate-001": 0.03,
    "veo-3.1-fast-generate-001": 0.08,
    "veo-3.1-generate-001": 0.20,
}


def resolve_binary(executable: str) -> str | None:
    """Resolve an executable from an explicit path, PATH, or Windows WinGet/registry PATH."""
    if os.path.isfile(executable):
        return executable
    found = shutil.which(executable)
    if found:
        return found

    if os.name == "nt":
        # Check refreshed Windows User/Machine PATH in case the tool was installed in this session.
        try:
            import winreg

            reg_paths: list[str] = []
            for root, subkey in (
                (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
                (winreg.HKEY_CURRENT_USER, r"Environment"),
            ):
                try:
                    with winreg.OpenKey(root, subkey) as key:
                        val, _ = winreg.QueryValueEx(key, "Path")
                        if isinstance(val, str):
                            reg_paths.append(os.path.expandvars(val))
                except OSError:
                    continue
            if reg_paths:
                found = shutil.which(executable, path=os.pathsep.join(reg_paths))
                if found:
                    return found
        except ImportError:
            pass

        local_app_data = os.getenv("LOCALAPPDATA", "")
        if local_app_data:
            exe_name = executable if executable.lower().endswith(".exe") else f"{executable}.exe"
            winget_pkgs = Path(local_app_data) / "Microsoft" / "WinGet" / "Packages"
            if winget_pkgs.is_dir():
                for match in winget_pkgs.glob(f"Gyan.FFmpeg*/**/bin/{exe_name}"):
                    if match.is_file():
                        return str(match)

    return None


def check_binary(executable: str) -> bool:
    """Return True if the given executable is resolvable."""
    return resolve_binary(executable) is not None


def get_system_readiness() -> dict:
    """Inspect local environment readiness without exposing secret values."""
    has_gemini_key = bool(settings.gemini_api_key)
    has_ffmpeg = check_binary(settings.ffmpeg_path)
    has_ffprobe = check_binary(settings.ffprobe_path)

    missing_items: list[str] = []
    setup_instructions: list[str] = []

    if not settings.free_mode and not has_gemini_key:
        missing_items.append("GEMINI_API_KEY")
        setup_instructions.append(
            "Create a .env file in the project root (copy .env.example) and set GEMINI_API_KEY=<your Google AI Studio key>."
        )
    if not has_ffmpeg or not has_ffprobe:
        missing_items.append("FFmpeg / FFprobe")
        setup_instructions.append(
            "Install FFmpeg on Windows (for example: winget install Gyan.FFmpeg) and restart your terminal so ffmpeg and ffprobe are on PATH."
        )

    return {
        "ready": len(missing_items) == 0,
        "free_mode": settings.free_mode,
        "has_gemini_key": has_gemini_key,
        "has_ffmpeg": has_ffmpeg,
        "has_ffprobe": has_ffprobe,
        "video_provider": settings.video_provider,
        "veo_model": settings.veo_model,
        "tts_provider": settings.tts_provider,
        "story_model": "local_templates" if settings.free_mode else settings.gemini_story_model,
        "missing_items": missing_items,
        "setup_instructions": setup_instructions,
    }


def estimate_generation_cost(duration_seconds: int, voice_mode: str) -> dict:
    """Calculate clip breakdown and estimated API cost before running."""
    clip_duration = 8
    clip_count = max(1, math.ceil(duration_seconds / clip_duration))

    if settings.free_mode:
        return {
            "duration_seconds": duration_seconds,
            "clip_count": clip_count,
            "clip_duration_seconds": clip_duration,
            "video_provider": f"{settings.video_provider} (Local Python + FFmpeg)",
            "tts_provider": "none" if voice_mode == "No Voice (Silent)" else settings.tts_provider,
            "story_model": "local_templates",
            "estimated_story_usd": 0.0,
            "estimated_video_usd": 0.0,
            "estimated_tts_usd": 0.0,
            "estimated_total_usd": 0.0,
            "requires_confirmation": False,
            "note": (
                "FREE MODE active: Story templates, Edge-TTS voices, local animated scenes, "
                "SRT subtitles, and FFmpeg MP4 assembly run with $0.00 API cost."
            ),
        }

    total_generated_video_seconds = clip_count * clip_duration
    video_rate = VEO_RATES_PER_SEC.get(settings.veo_model, 0.08)
    estimated_video_usd = round(total_generated_video_seconds * video_rate, 2)
    estimated_story_usd = 0.01

    if voice_mode == "No Voice (Silent)" or settings.tts_provider == "edge_tts":
        estimated_tts_usd = 0.0
    else:
        estimated_tts_usd = round((duration_seconds / 60.0) * 0.02, 3)

    total_usd = round(estimated_story_usd + estimated_video_usd + estimated_tts_usd, 2)

    return {
        "duration_seconds": duration_seconds,
        "clip_count": clip_count,
        "clip_duration_seconds": clip_duration,
        "video_provider": f"{settings.video_provider} ({settings.veo_model})",
        "tts_provider": "none" if voice_mode == "No Voice (Silent)" else settings.tts_provider,
        "story_model": settings.gemini_story_model,
        "estimated_story_usd": estimated_story_usd,
        "estimated_video_usd": estimated_video_usd,
        "estimated_tts_usd": estimated_tts_usd,
        "estimated_total_usd": total_usd,
        "requires_confirmation": total_usd > 0,
        "note": (
            "Estimates are based on published per-second Veo rates and scene clip counts. "
            "Edge TTS is free; Gemini story planning may qualify for free-tier rate limits."
        ),
    }
