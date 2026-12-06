"""Modular Gemini API story planner with structured JSON output and offline mock fallback."""

from __future__ import annotations

import logging
import math
from typing import Literal

from google import genai
from google.genai import types
from pydantic import BaseModel, Field

from app.config import settings
from app.providers.base import (
    CharacterProfile,
    DialogueLine,
    ScenePlan,
    StoryPlan,
    StoryPlanner,
)

logger = logging.getLogger("nammaverse.story_gemini")


class PaidApprovalRequiredError(RuntimeError):
    """Raised when a live Gemini API call is requested without explicit approval."""


class _GeminiCharacter(BaseModel):
    name: str = Field(description="Character or narrator name.")
    role: Literal["narrator", "protagonist", "supporting"] = Field(
        description="Role in the story."
    )
    gender: Literal["male", "female", "neutral"] = Field(
        description="Voice gender hint for TTS casting."
    )
    voice_style: str = Field(description="Short vocal tone description.")


class _GeminiLine(BaseModel):
    speaker: str = Field(description="Exact name matching characters list.")
    kind: Literal["narration", "dialogue"] = Field(
        description="Whether this line is narration or character dialogue."
    )
    gender: Literal["male", "female", "neutral"] = Field(
        description="Speaker gender hint."
    )
    text: str = Field(description="Spoken line in the target language.")
    emotion: str = Field(description="Emotional delivery, e.g. curious, warm, excited.")


class _GeminiScene(BaseModel):
    scene_number: int = Field(description="1-based sequential scene number.")
    title: str = Field(description="Short title for the scene.")
    visual_prompt: str = Field(
        description="Detailed animated video generation prompt in English matching the chosen style."
    )
    narration: str = Field(description="Concise summary of scene narration.")
    target_duration_seconds: int = Field(
        description="Target clip duration in seconds (between 5 and 8)."
    )
    mood: str = Field(description="Background mood, e.g. hopeful, mysterious, energetic.")
    lines: list[_GeminiLine] = Field(
        description="1 to 3 short spoken lines fitting within target_duration_seconds."
    )


class _GeminiStoryOutput(BaseModel):
    title: str = Field(description="Story title.")
    synopsis: str = Field(description="2-sentence story synopsis.")
    characters: list[_GeminiCharacter]
    scenes: list[_GeminiScene]


