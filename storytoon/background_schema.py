"""JSON Schema and validator for Panchatantra layered 1920x1080 SVG backgrounds."""

from __future__ import annotations

from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ET

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parent.parent
SVG_NS = "http://www.w3.org/2000/svg"

STANDARD_LIGHTING_PRESETS: tuple[str, ...] = ("morning", "day", "sunset")
CANONICAL_LAYER_NAMES: tuple[str, ...] = (
    "sky",
    "clouds",
    "distant_landscape",
    "distant_trees",
    "water",
    "middle_ground",
    "trees",
    "bushes",
    "ground",
    "flowers",
    "lighting",
    "foreground",
)

BACKGROUND_METADATA_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "required": [
        "schema_version",
        "background_id",
        "display_name",
        "theme_id",
        "location_type",
        "resolution",
        "source",
        "layers",
        "ground_anchors",
        "placement_zones",
        "walkable_area",
        "occlusion_areas",
        "character_scaling",
        "environmental_animations",
        "camera_limits",
        "lighting_presets",
        "review_status",
        "version",
    ],
    "properties": {
        "schema_version": {"type": "string"},
        "background_id": {"type": "string", "minLength": 2},
        "display_name": {"type": "string", "minLength": 2},
        "theme_id": {"type": "string", "minLength": 2},
        "location_type": {"type": "string", "minLength": 2},
        "resolution": {
            "type": "object",
            "required": ["width", "height", "view_box"],
            "properties": {
                "width": {"type": "integer", "const": 1920},
                "height": {"type": "integer", "const": 1080},
                "view_box": {"type": "string", "const": "0 0 1920 1080"},
            },
        },
        "source": {"type": "string", "minLength": 5},
        "layers": {"type": "array", "items": {"type": "string"}, "minItems": 6},
        "ground_anchors": {
            "type": "object",
            "required": ["default_y", "left", "center", "right"],
            "properties": {
                "default_y": {"type": "number", "minimum": 700, "maximum": 1040},
                "left": {"type": "object", "required": ["x", "y"]},
                "center": {"type": "object", "required": ["x", "y"]},
                "right": {"type": "object", "required": ["x", "y"]},
            },
        },
        "placement_zones": {
            "type": "object",
            "required": ["left", "center", "right"],
        },
        "walkable_area": {
            "type": "object",
            "required": ["x_min", "x_max", "y_min", "y_max"],
        },
        "occlusion_areas": {"type": "array"},
        "character_scaling": {
            "type": "object",
            "required": ["gajju_elephant", "chikki_squirrel"],
        },
        "environmental_animations": {"type": "object", "minProperties": 2},
        "camera_limits": {
            "type": "object",
            "required": ["min_zoom", "max_zoom", "max_pan_x", "max_pan_y"],
        },
        "lighting_presets": {
            "type": "object",
            "required": ["morning", "day", "sunset"],
        },
        "review_status": {
            "type": "string",
            "enum": ["planned", "draft", "pending_review", "approved", "rejected"],
        },
        "version": {"type": "integer", "minimum": 1},
    },
}

_VALIDATOR = Draft202012Validator(BACKGROUND_METADATA_SCHEMA)


def validate_background_metadata(
    data: dict[str, Any],
    *,
    check_svg_file: bool = True,
    base_root: Path = ROOT,
    raise_on_error: bool = False,
) -> dict[str, Any]:
    """Validate background metadata schema, bounds, and layered Full HD SVG structure."""
    errors: list[str] = []
    for err in sorted(_VALIDATOR.iter_errors(data), key=lambda e: list(e.path)):
        loc = ".".join(str(p) for p in err.path) or "<root>"
        errors.append(f"{loc}: {err.message}")

    wa = data.get("walkable_area", {})
    if isinstance(wa, dict) and {"x_min", "x_max", "y_min", "y_max"} <= set(wa):
        if float(wa["x_min"]) >= float(wa["x_max"]):
            errors.append("walkable_area: x_min must be < x_max")
        if float(wa["y_min"]) > float(wa["y_max"]):
            errors.append("walkable_area: y_min must be <= y_max")

    cl = data.get("camera_limits", {})
    if isinstance(cl, dict) and {"min_zoom", "max_zoom"} <= set(cl):
        if float(cl["min_zoom"]) <= 0 or float(cl["min_zoom"]) > float(cl["max_zoom"]):
            errors.append("camera_limits: invalid min_zoom / max_zoom range")

    if check_svg_file and isinstance(data.get("source"), str):
        src = Path(data["source"])
        svg_path = src if src.is_absolute() else (base_root / src)
        if not svg_path.is_file():
            errors.append(f"Missing SVG source file: {data['source']}")
        else:
            root = ET.parse(svg_path).getroot()
            if root.tag != f"{{{SVG_NS}}}svg":
                errors.append("SVG root must be <svg> in SVG namespace")
            if root.get("width") != "1920" or root.get("height") != "1080":
                errors.append("SVG width/height must be 1920x1080")
            if root.get("viewBox") != "0 0 1920 1080":
                errors.append("SVG viewBox must be '0 0 1920 1080'")
            ids = [el.get("id") for el in root.iter() if el.get("id")]
            if len(ids) != len(set(ids)):
                errors.append("Duplicate SVG element IDs detected")
            id_set = set(ids)
            for layer_id in data.get("layers", []):
                if layer_id not in id_set:
                    errors.append(f"Declared layer missing in SVG: #{layer_id}")
            for anim_key, spec in data.get("environmental_animations", {}).items():
                if isinstance(spec, dict) and spec.get("target_id"):
                    if spec["target_id"] not in id_set:
                        errors.append(
                            f"environmental_animations.{anim_key}.target_id missing in SVG: #{spec['target_id']}"
                        )

    if errors and raise_on_error:
        raise ValueError("Invalid background metadata:\n- " + "\n- ".join(errors))
    return {"valid": len(errors) == 0, "errors": errors}
