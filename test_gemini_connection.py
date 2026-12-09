"""Standalone Google Gemini API connection test for StoryToon Phase 1.

Loads GEMINI_API_KEY and GEMINI_MODEL from `.env` and verifies free-tier
structured JSON connectivity without ever printing the API key.
"""

import json
import sys
from typing import Any

from storytoon.config import Settings, load_settings
from storytoon.exceptions import ConfigurationError, GeminiAPIError, StoryToonError
from storytoon.gemini_client import extract_json_payload


def _redact_secret(text: str, secret: str) -> str:
    """Redact the API key from any diagnostic or error text."""
    if secret and secret in text:
        return text.replace(secret, "[REDACTED]")
    return text


def check_gemini_connection(
    settings: Settings | None = None,
    client: Any | None = None,
) -> dict[str, Any]:
    """Send a minimal structured-JSON ping to the configured Gemini model."""
    resolved_settings = settings or load_settings()

    if client is None:
        try:
            from google import genai
            from google.genai import types
        except ImportError as exc:
            raise ConfigurationError(
                "The 'google-genai' package is not installed. Run "
                "'pip install -r requirements.txt' first."
            ) from exc
        resolved_client = genai.Client(api_key=resolved_settings.gemini_api_key)
        config: Any = types.GenerateContentConfig(
            temperature=0.0,
            max_output_tokens=64,
            response_mime_type="application/json",
            response_json_schema={
                "type": "object",
                "properties": {"status": {"type": "string"}},
                "required": ["status"],
                "additionalProperties": False,
            },
        )
    else:
        resolved_client = client
        config = {
            "temperature": 0.0,
            "max_output_tokens": 64,
            "response_mime_type": "application/json",
        }

    try:
        response = resolved_client.models.generate_content(
            model=resolved_settings.gemini_model,
            contents='Return a JSON object with {"status": "ok"}.',
            config=config,
        )
    except Exception as exc:
        safe_msg = _redact_secret(str(exc), resolved_settings.gemini_api_key)
        raise GeminiAPIError(
            f"Gemini connection test failed for model '{resolved_settings.gemini_model}': {safe_msg}"
        ) from exc

    raw_text = getattr(response, "text", "") or ""
    payload = extract_json_payload(raw_text)
    return {
        "model": resolved_settings.gemini_model,
        "response": payload,
    }


def main() -> int:
    """Run the standalone Gemini API connection check."""
    try:
        result = check_gemini_connection()
    except StoryToonError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print(
        f"SUCCESS: Connected to Google Gemini model '{result['model']}'. "
        f"Structured JSON response: {json.dumps(result['response'])}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