class GeminiStoryPlanner(StoryPlanner):
    """Generates structured scene-by-scene story plans using Gemini API."""

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        free_mode: bool | None = None,
    ) -> None:
        self._api_key = (api_key if api_key is not None else settings.gemini_api_key).strip()
        self._model = (model if model is not None else settings.gemini_story_model).strip()
        self._free_mode = settings.free_mode if free_mode is None else free_mode

    async def plan_story(
        self,
        prompt: str,
        style: str,
        duration_seconds: int,
        language: str,
        voice_mode: str,
        allow_paid_api: bool = False,
        use_mock: bool = False,
    ) -> StoryPlan:
        cleaned_prompt = prompt.strip()
        if len(cleaned_prompt) < 5:
            raise ValueError("Story prompt must be at least 5 characters long.")

        scene_count = max(2, math.ceil(duration_seconds / 8))

        if self._free_mode or use_mock or not self._api_key:
            if self._free_mode and not use_mock:
                reason = "FREE MODE active: generated locally using story templates (zero API calls)."
            elif use_mock:
                reason = "Mock mode selected by user."
            else:
                reason = "GEMINI_API_KEY is not configured; using offline mock story fallback."
            logger.info("Generating mock_fallback story plan (%s)", reason)
            return self._build_mock_story(
                prompt=cleaned_prompt,
                style=style,
                duration_seconds=duration_seconds,
                scene_count=scene_count,
                language=language,
                voice_mode=voice_mode,
                notice=reason,
            )

        if not allow_paid_api:
            raise PaidApprovalRequiredError(
                "GEMINI_API_KEY is configured, but explicit approval (allow_paid_api=True) "
                "is required before calling the live Gemini API."
            )

        logger.info(
            "Calling Gemini story planner model=%s scenes=%d language=%s",
            self._model,
            scene_count,
            language,
        )

        system_instruction = (
            "You are an animation director and screenwriter. "
            "Break the user's story prompt into an engaging, coherent sequence of short scenes "
            "ready for AI video clip generation and multi-voice text-to-speech."
        )

        user_prompt = (
            f"Create a structured animated story plan with EXACTLY {scene_count} scenes.\n"
            f"- User Prompt: {cleaned_prompt}\n"
            f"- Animation Style: {style}\n"
            f"- Total Target Duration: {duration_seconds} seconds (~{round(duration_seconds / scene_count, 1)}s per scene, max 8s per scene)\n"
            f"- Spoken Language for all dialogue/narration lines: {language}\n"
            f"- Voice Mode: {voice_mode}\n"
            "Rules:\n"
            "1. visual_prompt must ALWAYS be written in vivid English describing camera framing, character actions, lighting, and the requested animation style.\n"
            "2. All spoken `text` inside `lines` MUST be written in the requested spoken Language.\n"
            "3. Keep each scene's spoken lines concise (1-2 short sentences total) so they comfortably fit within 6-8 seconds.\n"
            "4. If Voice Mode is 'Multiple Characters', include a Narrator plus 2 distinct named characters with clear genders.\n"
            "5. If Voice Mode is 'Narrator', 'Male', or 'Female', use a single consistent speaker.\n"
        )

        client = genai.Client(api_key=self._api_key)
        response = await client.aio.models.generate_content(
            model=self._model,
            contents=user_prompt,
            config=types.GenerateContentConfig(
                system_instruction=system_instruction,
                response_mime_type="application/json",
                response_schema=_GeminiStoryOutput,
                temperature=0.6,
            ),
        )

        if not response.text:
            raise RuntimeError("Gemini API returned an empty response for story planning.")

        parsed = _GeminiStoryOutput.model_validate_json(response.text)
        return self._convert_gemini_output(
            parsed=parsed,
            style=style,
            duration_seconds=duration_seconds,
            language=language,
        )

    def _convert_gemini_output(
        self,
        parsed: _GeminiStoryOutput,
        style: str,
        duration_seconds: int,
        language: str,
    ) -> StoryPlan:
        characters = [
            CharacterProfile(
                name=c.name,
                role=c.role,
                gender=c.gender,
                voice_style=c.voice_style,
            )
            for c in parsed.characters
        ]
        scenes = [
            ScenePlan(
                scene_number=idx + 1,
                title=s.title,
                visual_prompt=s.visual_prompt,
                narration=s.narration,
                target_duration_seconds=max(5, min(8, s.target_duration_seconds)),
                mood=s.mood,
                lines=[
                    DialogueLine(
                        speaker=line.speaker,
                        kind=line.kind,
                        gender=line.gender,
                        text=line.text,
                        emotion=line.emotion,
                    )
                    for line in s.lines
                ],
            )
            for idx, s in enumerate(parsed.scenes)
        ]
        return StoryPlan(
            title=parsed.title,
            synopsis=parsed.synopsis,
            language=language,
            style=style,
            total_duration_seconds=duration_seconds,
            characters=characters,
            scenes=scenes,
            source="gemini",
            notice=f"Generated via Gemini API ({self._model}).",
        )

    def _build_mock_story(
        self,
        prompt: str,
        style: str,
        duration_seconds: int,
        scene_count: int,
        language: str,
        voice_mode: str,
        notice: str,
    ) -> StoryPlan:
        """Create a deterministic structured story fallback without calling external AI."""
        short_subject = prompt[:90].rstrip(".")

        if voice_mode == "Multiple Characters":
            characters = [
                CharacterProfile(name="Narrator", role="narrator", gender="female", voice_style="warm storyteller"),
                CharacterProfile(name="Ananya", role="protagonist", gender="female", voice_style="curious and bright"),
                CharacterProfile(name="Rohan", role="supporting", gender="male", voice_style="calm and wise"),
            ]
        elif voice_mode == "Male":
            characters = [
                CharacterProfile(name="Narrator", role="narrator", gender="male", voice_style="deep cinematic")
            ]
        elif voice_mode == "Female":
            characters = [
                CharacterProfile(name="Narrator", role="narrator", gender="female", voice_style="expressive")
            ]
        else:
            characters = [
                CharacterProfile(name="Narrator", role="narrator", gender="neutral", voice_style="storyteller")
            ]

        localized_templates = _get_localized_mock_templates(language, short_subject)
        clip_dur = max(5, min(8, round(duration_seconds / scene_count)))
        scenes: list[ScenePlan] = []

        for idx in range(scene_count):
            tmpl = localized_templates[idx % len(localized_templates)]
            scene_num = idx + 1
            if voice_mode == "Multiple Characters":
                if idx == 0:
                    lines = [
                        DialogueLine(
                            speaker="Narrator",
                            kind="narration",
                            gender="female",
                            text=tmpl["narration"],
                            emotion="warm",
                        ),
                        DialogueLine(
                            speaker="Ananya",
                            kind="dialogue",
                            gender="female",
                            text=tmpl["female_line"],
                            emotion="curious",
                        ),
                    ]
                elif idx % 2 == 1:
                    lines = [
                        DialogueLine(
                            speaker="Rohan",
                            kind="dialogue",
                            gender="male",
                            text=tmpl["male_line"],
                            emotion="encouraging",
                        ),
                        DialogueLine(
                            speaker="Ananya",
                            kind="dialogue",
                            gender="female",
                            text=tmpl["female_line"],
                            emotion="excited",
                        ),
                    ]
                else:
                    lines = [
                        DialogueLine(
                            speaker="Narrator",
                            kind="narration",
                            gender="female",
                            text=tmpl["narration"],
                            emotion="wonder",
                        ),
                        DialogueLine(
                            speaker="Rohan",
                            kind="dialogue",
                            gender="male",
                            text=tmpl["male_line"],
                            emotion="calm",
                        ),
                    ]
            else:
                single_gender = (
                    "male" if voice_mode == "Male" else "female" if voice_mode == "Female" else "neutral"
                )
                lines = [
                    DialogueLine(
                        speaker="Narrator",
                        kind="narration",
                        gender=single_gender,
                        text=tmpl["narration"],
                        emotion="warm",
                    )
                ]

            scenes.append(
                ScenePlan(
                    scene_number=scene_num,
                    title=f"{tmpl['title']} (Part {scene_num})",
                    visual_prompt=(
                        f"{style} animation style, scene {scene_num} of {scene_count}: "
                        f"{tmpl['visual']}. Inspired by: {short_subject}."
                    ),
                    narration=tmpl["narration"],
                    target_duration_seconds=clip_dur,
                    mood=tmpl["mood"],
                    lines=lines,
                )
            )

        return StoryPlan(
            title=f"NammaVerse Preview: {short_subject[:45]}",
            synopsis=f"A {style} animated story in {language} inspired by: {short_subject}.",
            language=language,
            style=style,
            total_duration_seconds=duration_seconds,
            characters=characters,
            scenes=scenes,
            source="mock_fallback",
            notice=notice,
        )


