"""Reusable joint hierarchy, rotation limits, seam preview, and validation framework."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from storytoon.character_analyzer import create_checkerboard
from storytoon.character_workspace import (
    DEFAULT_CUSTOM_ROOT,
    resolve_workspace_path,
    validate_character_id,
)

ROOT = Path(__file__).resolve().parent.parent

STANDARD_JOINTS: tuple[str, ...] = (
    "neck",
    "left_shoulder",
    "right_shoulder",
    "left_elbow",
    "right_elbow",
    "left_wrist",
    "right_wrist",
    "left_hip",
    "right_hip",
    "left_knee",
    "right_knee",
    "left_ankle",
    "right_ankle",
    "ground",
)

DEFAULT_ROTATION_LIMITS: dict[str, dict[str, float]] = {
    "neck": {"min_deg": -15.0, "max_deg": 15.0},
    "head": {"min_deg": -15.0, "max_deg": 15.0},
    "left_arm": {"min_deg": -35.0, "max_deg": 155.0},
    "right_arm": {"min_deg": -155.0, "max_deg": 35.0},
    "left_shoulder": {"min_deg": -35.0, "max_deg": 155.0},
    "right_shoulder": {"min_deg": -155.0, "max_deg": 35.0},
    "left_elbow": {"min_deg": -90.0, "max_deg": 90.0},
    "right_elbow": {"min_deg": -90.0, "max_deg": 90.0},
    "left_hand": {"min_deg": -35.0, "max_deg": 35.0},
    "right_hand": {"min_deg": -35.0, "max_deg": 35.0},
    "left_wrist": {"min_deg": -35.0, "max_deg": 35.0},
    "right_wrist": {"min_deg": -35.0, "max_deg": 35.0},
    "left_leg": {"min_deg": -45.0, "max_deg": 70.0},
    "right_leg": {"min_deg": -70.0, "max_deg": 45.0},
    "left_hip": {"min_deg": -45.0, "max_deg": 70.0},
    "right_hip": {"min_deg": -70.0, "max_deg": 45.0},
    "left_knee": {"min_deg": -75.0, "max_deg": 75.0},
    "right_knee": {"min_deg": -75.0, "max_deg": 75.0},
    "left_shoe": {"min_deg": -25.0, "max_deg": 25.0},
    "right_shoe": {"min_deg": -25.0, "max_deg": 25.0},
    "left_ankle": {"min_deg": -25.0, "max_deg": 25.0},
    "right_ankle": {"min_deg": -25.0, "max_deg": 25.0},
}


class JointValidationError(ValueError):
    """Raised when character joint metadata or connections fail validation."""


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _safe_rel(path: Path, base: Path = ROOT) -> str:
    try:
        return path.resolve().relative_to(base.resolve()).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def _load_font(size: int = 11) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    for candidate in ("arial.ttf", "consola.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(candidate, size=size)
        except OSError:
            continue
    return ImageFont.load_default()


def _is_multi_segment_limb(parts: dict[str, Any], side: str, limb: str) -> bool:
    if limb == "arm":
        return f"{side}_upper_arm" in parts and f"{side}_forearm" in parts
    if limb == "leg":
        return f"{side}_thigh" in parts and f"{side}_lower_leg" in parts
    return False


def _point_near_bbox(px: float, py: float, bbox: list[int], tolerance: float = 35.0) -> bool:
    x0, y0, x1, y1 = bbox
    return (x0 - tolerance) <= px <= (x1 + tolerance) and (y0 - tolerance) <= py <= (y1 + tolerance)


def build_joint_framework(
    character_id: str,
    segmentation_metadata: dict[str, Any],
    extracted_parts_summary: dict[str, Any],
    *,
    source_image_path: Path | str | None = None,
    custom_root: Path = DEFAULT_CUSTOM_ROOT,
    base_root: Path = ROOT,
    raise_on_error: bool = True,
) -> dict[str, Any]:
    """Construct validated joints, rotation limits, parent inheritance, and seam preview."""
    clean_id = validate_character_id(character_id, allow_production_check=True)
    ws = resolve_workspace_path(clean_id, custom_root=custom_root)
    width = int(segmentation_metadata["image_width"])
    height = int(segmentation_metadata["image_height"])
    raw_joints = segmentation_metadata.get("joints", {})
    raw_limits = segmentation_metadata.get("rotation_limits", {})
    parts = extracted_parts_summary.get("parts", {})

    errors: list[str] = []
    warnings: list[str] = []
    resolved_joints: dict[str, Any] = {}

    elbow_left_supported = _is_multi_segment_limb(parts, "left", "arm")
    elbow_right_supported = _is_multi_segment_limb(parts, "right", "arm")
    knee_left_supported = _is_multi_segment_limb(parts, "left", "leg")
    knee_right_supported = _is_multi_segment_limb(parts, "right", "leg")

    segment_support_map = {
        "left_elbow": elbow_left_supported,
        "right_elbow": elbow_right_supported,
        "left_knee": knee_left_supported,
        "right_knee": knee_right_supported,
    }

    for j_id, j_raw in raw_joints.items():
        jx = float(j_raw["x"])
        jy = float(j_raw["y"])
        if not (0 <= jx <= width and 0 <= jy <= height):
            errors.append(f"Joint {j_id!r} ({jx}, {jy}) out of image bounds {width}x{height}")

        limits = (
            j_raw.get("rotation_limits")
            or raw_limits.get(j_id)
            or DEFAULT_ROTATION_LIMITS.get(j_id)
        )
        if limits is not None and float(limits["min_deg"]) > float(limits["max_deg"]):
            errors.append(f"Joint {j_id!r} rotation_limits min_deg > max_deg")

        parent_part = j_raw.get("parent_part")
        child_part = j_raw.get("child_part")

        for role, p_name in (("parent_part", parent_part), ("child_part", child_part)):
            if p_name and p_name in parts:
                bbox = parts[p_name]["crop_bbox"]
                if not _point_near_bbox(jx, jy, bbox, tolerance=max(40.0, width * 0.12)):
                    warnings.append(
                        f"Joint {j_id!r} ({jx}, {jy}) lies far from {role} {p_name!r} bbox {bbox}"
                    )

        is_supported = bool(j_raw.get("supported", True))
        disabled_reason: str | None = None
        if j_id in segment_support_map and not segment_support_map[j_id]:
            is_supported = False
            disabled_reason = (
                f"Single-segment limb detected: independent {j_id} articulation disabled."
            )

        resolved_joints[j_id] = {
            "joint_id": j_id,
            "x": round(jx, 2),
            "y": round(jy, 2),
            "parent_part": parent_part,
            "child_part": child_part,
            "supported": is_supported,
            "disabled_reason": disabled_reason,
            "rotation_limits": dict(limits) if limits is not None else None,
            "coordinate_status": j_raw.get("coordinate_status", "estimated"),
            "overlap_cap": j_raw.get("overlap_cap"),
        }

    # Build group-level rotation limits keyed by StoryToon SVG group IDs
    group_limits: dict[str, dict[str, float]] = {}
    group_mapping = {
        "head": ("neck", "head"),
        "left_arm": ("left_shoulder", "left_arm"),
        "right_arm": ("right_shoulder", "right_arm"),
        "left_hand": ("left_wrist", "left_hand"),
        "right_hand": ("right_wrist", "right_hand"),
        "left_leg": ("left_hip", "left_leg"),
        "right_leg": ("right_hip", "right_leg"),
        "left_shoe": ("left_ankle", "left_shoe"),
        "right_shoe": ("right_ankle", "right_shoe"),
    }
    for group_id, (joint_key, fallback_key) in group_mapping.items():
        lim = (
            raw_limits.get(group_id)
            or (resolved_joints.get(joint_key, {}) or {}).get("rotation_limits")
            or DEFAULT_ROTATION_LIMITS.get(fallback_key)
        )
        if lim is not None:
            group_limits[group_id] = {
                "min_deg": float(lim["min_deg"]),
                "max_deg": float(lim["max_deg"]),
            }

    if raise_on_error and errors:
        raise JointValidationError("; ".join(errors))

    seam_preview_path: str | None = None
    if source_image_path and Path(source_image_path).is_file():
        prev_file = ws / "previews" / "joint_seams_preview.png"
        _render_joint_seams_preview(
            Path(source_image_path),
            resolved_joints,
            parts,
            prev_file,
            clean_id,
        )
        seam_preview_path = _safe_rel(prev_file, base_root)

    joint_doc = {
        "character_id": clean_id,
        "generated_at": _now_iso(),
        "valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "articulation_capabilities": {
            "elbow_left_independent": elbow_left_supported,
            "elbow_right_independent": elbow_right_supported,
            "knee_left_independent": knee_left_supported,
            "knee_right_independent": knee_right_supported,
        },
        "joints": resolved_joints,
        "group_rotation_limits": group_limits,
        "parent_child_relationships": dict(segmentation_metadata.get("parent_child_relationships", {})),
        "seam_preview_path": seam_preview_path,
    }

    out_json = ws / "metadata" / "joint_framework.json"
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(joint_doc, indent=2), encoding="utf-8")
    joint_doc["metadata_path"] = _safe_rel(out_json, base_root)
    return joint_doc


def _render_joint_seams_preview(
    source_image_path: Path,
    joints: dict[str, Any],
    parts: dict[str, Any],
    output_path: Path,
    character_id: str,
) -> Path:
    with Image.open(source_image_path) as im:
        src_rgba = im.convert("RGBA")
        w, h = src_rgba.size

    header_h = 46
    canvas = Image.new("RGBA", (max(480, w + 48), header_h + h + 20), (248, 250, 252, 255))
    ox = (canvas.size[0] - w) // 2
    oy = header_h
    canvas.alpha_composite(create_checkerboard(w, h, square_size=16), (ox, oy))
    canvas.alpha_composite(src_rgba, (ox, oy))

    overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    font_title = _load_font(12)
    font_sm = _load_font(10)

    draw.text((12, 10), f"{character_id.upper()} JOINT & SEAM FRAMEWORK", fill=(15, 23, 42, 255), font=font_title)
    draw.text((12, 26), "Green = active joint pivot | Gray = disabled mid-limb joint (single-segment)", fill=(71, 85, 105, 255), font=font_sm)

    # Bone links
    links = [
        ("neck", "left_shoulder"), ("neck", "right_shoulder"),
        ("left_shoulder", "left_elbow"), ("left_elbow", "left_wrist"),
        ("right_shoulder", "right_elbow"), ("right_elbow", "right_wrist"),
        ("left_shoulder", "left_hip"), ("right_shoulder", "right_hip"),
        ("left_hip", "right_hip"),
        ("left_hip", "left_knee"), ("left_knee", "left_ankle"),
        ("right_hip", "right_knee"), ("right_knee", "right_ankle"),
    ]
    for a, b in links:
        if a in joints and b in joints:
            ja, jb = joints[a], joints[b]
            draw.line([(ox + ja["x"], oy + ja["y"]), (ox + jb["x"], oy + jb["y"])], fill=(37, 99, 235, 180), width=2)

    for jid, jinfo in joints.items():
        px = ox + float(jinfo["x"])
        py = oy + float(jinfo["y"])
        col = (22, 163, 74, 240) if jinfo.get("supported", True) else (100, 116, 139, 210)
        draw.ellipse([px - 5, py - 5, px + 5, py + 5], fill=col, outline=(255, 255, 255, 255), width=1)
        tag = jid if jinfo.get("supported", True) else f"{jid} (disabled)"
        draw.text((px + 7, py - 5), tag, fill=(15, 23, 42, 255), font=font_sm)

    final = Image.alpha_composite(canvas, overlay)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    final.save(output_path, format="PNG")
    return output_path
