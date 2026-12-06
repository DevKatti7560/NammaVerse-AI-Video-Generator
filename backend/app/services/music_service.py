"""Local background music upload validation and storage."""

from __future__ import annotations

import re
import uuid
from pathlib import Path

from app.config import GENERATED_VIDEOS_DIR
from app.services.audio_processor import AudioProcessingError, probe_audio_duration

MUSIC_UPLOADS_DIR = GENERATED_VIDEOS_DIR / "music_uploads"
ALLOWED_MUSIC_EXTS = {".mp3", ".wav", ".m4a", ".ogg", ".aac"}
MAX_MUSIC_BYTES = 25 * 1024 * 1024


def save_uploaded_music(original_filename: str, content: bytes) -> dict:
    """Validate and save user-uploaded background music locally."""
    if not original_filename:
        raise ValueError("Uploaded audio file must have a filename.")

    ext = Path(original_filename).suffix.lower()
    if ext not in ALLOWED_MUSIC_EXTS:
        raise ValueError(
            f"Unsupported audio format '{ext or '(none)'}'. Allowed: {sorted(ALLOWED_MUSIC_EXTS)}"
        )

    if not content:
        raise ValueError("Uploaded audio file is empty.")
    if len(content) > MAX_MUSIC_BYTES:
        raise ValueError("Background music file exceeds 25 MB limit.")

    MUSIC_UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    music_id = uuid.uuid4().hex[:12]
    dest = MUSIC_UPLOADS_DIR / f"{music_id}{ext}"
    dest.write_bytes(content)

    try:
        duration = probe_audio_duration(dest)
    except AudioProcessingError as exc:
        dest.unlink(missing_ok=True)
        raise ValueError(f"Uploaded file is not a valid audio track: {exc}") from exc

    if duration <= 0.1:
        dest.unlink(missing_ok=True)
        raise ValueError("Uploaded background music track has zero duration.")

    return {
        "music_id": music_id,
        "filename": dest.name,
        "original_filename": Path(original_filename).name,
        "duration_seconds": duration,
        "size_bytes": len(content),
    }


def resolve_uploaded_music(music_id: str) -> Path | None:
    """Look up a previously uploaded background music file by music_id."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", music_id):
        raise ValueError("Invalid music_id.")
    if not MUSIC_UPLOADS_DIR.is_dir():
        return None
    for ext in ALLOWED_MUSIC_EXTS:
        candidate = MUSIC_UPLOADS_DIR / f"{music_id}{ext}"
        if candidate.is_file():
            return candidate
    raise ValueError(f"Uploaded background music '{music_id}' was not found.")
