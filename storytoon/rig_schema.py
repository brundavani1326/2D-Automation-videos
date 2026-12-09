"""Generalized JSON Schema and validator for StoryToon custom character rigs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_RAJU_DIR = ROOT / "assets" / "characters" / "custom" / "raju"

REQUIRED_SVG_GROUPS = (
    "head",
    "eyes",
    "mouth",
    "torso",
    "left_arm",
    "right_arm",
    "left_leg",
    "right_leg",
)

RIG_VALIDATION_STATUSES = (
    "not_ready",
    "pending_review",
    "experimental_rig_ready",
    "validated",
    "approved",
)


class RigValidationError(ValueError):
    """Raised when rig metadata fails schema or integrity validation."""


_DIM_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["width", "height"],
    "properties": {
        "width": {"type": "integer", "minimum": 1},
        "height": {"type": "integer", "minimum": 1},
    },
    "additionalProperties": True,
}

_POINT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["x", "y"],
    "properties": {
        "x": {"type": "number"},
        "y": {"type": "number"},
    },
    "additionalProperties": True,
}

RIG_METADATA_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "StoryToon Custom Character Rig Metadata",
    "type": "object",
    "required": [
        "schema_version",
        "character_id",
        "character_name",
        "rig_type",
        "source_image_dimensions",
        "cropped_character_dimensions",
        "canvas_dimensions",
        "ground_alignment",
        "required_groups",
        "body_parts",
        "pivots",
        "layer_order",
        "parent_child_relationships",
        "rotation_limits",
        "anatomical_to_viewer_mapping",
        "facial_expression_assets",
        "supported_animations",
        "supported_mouth_shapes",
        "rig_validation_status",
    ],
    "properties": {
        "schema_version": {"type": "string", "minLength": 1},
        "character_id": {"type": "string", "pattern": "^[a-z][a-z0-9_]{1,47}$"},
        "character_name": {"type": "string", "minLength": 1},
        "rig_type": {
            "type": "string",
            "enum": ["raster_puppet_in_svg", "vector_svg", "hybrid_svg"],
        },
        "experimental": {"type": "boolean"},
        "production_registered": {"type": "boolean"},
        "base_svg": {"type": "string", "minLength": 1},
        "source_image_dimensions": _DIM_SCHEMA,
        "cropped_character_dimensions": _DIM_SCHEMA,
        "canvas_dimensions": {
            "type": "object",
            "required": ["width", "height"],
            "properties": {
                "width": {"type": "integer", "minimum": 1},
                "height": {"type": "integer", "minimum": 1},
                "view_box": {"type": "string"},
            },
            "additionalProperties": True,
        },
        "ground_alignment": {
            "type": "object",
            "required": ["anchor_x", "ground_y"],
            "properties": {
                "anchor_x": {"type": "number", "minimum": 0},
                "ground_y": {"type": "number", "minimum": 0},
            },
            "additionalProperties": True,
        },
        "required_groups": {
            "type": "array",
            "minItems": len(REQUIRED_SVG_GROUPS),
            "items": {"type": "string", "minLength": 1},
        },
        "body_parts": {
            "type": "object",
            "minProperties": 1,
            "additionalProperties": {
                "type": "object",
                "required": ["group_id", "source_file", "z_order"],
                "properties": {
                    "group_id": {"type": "string", "minLength": 1},
                    "source_file": {
                        "oneOf": [
                            {"type": "string", "minLength": 1},
                            {
                                "type": "array",
                                "minItems": 1,
                                "items": {"type": "string", "minLength": 1},
                            },
                        ]
                    },
                    "anatomical_part": {
                        "oneOf": [
                            {"type": "string"},
                            {"type": "array", "items": {"type": "string"}},
                        ]
                    },
                    "anatomical_side": {"type": "string"},
                    "viewer_side": {"type": "string"},
                    "parent": {"type": ["string", "null"]},
                    "z_order": {"type": "integer"},
                    "pivot": {"oneOf": [_POINT_SCHEMA, {"type": "null"}]},
                },
                "additionalProperties": True,
            },
        },
        "pivots": {
            "type": "object",
            "minProperties": 1,
            "additionalProperties": _POINT_SCHEMA,
        },
        "layer_order": {
            "type": "array",
            "minItems": 1,
            "items": {"type": "string", "minLength": 1},
        },
        "parent_child_relationships": {
            "type": "object",
            "additionalProperties": {
                "type": "array",
                "items": {"type": "string", "minLength": 1},
            },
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
                "additionalProperties": True,
            },
        },
        "anatomical_to_viewer_mapping": {
            "type": "object",
            "additionalProperties": {
                "type": "object",
                "required": ["part", "anatomical_side", "viewer_side"],
                "properties": {
                    "part": {
                        "oneOf": [
                            {"type": "string"},
                            {"type": "array", "items": {"type": "string"}},
                        ]
                    },
                    "anatomical_side": {"type": "string"},
                    "viewer_side": {"type": "string"},
                },
                "additionalProperties": True,
            },
        },
        "facial_expression_assets": {
            "type": "object",
            "additionalProperties": {
                "type": "object",
                "required": ["file"],
                "properties": {
                    "file": {"type": "string", "minLength": 1},
                },
                "additionalProperties": True,
            },
        },
        "supported_animations": {
            "type": "array",
            "items": {"type": "string", "minLength": 1},
        },
        "supported_mouth_shapes": {
            "type": "array",
            "items": {"type": "string", "minLength": 1},
        },
        "rig_validation_status": {
            "type": "string",
            "enum": list(RIG_VALIDATION_STATUSES),
        },
        "segmentation_data": {"type": "object"},
    },
    "additionalProperties": True,
}

_VALIDATOR = Draft202012Validator(RIG_METADATA_SCHEMA)


def _resolve_asset_path(raw_path: str, base_root: Path) -> Path:
    candidate = Path(raw_path)
    return candidate if candidate.is_absolute() else (base_root / candidate)


def validate_rig_metadata(
    data: dict[str, Any],
    *,
    check_asset_files: bool = False,
    base_root: Path = ROOT,
    raise_on_error: bool = False,
) -> dict[str, Any]:
    """Validate rig metadata against RIG_METADATA_SCHEMA and structural invariants."""
    errors: list[str] = []
    warnings: list[str] = []

    if not isinstance(data, dict):
        errors.append("Rig metadata must be a JSON object")
    else:
        for err in sorted(_VALIDATOR.iter_errors(data), key=lambda e: list(e.path)):
            loc = ".".join(str(part) for part in err.path) or "<root>"
            errors.append(f"{loc}: {err.message}")

        body_parts = data.get("body_parts") or {}
        if isinstance(body_parts, dict):
            missing_required = [g for g in REQUIRED_SVG_GROUPS if g not in body_parts]
            if missing_required:
                errors.append(
                    "body_parts missing required StoryToon groups: "
                    + ", ".join(missing_required)
                )

            if check_asset_files:
                base_svg = data.get("base_svg")
                if isinstance(base_svg, str) and not _resolve_asset_path(base_svg, base_root).is_file():
                    errors.append(f"Missing base_svg file: {base_svg}")

                for part_id, part_info in body_parts.items():
                    if not isinstance(part_info, dict):
                        continue
                    src = part_info.get("source_file")
                    src_list = [src] if isinstance(src, str) else (src if isinstance(src, list) else [])
                    for item in src_list:
                        if not _resolve_asset_path(item, base_root).is_file():
                            errors.append(f"Missing body_parts.{part_id} file: {item}")

        if check_asset_files and isinstance(data.get("facial_expression_assets"), dict):
            for layer_id, layer_info in data["facial_expression_assets"].items():
                if isinstance(layer_info, dict) and isinstance(layer_info.get("file"), str):
                    if not _resolve_asset_path(layer_info["file"], base_root).is_file():
                        errors.append(
                            f"Missing facial_expression_assets.{layer_id} file: {layer_info['file']}"
                        )

        rot_limits = data.get("rotation_limits") or {}
        if isinstance(rot_limits, dict):
            for joint_id, lim in rot_limits.items():
                if isinstance(lim, dict) and lim.get("min_deg") is not None and lim.get("max_deg") is not None:
                    if lim["min_deg"] > lim["max_deg"]:
                        errors.append(
                            f"rotation_limits.{joint_id}: min_deg ({lim['min_deg']}) > max_deg ({lim['max_deg']})"
                        )

        canvas = data.get("canvas_dimensions") or {}
        ground = data.get("ground_alignment") or {}
        if isinstance(canvas, dict) and isinstance(ground, dict):
            cw = canvas.get("width", 0)
            ch = canvas.get("height", 0)
            ax = ground.get("anchor_x", 0)
            gy = ground.get("ground_y", 0)
            if isinstance(cw, (int, float)) and cw > 0 and not (0 <= ax <= cw):
                errors.append(f"ground_alignment.anchor_x ({ax}) outside canvas width [0, {cw}]")
            if isinstance(ch, (int, float)) and ch > 0 and not (0 <= gy <= ch):
                errors.append(f"ground_alignment.ground_y ({gy}) outside canvas height [0, {ch}]")

        layer_order = data.get("layer_order") or []
        if isinstance(layer_order, list) and isinstance(body_parts, dict):
            missing_layers = [g for g in REQUIRED_SVG_GROUPS if g in body_parts and g not in layer_order]
            if missing_layers:
                warnings.append(
                    "Required body parts absent from layer_order: " + ", ".join(missing_layers)
                )

    result = {
        "valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
    }
    if raise_on_error and errors:
        raise RigValidationError("; ".join(errors))
    return result


def adapt_raju_rig_to_schema(raju_dir: Path = DEFAULT_RAJU_DIR) -> dict[str, Any]:
    """Build a RIG_METADATA_SCHEMA-compliant view of Raju's existing rig files."""
    rig_json_path = raju_dir / "rig" / "rig.json"
    rig_manifest_path = raju_dir / "rig" / "rig_manifest.json"
    facial_layers_path = raju_dir / "refined" / "facial_layers.json"

    for required_file in (rig_json_path, rig_manifest_path, facial_layers_path):
        if not required_file.is_file():
            raise FileNotFoundError(f"Required Raju rig file missing: {required_file}")

    rig_data = json.loads(rig_json_path.read_text(encoding="utf-8"))
    rig_manifest = json.loads(rig_manifest_path.read_text(encoding="utf-8"))
    facial_data = json.loads(facial_layers_path.read_text(encoding="utf-8"))

    body_parts = rig_data["body_parts"]
    sorted_parts = sorted(
        body_parts.items(),
        key=lambda kv: (int(kv[1].get("z_order", 0)), kv[0]),
    )
    layer_order = [part_id for part_id, _ in sorted_parts]

    coord_adapter = rig_data.get("coordinate_adapter", {})
    mapping = coord_adapter.get("mapping", {}) or rig_manifest.get("anatomical_to_viewer_mapping", {})

    dims = rig_data["dimensions"]
    view_box_dims = dims["view_box"]

    adapted: dict[str, Any] = {
        "schema_version": "1.0",
        "character_id": rig_data["character_id"],
        "character_name": rig_data["character_name"],
        "rig_type": rig_data.get("rig_type", "raster_puppet_in_svg"),
        "experimental": bool(rig_data.get("experimental", True)),
        "production_registered": False,
        "base_svg": rig_data.get("source", "assets/characters/custom/raju/rig/base.svg"),
        "source_image_dimensions": dims["original"],
        "cropped_character_dimensions": dims["refined"],
        "canvas_dimensions": {
            "width": view_box_dims["width"],
            "height": view_box_dims["height"],
            "view_box": rig_data.get("view_box", f"0 0 {view_box_dims['width']} {view_box_dims['height']}"),
            "character_offset_in_viewbox": dims.get("character_offset_in_viewbox"),
        },
        "ground_alignment": rig_data["ground_alignment"],
        "required_groups": list(rig_data.get("required_groups", REQUIRED_SVG_GROUPS)),
        "body_parts": body_parts,
        "pivots": rig_data["pivots"],
        "layer_order": layer_order,
        "parent_child_relationships": rig_data["parent_child_relationships"],
        "rotation_limits": rig_data["rotation_limits"],
        "anatomical_to_viewer_mapping": mapping,
        "facial_expression_assets": facial_data.get("layers", {}),
        "supported_animations": list(rig_data.get("supported_animations", [])),
        "supported_mouth_shapes": list(rig_manifest.get("facial_visemes", [])),
        "rig_validation_status": rig_manifest.get("status", "experimental_rig_ready"),
        "segmentation_data": {
            "method": "raju_refined_hybrid_segmentation",
            "part_count": len(body_parts),
            "reconstructed_regions": rig_manifest.get("reconstructed_regions", {}),
            "legacy_rig_json": "assets/characters/custom/raju/rig/rig.json",
            "legacy_rig_manifest": "assets/characters/custom/raju/rig/rig_manifest.json",
            "legacy_facial_layers": "assets/characters/custom/raju/refined/facial_layers.json",
        },
    }

    validate_rig_metadata(adapted, check_asset_files=True, base_root=ROOT, raise_on_error=True)
    return adapted
