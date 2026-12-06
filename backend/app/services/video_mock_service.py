"""Async multi-scene mock video generation service for Stage 3A."""

from __future__ import annotations

import asyncio
import logging
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

from app.config import GENERATED_VIDEOS_DIR
from app.providers.base import VideoClipRequest
from app.providers.registry import get_video_provider
from app.providers.video_mock import (
    SUPPORTED_RESOLUTIONS,
    VideoGenerationError,
    VideoValidationError,
    validate_clip_request,
)
from app.schemas import MockVideoGenerateRequest

logger = logging.getLogger("nammaverse.video_mock_service")

MOCK_CLIPS_DIR = GENERATED_VIDEOS_DIR / "mock_clips"

_mock_jobs: dict[str, dict] = {}
_mock_cancel_flags: dict[str, bool] = {}
_mock_tasks: dict[str, asyncio.Task] = {}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def resolve_default_resolution(aspect_ratio: str, explicit_resolution: str | None) -> str:
    if explicit_resolution:
        return explicit_resolution.strip()
    return "720x1280" if aspect_ratio == "9:16" else "1280x720"


def validate_mock_video_request(req: MockVideoGenerateRequest) -> tuple[str, list[dict]]:
    """Validate format, provider, resolutions, durations, and safe scene IDs upfront."""
    if req.output_format.strip().lower().lstrip(".") != "mp4":
        raise VideoValidationError(
            f"Unsupported output format '{req.output_format}'. Only 'mp4' is supported."
        )

    # Validate provider via registry (blocks real Veo in Stage 3A)
    get_video_provider(req.provider)

    default_res = resolve_default_resolution(req.aspect_ratio, req.resolution)
    if default_res not in SUPPORTED_RESOLUTIONS:
        raise VideoValidationError(
            f"Unsupported resolution '{default_res}'. Allowed: {sorted(SUPPORTED_RESOLUTIONS)}."
        )

    validated_scenes: list[dict] = []
    seen_ids: set[str] = set()

    for scene in req.scenes:
        sid = scene.scene_id.strip()
        if sid in seen_ids:
            raise VideoValidationError(f"Duplicate scene_id '{sid}' in request.")
        seen_ids.add(sid)

        res = (scene.resolution or default_res).strip()
        fps = scene.frame_rate if scene.frame_rate is not None else req.frame_rate

        # Validate against dry-run path inside MOCK_CLIPS_DIR before launching background job
        dry_path = MOCK_CLIPS_DIR / "_dry_run" / f"{sid}.mp4"
        validate_clip_request(
            VideoClipRequest(
                scene_id=sid,
                prompt=scene.prompt.strip(),
                duration_seconds=scene.duration,
                resolution=res,
                frame_rate=fps,
                output_path=dry_path,
            ),
            allowed_root=MOCK_CLIPS_DIR,
        )
        validated_scenes.append(
            {
                "scene_id": sid,
                "prompt": scene.prompt.strip(),
                "duration": float(scene.duration),
                "resolution": res,
                "frame_rate": int(fps),
            }
        )

    return req.provider.strip().lower(), validated_scenes


def start_mock_video_job(req: MockVideoGenerateRequest) -> dict:
    """Validate request, register an async multi-scene mock video job, and start it."""
    provider_name, scenes = validate_mock_video_request(req)
    job_id = uuid.uuid4().hex[:12]
    job_dir = MOCK_CLIPS_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)

    now = _now_iso()
    clips = [
        {
            "scene_id": s["scene_id"],
            "prompt": s["prompt"],
            "duration": s["duration"],
            "resolution": s["resolution"],
            "frame_rate": s["frame_rate"],
            "output_path": str(job_dir / f"{s['scene_id']}.mp4"),
            "clip_url": None,
            "status": "pending",
            "provider": provider_name,
            "codec": None,
            "file_size_bytes": 0,
            "error_message": None,
        }
        for s in scenes
    ]

    job = {
        "job_id": job_id,
        "provider": provider_name,
        "status": "queued",
        "stage": "Queued for mock clip generation",
        "progress": 0,
        "total_scenes": len(scenes),
        "completed_scenes": 0,
        "clips": clips,
        "error_message": None,
        "created_at": now,
        "updated_at": now,
    }
    _mock_jobs[job_id] = job
    _mock_cancel_flags[job_id] = False

    task = asyncio.create_task(_process_mock_video_job(job_id))
    _mock_tasks[job_id] = task
    return _snapshot(job)


