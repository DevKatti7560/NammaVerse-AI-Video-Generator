"""Modular Edge-TTS provider supporting multi-language and multi-character voices."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

import edge_tts

from app.providers.base import CharacterProfile, DialogueLine, TTSProvider

logger = logging.getLogger("nammaverse.tts_edge")

# Neural voice pools per supported language (zero API key required).
VOICE_CATALOG: dict[str, dict[str, list[str]]] = {
    "english": {
        "narrator": ["en-US-BrianNeural", "en-IN-NeerjaNeural"],
        "female": ["en-IN-NeerjaNeural", "en-US-AriaNeural", "en-US-JennyNeural"],
        "male": ["en-IN-PrabhatNeural", "en-US-AndrewNeural", "en-US-GuyNeural"],
    },
    "kannada": {
        "narrator": ["kn-IN-SapnaNeural"],
        "female": ["kn-IN-SapnaNeural"],
        "male": ["kn-IN-GaganNeural"],
    },
    "hindi": {
        "narrator": ["hi-IN-SwaraNeural"],
        "female": ["hi-IN-SwaraNeural"],
        "male": ["hi-IN-MadhurNeural"],
    },
    "tamil": {
        "narrator": ["ta-IN-PallaviNeural"],
        "female": ["ta-IN-PallaviNeural"],
        "male": ["ta-IN-ValluvarNeural"],
    },
    "telugu": {
        "narrator": ["te-IN-ShrutiNeural"],
        "female": ["te-IN-ShrutiNeural"],
        "male": ["te-IN-MohanNeural"],
    },
    "malayalam": {
        "narrator": ["ml-IN-SobhanaNeural"],
        "female": ["ml-IN-SobhanaNeural"],
        "male": ["ml-IN-MidhunNeural"],
    },
    "marathi": {
        "narrator": ["mr-IN-AarohiNeural"],
        "female": ["mr-IN-AarohiNeural"],
        "male": ["mr-IN-ManoharNeural"],
    },
    "bengali": {
        "narrator": ["bn-IN-TanishaaNeural"],
        "female": ["bn-IN-TanishaaNeural"],
        "male": ["bn-IN-BashkarNeural"],
    },
    "spanish": {
        "narrator": ["es-ES-ElviraNeural"],
        "female": ["es-ES-ElviraNeural"],
        "male": ["es-ES-AlvaroNeural"],
    },
    "french": {
        "narrator": ["fr-FR-DeniseNeural"],
        "female": ["fr-FR-DeniseNeural"],
        "male": ["fr-FR-HenriNeural"],
    },
    "japanese": {
        "narrator": ["ja-JP-NanamiNeural"],
        "female": ["ja-JP-NanamiNeural"],
        "male": ["ja-JP-KeitaNeural"],
    },
}

# Subtle pitch/rate variants so multiple same-gender characters in languages with
# 1 neural voice per gender (e.g., Kannada/Hindi) remain audibly distinct.
VARIANT_TUNINGS = [
    {"rate": "+0%", "pitch": "+0Hz"},
    {"rate": "+4%", "pitch": "+8Hz"},
    {"rate": "-4%", "pitch": "-6Hz"},
    {"rate": "+6%", "pitch": "+12Hz"},
]


class EdgeTTSProvider(TTSProvider):
    """Free neural TTS adapter powered by Microsoft Edge TTS."""

    def _get_pool(self, language: str) -> dict[str, list[str]]:
        return VOICE_CATALOG.get(language.strip().lower(), VOICE_CATALOG["english"])

    def assign_voices(
        self,
        characters: list[CharacterProfile],
        lines: list[DialogueLine],
        language: str,
        voice_mode: str,
    ) -> dict[str, dict[str, str]]:
        if voice_mode == "No Voice (Silent)":
            raise ValueError(
                "Voice mode is set to 'No Voice (Silent)'. Choose a voice option to generate speech."
            )

        pool = self._get_pool(language)
        assignments: dict[str, dict[str, str]] = {}

        # Collect ordered speakers from characters first, then any speaker appearing in lines.
        ordered_speakers: list[tuple[str, str, str]] = []
        seen: set[str] = set()
        for ch in characters:
            key = ch.name.strip()
            if key and key.lower() not in seen:
                seen.add(key.lower())
                ordered_speakers.append((key, ch.role.lower(), ch.gender.lower()))

        for line in lines:
            key = line.speaker.strip()
            if key and key.lower() not in seen:
                seen.add(key.lower())
                role = "narrator" if line.kind == "narration" or "narrator" in key.lower() else "supporting"
                ordered_speakers.append((key, role, line.gender.lower()))

        if not ordered_speakers:
            ordered_speakers = [("Narrator", "narrator", "neutral")]

        # Single-voice modes map all speakers cleanly to the requested profile.
        if voice_mode in ("Male", "Female", "Narrator"):
            bucket = (
                "male"
                if voice_mode == "Male"
                else "female"
                if voice_mode == "Female"
                else "narrator"
            )
            voice_id = pool[bucket][0]
            for speaker, _, _ in ordered_speakers:
                assignments[speaker] = {
                    "voice": voice_id,
                    "rate": "+0%",
                    "pitch": "+0Hz",
                }
            return assignments

        # Multiple Characters mode: assign distinct voices per speaker.
        voice_usage_counts: dict[str, int] = {}
        bucket_indices = {"narrator": 0, "female": 0, "male": 0}

        for speaker, role, gender in ordered_speakers:
            if role == "narrator" or "narrator" in speaker.lower():
                bucket = "narrator"
            elif gender == "male":
                bucket = "male"
            elif gender == "female":
                bucket = "female"
            else:
                # Alternate male/female for neutral characters
                bucket = "female" if len(assignments) % 2 == 0 else "male"

            candidates = pool[bucket]
            idx = bucket_indices[bucket]
            bucket_indices[bucket] += 1
            voice_id = candidates[idx % len(candidates)]

            use_count = voice_usage_counts.get(voice_id, 0)
            voice_usage_counts[voice_id] = use_count + 1
            tuning = VARIANT_TUNINGS[use_count % len(VARIANT_TUNINGS)]

            assignments[speaker] = {
                "voice": voice_id,
                "rate": tuning["rate"],
                "pitch": tuning["pitch"],
            }

        logger.info("Assigned Edge-TTS voices (%s): %s", language, assignments)
        return assignments

    async def synthesize_line(
        self,
        text: str,
        language: str,
        speaker: str,
        gender: str,
        voice_mode: str,
        output_path: Path,
        voice_override: Optional[dict[str, str]] = None,
    ) -> Path:
        cleaned = text.strip()
        if not cleaned:
            raise ValueError(f"Empty dialogue text for speaker '{speaker}'.")

        if voice_override is None:
            pool = self._get_pool(language)
            if voice_mode == "Male" or gender.lower() == "male":
                voice_id = pool["male"][0]
            elif voice_mode == "Female" or gender.lower() == "female":
                voice_id = pool["female"][0]
            else:
                voice_id = pool["narrator"][0]
            rate = "+0%"
            pitch = "+0Hz"
        else:
            voice_id = voice_override["voice"]
            rate = voice_override.get("rate", "+0%")
            pitch = voice_override.get("pitch", "+0Hz")

        output_path.parent.mkdir(parents=True, exist_ok=True)
        logger.debug(
            "Synthesizing line speaker=%s voice=%s rate=%s pitch=%s -> %s",
            speaker,
            voice_id,
            rate,
            pitch,
            output_path.name,
        )

        communicate = edge_tts.Communicate(
            text=cleaned,
            voice=voice_id,
            rate=rate,
            pitch=pitch,
        )
        await communicate.save(str(output_path))

        if not output_path.is_file() or output_path.stat().st_size == 0:
            raise RuntimeError(
                f"Edge-TTS produced no audio output for speaker '{speaker}' (voice={voice_id})."
            )
        return output_path
