"""FastAPI entrypoint for NammaVerse AI Video Generator."""

from __future__ import annotations

import asyncio
import json
import logging
import shutil
import uuid
from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from app import db
from app.config import (
    ANIMATION_STYLES,
    ASPECT_RATIOS,
    DURATION_OPTIONS,
    GENERATED_VIDEOS_DIR,
    LANGUAGE_OPTIONS,
    VOICE_OPTIONS,
    estimate_generation_cost,
    get_system_readiness,
    settings,
)
from app.providers.base import VideoClipRequest
from app.providers.registry import get_story_planner, get_video_provider
from app.providers.story_gemini import PaidApprovalRequiredError
from app.providers.video_mock import VideoValidationError
from app.schemas import (
    AudioGenerateRequest,
    AudioGenerateResponse,
    CostEstimateRequest,
    CostEstimateResponse,
    CreateJobRequest,
    JobResponse,
    MockVideoGenerateRequest,
    MockVideoJobResponse,
    StoryPlanRequest,
    StoryPlanSchema,
)
from app.services.audio_processor import AudioProcessingError
from app.services.music_service import resolve_uploaded_music, save_uploaded_music
from app.services.scene_audio_service import AUDIO_SESSIONS_DIR, generate_story_audio
from app.services.subtitle_service import generate_srt_subtitles
from app.services.video_assembler import assemble_final_mp4
from app.services.video_mock_service import (
    cancel_mock_video_job,
    get_mock_video_job,
    safe_mock_clip_path,
    start_mock_video_job,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("nammaverse.api")

# In-memory cancellation registry and single-job lock
_cancel_flags: dict[str, bool] = {}
_job_lock = asyncio.Lock()
_active_tasks: dict[str, asyncio.Task] = {}


@asynccontextmanager
async def lifespan(_: FastAPI):
    GENERATED_VIDEOS_DIR.mkdir(parents=True, exist_ok=True)
    db.init_db()
    yield
    for task in list(_active_tasks.values()):
        task.cancel()


app = FastAPI(
    title="NammaVerse AI Video Generator API",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health() -> dict:
    return {
        "status": "ok",
        "app": "NammaVerse AI Video Generator",
        "readiness": get_system_readiness(),
        "active_jobs": db.count_active_jobs(),
        "max_concurrent_jobs": settings.max_concurrent_jobs,
    }


@app.get("/api/options")
def get_options() -> dict:
    return {
        "styles": ANIMATION_STYLES,
        "durations": DURATION_OPTIONS,
        "languages": LANGUAGE_OPTIONS,
        "voices": VOICE_OPTIONS,
        "aspect_ratios": ASPECT_RATIOS,
    }


@app.post("/api/jobs/estimate", response_model=CostEstimateResponse)
def estimate_job(req: CostEstimateRequest) -> dict:
    return estimate_generation_cost(req.duration_seconds, req.voice_mode)


@app.post("/api/jobs", response_model=JobResponse)
async def create_generation_job(req: CreateJobRequest) -> dict:
    estimate = estimate_generation_cost(req.duration_seconds, req.voice_mode)
    if estimate["requires_confirmation"] and not req.confirmed:
        raise HTTPException(
            status_code=400,
            detail="Explicit cost confirmation is required before starting paid API calls.",
        )

    readiness = get_system_readiness()
    if not readiness["ready"]:
        raise HTTPException(
            status_code=400,
            detail={
                "message": "Required local dependencies or API credentials are missing.",
                "missing_items": readiness["missing_items"],
                "setup_instructions": readiness["setup_instructions"],
            },
        )

    if _job_lock.locked() or db.count_active_jobs() >= settings.max_concurrent_jobs:
        raise HTTPException(
            status_code=409,
            detail="A generation job is already running. Cancel it or wait for it to finish.",
        )

    if req.music_id:
        try:
            resolve_uploaded_music(req.music_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    job_id = uuid.uuid4().hex[:12]
    _cancel_flags[job_id] = False
    job = db.create_job(
        {
            "id": job_id,
            "prompt": req.prompt.strip(),
            "style": req.style,
            "duration_seconds": req.duration_seconds,
            "language": req.language,
            "voice_mode": req.voice_mode,
            "aspect_ratio": req.aspect_ratio,
            "subtitles": req.subtitles,
            "video_provider": settings.video_provider,
            "tts_provider": "none" if req.voice_mode == "No Voice (Silent)" else settings.tts_provider,
            "status": "queued",
            "stage": "Queued for FREE MODE generation",
            "progress": 0,
            "estimated_cost_usd": estimate["estimated_total_usd"],
        }
    )

    task = asyncio.create_task(_run_generation_pipeline(job_id, music_id=req.music_id))
    _active_tasks[job_id] = task
    return job


@app.get("/api/jobs")
def list_recent_jobs() -> list[dict]:
    return db.list_jobs(limit=10)


@app.get("/api/jobs/{job_id}", response_model=JobResponse)
def get_job_status(job_id: str) -> dict:
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@app.post("/api/jobs/{job_id}/cancel", response_model=JobResponse)
def cancel_job(job_id: str) -> dict:
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if job["status"] in ("completed", "failed", "cancelled"):
        return job
    _cancel_flags[job_id] = True
    updated = db.update_job(
        job_id,
        status="cancelled",
        stage="Cancelled by user",
        error_message="Generation cancelled by user.",
    )
    return updated  # type: ignore[return-value]


@app.post("/api/stories/plan", response_model=StoryPlanSchema)
async def plan_story_endpoint(req: StoryPlanRequest) -> dict:
    planner = get_story_planner()
    try:
        plan = await planner.plan_story(
            prompt=req.prompt,
            style=req.style,
            duration_seconds=req.duration_seconds,
            language=req.language,
            voice_mode=req.voice_mode,
            allow_paid_api=req.allow_paid_api,
            use_mock=req.use_mock,
        )
        return asdict(plan)
    except PaidApprovalRequiredError as exc:
        raise HTTPException(
            status_code=402,
            detail={
                "code": "PAID_APPROVAL_REQUIRED",
                "message": str(exc),
            },
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Story planning failed")
        raise HTTPException(status_code=500, detail=f"Story planning failed: {exc}") from exc


@app.post("/api/audio/upload-music")
async def upload_background_music(file: UploadFile = File(...)) -> dict:
    try:
        content = await file.read()
        return save_uploaded_music(file.filename or "", content)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Music upload failed")
        raise HTTPException(status_code=500, detail=f"Music upload failed: {exc}") from exc


@app.post("/api/audio/generate", response_model=AudioGenerateResponse)
async def generate_audio_endpoint(req: AudioGenerateRequest) -> dict:
    try:
        return await generate_story_audio(
            story=req.story,
            voice_mode=req.voice_mode,
            language=req.language,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except AudioProcessingError as exc:
        logger.error("FFmpeg audio processing error: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Audio generation failed")
        raise HTTPException(status_code=500, detail=f"Audio generation failed: {exc}") from exc


@app.get("/api/audio/{session_id}/{filename}")
def get_generated_audio(session_id: str, filename: str):
    safe_session = Path(session_id).name
    safe_name = Path(filename).name
    if safe_session != session_id or safe_name != filename or not safe_name.endswith(".mp3"):
        raise HTTPException(status_code=400, detail="Invalid audio file path")
    audio_path = AUDIO_SESSIONS_DIR / safe_session / safe_name
    if not audio_path.is_file():
        raise HTTPException(status_code=404, detail="Generated audio file not found")
    return FileResponse(
        path=audio_path,
        media_type="audio/mpeg",
        filename=safe_name,
    )


@app.post("/api/videos/mock/generate", response_model=MockVideoJobResponse)
async def start_mock_video_endpoint(req: MockVideoGenerateRequest) -> dict:
    try:
        return start_mock_video_job(req)
    except (VideoValidationError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Failed to start mock video job")
        raise HTTPException(status_code=500, detail=f"Failed to start mock video job: {exc}") from exc


@app.get("/api/videos/mock/jobs/{job_id}", response_model=MockVideoJobResponse)
def get_mock_video_job_endpoint(job_id: str) -> dict:
    job = get_mock_video_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Mock video job not found")
    return job


@app.post("/api/videos/mock/jobs/{job_id}/cancel", response_model=MockVideoJobResponse)
def cancel_mock_video_job_endpoint(job_id: str) -> dict:
    job = cancel_mock_video_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Mock video job not found")
    return job


@app.get("/api/videos/mock/{job_id}/{filename}")
def get_mock_clip_file(job_id: str, filename: str):
    try:
        clip_path = safe_mock_clip_path(job_id, filename)
    except VideoValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not clip_path.is_file():
        raise HTTPException(status_code=404, detail="Mock video clip not found")
    return FileResponse(
        path=clip_path,
        media_type="video/mp4",
        filename=clip_path.name,
    )


@app.get("/api/videos/{filename}")
def get_generated_video(filename: str):
    safe_name = Path(filename).name
    if safe_name != filename or not safe_name.endswith(".mp4"):
        raise HTTPException(status_code=400, detail="Invalid video filename")
    video_path = GENERATED_VIDEOS_DIR / safe_name
    if not video_path.is_file():
        raise HTTPException(status_code=404, detail="Generated video not found")
    return FileResponse(
        path=video_path,
        media_type="video/mp4",
        filename=safe_name,
    )


async def _run_generation_pipeline(job_id: str, music_id: str | None = None) -> None:
    """Async FREE MODE pipeline: story -> Edge-TTS -> local animated scenes -> SRT -> FFmpeg MP4."""
    job_work_dir = GENERATED_VIDEOS_DIR / ".jobs" / job_id
    async with _job_lock:
        try:
            job = db.get_job(job_id)
            if not job:
                return

            if _cancel_flags.get(job_id):
                db.update_job(job_id, status="cancelled", stage="Cancelled by user")
                return

            if not settings.free_mode and settings.video_provider == "veo":
                db.update_job(
                    job_id,
                    status="failed",
                    stage="Paid Veo provider disabled",
                    error_message="Paid Veo generation is disabled. Use FREE MODE (APP_MODE=free).",
                )
                return

            job_work_dir.mkdir(parents=True, exist_ok=True)

            # 1. Story planning (local templates/mock — zero paid API calls)
            db.update_job(
                job_id,
                status="running",
                stage="Planning story & dialogue (FREE MODE)",
                progress=10,
            )
            planner = get_story_planner()
            story_plan = await planner.plan_story(
                prompt=job["prompt"],
                style=job["style"],
                duration_seconds=job["duration_seconds"],
                language=job["language"],
                voice_mode=job["voice_mode"],
                allow_paid_api=False,
                use_mock=True,
            )
            story_dict = asdict(story_plan)
            story_schema = StoryPlanSchema.model_validate(story_dict)
            db.update_job(
                job_id,
                story_json=json.dumps(story_dict, ensure_ascii=False),
                progress=20,
            )

            if _cancel_flags.get(job_id):
                db.update_job(job_id, status="cancelled", stage="Cancelled by user")
                return

            # 2. Speech synthesis (Edge-TTS, unless user chose No Voice)
            voice_audio_path: Path | None = None
            scene_durations: list[float] = []

            if job["voice_mode"] != "No Voice (Silent)":
                db.update_job(
                    job_id,
                    stage=f"Generating {job['language']} character voices (Edge-TTS)",
                    progress=30,
                )
                audio_result = await generate_story_audio(
                    story=story_schema,
                    voice_mode=job["voice_mode"],
                    language=job["language"],
                    session_id=f"job_{job_id}",
                )
                voice_audio_path = AUDIO_SESSIONS_DIR / f"job_{job_id}" / audio_result["master_audio_filename"]
                scene_durations = [float(s["duration_seconds"]) for s in audio_result["scenes"]]
            else:
                scene_durations = [float(s.target_duration_seconds) for s in story_schema.scenes]

            if _cancel_flags.get(job_id):
                db.update_job(job_id, status="cancelled", stage="Cancelled by user")
                return

            # 3. Local animated scene generation (Python Pillow + FFmpeg zoompan)
            resolution = "720x1280" if job["aspect_ratio"] == "9:16" else "1280x720"
            provider_name = "local_animated" if settings.free_mode else settings.video_provider
            video_provider = get_video_provider(
                provider_name=provider_name,
                style=job["style"],
                allowed_root=job_work_dir,
            )

            scene_video_paths: list[Path] = []
            total_scenes = len(story_schema.scenes)

            for idx, (scene, target_dur) in enumerate(zip(story_schema.scenes, scene_durations)):
                if _cancel_flags.get(job_id):
                    db.update_job(job_id, status="cancelled", stage="Cancelled by user")
                    return

                pct = 40 + int(round(((idx) / max(1, total_scenes)) * 40))
                db.update_job(
                    job_id,
                    stage=f"Animating scene {idx + 1}/{total_scenes} locally ({job['style']})",
                    progress=pct,
                )

                clip_path = job_work_dir / f"scene_{scene.scene_number:02d}.mp4"
                clip_result = await video_provider.generate_clip(
                    VideoClipRequest(
                        scene_id=f"scene_{scene.scene_number:02d}",
                        prompt=scene.visual_prompt,
                        duration_seconds=max(1.5, min(30.0, target_dur)),
                        resolution=resolution,
                        frame_rate=24,
                        output_path=clip_path,
                    ),
                    is_cancelled=lambda jid=job_id: _cancel_flags.get(jid, False),
                )
                if clip_result.status == "cancelled":
                    db.update_job(job_id, status="cancelled", stage="Cancelled by user")
                    return
                scene_video_paths.append(clip_path)

            if _cancel_flags.get(job_id):
                db.update_job(job_id, status="cancelled", stage="Cancelled by user")
                return

            # 4. Local SRT subtitle generation
            subtitles_path: Path | None = None
            if job["subtitles"]:
                db.update_job(job_id, stage="Generating local SRT subtitles", progress=84)
                subtitles_path = GENERATED_VIDEOS_DIR / f"{job_id}.srt"
                generate_srt_subtitles(
                    story=story_schema,
                    scene_durations=scene_durations,
                    output_path=subtitles_path,
                    gap_between_scenes=0.25,
                )

            # 5. Optional uploaded background music
            music_path = resolve_uploaded_music(music_id) if music_id else None

            # 6. Final MP4 assembly via FFmpeg
            db.update_job(job_id, stage="Assembling final MP4 with FFmpeg", progress=90)
            output_filename = f"{job_id}.mp4"
            final_mp4_path = GENERATED_VIDEOS_DIR / output_filename

            await assemble_final_mp4(
                scene_video_paths=scene_video_paths,
                voice_audio_path=voice_audio_path,
                output_mp4_path=final_mp4_path,
                music_audio_path=music_path,
                subtitles_srt_path=subtitles_path,
            )

            db.update_job(
                job_id,
                status="completed",
                stage="Completed (FREE MODE MP4 ready)",
                progress=100,
                output_filename=output_filename,
            )
            logger.info("FREE MODE job %s completed -> %s", job_id, final_mp4_path)

        except asyncio.CancelledError:
            db.update_job(
                job_id,
                status="cancelled",
                stage="Cancelled",
                error_message="Generation task was cancelled.",
            )
        except Exception as exc:
            logger.exception("FREE MODE generation job %s failed", job_id)
            db.update_job(
                job_id,
                status="failed",
                stage="Failed",
                error_message=str(exc),
            )
        finally:
            try:
                shutil.rmtree(job_work_dir, ignore_errors=True)
            except OSError:
                pass
            _active_tasks.pop(job_id, None)
            _cancel_flags.pop(job_id, None)
