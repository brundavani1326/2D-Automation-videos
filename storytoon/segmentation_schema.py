"""Generic JSON Schema and validation utilities for custom character segmentation."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parent.parent

REQUIRED_HUMANOID_PARTS: tuple[str, ...] = (
    "head",
    "neck",
    "torso",
    "left_arm",
    "right_arm",
    "left_hand",
    "right_hand",
    "left_leg",
    "right_leg",
    "left_shoe",
    "right_shoe",
)

OPTIONAL_HUMANOID_PARTS: tuple[str, ...] = (
    "hair",
    "ponytail",
    "eyebrows",
    "eyes",
    "mouth",
    "left_upper_arm",
    "right_upper_arm",
    "left_forearm",
    "right_forearm",
    "left_thigh",
    "right_thigh",
    "left_lower_leg",
    "right_lower_leg",
    "accessories",
)

ALL_KNOWN_PARTS = frozenset(REQUIRED_HUMANOID_PARTS) | frozenset(OPTIONAL_HUMANOID_PARTS)


class SegmentationValidationError(ValueError):
    """Raised when segmentation metadata fails schema or geometric checks."""


_POINT_2D: dict[str, Any] = {
    "type": "array",
    "minItems": 2,
    "maxItems": 2,
    "items": {"type": "number"},
}

_BBOX_4: dict[str, Any] = {
    "type": "array",
    "minItems": 4,
    "maxItems": 4,
    "items": {"type": "number"},
}

_POLYGON_SCHEMA: dict[str, Any] = {
    "type": "array",
    "minItems": 3,
    "items": _POINT_2D,
}

_FACIAL_REGION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "bbox": _BBOX_4,
        "polygon": _POLYGON_SCHEMA,
        "coordinate_status": {"type": "string", "enum": ["estimated", "verified"]},
        "source_type": {"type": "string", "enum": ["extracted", "synthetic", "none"]},
        "file": {"type": ["string", "null"]},
        "anatomical_side": {"type": "string"},
        "viewer_side": {"type": "string"},
    },
    "additionalProperties": True,
}

SEGMENTATION_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "StoryToon Custom Character Segmentation Metadata",
    "type": "object",
    "required": [
        "schema_version",
        "character_id",
        "source_image_path",
        "source_image_checksum",
        "image_width",
        "image_height",
        "coordinate_system",
        "anatomical_convention",
        "body_parts",
        "joints",
        "parent_child_relationships",
        "layer_order",
        "review_status",
    ],
    "properties": {
        "schema_version": {"type": "string", "minLength": 1},
        "character_id": {"type": "string", "pattern": "^[a-z][a-z0-9_]{1,47}$"},
        "source_image_path": {"type": "string", "minLength": 1},
        "source_image_checksum": {"type": "string", "pattern": "^[a-fA-F0-9]{64}$"},
        "image_width": {"type": "integer", "minimum": 1},
        "image_height": {"type": "integer", "minimum": 1},
        "coordinate_system": {
            "type": "object",
            "required": ["origin", "units", "axis_y"],
            "properties": {
                "origin": {"type": "string", "enum": ["top_left"]},
                "units": {"type": "string", "enum": ["pixels"]},
                "axis_y": {"type": "string", "enum": ["down"]},
                "space": {"type": "string"},
            },
            "additionalProperties": True,
        },
        "anatomical_convention": {
            "type": "object",
            "required": ["viewer_left", "viewer_right"],
            "properties": {
                "viewer_left": {"type": "string", "minLength": 1},
                "viewer_right": {"type": "string", "minLength": 1},
            },
            "additionalProperties": True,
        },
        "crop_boundaries": _BBOX_4,
        "original_image_offset": {
            "oneOf": [
                _BBOX_4,
                {
                    "type": "object",
                    "required": ["x", "y"],
                    "properties": {"x": {"type": "number"}, "y": {"type": "number"}},
                },
            ]
        },
        "body_parts": {
            "type": "object",
            "minProperties": 1,
            "additionalProperties": {
                "type": "object",
                "required": [
                    "part_id",
                    "anatomical_side",
                    "viewer_side",
                    "parent",
                    "layer_order",
                    "coordinate_status",
                ],
                "properties": {
                    "part_id": {"type": "string", "minLength": 1},
                    "anatomical_side": {
                        "type": "string",
                        "enum": ["center", "anatomical_left", "anatomical_right", "both"],
                    },
                    "viewer_side": {
                        "type": "string",
                        "enum": ["center", "viewer_left", "viewer_right", "both"],
                    },
                    "polygon": _POLYGON_SCHEMA,
                    "polygons": {
                        "type": "array",
                        "minItems": 1,
                        "items": _POLYGON_SCHEMA,
                    },
                    "raster_mask_path": {"type": ["string", "null"]},
                    "crop_bbox": _BBOX_4,
                    "original_image_offset": _BBOX_4,
                    "parent": {"type": ["string", "null"]},
                    "layer_order": {"type": "integer", "minimum": 0},
                    "joint_overlap_regions": {
                        "type": "array",
                        "items": {"type": "object"},
                    },
                    "reconstructed_regions": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                    "coordinate_status": {
                        "type": "string",
                        "enum": ["estimated", "verified"],
                    },
                },
                "additionalProperties": True,
            },
        },
        "joints": {
            "type": "object",
            "additionalProperties": {
                "type": "object",
                "required": ["x", "y", "coordinate_status"],
                "properties": {
                    "x": {"type": "number"},
                    "y": {"type": "number"},
                    "parent_part": {"type": ["string", "null"]},
                    "child_part": {"type": ["string", "null"]},
                    "supported": {"type": "boolean"},
                    "rotation_limits": {
                        "type": "object",
                        "required": ["min_deg", "max_deg"],
                        "properties": {
                            "min_deg": {"type": "number"},
                            "max_deg": {"type": "number"},
                        },
                        "additionalProperties": True,
                    },
                    "coordinate_status": {
                        "type": "string",
                        "enum": ["estimated", "verified"],
                    },
                },
                "additionalProperties": True,
            },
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
            "minItems": 1,
            "items": {"type": "string", "minLength": 1},
        },
        "facial_feature_regions": {
            "type": "object",
            "properties": {
                "left_eye": _FACIAL_REGION_SCHEMA,
                "right_eye": _FACIAL_REGION_SCHEMA,
                "eyebrows": _FACIAL_REGION_SCHEMA,
                "mouth": _FACIAL_REGION_SCHEMA,
                "facial_skin_region": _FACIAL_REGION_SCHEMA,
            },
            "additionalProperties": _FACIAL_REGION_SCHEMA,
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
        "review_status": {
            "type": "object",
            "required": ["manually_reviewed"],
            "properties": {
                "manually_reviewed": {"type": "boolean"},
                "reviewed_by": {"type": ["string", "null"]},
                "reviewed_at": {"type": ["string", "null"]},
                "review_notes": {"type": "string"},
            },
            "additionalProperties": True,
        },
        "metadata_confidence": {
            "type": "string",
            "enum": ["estimated", "partially_reviewed", "verified"],
        },
    },
    "additionalProperties": True,
}

_VALIDATOR = Draft202012Validator(SEGMENTATION_SCHEMA)


def _resolve_path(raw: str, base_root: Path) -> Path:
    p = Path(raw)
    return p if p.is_absolute() else (base_root / p)


def _polygon_area(poly: list[list[float]]) -> float:
    area = 0.0
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        area += x1 * y2 - x2 * y1
    return abs(area) * 0.5


def _detect_parent_cycle(parent_map: dict[str, str | None]) -> str | None:
    for start in parent_map:
        visited: set[str] = set()
        curr: str | None = start
        while curr is not None:
            if curr in visited:
                return f"Cycle detected involving '{curr}'"
            visited.add(curr)
            curr = parent_map.get(curr)
    return None


def validate_segmentation_metadata(
    data: dict[str, Any],
    *,
    check_asset_files: bool = False,
    base_root: Path = ROOT,
    require_all_required_parts: bool = True,
    require_reviewed: bool = False,
    raise_on_error: bool = False,
) -> dict[str, Any]:
    """Validate segmentation JSON against schema, geometry bounds, DAG, and asset refs."""
    errors: list[str] = []
    warnings: list[str] = []

    if not isinstance(data, dict):
        errors.append("Segmentation metadata must be a JSON object")
    else:
        for err in sorted(_VALIDATOR.iter_errors(data), key=lambda e: list(e.path)):
            loc = ".".join(str(p) for p in err.path) or "<root>"
            errors.append(f"{loc}: {err.message}")

        width = data.get("image_width", 0)
        height = data.get("image_height", 0)
        body_parts = data.get("body_parts") or {}
        joints = data.get("joints") or {}
        parent_tree = data.get("parent_child_relationships") or {}

        if check_asset_files and isinstance(data.get("source_image_path"), str):
            if not _resolve_path(data["source_image_path"], base_root).is_file():
                errors.append(f"Missing source_image_path file: {data['source_image_path']}")

        if require_all_required_parts and isinstance(body_parts, dict):
            missing_req = [p for p in REQUIRED_HUMANOID_PARTS if p not in body_parts]
            if missing_req:
                errors.append("Missing required humanoid parts: " + ", ".join(missing_req))

        parent_lookup: dict[str, str | None] = {}
        if isinstance(body_parts, dict):
            for part_key, info in body_parts.items():
                if not isinstance(info, dict):
                    continue
                if info.get("part_id") != part_key:
                    errors.append(
                        f"body_parts.{part_key}.part_id ({info.get('part_id')!r}) must match key {part_key!r}"
                    )
                polys: list[list[list[float]]] = []
                if "polygon" in info:
                    polys.append(info["polygon"])
                if "polygons" in info:
                    polys.extend(info["polygons"])

                raster_mask = info.get("raster_mask_path")
                crop_bbox = info.get("crop_bbox")
                if not polys and not raster_mask and not crop_bbox:
                    errors.append(
                        f"body_parts.{part_key} must specify at least one of polygon, polygons, raster_mask_path, or crop_bbox"
                    )

                for p_idx, poly in enumerate(polys):
                    if isinstance(poly, list) and len(poly) >= 3:
                        for pt in poly:
                            px, py = pt[0], pt[1]
                            if not (0 <= px <= width and 0 <= py <= height):
                                errors.append(
                                    f"body_parts.{part_key} polygon[{p_idx}] point ({px}, {py}) out of bounds [0..{width}, 0..{height}]"
                                )
                                break
                        if _polygon_area(poly) <= 0.5:
                            errors.append(
                                f"body_parts.{part_key} polygon[{p_idx}] has degenerate area"
                            )

                if isinstance(crop_bbox, list) and len(crop_bbox) == 4:
                    x0, y0, x1, y1 = crop_bbox
                    if not (0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height):
                        errors.append(
                            f"body_parts.{part_key}.crop_bbox {crop_bbox} invalid for image {width}x{height}"
                        )

                if check_asset_files and isinstance(raster_mask, str):
                    if not _resolve_path(raster_mask, base_root).is_file():
                        errors.append(f"Missing raster_mask_path for {part_key}: {raster_mask}")

                parent_val = info.get("parent")
                parent_lookup[part_key] = parent_val
                if parent_val is not None and parent_val not in body_parts and parent_val not in ("root", "character_body"):
                    # Allow explicit root wrapper names like 'character_body' or '<id>_body'
                    if not str(parent_val).endswith("_body"):
                        errors.append(f"body_parts.{part_key}.parent references unknown part {parent_val!r}")

        cycle_msg = _detect_parent_cycle(parent_lookup)
        if cycle_msg:
            errors.append(f"Invalid parent hierarchy: {cycle_msg}")

        if isinstance(parent_tree, dict) and isinstance(body_parts, dict):
            for parent_name, children in parent_tree.items():
                if parent_name not in body_parts and parent_name not in ("root", "character_body") and not str(parent_name).endswith("_body"):
                    errors.append(f"parent_child_relationships unknown parent: {parent_name!r}")
                for child in children:
                    if child not in body_parts:
                        errors.append(f"parent_child_relationships[{parent_name!r}] unknown child: {child!r}")

        if isinstance(joints, dict):
            for j_id, j_info in joints.items():
                if not isinstance(j_info, dict):
                    continue
                jx, jy = j_info.get("x", -1), j_info.get("y", -1)
                if not (0 <= jx <= width and 0 <= jy <= height):
                    errors.append(
                        f"joints.{j_id} ({jx}, {jy}) out of bounds [0..{width}, 0..{height}]"
                    )
                rot = j_info.get("rotation_limits")
                if isinstance(rot, dict) and rot.get("min_deg") is not None and rot.get("max_deg") is not None:
                    if rot["min_deg"] > rot["max_deg"]:
                        errors.append(f"joints.{j_id}.rotation_limits min_deg > max_deg")

        rot_top = data.get("rotation_limits") or {}
        if isinstance(rot_top, dict):
            for r_id, rot in rot_top.items():
                if isinstance(rot, dict) and rot["min_deg"] > rot["max_deg"]:
                    errors.append(f"rotation_limits.{r_id} min_deg > max_deg")

        facial = data.get("facial_feature_regions") or {}
        if isinstance(facial, dict):
            for f_name, f_info in facial.items():
                if not isinstance(f_info, dict):
                    continue
                fb = f_info.get("bbox")
                if isinstance(fb, list) and len(fb) == 4:
                    x0, y0, x1, y1 = fb
                    if not (0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height):
                        errors.append(f"facial_feature_regions.{f_name}.bbox {fb} out of bounds")
                if check_asset_files and isinstance(f_info.get("file"), str):
                    if not _resolve_path(f_info["file"], base_root).is_file():
                        errors.append(f"Missing facial_feature_regions.{f_name}.file: {f_info['file']}")

        review = data.get("review_status") or {}
        is_reviewed = bool(review.get("manually_reviewed", False))
        if require_reviewed and not is_reviewed:
            errors.append("Segmentation metadata has not been manually reviewed (manually_reviewed is False)")

        if isinstance(body_parts, dict) and not is_reviewed:
            verified_count = sum(
                1 for p in body_parts.values() if isinstance(p, dict) and p.get("coordinate_status") == "verified"
            )
            if verified_count == 0:
                warnings.append("All body part coordinates are currently 'estimated' and await manual review.")

    result = {
        "valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
    }
    if raise_on_error and errors:
        raise SegmentationValidationError("; ".join(errors))
    return result
