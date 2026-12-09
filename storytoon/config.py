"""Configuration management for StoryToon.

Loads Google Gemini API credentials and model settings from `.env` / environment variables.
"""

from dataclasses import dataclass
import os

from dotenv import load_dotenv

from storytoon.exceptions import ConfigurationError

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
DEFAULT_MAX_OUTPUT_TOKENS = 4096


@dataclass(frozen=True)
class Settings:
    """Runtime settings loaded from environment variables."""

    gemini_api_key: str
    gemini_model: str = DEFAULT_GEMINI_MODEL
    max_output_tokens: int = DEFAULT_MAX_OUTPUT_TOKENS


def load_settings(env_file: str | None = None) -> Settings:
    """Load and validate StoryToon settings from `.env` and process environment.

    Args:
        env_file: Optional path to a `.env` file. If omitted, python-dotenv
            searches upward from the current working directory.

    Raises:
        ConfigurationError: If `GEMINI_API_KEY` is missing or still set to
            the placeholder value.
    """
    load_dotenv(dotenv_path=env_file, override=False)

    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key or api_key == "your_gemini_api_key_here":
        raise ConfigurationError(
            "GEMINI_API_KEY is missing. Copy '.env.example' to '.env' and "
            "set your real Google Gemini API key."
        )

    model = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL
    return Settings(gemini_api_key=api_key, gemini_model=model)
