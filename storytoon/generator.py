"""Core orchestrator for StoryToon Phase 1: Script-to-JSON scene generation."""

from typing import Any, Protocol

from storytoon.config import Settings, load_settings
from storytoon.exceptions import InputValidationError
from storytoon.gemini_client import GeminiScriptClient
from storytoon.prompt_builder import build_system_prompt, build_user_prompt
from storytoon.schema import validate_scene_script

MIN_STORY_LENGTH = 10
MAX_STORY_LENGTH = 20000


class StoryAnalyzer(Protocol):
    """Protocol for any client capable of analyzing a story prompt into JSON."""

    def analyze_story(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        """Analyze prompts and return a parsed JSON dictionary."""


def validate_story_text(story_text: str) -> str:
    """Validate and normalize raw story text input."""
    if not isinstance(story_text, str):
        raise InputValidationError("Story input must be a string.")

    cleaned = story_text.strip()
    if len(cleaned) < MIN_STORY_LENGTH:
        raise InputValidationError(
            f"Story input is too short (minimum {MIN_STORY_LENGTH} characters)."
        )
    if len(cleaned) > MAX_STORY_LENGTH:
        raise InputValidationError(
            f"Story input is too long (maximum {MAX_STORY_LENGTH} characters)."
        )
    return cleaned


def generate_scenes_from_story(
    story_text: str,
    settings: Settings | None = None,
    analyzer: StoryAnalyzer | None = None,
) -> dict[str, Any]:
    """Convert a short story into a validated StoryToon scene script dictionary.

    Args:
        story_text: Plain-text short story input.
        settings: Optional pre-loaded Settings object. If omitted and no analyzer
            is provided, settings are loaded from `.env`.
        analyzer: Optional custom StoryAnalyzer (useful for testing/mocking).

    Returns:
        Validated dictionary matching `SCENE_SCRIPT_SCHEMA` and the asset catalog.
    """
    cleaned_story = validate_story_text(story_text)

    if analyzer is None:
        resolved_settings = settings or load_settings()
        analyzer = GeminiScriptClient(resolved_settings)

    system_prompt = build_system_prompt()
    user_prompt = build_user_prompt(cleaned_story)

    raw_script = analyzer.analyze_story(system_prompt=system_prompt, user_prompt=user_prompt)
    return validate_scene_script(raw_script)
