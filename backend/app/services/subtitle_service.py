"""Local SRT subtitle generation from story scenes and measured durations."""

from __future__ import annotations

from pathlib import Path

from app.schemas import StoryPlanSchema


def _format_srt_timestamp(seconds: float) -> str:
    total_ms = max(0, int(round(seconds * 1000)))
    hours = total_ms // 3_600_000
    minutes = (total_ms % 3_600_000) // 60_000
    secs = (total_ms % 60_000) // 1000
    millis = total_ms % 1000
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def generate_srt_subtitles(
    story: StoryPlanSchema,
    scene_durations: list[float],
    output_path: Path,
    gap_between_scenes: float = 0.25,
) -> Path:
    """Create a UTF-8 .srt file aligned to each scene's measured audio/video duration."""
    if len(scene_durations) != len(story.scenes):
        raise ValueError("scene_durations length must match story.scenes length.")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    entries: list[str] = []
    cue_index = 1
    cursor = 0.0

    for scene_idx, (scene, scene_dur) in enumerate(zip(story.scenes, scene_durations)):
        lines = [ln for ln in scene.lines if ln.text.strip()]
        if not lines:
            cursor += scene_dur + (gap_between_scenes if scene_idx < len(story.scenes) - 1 else 0.0)
            continue

        weights = [max(4, len(ln.text.strip())) for ln in lines]
        total_weight = sum(weights)
        usable_dur = max(0.5, scene_dur - 0.1)

        line_cursor = cursor
        for line_idx, (line, weight) in enumerate(zip(lines, weights)):
            if line_idx == len(lines) - 1:
                end_time = cursor + usable_dur
            else:
                slice_dur = usable_dur * (weight / total_weight)
                end_time = min(cursor + usable_dur, line_cursor + max(0.4, slice_dur))

            speaker_prefix = (
                f"[{line.speaker}] "
                if line.kind == "dialogue" and line.speaker.lower() != "narrator"
                else ""
            )
            caption_text = f"{speaker_prefix}{line.text.strip()}"

            entries.append(
                f"{cue_index}\n"
                f"{_format_srt_timestamp(line_cursor)} --> {_format_srt_timestamp(end_time)}\n"
                f"{caption_text}\n"
            )
            cue_index += 1
            line_cursor = end_time

        cursor += scene_dur + (gap_between_scenes if scene_idx < len(story.scenes) - 1 else 0.0)

    output_path.write_text("\n".join(entries), encoding="utf-8")
    return output_path
