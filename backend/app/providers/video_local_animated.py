"""Free local animated scene generator using Python (Pillow) + FFmpeg."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import math
import subprocess
from pathlib import Path
from typing import Callable, Optional

from PIL import Image, ImageDraw, ImageFont

from app.providers.base import (
    CancelCheck,
    VideoClipRequest,
    VideoClipResult,
    VideoProvider,
)
from app.providers.video_mock import (
    VideoGenerationError,
    _require_video_tools,
    probe_video_metadata,
    validate_clip_request,
)

logger = logging.getLogger("nammaverse.video_local_animated")

STYLE_THEMES = {
    "anime": {
        "sky_top": (22, 28, 72),
        "sky_bottom": (222, 118, 128),
        "hill_far": (58, 45, 96),
        "hill_near": (26, 22, 54),
        "accent": (255, 224, 130),
        "letterbox": False,
    },
    "2d": {
        "sky_top": (32, 92, 148),
        "sky_bottom": (146, 206, 232),
        "hill_far": (64, 136, 118),
        "hill_near": (32, 82, 74),
        "accent": (255, 236, 150),
        "letterbox": False,
    },
    "3d": {
        "sky_top": (18, 34, 58),
        "sky_bottom": (72, 132, 178),
        "hill_far": (42, 74, 112),
        "hill_near": (22, 42, 68),
        "accent": (140, 230, 255),
        "letterbox": False,
    },
    "cartoon": {
        "sky_top": (56, 142, 236),
        "sky_bottom": (196, 238, 255),
        "hill_far": (94, 192, 98),
        "hill_near": (46, 138, 68),
        "accent": (255, 214, 70),
        "letterbox": False,
    },
    "cinematic": {
        "sky_top": (12, 18, 32),
        "sky_bottom": (142, 78, 56),
        "hill_far": (34, 30, 44),
        "hill_near": (16, 14, 22),
        "accent": (255, 196, 112),
        "letterbox": True,
    },
}


def _load_font(size: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    for candidate in (
        "C:/Windows/Fonts/segoeuib.ttf",
        "C:/Windows/Fonts/segoeui.ttf",
        "C:/Windows/Fonts/arial.ttf",
    ):
        if Path(candidate).is_file():
            try:
                return ImageFont.truetype(candidate, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def _lerp_color(c1: tuple[int, int, int], c2: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    return (
        int(c1[0] + (c2[0] - c1[0]) * t),
        int(c1[1] + (c2[1] - c1[1]) * t),
        int(c1[2] + (c2[2] - c1[2]) * t),
    )


def _render_scene_artwork(
    scene_id: str,
    prompt: str,
    style: str,
    width: int,
    height: int,
    output_png: Path,
) -> Path:
    """Render an illustrated stylized scene canvas to be animated with FFmpeg zoompan."""
    # Render slightly oversized canvas for smooth subpixel Ken Burns camera motion
    cw = int(width * 1.15)
    ch = int(height * 1.15)
    theme = STYLE_THEMES.get(style.strip().lower(), STYLE_THEMES["cinematic"])

    digest = int(hashlib.sha256(f"{scene_id}:{prompt}".encode()).hexdigest()[:8], 16)
    img = Image.new("RGB", (cw, ch))
    draw = ImageDraw.Draw(img)

    # 1. Sky gradient
    for y in range(ch):
        t = y / max(1, ch - 1)
        color = _lerp_color(theme["sky_top"], theme["sky_bottom"], t)
        draw.line([(0, y), (cw, y)], fill=color)

    # 2. Glowing celestial orb (sun/moon/lantern)
    orb_x = int(cw * (0.22 + ((digest % 55) / 100.0)))
    orb_y = int(ch * (0.22 + (((digest >> 4) % 20) / 100.0)))
    orb_r = max(36, min(cw, ch) // 9)
    for ring in range(4, 0, -1):
        glow_r = orb_r + ring * 18
        glow_col = _lerp_color(theme["sky_bottom"], theme["accent"], 0.25 + 0.15 * (5 - ring))
        draw.ellipse(
            [orb_x - glow_r, orb_y - glow_r, orb_x + glow_r, orb_y + glow_r],
            fill=glow_col,
        )
    draw.ellipse([orb_x - orb_r, orb_y - orb_r, orb_x + orb_r, orb_y + orb_r], fill=theme["accent"])

    # 3. Stars / floating fireflies
    for i in range(28):
        px = (digest * (i + 3) * 37) % cw
        py = (digest * (i + 7) * 53) % int(ch * 0.65)
        pr = 2 + (i % 3)
        draw.ellipse([px - pr, py - pr, px + pr, py + pr], fill=(255, 250, 225))

    # 4. Layered hills / landscape
    far_points = [(0, ch)]
    for x in range(0, cw + 40, 40):
        y = int(ch * 0.60 + math.sin(x * 0.005 + (digest % 10)) * (ch * 0.07))
        far_points.append((x, y))
    far_points.append((cw, ch))
    draw.polygon(far_points, fill=theme["hill_far"])

    near_points = [(0, ch)]
    for x in range(0, cw + 40, 40):
        y = int(ch * 0.74 + math.cos(x * 0.007 + (digest % 7)) * (ch * 0.06))
        near_points.append((x, y))
    near_points.append((cw, ch))
    draw.polygon(near_points, fill=theme["hill_near"])

    # 5. Stylized traveler silhouettes on foreground ridge
    base_x = int(cw * (0.38 + ((digest % 24) / 100.0)))
    base_y = int(ch * 0.77)
    for offset, scale in ((0, 1.0), (54, 0.86)):
        cx = base_x + offset
        head_r = int(14 * scale)
        body_h = int(48 * scale)
        draw.ellipse([cx - head_r, base_y - body_h - head_r * 2, cx + head_r, base_y - body_h], fill=(14, 16, 26))
        draw.rounded_rectangle(
            [cx - int(16 * scale), base_y - body_h, cx + int(16 * scale), base_y],
            radius=8,
            fill=(14, 16, 26),
        )

    # 6. Subtle scene label pill in top-left corner
    font = _load_font(max(18, ch // 36))
    label = f"{style.upper()} • {scene_id.replace('_', ' ').upper()}"
    draw.rounded_rectangle([28, 28, 330, 74], radius=12, fill=(14, 18, 28))
    draw.text((44, 40), label, fill=(235, 240, 252), font=font)

    if theme["letterbox"]:
        bar_h = int(ch * 0.07)
        draw.rectangle([0, 0, cw, bar_h], fill=(0, 0, 0))
        draw.rectangle([0, ch - bar_h, cw, ch], fill=(0, 0, 0))

    output_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(output_png, format="PNG")
    return output_png


class LocalAnimatedVideoProvider(VideoProvider):
    """Generates free local animated MP4 scenes using Pillow artwork + FFmpeg zoompan."""

    def __init__(self, style: str = "Cinematic", allowed_root: Path | None = None) -> None:
        self._style = style
        self._allowed_root = allowed_root

    @property
    def provider_name(self) -> str:
        return "local_animated"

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
                error_message="Cancelled before local scene animation started.",
            )

        resolved_output = validate_clip_request(request, allowed_root=self._allowed_root)
        ffmpeg, _ = _require_video_tools()
        resolved_output.parent.mkdir(parents=True, exist_ok=True)

        width, height = (int(v) for v in request.resolution.split("x"))
        artwork_path = resolved_output.with_suffix(".png")

        if on_poll:
            on_poll(f"Drawing and animating {request.scene_id}")

        await asyncio.to_thread(
            _render_scene_artwork,
            request.scene_id,
            request.prompt,
            self._style,
            width,
            height,
            artwork_path,
        )

        total_frames = max(1, int(round(request.duration_seconds * request.frame_rate)))
        fade_out_start = max(0.0, request.duration_seconds - 0.35)

        # Pan/zoom gently across the oversized PNG canvas at exact fps & frame count.
        zoompan_expr = (
            f"zoompan=z='min(zoom+0.0008,1.15)':"
            f"x='iw/2-(iw/zoom/2)+sin(on/{max(1, total_frames)}*3.14)*24':"
            f"y='ih/2-(ih/zoom/2)':"
            f"d={total_frames}:s={width}x{height}:fps={request.frame_rate},"
            f"fade=t=in:st=0:d=0.30,"
            f"fade=t=out:st={fade_out_start:.2f}:d=0.30,"
            f"format=yuv420p"
        )

        cmd = [
            ffmpeg,
            "-nostdin",
            "-y",
            "-loop",
            "1",
            "-i",
            str(artwork_path),
            "-vf",
            zoompan_expr,
            "-t",
            f"{request.duration_seconds:.3f}",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-pix_fmt",
            "yuv420p",
            "-r",
            str(request.frame_rate),
            "-movflags",
            "+faststart",
            str(resolved_output),
        ]

        logger.info(
            "Rendering local animated clip scene_id=%s style=%s dur=%.2fs res=%s -> %s",
            request.scene_id,
            self._style,
            request.duration_seconds,
            request.resolution,
            resolved_output.name,
        )

        proc = await asyncio.to_thread(
            subprocess.run,
            cmd,
            capture_output=True,
            text=True,
            check=False,
        )

        # Clean up temporary still image
        try:
            artwork_path.unlink(missing_ok=True)
        except OSError:
            pass

        if proc.returncode != 0:
            raise VideoGenerationError(
                f"FFmpeg local scene animation failed for {request.scene_id}: "
                f"{proc.stderr.strip()[-600:]}"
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
