"""Unit tests for Stage 3A: VideoProvider interface, registry, validation, and MockVideoProvider."""

from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.providers.base import VideoClipRequest
from app.providers.registry import get_video_provider
from app.providers.video_mock import (
    MockVideoProvider,
    VideoValidationError,
    probe_video_metadata,
    validate_clip_request,
)


class TestStage3AModules(unittest.TestCase):
    def test_video_provider_registry(self) -> None:
        provider = get_video_provider("mock")
        self.assertIsInstance(provider, MockVideoProvider)
        self.assertEqual(provider.provider_name, "mock")

        with self.assertRaises(ValueError):
            get_video_provider("veo")

        with self.assertRaises(ValueError):
            get_video_provider("unknown_provider")

    def test_clip_request_validation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # Invalid duration (too short / too long)
            with self.assertRaises(VideoValidationError):
                validate_clip_request(
                    VideoClipRequest(
                        scene_id="scene_01",
                        prompt="A calm river.",
                        duration_seconds=0.2,
                        resolution="1280x720",
                        frame_rate=24,
                        output_path=root / "scene_01.mp4",
                    ),
                    allowed_root=root,
                )

            # Unsupported format
            with self.assertRaises(VideoValidationError):
                validate_clip_request(
                    VideoClipRequest(
                        scene_id="scene_01",
                        prompt="A calm river.",
                        duration_seconds=3.0,
                        resolution="1280x720",
                        frame_rate=24,
                        output_path=root / "scene_01.avi",
                    ),
                    allowed_root=root,
                )

            # Unsupported resolution
            with self.assertRaises(VideoValidationError):
                validate_clip_request(
                    VideoClipRequest(
                        scene_id="scene_01",
                        prompt="A calm river.",
                        duration_seconds=3.0,
                        resolution="100x100",
                        frame_rate=24,
                        output_path=root / "scene_01.mp4",
                    ),
                    allowed_root=root,
                )

            # Path traversal outside allowed root
            with self.assertRaises(VideoValidationError):
                validate_clip_request(
                    VideoClipRequest(
                        scene_id="scene_01",
                        prompt="A calm river.",
                        duration_seconds=3.0,
                        resolution="1280x720",
                        frame_rate=24,
                        output_path=root.parent / "escaped.mp4",
                    ),
                    allowed_root=root,
                )

    def test_mock_video_provider_generates_two_valid_clips(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            provider = MockVideoProvider(allowed_root=root)

            clip1 = root / "scene_01.mp4"
            clip2 = root / "scene_02.mp4"

            res1 = asyncio.run(
                provider.generate_clip(
                    VideoClipRequest(
                        scene_id="scene_01",
                        prompt="Golden hour hills in Mysuru, Anime style",
                        duration_seconds=2.0,
                        resolution="1280x720",
                        frame_rate=24,
                        output_path=clip1,
                    )
                )
            )
            res2 = asyncio.run(
                provider.generate_clip(
                    VideoClipRequest(
                        scene_id="scene_02",
                        prompt="Glowing lantern in forest, 9:16 portrait",
                        duration_seconds=2.5,
                        resolution="720x1280",
                        frame_rate=30,
                        output_path=clip2,
                    )
                )
            )

            self.assertEqual(res1.status, "completed")
            self.assertTrue(clip1.is_file() and clip1.stat().st_size > 0)
            meta1 = probe_video_metadata(clip1)
            self.assertEqual(meta1["codec"], "h264")
            self.assertEqual(meta1["resolution"], "1280x720")
            self.assertEqual(int(round(meta1["frame_rate"])), 24)
            self.assertAlmostEqual(meta1["duration_seconds"], 2.0, delta=0.25)

            self.assertEqual(res2.status, "completed")
            self.assertTrue(clip2.is_file() and clip2.stat().st_size > 0)
            meta2 = probe_video_metadata(clip2)
            self.assertEqual(meta2["codec"], "h264")
            self.assertEqual(meta2["resolution"], "720x1280")
            self.assertEqual(int(round(meta2["frame_rate"])), 30)
            self.assertAlmostEqual(meta2["duration_seconds"], 2.5, delta=0.25)


if __name__ == "__main__":
    unittest.main(verbosity=2)
