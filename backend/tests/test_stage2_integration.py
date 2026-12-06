"""Stage 2 end-to-end integration test against live FastAPI and Vite proxy."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import requests

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import GENERATED_VIDEOS_DIR, resolve_binary, settings

FASTAPI_URL = "http://127.0.0.1:8000"
VITE_URL = "http://127.0.0.1:5173"


def inspect_with_ffprobe(path: Path) -> dict:
    ffprobe = resolve_binary(settings.ffprobe_path)
    assert ffprobe, "ffprobe binary could not be resolved"
    proc = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=format_name,duration,size,bit_rate",
            "-show_entries",
            "stream=codec_name,codec_type,sample_rate,channels",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(proc.stdout)


def main() -> None:
    # 1. Health & options direct check
    health_res = requests.get(f"{FASTAPI_URL}/api/health", timeout=10)
    health_res.raise_for_status()
    health_data = health_res.json()
    print("1. FastAPI /api/health:", json.dumps(health_data, indent=2))
    assert health_data["status"] == "ok"
    assert health_data["readiness"]["has_ffmpeg"] is True
    assert health_data["readiness"]["has_ffprobe"] is True

    opts_res = requests.get(f"{FASTAPI_URL}/api/options", timeout=10)
    opts_res.raise_for_status()
    assert "Kannada" in opts_res.json()["languages"]

    # 2. Frontend HTML check
    html_res = requests.get(f"{VITE_URL}/", timeout=10)
    html_res.raise_for_status()
    assert "NammaVerse AI Video Generator" in html_res.text
    print("2. Vite HTML served HTTP", html_res.status_code)

    # 3. Story planning API via Vite proxy (Mock Gemini mode - zero paid calls)
    story_payload = {
        "prompt": "A young inventor in Mysuru builds a solar-powered paper glider.",
        "style": "Anime",
        "duration_seconds": 30,
        "language": "English",
        "voice_mode": "Multiple Characters",
        "allow_paid_api": False,
        "use_mock": True,
    }
    story_res = requests.post(
        f"{VITE_URL}/api/stories/plan",
        json=story_payload,
        timeout=15,
    )
    story_res.raise_for_status()
    story = story_res.json()
    print("\n3. Story Planning Response (via Vite proxy):")
    print(json.dumps(story, indent=2, ensure_ascii=False))

    assert story["source"] == "mock_fallback"
    assert len(story["scenes"]) == 4
    assert len(story["characters"]) >= 3
    for scene in story["scenes"]:
        assert scene["visual_prompt"]
        assert scene["narration"]
        assert scene["target_duration_seconds"] > 0
        assert len(scene["lines"]) >= 1

    # 4. Multi-character voice generation via Vite proxy (Edge-TTS + FFmpeg)
    audio_payload = {
        "story": story,
        "voice_mode": "Multiple Characters",
        "language": "English",
    }
    audio_res = requests.post(
        f"{VITE_URL}/api/audio/generate",
        json=audio_payload,
        timeout=120,
    )
    audio_res.raise_for_status()
    audio_data = audio_res.json()
    print("\n4. Audio Generation Response (via Vite proxy):")
    print(json.dumps(audio_data, indent=2))

    session_id = audio_data["session_id"]
    assert len(audio_data["voice_assignments"]) >= 3
    assert len(audio_data["scenes"]) == 4
    assert audio_data["total_duration_seconds"] > 0

    # 5. Verify saved files on disk and inspect with FFprobe
    session_dir = GENERATED_VIDEOS_DIR / "audio_sessions" / session_id
    assert session_dir.is_dir(), f"Missing session dir: {session_dir}"

    print("\n5. Generated Files & FFprobe Inspection:")
    for scene_out in audio_data["scenes"]:
        file_path = session_dir / scene_out["filename"]
        assert file_path.is_file(), f"Missing file: {file_path}"
        size = file_path.stat().st_size
        assert size > 0, f"Zero-byte file: {file_path}"
        probe = inspect_with_ffprobe(file_path)
        stream = probe["streams"][0]
        fmt = probe["format"]
        print(
            f"  - {file_path} | size={size} bytes | format={fmt['format_name']} | "
            f"codec={stream['codec_name']} | sample_rate={stream['sample_rate']} | "
            f"channels={stream['channels']} | duration={fmt['duration']}s"
        )
        assert stream["codec_name"] == "mp3"

    master_path = session_dir / audio_data["master_audio_filename"]
    assert master_path.is_file() and master_path.stat().st_size > 0
    master_probe = inspect_with_ffprobe(master_path)
    master_stream = master_probe["streams"][0]
    master_fmt = master_probe["format"]
    print(
        f"  - MASTER {master_path} | size={master_path.stat().st_size} bytes | "
        f"format={master_fmt['format_name']} | codec={master_stream['codec_name']} | "
        f"sample_rate={master_stream['sample_rate']} | channels={master_stream['channels']} | "
        f"duration={master_fmt['duration']}s"
    )

    # 6. Verify HTTP audio streaming through both Vite proxy and FastAPI direct
    master_fetch = requests.get(f"{VITE_URL}{audio_data['master_audio_url']}", timeout=15)
    master_fetch.raise_for_status()
    assert "audio/mpeg" in master_fetch.headers.get("content-type", "")
    assert len(master_fetch.content) == master_path.stat().st_size

    scene1_fetch = requests.get(
        f"{FASTAPI_URL}{audio_data['scenes'][0]['audio_url']}", timeout=15
    )
    scene1_fetch.raise_for_status()
    assert "audio/mpeg" in scene1_fetch.headers.get("content-type", "")
    print("\n6. Audio HTTP download verification passed (Vite proxy + FastAPI direct).")
    print("\nALL STAGE 2 INTEGRATION CHECKS PASSED.")


if __name__ == "__main__":
    main()
