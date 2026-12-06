"""Orchestrates multi-character TTS synthesis and FFmpeg per-scene audio assembly."""

from __future__ import annotations

import logging
import uuid
from pathlib import Path

from app.config import GENERATED_VIDEOS_DIR, settings
from app.providers.base import CharacterProfile, DialogueLine
from app.providers.registry import get_tts_provider
from app.schemas import StoryPlanSchema
from app.services.audio_processor import combine_audio_segments

logger = logging.getLogger("nammaverse.scene_audio_service")
AUDIO_SESSIONS_DIR = GENERATED_VIDEOS_DIR / "audio_sessions"


async def generate_story_audio(
    story: StoryPlanSchema,
    voice_mode: str,
    language: str | None = None,
    session_id: str | None = None,
) -> dict:
    """Synthesize per-line speech, assemble per-scene MP3s and master MP3 via FFmpeg."""
    if voice_mode == "No Voice (Silent)":
        raise ValueError(
            "Voice mode is 'No Voice (Silent)'. Select Narrator, Male, Female, or Multiple Characters to generate audio."
        )

    effective_language = (language or story.language or "English").strip()
    sid = session_id or uuid.uuid4().hex[:12]
    session_dir = AUDIO_SESSIONS_DIR / sid
    lines_dir = session_dir / "lines"
    lines_dir.mkdir(parents=True, exist_ok=True)

    tts = get_tts_provider()
    characters = [
        CharacterProfile(
            name=c.name,
            role=c.role,
            gender=c.gender,
            voice_style=c.voice_style,
        )
        for c in story.characters
    ]
    all_lines = [
        DialogueLine(
            speaker=ln.speaker,
            kind=ln.kind,
            gender=ln.gender,
            text=ln.text,
            emotion=ln.emotion,
        )
        for scene in story.scenes
        for ln in scene.lines
    ]

    voice_assignments = tts.assign_voices(
        characters=characters,
        lines=all_lines,
        language=effective_language,
        voice_mode=voice_mode,
    )

    scene_outputs: list[dict] = []
    scene_audio_paths: list[Path] = []

    for scene in story.scenes:
        scene_line_paths: list[Path] = []
        scene_speakers: list[str] = []

        for line_idx, line in enumerate(scene.lines, start=1):
            speaker_key = line.speaker.strip() or "Narrator"
            if speaker_key not in scene_speakers:
                scene_speakers.append(speaker_key)

            voice_cfg = voice_assignments.get(speaker_key)
            raw_line_path = lines_dir / f"scene_{scene.scene_number:02d}_line_{line_idx:02d}.mp3"

            await tts.synthesize_line(
                text=line.text,
                language=effective_language,
                speaker=speaker_key,
                gender=line.gender,
                voice_mode=voice_mode,
                output_path=raw_line_path,
                voice_override=voice_cfg,
            )
            scene_line_paths.append(raw_line_path)

        scene_filename = f"scene_{scene.scene_number:02d}.mp3"
        scene_mp3_path = session_dir / scene_filename
        combined = combine_audio_segments(
            input_files=scene_line_paths,
            output_path=scene_mp3_path,
            gap_seconds=0.30,
        )
        scene_audio_paths.append(scene_mp3_path)

        scene_outputs.append(
            {
                "scene_number": scene.scene_number,
                "title": scene.title,
                "filename": scene_filename,
                "audio_url": f"/api/audio/{sid}/{scene_filename}",
                "duration_seconds": combined["duration_seconds"],
                "line_count": len(scene.lines),
                "speakers": scene_speakers,
            }
        )

    master_filename = "master_audio.mp3"
    master_path = session_dir / master_filename
    master_info = combine_audio_segments(
        input_files=scene_audio_paths,
        output_path=master_path,
        gap_seconds=0.25,
    )

    logger.info(
        "Generated audio session=%s scenes=%d total_duration=%.2fs",
        sid,
        len(scene_outputs),
        master_info["duration_seconds"],
    )

    return {
        "session_id": sid,
        "tts_provider": settings.tts_provider,
        "language": effective_language,
        "voice_mode": voice_mode,
        "voice_assignments": voice_assignments,
        "scenes": scene_outputs,
        "master_audio_filename": master_filename,
        "master_audio_url": f"/api/audio/{sid}/{master_filename}",
        "total_duration_seconds": master_info["duration_seconds"],
    }