def _get_localized_mock_templates(language: str, subject: str) -> list[dict[str, str]]:
    """Return natural sample narration and dialogue in the selected language for offline testing."""
    lang = language.strip().lower()
    if lang == "kannada":
        return [
            {
                "title": "ಆರಂಭಿಕ ದೃಶ್ಯ",
                "visual": "Wide establishing shot at golden hour with glowing lanterns drifting over lush hills",
                "mood": "wonder",
                "narration": "ಸಂಜೆಯ ಬಂಗಾರದ ಬೆಳಕಿನಲ್ಲಿ ನಮ್ಮ ಕಥೆ ಪ್ರಾರಂಭವಾಗುತ್ತದೆ.",
                "female_line": "ನೋಡು ರೋಹನ್, ಆ ಬೆಳಕು ಎಷ್ಟು ಸುಂದರವಾಗಿ ಹೊಳೆಯುತ್ತಿದೆ!",
                "male_line": "ಹೌದು ಅನನ್ಯ, ಅದರ ಹಿಂದೆ ಒಂದು ವಿಶೇಷ ರಹಸ್ಯವಿದೆ.",
            },
            {
                "title": "ಪ್ರಯಾಣ ಮತ್ತು ಅನ್ವೇಷಣೆ",
                "visual": "Dynamic tracking shot following the characters across a misty stone bridge",
                "mood": "adventure",
                "narration": "ಇಬ್ಬರೂ ಹೊಸ ದಾರಿಯಲ್ಲಿ ಧೈರ್ಯದಿಂದ ಮುಂದೆ ಸಾಗುತ್ತಾರೆ.",
                "female_line": "ನಾವು ಈ ಗುರಿ ತಲುಪಲು ಒಟ್ಟಾಗಿ ಪ್ರಯತ್ನಿಸೋಣ.",
                "male_line": "ಖಂಡಿತ, ಪ್ರತಿಯೊಂದು ಹೆಜ್ಜೆಯಲ್ಲೂ ಹೊಸ ಕಲಿಕೆಯಿದೆ.",
            },
            {
                "title": "ಅದ್ಭುತ ಕ್ಷಣ",
                "visual": "Dramatic close-up with swirling sparks and warm triumphant lighting",
                "mood": "inspiring",
                "narration": "ಕೊನೆಗೆ ಅವರ ಕನಸು ನನಸಾಗುವ ಕ್ಷಣ ಹತ್ತಿರವಾಗುತ್ತದೆ.",
                "female_line": "ನಾವು ಸಾಧಿಸಿಯೇ ಬಿಟ್ಟೆವು!",
                "male_line": "ಇದು ಕೇವಲ ಹೊಸ ಆರಂಭ ಅಷ್ಟೇ.",
            },
        ]
    if lang == "hindi":
        return [
            {
                "title": "कहानी की शुरुआत",
                "visual": "Wide establishing shot at sunrise over a peaceful valley with floating lights",
                "mood": "wonder",
                "narration": "सुनहरी सुबह के साथ हमारी कहानी की शुरुआत होती है।",
                "female_line": "देखो रोहन, सामने वह चमकती हुई रोशनी कितनी सुंदर है!",
                "male_line": "हाँ अनन्या, लगता है यह हमें किसी नए सफर पर ले जा रही है।",
            },
            {
                "title": "सफर और खोज",
                "visual": "Tracking camera moving through a vibrant market and ancient archway",
                "mood": "adventure",
                "narration": "दोनों दोस्त हिम्मत और उम्मीद के साथ आगे बढ़ते हैं।",
                "female_line": "चलो मिलकर पता लगाते हैं कि आगे क्या है।",
                "male_line": "बिल्कुल, साथ मिलकर हम हर मुश्किल पार कर लेंगे।",
            },
            {
                "title": "सुनहरा अंजाम",
                "visual": "Warm cinematic finale with glowing embers rising into a starry sky",
                "mood": "inspiring",
                "narration": "आखिरकार उनकी मेहनत और दोस्ती रंग लाती है।",
                "female_line": "हमने कर दिखाया!",
                "male_line": "यह पल हमेशा याद रहेगा।",
            },
        ]

    return [
        {
            "title": "Opening Horizon",
            "visual": "Wide cinematic establishing shot at golden hour with atmospheric mist and warm rim lighting",
            "mood": "wonder",
            "narration": f"As golden light sweeps across the horizon, our story begins: {subject}.",
            "female_line": "Look ahead! Something extraordinary is waiting just beyond the ridge.",
            "male_line": "Stay close—every great journey starts with a single curious step.",
        },
        {
            "title": "Into the Discovery",
            "visual": "Smooth tracking shot following the characters past glowing details and rich textures",
            "mood": "adventure",
            "narration": "Together they follow the trail as new clues unfold around them.",
            "female_line": "Did you hear that? Everything here seems to come alive!",
            "male_line": "Keep moving forward; we are closer than we think.",
        },
        {
            "title": "Radiant Finale",
            "visual": "Dramatic hero close-up turning into a sweeping panoramic reveal under warm starlight",
            "mood": "inspiring",
            "narration": "In the end, courage and imagination light up the entire world.",
            "female_line": "We actually made it happen!",
            "male_line": "And this is only the beginning of our next adventure.",
        },
    ]
