"""Validated ResolvedScenePlan JSON Schema (Task 12 — zero invented audio timings)."""

from __future__ import annotations

from typing import Any

from jsonschema import Draft202012Validator

RESOLVED_SCENE_PLAN_SCHEMA: dict[str, Any] = {
    "$schema": "https://jsonschema.org/draft/2020-12/schema",
    "title": "StoryToonResolvedScenePlan",
    "type": "object",
    "additionalProperties": True,
    "required": [
        "schema_version",
        "story_id",
        "title",
        "script_checksums",
        "language",
        "theme_id",
        "mode",
        "script_approval_status",
        "selected_characters",
        "selected_voices",
        "asset_checksums",
        "asset_review_status",
        "missing_capability_warnings",
        "selection_reasons",
        "rendering_readiness",
        "scenes",
    ],
    "properties": {
        "schema_version": {"type": "string", "minLength": 1},
        "story_id": {"type": "string", "minLength": 1},
        "title": {"type": "string", "minLength": 1},
        "language": {"type": "string", "enum": ["en", "te"]},
        "theme_id": {"type": "string", "minLength": 1},
        "mode": {"type": "string", "enum": ["review", "production"]},
        "script_approval_status": {"type": "string"},
        "selected_characters": {"type": "object"},
        "selected_voices": {"type": "object"},
        "asset_checksums": {"type": "object"},
        "asset_review_status": {"type": "object"},
        "missing_capability_warnings": {"type": "array"},
        "selection_reasons": {"type": "object"},
        "rendering_readiness": {
            "type": "object",
            "required": ["mode", "ready", "mandatory_blockers", "pending_human_approval"],
        },
        "scenes": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "required": [
                    "scene_id",
                    "scene_number",
                    "selected_background",
                    "character_positions",
                    "character_rig_references",
                    "walking_destinations",
                    "facing_targets",
                    "necessary_props",
                    "camera_configuration",
                    "environmental_animation",
                    "dialogue_events",
                    "selected_animation_handlers",
                ],
            },
        },
    },
}

_VALIDATOR = Draft202012Validator(RESOLVED_SCENE_PLAN_SCHEMA)


def validate_resolved_scene_plan(plan: dict[str, Any], *, raise_on_error: bool = False) -> dict[str, Any]:
    """Validate complete resolved scene plan schema & forbid invented final dialogue audio timings."""
    errors: list[str] = []
    for err in sorted(_VALIDATOR.iter_errors(plan), key=lambda e: list(e.path)):
        loc = ".".join(str(p) for p in err.path) or "<root>"
        errors.append(f"{loc}: {err.message}")

    for sc in plan.get("scenes", []):
        for ev in sc.get("dialogue_events", []):
            for forbidden in ("actual_duration_seconds", "audio_start_s", "audio_end_s"):
                if forbidden in ev:
                    errors.append(f"{sc.get('scene_id')}.{ev.get('turn_id')}: must not invent '{forbidden}' prior to Phase 7 TTS")

    if errors and raise_on_error:
        raise ValueError("Invalid ResolvedScenePlan:\n- " + "\n- ".join(errors))
    return {"valid": len(errors) == 0, "errors": errors}
