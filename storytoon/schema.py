"""JSON Schema definition and catalog validation for StoryToon scene scripts."""

from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

from storytoon.catalog import (
    ALLOWED_EMOTIONS,
    ALLOWED_POSITIONS,
    BACKGROUNDS,
    CHARACTERS,
)
from storytoon.exceptions import SchemaValidationError

SCENE_SCRIPT_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "StoryToonSceneScript",
    "type": "object",
    "additionalProperties": False,
    "required": ["title", "scenes"],
    "properties": {
        "title": {
            "type": "string",
            "minLength": 1,
        },
        "scenes": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": [
                    "scene_number",
                    "background_id",
                    "characters",
                    "dialogue",
                ],
                "properties": {
                    "scene_number": {
                        "type": "integer",
                        "minimum": 1,
                    },
                    "background_id": {
                        "type": "string",
                        "enum": list(BACKGROUNDS.keys()),
                    },
                    "characters": {
                        "type": "array",
                        "minItems": 1,
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "required": [
                                "character_id",
                                "name",
                                "position",
                                "emotion",
                                "action",
                            ],
                            "properties": {
                                "character_id": {
                                    "type": "string",
                                    "enum": list(CHARACTERS.keys()),
                                },
                                "name": {
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "position": {
                                    "type": "string",
                                    "enum": list(ALLOWED_POSITIONS),
                                },
                                "emotion": {
                                    "type": "string",
                                    "enum": list(ALLOWED_EMOTIONS),
                                },
                                "action": {
                                    "type": "string",
                                    "minLength": 1,
                                },
                            },
                        },
                    },
                    "dialogue": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["speaker_id", "speaker_name", "line"],
                            "properties": {
                                "speaker_id": {
                                    "type": "string",
                                    "enum": list(CHARACTERS.keys()),
                                },
                                "speaker_name": {
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "line": {
                                    "type": "string",
                                    "minLength": 1,
                                },
                            },
                        },
                    },
                },
            },
        },
    },
}

_VALIDATOR = Draft202012Validator(SCENE_SCRIPT_SCHEMA, format_checker=FormatChecker())


def _format_jsonschema_path(path_parts: list[Any]) -> str:
    """Format a jsonschema error path into a readable dot/bracket notation."""
    if not path_parts:
        return "<root>"
    formatted = ""
    for part in path_parts:
        if isinstance(part, int):
            formatted += f"[{part}]"
        elif not formatted:
            formatted = str(part)
        else:
            formatted += f".{part}"
    return formatted


def _validate_catalog_consistency(data: dict[str, Any]) -> list[str]:
    """Validate semantic consistency rules beyond structural JSON Schema checks."""
    errors: list[str] = []
    scenes = data.get("scenes", [])

    for index, scene in enumerate(scenes):
        expected_number = index + 1
        actual_number = scene.get("scene_number")
        if actual_number != expected_number:
            errors.append(
                f"scenes[{index}].scene_number: expected {expected_number}, got {actual_number}"
            )

        scene_character_ids: set[str] = set()
        for char_index, char_entry in enumerate(scene.get("characters", [])):
            char_id = char_entry["character_id"]
            char_name = char_entry["name"]
            if char_id in scene_character_ids:
                errors.append(
                    f"scenes[{index}].characters[{char_index}]: duplicate character_id '{char_id}' in the same scene"
                )
            scene_character_ids.add(char_id)

            expected_name = CHARACTERS[char_id].name
            if char_name != expected_name:
                errors.append(
                    f"scenes[{index}].characters[{char_index}].name: expected '{expected_name}' for '{char_id}', got '{char_name}'"
                )

        for dlg_index, dlg_entry in enumerate(scene.get("dialogue", [])):
            speaker_id = dlg_entry["speaker_id"]
            speaker_name = dlg_entry["speaker_name"]
            expected_speaker_name = CHARACTERS[speaker_id].name

            if speaker_name != expected_speaker_name:
                errors.append(
                    f"scenes[{index}].dialogue[{dlg_index}].speaker_name: expected '{expected_speaker_name}' for '{speaker_id}', got '{speaker_name}'"
                )
            if speaker_id not in scene_character_ids:
                errors.append(
                    f"scenes[{index}].dialogue[{dlg_index}].speaker_id: speaker '{speaker_id}' must also appear in the scene's characters list"
                )

    return errors


def validate_scene_script(data: Any) -> dict[str, Any]:
    """Validate parsed JSON data against StoryToon's schema and asset catalog.

    Args:
        data: Parsed Python object produced from JSON.

    Returns:
        The validated scene script dictionary.

    Raises:
        SchemaValidationError: If any structural or catalog rule is violated.
    """
    schema_errors = sorted(_VALIDATOR.iter_errors(data), key=lambda err: list(err.path))
    if schema_errors:
        messages = [
            f"{_format_jsonschema_path(list(err.path))}: {err.message}"
            for err in schema_errors
        ]
        raise SchemaValidationError(
            "JSON schema validation failed:\n- " + "\n- ".join(messages)
        )

    semantic_errors = _validate_catalog_consistency(data)
    if semantic_errors:
        raise SchemaValidationError(
            "Asset catalog validation failed:\n- " + "\n- ".join(semantic_errors)
        )

    return data


_GEMINI_UNSUPPORTED_SCHEMA_KEYS = {"$schema", "minLength"}


def _strip_unsupported_gemini_keys(node: Any) -> Any:
    """Recursively remove JSON Schema keys unsupported by Gemini response_json_schema."""
    if isinstance(node, dict):
        return {
            key: _strip_unsupported_gemini_keys(value)
            for key, value in node.items()
            if key not in _GEMINI_UNSUPPORTED_SCHEMA_KEYS
        }
    if isinstance(node, list):
        return [_strip_unsupported_gemini_keys(item) for item in node]
    return node


def get_gemini_response_schema() -> dict[str, Any]:
    """Return a Gemini-compatible JSON Schema derived from SCENE_SCRIPT_SCHEMA."""
    return _strip_unsupported_gemini_keys(SCENE_SCRIPT_SCHEMA)
