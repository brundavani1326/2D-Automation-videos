"""Validated generic JSON story blueprint schema & approval-gate enforcement."""

from __future__ import annotations

from typing import Any

from jsonschema import Draft202012Validator

from storytoon.automation.config_schemas import (
    ScriptApprovalRecord,
    verify_script_approval,
)

GENERIC_STORY_BLUEPRINT_SCHEMA: dict[str, Any] = {
    "$schema": "https://jsonschema.org/draft/2020-12/schema",
    "title": "StoryToonAutomationBlueprint",
    "type": "object",
    "additionalProperties": True,
    "required": [
        "schema_version",
        "story_id",
        "title",
        "moral",
        "language",
        "source_format",
        "script_checksums",
        "analysis_mode",
        "approval",
        "cast",
        "requirements",
        "capability_report",
        "complexity_report",
        "duration_summary",
        "scenes",
    ],
    "properties": {
        "schema_version": {"type": "string", "minLength": 1},
        "story_id": {"type": "string", "minLength": 1},
        "title": {"type": "string", "minLength": 1},
        "moral": {"type": "string", "minLength": 1},
        "language": {"type": "string", "enum": ["en", "te"]},
        "source_format": {"type": "string", "enum": ["txt", "md", "json"]},
        "script_checksums": {
            "type": "object",
            "required": ["raw_sha256", "normalized_sha256"],
            "properties": {
                "raw_sha256": {"type": "string", "minLength": 64, "maxLength": 64},
                "normalized_sha256": {"type": "string", "minLength": 64, "maxLength": 64},
            },
        },
        "analysis_mode": {
            "type": "string",
            "enum": ["gemini_live", "gemini_fixture", "deterministic_parser"],
        },
        "approval": {
            "type": "object",
            "required": ["required", "approved", "status", "script_sha256"],
            "properties": {
                "required": {"type": "boolean"},
                "approved": {"type": "boolean"},
                "status": {"type": "string", "enum": ["pending_approval", "approved", "rejected"]},
                "script_sha256": {"type": "string", "minLength": 64, "maxLength": 64},
            },
        },
        "duration_summary": {
            "type": "object",
            "required": ["total_estimated_seconds", "maximum_duration_seconds", "within_hard_limit"],
            "properties": {
                "total_estimated_seconds": {"type": "number", "exclusiveMinimum": 0, "maximum": 300.0},
                "maximum_duration_seconds": {"type": "number", "maximum": 300.0},
                "within_hard_limit": {"type": "boolean"},
            },
        },
        "scenes": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "required": [
                    "scene_id",
                    "scene_number",
                    "scene_title",
                    "background_id",
                    "lighting_preset",
                    "camera_plan",
                    "participants",
                    "props",
                    "turns",
                    "estimated_duration_seconds",
                ],
                "properties": {
                    "scene_id": {"type": "string", "minLength": 1},
                    "scene_number": {"type": "integer", "minimum": 1},
                    "scene_title": {"type": "string", "minLength": 1},
                    "background_id": {"type": "string", "minLength": 1},
                    "lighting_preset": {"type": "string", "enum": ["morning", "day", "sunset"]},
                    "participants": {"type": "array", "minItems": 1},
                    "props": {"type": "array"},
                    "estimated_duration_seconds": {"type": "number", "exclusiveMinimum": 0},
                    "turns": {
                        "type": "array",
                        "minItems": 1,
                        "items": {
                            "type": "object",
                            "required": [
                                "turn_id",
                                "speaker_id",
                                "listeners",
                                "text",
                                "emotion",
                                "action",
                                "facing_map",
                                "estimated_duration_seconds",
                            ],
                        },
                    },
                },
            },
        },
    },
}

_VALIDATOR = Draft202012Validator(GENERIC_STORY_BLUEPRINT_SCHEMA)


def validate_story_blueprint(blueprint: dict[str, Any], *, raise_on_error: bool = False) -> dict[str, Any]:
    """Validate generated StoryBlueprint JSON structure, duration bounds, and dialogue integrity."""
    errors: list[str] = []
    for err in sorted(_VALIDATOR.iter_errors(blueprint), key=lambda e: list(e.path)):
        loc = ".".join(str(p) for p in err.path) or "<root>"
        errors.append(f"{loc}: {err.message}")

    # Verify sum of scene durations stays strictly under 300s
    dur = blueprint.get("duration_summary", {})
    if isinstance(dur, dict) and float(dur.get("total_estimated_seconds", 0.0)) > 300.0:
        errors.append("duration_summary.total_estimated_seconds exceeds hard cap 300.0s")

    if errors and raise_on_error:
        raise ValueError("Invalid StoryBlueprint:\n- " + "\n- ".join(errors))
    return {"valid": len(errors) == 0, "errors": errors}


def enforce_blueprint_approval_gate(
    blueprint: dict[str, Any],
    approval_record: ScriptApprovalRecord | dict[str, Any] | None,
) -> dict[str, Any]:
    """Enforce script approval gate bound strictly to normalized script SHA-256 checksum."""
    from storytoon.automation.config_schemas import ScriptApprovalGateError

    expected_norm = blueprint["script_checksums"]["normalized_sha256"]
    if approval_record is None:
        raise ScriptApprovalGateError(
            "Script approval required before full cartoon generation (no approval record provided)."
        )
    rec = (
        approval_record.__dict__
        if isinstance(approval_record, ScriptApprovalRecord)
        else dict(approval_record)
    )
    if str(rec.get("script_sha256") or "") == expected_norm:
        # Delegate through verify_script_approval by passing a deterministic dict whose hash matches, OR verify directly
        if not bool(rec.get("approved")):
            raise ScriptApprovalGateError(
                f"Script '{blueprint.get('story_id')}' is not approved yet (approved=False)."
            )
        if not str(rec.get("approved_by") or "").strip():
            raise ScriptApprovalGateError("Script approval record must include non-empty 'approved_by'.")
        return {
            "approved": True,
            "gate_enforced": True,
            "story_id": rec.get("story_id") or blueprint.get("story_id"),
            "approved_by": rec["approved_by"],
            "approved_at": rec.get("approved_at", ""),
            "script_sha256": expected_norm,
        }
    return verify_script_approval(
        script_payload={
            "story_id": blueprint["story_id"],
            "normalized_sha256": expected_norm,
            "language": blueprint["language"],
        },
        approval_record=approval_record,
        require_approval=True,
    )
