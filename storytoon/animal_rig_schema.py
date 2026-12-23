"""Documented JSON Schema and validator for quadruped & small-mammal SVG rigs."""

from __future__ import annotations

from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ET

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parent.parent

ANIMAL_RIG_CATEGORIES: tuple[str, ...] = ("quadruped", "small_mammal")

CATEGORY_REQUIRED_GROUPS: dict[str, tuple[str, ...]] = {
    "quadruped": (
        "body",
        "head",
        "left_ear",
        "right_ear",
        "eyes",
        "eyebrows",
        "mouth",
        "front_left_leg",
        "front_right_leg",
        "back_left_leg",
        "back_right_leg",
        "tail",
    ),
    "small_mammal": (
        "body",
        "head",
        "left_ear",
        "right_ear",
        "eyes",
        "eyebrows",
        "mouth",
        "left_foreleg",
        "right_foreleg",
        "left_paw",
        "right_paw",
        "left_hindleg",
        "right_hindleg",
        "tail",
    ),
}

QUADRUPED_TRUNK_GROUPS: tuple[str, ...] = ("trunk_base", "trunk_mid", "trunk_tip")

STANDARD_ANIMAL_EMOTIONS: tuple[str, ...] = (
    "neutral",
    "happy",
    "sad",
    "angry",
    "surprised",
    "scared",
    "curious",
    "excited",
)

EXTENDED_ANIMAL_EMOTIONS: tuple[str, ...] = (*STANDARD_ANIMAL_EMOTIONS, "shy")

STANDARD_MOUTH_SHAPES: tuple[str, ...] = (
    "neutral",
    "closed",
    "open",
    "wide",
    "rounded",
    "narrow",
)


class AnimalRigValidationError(ValueError):
    """Raised when animal rig metadata or SVG structure fails validation."""


_POINT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["x", "y"],
    "properties": {"x": {"type": "number"}, "y": {"type": "number"}},
    "additionalProperties": True,
}

ANIMAL_RIG_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "StoryToon Reusable Animal SVG Rig",
    "type": "object",
    "required": [
        "schema_version",
        "character_id",
        "species",
        "character_category",
        "rig_type",
        "canvas_size",
        "character_orientation",
        "ground_alignment",
        "theme_id",
        "body_wrapper_id",
        "source",
        "body_part_groups",
        "joint_pivots",
        "parent_child_relationships",
        "layer_order",
        "supported_emotions",
        "supported_movements",
        "rotation_limits",
        "mouth_shapes",
        "mouth_config",
        "eye_config",
        "brow_config",
        "appendages",
        "voice_personality",
        "asset_version",
        "review_status",
    ],
    "properties": {
        "schema_version": {"type": "string", "minLength": 1},
        "character_id": {"type": "string", "pattern": "^[a-z][a-z0-9_]{1,47}$"},
        "display_name": {"type": "string", "minLength": 1},
        "species": {"type": "string", "minLength": 1},
        "character_category": {"type": "string", "enum": list(ANIMAL_RIG_CATEGORIES)},
        "rig_type": {"type": "string", "minLength": 1},
        "canvas_size": {
            "type": "object",
            "required": ["width", "height", "view_box"],
            "properties": {
                "width": {"type": "integer", "minimum": 1},
                "height": {"type": "integer", "minimum": 1},
                "view_box": {"type": "string", "minLength": 1},
            },
            "additionalProperties": True,
        },
        "character_orientation": {"type": "string", "minLength": 1},
        "ground_alignment": {
            "type": "object",
            "required": ["anchor_x", "ground_y"],
            "properties": {
                "anchor_x": {"type": "number"},
                "ground_y": {"type": "number"},
            },
            "additionalProperties": True,
        },
        "theme_id": {"type": "string", "minLength": 1},
        "body_wrapper_id": {"type": "string", "minLength": 1},
        "source": {"type": "string", "minLength": 1},
        "body_part_groups": {
            "type": "array",
            "minItems": 5,
            "items": {"type": "string", "minLength": 1},
        },
        "joint_pivots": {
            "type": "object",
            "minProperties": 4,
            "additionalProperties": _POINT_SCHEMA,
        },
        "parent_child_relationships": {
            "type": "object",
            "additionalProperties": {
                "type": "array",
                "items": {"type": "string", "minLength": 1},
            },
        },
        "layer_order": {
            "type": "array",
            "minItems": 5,
            "items": {"type": "string", "minLength": 1},
        },
        "supported_emotions": {
            "type": "array",
            "minItems": 1,
            "items": {"type": "string", "minLength": 1},
        },
        "supported_movements": {
            "type": "array",
            "minItems": 1,
            "items": {"type": "string", "minLength": 1},
        },
        "rotation_limits": {
            "type": "object",
            "additionalProperties": {
                "type": "object",
                "required": ["min_deg", "max_deg"],
                "properties": {
                    "min_deg": {"type": "number"},
                    "max_deg": {"type": "number"},
                },
            },
        },
        "mouth_shapes": {
            "type": "array",
            "minItems": 1,
            "items": {"type": "string", "minLength": 1},
        },
        "mouth_config": {
            "type": "object",
            "required": ["cx", "cy", "width", "color", "stroke_width"],
            "properties": {
                "cx": {"type": "number"},
                "cy": {"type": "number"},
                "width": {"type": "number", "minimum": 2},
                "color": {"type": "string", "minLength": 1},
                "lip_fill": {"type": "string"},
                "stroke_width": {"type": "number", "minimum": 1},
            },
            "additionalProperties": True,
        },
        "eye_config": {
            "type": "object",
            "required": ["left_center", "right_center", "blink_pivot_y"],
            "properties": {
                "left_center": _POINT_SCHEMA,
                "right_center": _POINT_SCHEMA,
                "blink_pivot_y": {"type": "number"},
            },
            "additionalProperties": True,
        },
        "brow_config": {
            "type": "object",
            "required": ["left_brow", "right_brow", "color", "stroke_width"],
            "additionalProperties": True,
        },
        "appendages": {"type": "object"},
        "voice_personality": {"type": "string", "minLength": 1},
        "asset_version": {"type": "string", "minLength": 1},
        "review_status": {
            "type": "string",
            "enum": ["planned", "draft", "pending_visual_review", "approved", "rejected"],
        },
    },
    "additionalProperties": True,
}

