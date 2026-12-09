"""Google Gemini API client wrapper for StoryToon Phase 1."""

import json
import re
from typing import Any

from storytoon.config import Settings
from storytoon.exceptions import (
    ConfigurationError,
    GeminiAPIError,
    InvalidModelOutputError,
)
from storytoon.schema import get_gemini_response_schema

_CODE_FENCE_RE = re.compile(r"^```(?:json)?\s*\n?(.*?)\n?```$", re.DOTALL | re.IGNORECASE)


def extract_json_payload(raw_text: str) -> dict[str, Any]:
    """Parse raw model text into a JSON object, stripping optional code fences.

    Args:
        raw_text: Raw text returned by Gemini.

    Returns:
        Parsed dictionary object.

    Raises:
        InvalidModelOutputError: If the text is empty, invalid JSON, or not a JSON object.
    """
    cleaned = raw_text.strip()
    if not cleaned:
        raise InvalidModelOutputError("Gemini returned an empty response.")

    fence_match = _CODE_FENCE_RE.match(cleaned)
    if fence_match:
        cleaned = fence_match.group(1).strip()

    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise InvalidModelOutputError(
            f"Gemini returned invalid JSON: {exc.msg} (line {exc.lineno}, column {exc.colno})."
        ) from exc

    if not isinstance(parsed, dict):
        raise InvalidModelOutputError(
            f"Expected a JSON object at the top level, got {type(parsed).__name__}."
        )

    return parsed


class GeminiScriptClient:
    """Thin wrapper around the official google-genai SDK for scene extraction."""

    def __init__(self, settings: Settings, client: Any | None = None) -> None:
        self._settings = settings
        self._types: Any = None
        self._api_error_cls: type[Exception] | None = None

        try:
            from google import genai
            from google.genai import errors as genai_errors
            from google.genai import types
        except ImportError as exc:
            if client is None:
                raise ConfigurationError(
                    "The 'google-genai' package is not installed. Run "
                    "'pip install -r requirements.txt' first."
                ) from exc
            genai = None
            genai_errors = None
            types = None

        self._types = types
        if genai_errors is not None:
            self._api_error_cls = genai_errors.APIError

        if client is not None:
            self._client = client
        else:
            self._client = genai.Client(api_key=settings.gemini_api_key)

    def analyze_story(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        """Send prompts to the Gemini API with structured JSON output and return parsed JSON."""
        config_payload: dict[str, Any] = {
            "system_instruction": system_prompt,
            "temperature": 0.2,
            "max_output_tokens": self._settings.max_output_tokens,
            "response_mime_type": "application/json",
            "response_json_schema": get_gemini_response_schema(),
        }
        config: Any = (
            self._types.GenerateContentConfig(**config_payload)
            if self._types is not None
            else config_payload
        )

        try:
            response = self._client.models.generate_content(
                model=self._settings.gemini_model,
                contents=user_prompt,
                config=config,
            )
        except Exception as exc:
            raise GeminiAPIError(self._format_api_error(exc)) from exc

        raw_text = self._extract_text_from_response(response)
        return extract_json_payload(raw_text)

    @staticmethod
    def _extract_text_from_response(response: Any) -> str:
        """Extract the text payload from a Gemini GenerateContentResponse."""
        text = getattr(response, "text", None)
        if isinstance(text, str) and text.strip():
            return text
        raise InvalidModelOutputError("Gemini response contained no text output.")

    def _redact_secret(self, text: str) -> str:
        """Ensure the configured API key never appears in error messages."""
        secret = self._settings.gemini_api_key
        if secret and secret in text:
            return text.replace(secret, "[REDACTED]")
        return text

    def _format_api_error(self, exc: Exception) -> str:
        """Convert google-genai errors into concise, secret-free messages."""
        if self._api_error_cls is not None and isinstance(exc, self._api_error_cls):
            status_code = getattr(exc, "code", None)
            message = self._redact_secret(str(getattr(exc, "message", None) or exc))
            if status_code in (401, 403):
                return (
                    "Gemini API authentication failed. Verify GEMINI_API_KEY in your .env file."
                )
            if status_code == 429:
                return (
                    "Gemini API free-tier rate limit or quota exceeded. Wait a moment and try again."
                )
            if status_code == 404:
                return (
                    f"Gemini model '{self._settings.gemini_model}' was not found. "
                    "Check GEMINI_MODEL in your .env file."
                )
            return f"Gemini API returned status {status_code}: {message}"

        return f"Gemini API call failed: {self._redact_secret(str(exc))}"
