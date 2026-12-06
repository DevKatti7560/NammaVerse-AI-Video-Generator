"""FFmpeg and FFprobe audio processing utilities."""

from __future__ import annotations

import logging
import subprocess
from pathlib import Path

from app.config import resolve_binary, settings

logger = logging.getLogger("nammaverse.audio_processor")


class AudioProcessingError(RuntimeError):
    """Raised when FFmpeg or FFprobe fails to inspect or process audio."""


def _require_ffmpeg() -> tuple[str, str]:
    ffmpeg = resolve_binary(settings.ffmpeg_path)
    ffprobe = resolve_binary(settings.ffprobe_path)
    if not ffmpeg or not ffprobe:
        raise AudioProcessingError(
            "FFmpeg and/or FFprobe were not found. Install FFmpeg (e.g., winget install Gyan.FFmpeg) "
            "or set FFMPEG_PATH and FFPROBE_PATH in .env."
        )
    return ffmpeg, ffprobe


def probe_audio_duration(audio_path: Path) -> float:
    """Return duration of an audio file in seconds using ffprobe."""
    if not audio_path.is_file():
        raise AudioProcessingError(f"Audio file not found: {audio_path}")
    _, ffprobe = _require_ffmpeg()
    cmd = [
        ffprobe,
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(audio_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise AudioProcessingError(
            f"ffprobe failed for {audio_path.name}: {proc.stderr.strip()}"
        )
    try:
        duration = float(proc.stdout.strip())
    except ValueError as exc:
        raise AudioProcessingError(
            f"Invalid ffprobe duration output for {audio_path.name}: {proc.stdout!r}"
        ) from exc
    return round(max(0.0, duration), 3)


def combine_audio_segments(
    input_files: list[Path],
    output_path: Path,
    gap_seconds: float = 0.3,
) -> dict:
    """Normalize and concatenate multiple audio clips with short pauses into one MP3."""
    if not input_files:
        raise ValueError("At least one input audio file is required.")

    for path in input_files:
        if not path.is_file() or path.stat().st_size == 0:
            raise AudioProcessingError(f"Missing or empty audio clip: {path}")

    ffmpeg, _ = _require_ffmpeg()
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # Build a single-pass FFmpeg filter_complex that normalizes sample rate/channels,
    # inserts short silence gaps between lines, and normalizes loudness.
    cmd: list[str] = [ffmpeg, "-y"]
    for path in input_files:
        cmd.extend(["-i", str(path)])

    filter_parts: list[str] = []
    concat_labels: list[str] = []

    for idx in range(len(input_files)):
        norm_label = f"a{idx}"
        filter_parts.append(
            f"[{idx}:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo[{norm_label}]"
        )
        concat_labels.append(f"[{norm_label}]")

        if gap_seconds > 0 and idx < len(input_files) - 1:
            gap_label = f"gap{idx}"
            filter_parts.append(
                f"anullsrc=r=44100:cl=stereo,atrim=duration={gap_seconds:.3f}[{gap_label}]"
            )
            concat_labels.append(f"[{gap_label}]")

    total_segments = len(concat_labels)
    filter_parts.append(
        f"{''.join(concat_labels)}concat=n={total_segments}:v=0:a=1,dynaudnorm=f=150:g=15[outa]"
    )

    cmd.extend(
        [
            "-filter_complex",
            ";".join(filter_parts),
            "-map",
            "[outa]",
            "-c:a",
            "libmp3lame",
            "-b:a",
            "192k",
            str(output_path),
        ]
    )

    logger.debug("Running FFmpeg combine: %s", " ".join(cmd))
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise AudioProcessingError(
            f"FFmpeg audio combination failed: {proc.stderr.strip()[-600:]}"
        )

    duration = probe_audio_duration(output_path)
    return {
        "path": str(output_path),
        "filename": output_path.name,
        "duration_seconds": duration,
        "size_bytes": output_path.stat().st_size,
    }