def get_mock_video_job(job_id: str) -> dict | None:
    job = _mock_jobs.get(job_id)
    return _snapshot(job) if job else None


def cancel_mock_video_job(job_id: str) -> dict | None:
    job = _mock_jobs.get(job_id)
    if not job:
        return None
    if job["status"] in ("completed", "failed", "cancelled"):
        return _snapshot(job)
    _mock_cancel_flags[job_id] = True
    job["status"] = "cancelled"
    job["stage"] = "Cancelled by user"
    job["error_message"] = "Mock video generation cancelled by user."
    job["updated_at"] = _now_iso()
    return _snapshot(job)


async def _process_mock_video_job(job_id: str) -> None:
    job = _mock_jobs[job_id]
    provider = get_video_provider(job["provider"])
    total = job["total_scenes"]

    try:
        job["status"] = "running"
        job["stage"] = f"Generating 0/{total} mock clips"
        job["updated_at"] = _now_iso()

        for idx, clip_entry in enumerate(job["clips"]):
            if _mock_cancel_flags.get(job_id):
                clip_entry["status"] = "cancelled"
                job["status"] = "cancelled"
                job["stage"] = "Cancelled by user"
                job["updated_at"] = _now_iso()
                return

            clip_entry["status"] = "running"
            job["stage"] = f"Generating clip {idx + 1}/{total} ({clip_entry['scene_id']})"
            job["updated_at"] = _now_iso()

            output_path = Path(clip_entry["output_path"])
            result = await provider.generate_clip(
                VideoClipRequest(
                    scene_id=clip_entry["scene_id"],
                    prompt=clip_entry["prompt"],
                    duration_seconds=clip_entry["duration"],
                    resolution=clip_entry["resolution"],
                    frame_rate=clip_entry["frame_rate"],
                    output_path=output_path,
                ),
                is_cancelled=lambda jid=job_id: _mock_cancel_flags.get(jid, False),
            )

            clip_entry["status"] = result.status
            clip_entry["duration"] = result.duration_seconds
            clip_entry["resolution"] = result.resolution
            clip_entry["frame_rate"] = result.frame_rate
            clip_entry["codec"] = result.codec
            clip_entry["file_size_bytes"] = result.file_size_bytes
            clip_entry["error_message"] = result.error_message

            if result.status == "completed":
                clip_entry["clip_url"] = f"/api/videos/mock/{job_id}/{output_path.name}"
                job["completed_scenes"] += 1
                job["progress"] = int(round((job["completed_scenes"] / total) * 100))
            elif result.status == "cancelled":
                job["status"] = "cancelled"
                job["stage"] = "Cancelled by user"
                job["updated_at"] = _now_iso()
                return
            else:
                raise VideoGenerationError(
                    result.error_message or f"Failed generating clip {clip_entry['scene_id']}"
                )

            job["updated_at"] = _now_iso()

        job["status"] = "completed"
        job["stage"] = f"Completed {total}/{total} mock clips"
        job["progress"] = 100
        job["updated_at"] = _now_iso()
        logger.info("Mock video job %s completed (%d clips).", job_id, total)

    except asyncio.CancelledError:
        job["status"] = "cancelled"
        job["stage"] = "Cancelled"
        job["error_message"] = "Mock video job was cancelled."
        job["updated_at"] = _now_iso()
    except Exception as exc:
        logger.exception("Mock video job %s failed", job_id)
        job["status"] = "failed"
        job["stage"] = "Failed"
        job["error_message"] = str(exc)
        job["updated_at"] = _now_iso()
    finally:
        _mock_tasks.pop(job_id, None)
        _mock_cancel_flags.pop(job_id, None)


def safe_mock_clip_path(job_id: str, filename: str) -> Path:
    """Resolve a safe mock clip path inside MOCK_CLIPS_DIR."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", job_id):
        raise VideoValidationError("Invalid job_id")
    safe_name = Path(filename).name
    if safe_name != filename or not safe_name.lower().endswith(".mp4"):
        raise VideoValidationError("Invalid clip filename")
    return MOCK_CLIPS_DIR / job_id / safe_name


def _snapshot(job: dict) -> dict:
    return {
        **job,
        "clips": [dict(c) for c in job["clips"]],
    }
