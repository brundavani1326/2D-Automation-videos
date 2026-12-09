"""Custom exception hierarchy for StoryToon Phase 1."""


class StoryToonError(Exception):
    """Base exception for all StoryToon errors."""


class ConfigurationError(StoryToonError):
    """Raised when required environment variables or settings are missing."""


class InputValidationError(StoryToonError):
    """Raised when the user-provided story input is missing or invalid."""


class GeminiAPIError(StoryToonError):
    """Raised when a call to the Google Gemini API fails."""


class InvalidModelOutputError(StoryToonError):
    """Raised when the AI model returns output that cannot be parsed as valid JSON."""


class SchemaValidationError(StoryToonError):
    """Raised when generated JSON violates the schema or asset catalog rules."""
