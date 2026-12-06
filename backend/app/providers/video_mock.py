"""Local FFmpeg-based mock video provider for Stage 3A testing (zero paid API calls)."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import subprocess
from pathlib import Path
from typing import Callable, Optional

from app.config import GENERATED_VIDEOS_DIR, resolve_binary, settings
from app.providers.base import (
    CancelCheck,
    VideoClipRequest,
    VideoClipResult,
    VideoProvider,
)

logger = logging.getLogger("nammaverse.video_mock")

SUPPORTED_RESOLUTIONS = {
    "640x360",
    "360x640",
    "1280x720",
    "720x1280",
    "1920x1080",
    "1080x1920",
}
SUPPORTED_FORMATS = {".mp4"}
MIN_DURATION_SECONDS = 1.0
MAX_DURATION_SECONDS = 30.0
MIN_FRAME_RATE = 15
MAX_FRAME_RATE = 60

_SCENE_PALETTE = [
    "#1e2a4a",
    "#2a1e4a",
    "#183a37",
    "#3d2336",
    "#1f334d",
]


class VideoValidationError(ValueError):
    """Raised when a video generation request violates safety or format constraints."""


class VideoGenerationError(RuntimeError):
    """Raised when FFmpeg/FFprobe fails to generate or verify a video clip."""


def _require_video_tools() -> tuple[str, str]:
    ffmpeg = resolve_binary(settings.ffmpeg_path)
    ffprobe = resolve_binary(settings.ffprobe_path)
    if not ffmpeg or not ffprobe:
        raise VideoGenerationError(
            "FFmpeg and/or FFprobe are required for video generation. "
            "Install FFmpeg (e.g., winget install Gyan.FFmpeg) or set FFMPEG_PATH/FFPROBE_PATH."
        )
    return ffmpeg, ffprobe


def validate_clip_request(
    request: VideoClipRequest,
    allowed_root: Path | None = None,
) -> Path:
    """Validate prompt, duration, resolution, frame rate, format, and safe output path."""
    if not request.scene_id or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", request.scene_id):
        raise VideoValidationError(
            "scene_id must be 1-64 alphanumeric, underscore, or hyphen characters."
        )

    if len(request.prompt.strip()) < 3:
        raise VideoValidationError("Video prompt must be at least 3 characters long.")

    if not (MIN_DURATION_SECONDS <= request.duration_seconds <= MAX_DURATION_SECONDS):
        raise VideoValidationError(
            f"Duration must be between {MIN_DURATION_SECONDS}s and {MAX_DURATION_SECONDS}s."
        )

    if request.resolution not in SUPPORTED_RESOLUTIONS:
        raise VideoValidationError(
            f"Unsupported resolution '{request.resolution}'. Allowed: {sorted(SUPPORTED_RESOLUTIONS)}."
        )

    if not (MIN_FRAME_RATE <= request.frame_rate <= MAX_FRAME_RATE):
        raise VideoValidationError(
            f"Frame rate must be between {MIN_FRAME_RATE} and {MAX_FRAME_RATE} fps."
        )

    suffix = request.output_path.suffix.lower()
    if suffix not in SUPPORTED_FORMATS:
        raise VideoValidationError(
            f"Unsupported output video format '{suffix or '(none)'}'. Only .mp4 is supported."
        )

    root = (allowed_root or GENERATED_VIDEOS_DIR).resolve()
    resolved = request.output_path.resolve()
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise VideoValidationError(
            f"Unsafe output path '{request.output_path}': must stay inside {root}."
        ) from exc

    return resolved


def probe_video_metadata(video_path: Path) -> dict:
    """Inspect video codec, resolution, frame rate, and duration using ffprobe."""
    if not video_path.is_file():
        raise VideoGenerationError(f"Video file not found: {video_path}")
    _, ffprobe = _require_video_tools()
    cmd = [
        ffprobe,
        "-v",
        "error",
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=codec_name,width,height,r_frame_rate,avg_frame_rate",
        "-show_entries",
        "format=format_name,duration,size",
        "-of",
        "json",
        str(video_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise VideoGenerationError(
            f"ffprobe failed for {video_path.name}: {proc.stderr.strip()}"
        )

    data = json.loads(proc.stdout)
    streams = data.get("streams") or []
    fmt = data.get("format") or {}
    if not streams:
        raise VideoGenerationError(f"No video stream found in {video_path.name}")

    stream = streams[0]
    fps_raw = stream.get("avg_frame_rate") or stream.get("r_frame_rate") or "0/1"
    if "/" in fps_raw:
        num, den = fps_raw.split("/", 1)
        fps = round(float(num) / float(den), 2) if float(den) else 0.0
    else:
        fps = round(float(fps_raw), 2)

    return {
        "codec": stream.get("codec_name"),
        "width": int(stream.get("width", 0)),
        "height": int(stream.get("height", 0)),
        "resolution": f"{stream.get('width', 0)}x{stream.get('height', 0)}",
        "frame_rate": fps,
        "duration_seconds": round(float(fmt.get("duration", 0.0)), 3),
        "size_bytes": int(fmt.get("size", video_path.stat().st_size)),
        "format_name": fmt.get("format_name"),
    }


class MockVideoProvider(VideoProvider):
    """Generates real local H.264 MP4 placeholder clips with FFmpeg (no paid API calls)."""

    def __init__(self, allowed_root: Path | None = None) -> None:
        self._allowed_root = allowed_root

    @property
    def provider_name(self) -> str:
        return "mock"

    async def generate_clip(
        self,
        request: VideoClipRequest,
        is_cancelled: Optional[CancelCheck] = None,
        on_poll: Optional[Callable[[str], None]] = None,
    ) -> VideoClipResult:
        if is_cancelled and is_cancelled():
            return VideoClipResult(
                scene_id=request.scene_id,
                prompt=request.prompt,
                duration_seconds=request.duration_seconds,
                resolution=request.resolution,
                frame_rate=request.frame_rate,
                output_path=str(request.output_path),
                status="cancelled",
                provider=self.provider_name,
                error_message="Cancelled before clip generation started.",
            )

        resolved_output = validate_clip_request(request, allowed_root=self._allowed_root)
        ffmpeg, _ = _require_video_tools()
        resolved_output.parent.mkdir(parents=True, exist_ok=True)

        if on_poll:
            on_poll(f"Rendering mock clip for {request.scene_id}")

        digest = int(hashlib.sha256(f"{request.scene_id}:{request.prompt}".encode()).hexdigest()[:8], 16)
        base_color = _SCENE_PALETTE[digest % len(_SCENE_PALETTE)]

        # Create a smooth animated color/hue test clip so every scene is distinct,
        # deterministic, fast to render, and 100% H.264 compatible.
        filter_graph = (
            f"color=c={base_color}:s={request.resolution}:r={request.frame_rate}:d={request.duration_seconds:.2f},"
            f"hue=h='t*45+{digest % 180}':s=1.4,"
            f"fade=t=in:st=0:d=0.35,"
            f"fade=t=out:st={max(0.0, request.duration_seconds - 0.35):.2f}:d=0.35,"
            f"format=yuv420p"
        )

        cmd = [
            ffmpeg,
            "-nostdin",
            "-y",
            "-f",
            "lavfi",
            "-i",
            filter_graph,
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-r",
            str(request.frame_rate),
            "-t",
            f"{request.duration_seconds:.2f}",
            "-movflags",
            "+faststart",
            str(resolved_output),
        ]

        logger.info(
            "Generating mock MP4 scene_id=%s res=%s fps=%d dur=%.2fs -> %s",
            request.scene_id,
            request.resolution,
            request.frame_rate,
            request.duration_seconds,
            resolved_output,
        )

        proc = await asyncio.to_thread(
            subprocess.run,
            cmd,
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            raise VideoGenerationError(
                f"FFmpeg mock clip generation failed for {request.scene_id}: "
                f"{proc.stderr.strip()[-600:]}"
            )

        if not resolved_output.is_file() or resolved_output.stat().st_size == 0:
            raise VideoGenerationError(
                f"Mock clip file was not created or is empty: {resolved_output}"
            )

        meta = probe_video_metadata(resolved_output)
        return VideoClipResult(
            scene_id=request.scene_id,
            prompt=request.prompt,
            duration_seconds=meta["duration_seconds"],
            resolution=meta["resolution"],
            frame_rate=int(round(meta["frame_rate"])),
            output_path=str(resolved_output),
            status="completed",
            provider=self.provider_name,
            codec=meta["codec"],
            file_size_bytes=meta["size_bytes"],
        )