_VALIDATOR = Draft202012Validator(ANIMAL_RIG_SCHEMA)


def validate_animal_rig_metadata(
    data: dict[str, Any],
    *,
    check_svg_file: bool = True,
    base_root: Path = ROOT,
    raise_on_error: bool = False,
) -> dict[str, Any]:
    """Validate animal rig JSON, joint bounds, SVG group presence, and unique IDs."""
    errors: list[str] = []
    if not isinstance(data, dict):
        errors.append("Animal rig metadata must be a JSON object")
    else:
        for err in sorted(_VALIDATOR.iter_errors(data), key=lambda e: list(e.path)):
            loc = ".".join(str(p) for p in err.path) or "<root>"
            errors.append(f"{loc}: {err.message}")

        canvas = data.get("canvas_size") or {}
        cw = float(canvas.get("width", 0))
        ch = float(canvas.get("height", 0))
        pivots = data.get("joint_pivots") or {}
        for jid, pt in pivots.items():
            px, py = float(pt.get("x", -1)), float(pt.get("y", -1))
            if not (0 <= px <= cw and 0 <= py <= ch):
                errors.append(f"joint_pivots.{jid} ({px}, {py}) outside canvas {cw}x{ch}")

        ground = data.get("ground_alignment") or {}
        if cw > 0 and ch > 0:
            gx, gy = float(ground.get("anchor_x", -1)), float(ground.get("ground_y", -1))
            if not (0 <= gx <= cw and 0 <= gy <= ch):
                errors.append(f"ground_alignment ({gx}, {gy}) outside canvas {cw}x{ch}")

        for r_key, lim in (data.get("rotation_limits") or {}).items():
            if float(lim["min_deg"]) > float(lim["max_deg"]):
                errors.append(f"rotation_limits.{r_key}: min_deg > max_deg")

        cat = data.get("character_category")
        req_groups = tuple(CATEGORY_REQUIRED_GROUPS.get(cat, ()))
        if cat == "quadruped":
            rig_type_l = str(data.get("rig_type", "")).lower()
            species_l = str(data.get("species", "")).lower()
            has_trunk_flag = data.get("has_trunk")
            if has_trunk_flag is None:
                needs_trunk = ("trunk" in rig_type_l) or ("elephant" in species_l) or (data.get("character_id") == "gajju_elephant")
            else:
                needs_trunk = bool(has_trunk_flag)
            if needs_trunk:
                req_groups = (*req_groups, *QUADRUPED_TRUNK_GROUPS)
        declared_groups = set(data.get("body_part_groups") or [])
        missing_declared = [g for g in req_groups if g not in declared_groups]
        if missing_declared:
            errors.append(f"Missing required {cat} body_part_groups: {missing_declared}")

        if check_svg_file and isinstance(data.get("source"), str):
            svg_path = Path(data["source"])
            if not svg_path.is_absolute():
                svg_path = base_root / svg_path
            if not svg_path.is_file():
                errors.append(f"SVG file missing: {svg_path}")
            else:
                svg_root = ET.parse(svg_path).getroot()
                seen_ids: set[str] = set()
                duplicates: list[str] = []
                for el in svg_root.iter():
                    eid = el.get("id")
                    if eid:
                        if eid in seen_ids:
                            duplicates.append(eid)
                        seen_ids.add(eid)
                if duplicates:
                    errors.append(f"Duplicate SVG element IDs: {duplicates}")
                missing_svg = [g for g in req_groups if g not in seen_ids]
                if missing_svg:
                    errors.append(f"SVG missing required {cat} groups: {missing_svg}")
                if data.get("body_wrapper_id") not in seen_ids:
                    errors.append(f"SVG missing body_wrapper_id {data.get('body_wrapper_id')!r}")

    res = {"valid": len(errors) == 0, "errors": errors}
    if raise_on_error and errors:
        raise AnimalRigValidationError("; ".join(errors))
    return res
