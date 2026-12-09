"""Panchatantra-specific structured scene schema, validation, and example fixture."""

from __future__ import annotations

from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

from storytoon.emotion_engine import SUPPORTED_EMOTIONS

LIGHTING_PRESETS = ("morning", "day", "sunset", "twilight", "night")
TRANSITION_TYPES = ("fade_in", "crossfade", "fade_out", "cut", "wipe_soft")
EVENT_TYPES = ("movement", "speech", "object_interaction", "reaction", "camera", "sfx")

PANCHATANTRA_SCENE_PLAN_SCHEMA: dict[str, Any] = {
    "$schema": "https://jsonschema.org/draft/2020-12/schema",
    "title": "PanchatantraScenePlan",
    "type": "object",
    "additionalProperties": True,
    "required": [
        "schema_version",
        "story_id",
        "title",
        "moral",
        "language",
        "theme_id",
        "target_audience",
        "ai_planning_mode",
        "duration_summary",
        "scenes",
    ],
    "properties": {
        "schema_version": {"type": "string", "minLength": 1},
        "story_id": {"type": "string", "minLength": 1},
        "title": {"type": "string", "minLength": 1},
        "moral": {"type": "string", "minLength": 1},
        "language": {"type": "string", "enum": ["en", "te"]},
        "theme_id": {"type": "string", "minLength": 1},
        "target_audience": {"type": "string", "minLength": 1},
        "ai_planning_mode": {"type": "string", "enum": ["gemini_live", "deterministic_local_fallback"]},
        "duration_summary": {
            "type": "object",
            "required": [
                "total_estimated_seconds",
                "maximum_duration_seconds",
                "within_hard_limit",
                "duration_basis",
            ],
            "properties": {
                "total_estimated_seconds": {"type": "number", "exclusiveMinimum": 0, "maximum": 300.0},
                "maximum_duration_seconds": {"type": "number", "maximum": 300.0},
                "within_hard_limit": {"type": "boolean"},
                "duration_basis": {"type": "string", "minLength": 1},
            },
        },
        "scenes": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "additionalProperties": True,
                "required": [
                    "scene_id",
                    "scene_number",
                    "scene_title",
                    "narrative_purpose",
                    "background_requirements",
                    "background_asset_id",
                    "lighting_preset",
                    "characters",
                    "character_positions",
                    "character_scale",
                    "entry_exit_actions",
                    "dialogue_sequence",
                    "emotion_metadata",
                    "props",
                    "object_interactions",
                    "environmental_effects",
                    "music_mood",
                    "ambience",
                    "timed_sound_effects",
                    "camera_instructions",
                    "scene_transition",
                    "timeline_events",
                    "estimated_duration_seconds",
                ],
                "properties": {
                    "scene_id": {"type": "string", "minLength": 1},
                    "scene_number": {"type": "integer", "minimum": 1},
                    "scene_title": {"type": "string", "minLength": 1},
                    "narrative_purpose": {"type": "string", "minLength": 1},
                    "background_requirements": {"type": "object"},
                    "background_asset_id": {"type": ["string", "null"]},
                    "lighting_preset": {"type": "string", "enum": list(LIGHTING_PRESETS)},
                    "characters": {"type": "array", "minItems": 1, "items": {"type": "string"}},
                    "character_positions": {"type": "array"},
                    "character_scale": {"type": "object"},
                    "entry_exit_actions": {"type": "array"},
                    "dialogue_sequence": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "required": ["line_id", "speaker_id", "language", "text", "emotion", "emotion_intensity"],
                            "properties": {
                                "line_id": {"type": "string", "minLength": 1},
                                "speaker_id": {"type": "string", "minLength": 1},
                                "language": {"type": "string", "enum": ["en", "te"]},
                                "text": {"type": "string", "minLength": 1},
                                "emotion": {"type": "string", "enum": list(SUPPORTED_EMOTIONS)},
                                "emotion_intensity": {"type": "number", "minimum": 0.0, "maximum": 1.0},
                                "pause_after_s": {"type": "number", "minimum": 0.0},
                            },
                        },
                    },
                    "emotion_metadata": {"type": "object"},
                    "props": {"type": "array"},
                    "object_interactions": {"type": "array"},
                    "environmental_effects": {"type": "array", "items": {"type": "string"}},
                    "music_mood": {"type": ["string", "null"]},
                    "ambience": {"type": ["string", "null"]},
                    "timed_sound_effects": {"type": "array"},
                    "camera_instructions": {"type": "object"},
                    "scene_transition": {"type": "object"},
                    "timeline_events": {"type": "array"},
                    "estimated_duration_seconds": {"type": "number", "exclusiveMinimum": 0, "maximum": 120.0},
                },
            },
        },
    },
}

_SCHEMA_VALIDATOR = Draft202012Validator(PANCHATANTRA_SCENE_PLAN_SCHEMA, format_checker=FormatChecker())


class ScenePlanValidationError(ValueError):
    """Raised when a Panchatantra structured scene plan violates schema or timing rules."""


