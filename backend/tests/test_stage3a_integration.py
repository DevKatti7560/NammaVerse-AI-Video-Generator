"""Stage 3A FastAPI integration tests for mock video generation endpoints."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import requests

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.providers.video_mock import probe_video_metadata

FASTAPI_URL = "http://127.0.0.1:8000"


def main() -> None:
    # 1. Confirm FFmpeg and FFprobe readiness via /api/health
    health = requests.get(f"{FASTAPI_URL}/api/health", timeout=10)
    health.raise_for_status()
    health_data = health.json()
    assert health_data["readiness"]["has_ffmpeg"] is True
    assert health_data["readiness"]["has_ffprobe"] is True
    print("1. Health readiness confirmed (FFmpeg + FFprobe available).")

    # 2. Validation and error-handling checks
    bad_provider = requests.post(
        f"{FASTAPI_URL}/api/videos/mock/generate",
        json={
            "provider": "veo",
            "scenes": [{"scene_id": "scene_01", "prompt": "Test", "duration": 2.0}],
        },
        timeout=10,
    )
    assert bad_provider.status_code == 400, bad_provider.text
    print("2a. Veo block check HTTP 400:", bad_provider.json())

    bad_format = requests.post(
        f"{FASTAPI_URL}/api/videos/mock/generate",
        json={
            "output_format": "avi",
            "scenes": [{"scene_id": "scene_01", "prompt": "Test", "duration": 2.0}],
        },
        timeout=10,
    )
    assert bad_format.status_code == 400, bad_format.text
    print("2b. Unsupported format check HTTP 400:", bad_format.json())

    bad_duration = requests.post(
        f"{FASTAPI_URL}/api/videos/mock/generate",
        json={
            "scenes": [{"scene_id": "scene_01", "prompt": "Test", "duration": 999.0}],
        },
        timeout=10,
    )
    assert bad_duration.status_code == 400, bad_duration.text
    print("2c. Invalid duration check HTTP 400:", bad_duration.json())

    missing_job = requests.get(f"{FASTAPI_URL}/api/videos/mock/jobs/doesnotexist", timeout=10)
    assert missing_job.status_code == 404
    print("2d. Missing job check HTTP 404:", missing_job.json())

    # 3. Start multi-scene mock video generation job
    payload = {
        "aspect_ratio": "16:9",
        "frame_rate": 24,
        "output_format": "mp4",
        "provider": "mock",
        "scenes": [
            {
                "scene_id": "scene_01",
                "prompt": "Anime sunrise over Nandi Hills with warm golden light",
                "duration": 2.0,
            },
            {
                "scene_id": "scene_02",
                "prompt": "Two friends launching a solar glider from a grassy ridge",
                "duration": 3.0,
            },
        ],
    }
    start_res = requests.post(
        f"{FASTAPI_URL}/api/videos/mock/generate",
        json=payload,
        timeout=10,
    )
    start_res.raise_for_status()
    job = start_res.json()
    job_id = job["job_id"]
    print("\n3. Started Mock Video Job:")
    print(json.dumps(job, indent=2))

    # 4. Poll job status until completion (max 30s)
    deadline = time.time() + 30.0
    while job["status"] in ("queued", "running"):
        if time.time() > deadline:
            raise TimeoutError("Timed out waiting for mock video job to complete")
        time.sleep(0.5)
        poll_res = requests.get(f"{FASTAPI_URL}/api/videos/mock/jobs/{job_id}", timeout=10)
        poll_res.raise_for_status()
        job = poll_res.json()

    print("\n4. Final Mock Video Job Status:")
    print(json.dumps(job, indent=2))
    assert job["status"] == "completed"
    assert job["progress"] == 100
    assert job["completed_scenes"] == 2
    assert len(job["clips"]) == 2

    # 5. Inspect generated files with FFprobe and test file serving endpoint
    print("\n5. FFprobe & HTTP File Verification:")
    for clip in job["clips"]:
        clip_path = Path(clip["output_path"])
        assert clip_path.is_file(), f"Missing clip: {clip_path}"
        size = clip_path.stat().st_size
        assert size > 0, f"Empty clip: {clip_path}"
        meta = probe_video_metadata(clip_path)
        assert meta["codec"] == "h264"
        assert meta["resolution"] == "1280x720"
        assert int(round(meta["frame_rate"])) == 24
        assert meta["duration_seconds"] >= 1.8

        file_res = requests.get(f"{FASTAPI_URL}{clip['clip_url']}", timeout=10)
        file_res.raise_for_status()
        assert "video/mp4" in file_res.headers.get("content-type", "")
        assert len(file_res.content) == size
        print(
            f"  - {clip_path} | size={size} bytes | codec={meta['codec']} | "
            f"res={meta['resolution']} | fps={meta['frame_rate']} | dur={meta['duration_seconds']}s"
        )

    print("\nALL STAGE 3A INTEGRATION TESTS PASSED.")


if __name__ == "__main__":
    main()
