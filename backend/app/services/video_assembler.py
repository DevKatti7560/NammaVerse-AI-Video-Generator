"""FFmpeg assembler combining animated scene clips, voice audio, uploaded music, and SRT subtitles into MP4."""

from __future__ import annotations

import asyncio
import logging
import subprocess
from pathlib import Path
from typing import Optional

from app.providers.video_mock import VideoGenerationError, _require_video_tools, probe_video_metadata

logger = logging.getLogger("nammaverse.video_assembler")


def _escape_ffmpeg_filter_path(path: Path) -> str:
    """Escape Windows path characters for FFmpeg subtitles filter."""
    posix = path.resolve().as_posix()
    return posix.replace(":", "\\:").replace("'", "\\'")


async def assemble_final_mp4(
    scene_video_paths: list[Path],
    voice_audio_path: Optional[Path],
    output_mp4_path: Path,
    music_audio_path: Optional[Path] = None,
    subtitles_srt_path: Optional[Path] = None,
    music_volume: float = 0.18,
    gap_seconds: float = 0.25,
) -> dict:
    """Concatenate scene clips, mux voice + optional background music, burn subtitles, and write MP4."""
    if not scene_video_paths:
        raise ValueError("At least one scene video clip is required.")

    for p in scene_video_paths:
        if not p.is_file() or p.stat().st_size == 0:
            raise VideoGenerationError(f"Missing or empty scene clip: {p}")

    ffmpeg, _ = _require_video_tools()
    output_mp4_path.parent.mkdir(parents=True, exist_ok=True)

    work_dir = output_mp4_path.parent / f".work_{output_mp4_path.stem}"
    work_dir.mkdir(parents=True, exist_ok=True)
    concat_video_path = work_dir / "concat_video.mp4"

    # Step 1: Concatenate all scene video clips cleanly (uniform 24fps H.264)
    cmd_concat: list[str] = [ffmpeg, "-nostdin", "-y"]
    for p in scene_video_paths:
        cmd_concat.extend(["-i", str(p)])

    v_labels: list[str] = []
    v_filters: list[str] = []
    for idx in range(len(scene_video_paths)):
        lbl = f"v{idx}"
        # Append short black pause frame at the end of every scene except last if gap > 0
        if gap_seconds > 0 and idx < len(scene_video_paths) - 1:
            v_filters.append(
                f"[{idx}:v]tpad=stop_mode=clone:stop_duration={gap_seconds:.3f},setsar=1[{lbl}]"
            )
        else:
            v_filters.append(f"[{idx}:v]setsar=1[{lbl}]")
        v_labels.append(f"[{lbl}]")

    v_filters.append(f"{''.join(v_labels)}concat=n={len(v_labels)}:v=1:a=0[vcat]")
    if subtitles_srt_path and subtitles_srt_path.is_file() and subtitles_srt_path.stat().st_size > 0:
        esc_srt = _escape_ffmpeg_filter_path(subtitles_srt_path)
        v_filters.append(
            f"[vcat]subtitles='{esc_srt}':force_style='FontName=Arial,FontSize=20,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BackColour=&H80000000,BorderStyle=1,Outline=2,MarginV=28'[vout]"
        )
        final_v_label = "[vout]"
    else:
        final_v_label = "[vcat]"

    cmd_concat.extend(
        [
            "-filter_complex",
            ";".join(v_filters),
            "-map",
            final_v_label,
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-pix_fmt",
            "yuv420p",
            "-r",
            "24",
            str(concat_video_path),
        ]
    )

    proc_v = await asyncio.to_thread(
        subprocess.run,
        cmd_concat,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc_v.returncode != 0:
        raise VideoGenerationError(
            f"FFmpeg video concat/subtitle step failed: {proc_v.stderr.strip()[-700:]}"
        )

    video_meta = probe_video_metadata(concat_video_path)
    total_video_dur = max(0.5, video_meta["duration_seconds"])

    # Step 2: Mux video with voice audio and/or uploaded background music
    has_voice = voice_audio_path is not None and voice_audio_path.is_file() and voice_audio_path.stat().st_size > 0
    has_music = music_audio_path is not None and music_audio_path.is_file() and music_audio_path.stat().st_size > 0

    if has_voice and has_music:
        cmd_mux = [
            ffmpeg,
            "-nostdin",
            "-y",
            "-i",
            str(concat_video_path),
            "-i",
            str(voice_audio_path),
            "-stream_loop",
            "-1",
            "-i",
            str(music_audio_path),
            "-filter_complex",
            (
                f"[1:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo[voice];"
                f"[2:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo,"
                f"atrim=0:{total_video_dur:.3f},volume={music_volume:.2f}[bgm];"
                f"[voice][bgm]amix=inputs=2:duration=first:dropout_transition=2,dynaudnorm=f=150:g=15[aout]"
            ),
            "-map",
            "0:v",
            "-map",
            "[aout]",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-shortest",
            "-movflags",
            "+faststart",
            str(output_mp4_path),
        ]
    elif has_voice:
        cmd_mux = [
            ffmpeg,
            "-nostdin",
            "-y",
            "-i",
            str(concat_video_path),
            "-i",
            str(voice_audio_path),
            "-map",
            "0:v",
            "-map",
            "1:a",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-shortest",
            "-movflags",
            "+faststart",
            str(output_mp4_path),
        ]
    elif has_music:
        cmd_mux = [
            ffmpeg,
            "-nostdin",
            "-y",
            "-i",
            str(concat_video_path),
            "-stream_loop",
            "-1",
            "-i",
            str(music_audio_path),
            "-filter_complex",
            (
                f"[1:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo,"
                f"atrim=0:{total_video_dur:.3f},volume={max(music_volume, 0.35):.2f}[aout]"
            ),
            "-map",
            "0:v",
            "-map",
            "[aout]",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-shortest",
            "-movflags",
            "+faststart",
            str(output_mp4_path),
        ]
    else:
        # Explicit No Voice (Silent) and no background music
        cmd_mux = [
            ffmpeg,
            "-nostdin",
            "-y",
            "-i",
            str(concat_video_path),
            "-c:v",
            "copy",
            "-an",
            "-movflags",
            "+faststart",
            str(output_mp4_path),
        ]

    proc_mux = await asyncio.to_thread(
        subprocess.run,
        cmd_mux,
        capture_output=True,
        text=True,
        check=False,
    )

    try:
        concat_video_path.unlink(missing_ok=True)
        work_dir.rmdir()
    except OSError:
        pass

    if proc_mux.returncode != 0:
        raise VideoGenerationError(
            f"FFmpeg final MP4 mux failed: {proc_mux.stderr.strip()[-700:]}"
        )

    final_meta = probe_video_metadata(output_mp4_path)
    logger.info(
        "Assembled final MP4 %s | size=%d bytes | dur=%.2fs | res=%s",
        output_mp4_path.name,
        final_meta["size_bytes"],
        final_meta["duration_seconds"],
        final_meta["resolution"],
    )
    return {
        "output_path": str(output_mp4_path),
        "filename": output_mp4_path.name,
        **final_meta,
    }
