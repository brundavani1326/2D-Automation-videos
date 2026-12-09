"""Validated Generic MasterTimeline JSON Schema (30 FPS, <= 300.0s hard cap)."""

from __future__ import annotations

from typing import Any

from jsonschema import Draft202012Validator

MASTER_TIMELINE_SCHEMA: dict[str, Any] = {
    "$schema": "https://jsonschema.org/draft/2020-12/schema",
    "title": "StoryToonMasterTimeline",
    "type": "object",
    "additionalProperties": True,
    "required": [
        "schema_version",
        "story_id",
        "script_checksum",
        "resolved_plan_checksum",
        "language",
        "audio_mode",
        "fps",
        "total_duration_seconds",
        "total_frames",
        "rendering_readiness",
        "scene_boundaries",
        "character_positions",
        "dialogue_audio_paths",
        "dialogue_timings",
        "subtitles",
        "mixed_audio_path",
        "music_and_sound_events",
        "frames",
    ],
    "properties": {
        "schema_version": {"type": "string", "minLength": 1},
        "story_id": {"type": "string", "minLength": 1},
        "script_checksum": {"type": "string", "minLength": 64},
        "resolved_plan_checksum": {"type": "string", "minLength": 64},
        "language": {"type": "string", "enum": ["en", "te"]},
        "audio_mode": {"type": "string", "enum": ["offline_fixture", "cached_only", "authorized_live", "production"]},
        "fps": {"type": "integer", "const": 30},
        "total_duration_seconds": {"type": "number", "exclusiveMinimum": 0, "maximum": 300.0},
        "total_frames": {"type": "integer", "minimum": 1},
        "rendering_readiness": {"type": "object"},
        "scene_boundaries": {"type": "array", "minItems": 1},
        "character_positions": {"type": "object"},
        "dialogue_audio_paths": {"type": "array", "minItems": 1},
        "dialogue_timings": {"type": "array", "minItems": 1},
        "subtitles": {"type": "object"},
        "mixed_audio_path": {"type": ["string", "null"]},
        "music_and_sound_events": {"type": "array"},
        "frames": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "required": [
                    "frame",
                    "time_seconds",
                    "scene_id",
                    "background_id",
                    "speaker_id",
                    "subtitle",
                    "characters",
                    "camera",
                    "env_state",
                ],
            },
        },
    },
}

_VALIDATOR = Draft202012Validator(MASTER_TIMELINE_SCHEMA)


def validate_master_timeline_schema(timeline: dict[str, Any], *, raise_on_error: bool = False) -> dict[str, Any]:
    """Validate MasterTimeline document structure cleanly."""
    errors: list[str] = []
    for err in sorted(_VALIDATOR.iter_errors(timeline), key=lambda e: list(e.path)):
        loc = ".".join(str(p) for p in err.path) or "<root>"
        errors.append(f"{loc}: {err.message}")

    if errors and raise_on_error:
        raise ValueError("Invalid MasterTimeline:\n- " + "\n- ".join(errors))
    return {"valid": len(errors) == 0, "errors": errors}