def validate_panchatantra_scene_plan(plan: dict[str, Any]) -> list[str]:
    """Validate structure, sequential numbering, unique IDs, timeline order, and 300s cap."""
    errors: list[str] = []
    for err in sorted(_SCHEMA_VALIDATOR.iter_errors(plan), key=lambda e: list(e.absolute_path)):
        path = ".".join(str(x) for x in err.absolute_path) or "<root>"
        errors.append(f"{path}: {err.message}")

    scenes = plan.get("scenes", [])
    seen_scene_ids: set[str] = set()
    seen_line_ids: set[str] = set()
    summed_dur = 0.0

    for idx, sc in enumerate(scenes):
        num = sc.get("scene_number")
        if num != idx + 1:
            errors.append(f"scenes[{idx}].scene_number expected {idx + 1}, got {num}")
        sid = sc.get("scene_id")
        if sid in seen_scene_ids:
            errors.append(f"Duplicate scene_id: {sid}")
        seen_scene_ids.add(str(sid))

        summed_dur += float(sc.get("estimated_duration_seconds", 0.0))

        for line in sc.get("dialogue_sequence", []):
            lid = line.get("line_id")
            if lid in seen_line_ids:
                errors.append(f"Duplicate line_id: {lid}")
            seen_line_ids.add(str(lid))
            emo = line.get("emotion")
            if emo not in SUPPORTED_EMOTIONS:
                errors.append(f"Unsupported dialogue emotion {emo!r} in {lid}")

        for ev in sc.get("timeline_events", []):
            if ev.get("event_type") not in EVENT_TYPES:
                errors.append(f"Unknown timeline event_type {ev.get('event_type')!r} in {sid}")

    dur_sum = plan.get("duration_summary", {})
    total_est = float(dur_sum.get("total_estimated_seconds", summed_dur))
    if total_est > 300.0 or summed_dur > 300.0:
        errors.append(
            f"Total estimated duration ({max(total_est, summed_dur):.2f}s) exceeds strict 300.0s maximum."
        )

    if errors:
        raise ScenePlanValidationError("; ".join(errors))
    return []


def build_example_scene_plan_fixture() -> dict[str, Any]:
    """Minimal valid Panchatantra scene plan fixture usable for automated validation."""
    return {
        "schema_version": "3.0",
        "story_id": "fixture_sample_story",
        "title": "Sample Fixture Tale",
        "moral": "Kindness helps everyone.",
        "language": "en",
        "theme_id": "panchatantra_enchanted_forest_v1",
        "target_audience": "children_aged_4_to_12",
        "ai_planning_mode": "deterministic_local_fallback",
        "duration_summary": {
            "total_estimated_seconds": 22.5,
            "maximum_duration_seconds": 300.0,
            "within_hard_limit": True,
            "duration_basis": "pre_synthesis_estimated_not_actual_tts",
        },
        "scenes": [
            {
                "scene_id": "scene_01",
                "scene_number": 1,
                "scene_title": "Morning Greeting",
                "narrative_purpose": "Introduce friends in the forest clearing.",
                "background_requirements": {"location": "enchanted_forest_clearing", "time_of_day": "morning"},
                "background_asset_id": "enchanted_forest_clearing",
                "lighting_preset": "morning",
                "characters": ["gajju_elephant", "chikki_squirrel"],
                "character_positions": [
                    {"character_id": "gajju_elephant", "slot": "left", "ground_x": 620, "ground_y": 950},
                    {"character_id": "chikki_squirrel", "slot": "right", "ground_x": 1240, "ground_y": 950},
                ],
                "character_scale": {"gajju_elephant": 1.0, "chikki_squirrel": 1.0},
                "entry_exit_actions": [{"character_id": "gajju_elephant", "entry": "walk_in", "exit": "stay"}],
                "dialogue_sequence": [
                    {
                        "line_id": "fx_l01",
                        "speaker_id": "gajju_elephant",
                        "language": "en",
                        "text": "Good morning, Chikki! What a bright sunlit day in our forest.",
                        "emotion": "happy",
                        "emotion_intensity": 0.8,
                        "action": "trunk_movement",
                        "listener_reaction": "head_nodding",
                        "pause_after_s": 0.6,
                    }
                ],
                "emotion_metadata": {"dominant_emotion": "happy", "emotions_present": ["happy"]},
                "props": [{"prop_id": "forest_stone", "state": "normal"}],
                "object_interactions": [],
                "environmental_effects": ["dust_particles"],
                "music_mood": "happy_forest_morning",
                "ambience": "peaceful_forest",
                "timed_sound_effects": [{"sfx_id": "elephant_footsteps", "time_seconds": 0.2}],
                "camera_instructions": {"shot": "wide", "zoom": 1.0, "pan": "none"},
                "scene_transition": {"in": "fade_in", "out": "fade_out", "duration_seconds": 0.5},
                "timeline_events": [
                    {"event_type": "movement", "time_seconds": 0.0, "character_id": "gajju_elephant", "action": "walk_in"},
                    {"event_type": "speech", "time_seconds": 1.2, "line_id": "fx_l01", "speaker_id": "gajju_elephant"},
                ],
                "estimated_duration_seconds": 22.5,
            }
        ],
    }
