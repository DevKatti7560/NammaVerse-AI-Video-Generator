"""Independent module tests for Stage 2: Story Planner, Edge-TTS, and FFmpeg Audio Processor."""

from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from pathlib import Path

# Allow running directly from repo root or backend/
BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from dataclasses import asdict

from app.providers.base import CharacterProfile, DialogueLine
from app.providers.story_gemini import GeminiStoryPlanner, PaidApprovalRequiredError
from app.providers.tts_edge import EdgeTTSProvider
from app.schemas import StoryPlanSchema
from app.services.audio_processor import combine_audio_segments, probe_audio_duration


class TestStage2Modules(unittest.TestCase):
    def test_story_planner_mock_fallback_and_durations(self) -> None:
        planner = GeminiStoryPlanner(api_key="")
        plan_30 = asyncio.run(
            planner.plan_story(
                prompt="A young inventor builds a solar kite in Bengaluru.",
                style="Anime",
                duration_seconds=30,
                language="English",
                voice_mode="Multiple Characters",
            )
        )
        self.assertEqual(plan_30.source, "mock_fallback")
        self.assertEqual(len(plan_30.scenes), 4)
        self.assertGreaterEqual(len(plan_30.characters), 3)
        validated = StoryPlanSchema.model_validate(asdict(plan_30))
        self.assertEqual(validated.style, "Anime")

        plan_180 = asyncio.run(
            planner.plan_story(
                prompt="A peaceful river journey across Karnataka.",
                style="Cinematic",
                duration_seconds=180,
                language="Kannada",
                voice_mode="Multiple Characters",
            )
        )
        self.assertEqual(len(plan_180.scenes), 23)
        self.assertEqual(plan_180.language, "Kannada")

    def test_story_planner_blocks_unapproved_paid_call(self) -> None:
        planner = GeminiStoryPlanner(api_key="configured-dummy-key", free_mode=False)
        with self.assertRaises(PaidApprovalRequiredError):
            asyncio.run(
                planner.plan_story(
                    prompt="Test prompt for approval guard.",
                    style="2D",
                    duration_seconds=30,
                    language="Hindi",
                    voice_mode="Narrator",
                    allow_paid_api=False,
                    use_mock=False,
                )
            )

    def test_edge_tts_voice_assignment(self) -> None:
        tts = EdgeTTSProvider()
        chars = [
            CharacterProfile(name="Narrator", role="narrator", gender="female"),
            CharacterProfile(name="Ananya", role="protagonist", gender="female"),
            CharacterProfile(name="Rohan", role="supporting", gender="male"),
        ]
        lines = [
            DialogueLine(speaker="Narrator", gender="female", text="Intro", kind="narration"),
            DialogueLine(speaker="Ananya", gender="female", text="Hello", kind="dialogue"),
            DialogueLine(speaker="Rohan", gender="male", text="Hi", kind="dialogue"),
        ]

        kn_voices = tts.assign_voices(chars, lines, "Kannada", "Multiple Characters")
        self.assertEqual(kn_voices["Narrator"]["voice"], "kn-IN-SapnaNeural")
        self.assertEqual(kn_voices["Rohan"]["voice"], "kn-IN-GaganNeural")
        # Ananya shares kn-IN-SapnaNeural with Narrator so pitch/rate variant distinguishes her
        self.assertNotEqual(kn_voices["Ananya"], kn_voices["Narrator"])

        hi_voices = tts.assign_voices(chars, lines, "Hindi", "Multiple Characters")
        self.assertEqual(hi_voices["Rohan"]["voice"], "hi-IN-MadhurNeural")

        with self.assertRaises(ValueError):
            tts.assign_voices(chars, lines, "English", "No Voice (Silent)")

    def test_edge_tts_and_ffmpeg_audio_pipeline(self) -> None:
        tts = EdgeTTSProvider()
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            line1 = tmp_dir / "line1.mp3"
            line2 = tmp_dir / "line2.mp3"
            combined_mp3 = tmp_dir / "scene_01.mp3"

            asyncio.run(
                tts.synthesize_line(
                    text="Welcome to NammaVerse studio.",
                    language="English",
                    speaker="Narrator",
                    gender="female",
                    voice_mode="Multiple Characters",
                    output_path=line1,
                    voice_override={"voice": "en-IN-NeerjaNeural", "rate": "+0%", "pitch": "+0Hz"},
                )
            )
            asyncio.run(
                tts.synthesize_line(
                    text="ನಮ್ಮ ಕಥೆಗೆ ಸ್ವಾಗತ.",
                    language="Kannada",
                    speaker="Rohan",
                    gender="male",
                    voice_mode="Multiple Characters",
                    output_path=line2,
                    voice_override={"voice": "kn-IN-GaganNeural", "rate": "+0%", "pitch": "+0Hz"},
                )
            )

            d1 = probe_audio_duration(line1)
            d2 = probe_audio_duration(line2)
            self.assertGreater(d1, 0.5)
            self.assertGreater(d2, 0.5)

            result = combine_audio_segments([line1, line2], combined_mp3, gap_seconds=0.35)
            self.assertTrue(combined_mp3.is_file())
            self.assertGreater(result["size_bytes"], 1000)
            self.assertGreater(result["duration_seconds"], d1 + d2 - 0.1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
