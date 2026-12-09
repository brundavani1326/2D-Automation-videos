"""Validation suite for Raju custom character preparation and StoryToon preservation."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from storytoon.catalog import CHARACTERS as CATALOG_CHARACTERS
from storytoon.character_analyzer import compute_alpha_metrics, find_original_image
from storytoon.character_rig import CHARACTERS as RIG_CHARACTERS

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CHARACTER_DIR = ROOT / "assets" / "characters" / "custom" / "raju"
EXPECTED_BASE_CHARACTERS = ("leo", "maya", "pip", "professor_oakley")


def validate_all_raju_assets(character_dir: Path = DEFAULT_CHARACTER_DIR) -> dict[str, Any]:
    """Run all Step 7 validation checks and return structured pass/fail results."""
    checks: dict[str, dict[str, Any]] = {}

    # 1. Original image preservation
    orig_path = find_original_image(character_dir / "original")
    with Image.open(orig_path) as orig_img:
        orig_w, orig_h = orig_img.size
        orig_format = orig_img.format
        orig_mode = orig_img.mode
    if orig_w <= 0 or orig_h <= 0:
        raise ValueError(f"Invalid original image dimensions: {(orig_w, orig_h)}")
    checks["original_image_preservation"] = {
        "passed": True,
        "path": orig_path.relative_to(ROOT).as_posix(),
        "format": orig_format,
        "mode": orig_mode,
        "dimensions": {"width": orig_w, "height": orig_h},
    }

    # 2 & 3. Transparent PNG validity and character visibility
    transparent_path = character_dir / "processed" / "raju_transparent.png"
    cropped_path = character_dir / "processed" / "raju_cropped.png"
    for label, path in (("transparent", transparent_path), ("cropped", cropped_path)):
        if not path.is_file():
            raise FileNotFoundError(f"Missing processed PNG: {path}")
        with Image.open(path) as img:
            if img.mode != "RGBA":
                raise ValueError(f"{path.name} must be RGBA, got {img.mode}")
            metrics = compute_alpha_metrics(img)
            if metrics["alpha_min"] != 0 or metrics["alpha_max"] != 255:
                raise ValueError(
                    f"{path.name} lacks genuine transparency (alpha range {metrics['alpha_min']}..{metrics['alpha_max']})"
                )
            if metrics["solid_core_bbox"] is None or metrics["pixel_counts"]["opaque_solid"] < 1000:
                raise ValueError(f"{path.name} does not contain a visible character")
            if label == "cropped":
                cropped_w, cropped_h = img.size
                cropped_arr = np.array(img)

    checks["transparent_png_validity"] = {
        "passed": True,
        "transparent_path": transparent_path.relative_to(ROOT).as_posix(),
        "cropped_path": cropped_path.relative_to(ROOT).as_posix(),
    }
    checks["character_visibility"] = {
        "passed": True,
        "cropped_dimensions": {"width": cropped_w, "height": cropped_h},
        "solid_core_bbox": metrics["solid_core_bbox"],
        "opaque_solid_percentage": metrics["pixel_percentages"]["opaque_solid"],
    }

    # 4. Coordinate grid accuracy & preview files
    analysis_path = character_dir / "previews" / "character_analysis.json"
    grid_path = character_dir / "previews" / "raju_coordinate_grid.png"
    trans_preview_path = character_dir / "previews" / "raju_transparency_preview.png"
    annotated_path = character_dir / "previews" / "raju_segmentation_annotated.png"

    for p in (analysis_path, grid_path, trans_preview_path, annotated_path):
        if not p.is_file():
            raise FileNotFoundError(f"Missing preview artifact: {p}")

    analysis = json.loads(analysis_path.read_text(encoding="utf-8"))
    grid_info = analysis["previews"]["coordinate_grid"]
    with Image.open(grid_path) as grid_img:
        gw, gh = grid_img.size
    expected_gw = grid_info["preview_dimensions"]["width"]
    expected_gh = grid_info["preview_dimensions"]["height"]
    if (gw, gh) != (expected_gw, expected_gh) or not grid_info.get("preserves_aspect_ratio"):
        raise ValueError("Coordinate grid dimensions or aspect ratio metadata mismatch")
    if grid_info.get("scale_factor") != 1.0:
        raise ValueError(f"Expected 1:1 coordinate grid scale, got {grid_info.get('scale_factor')}")

    checks["coordinate_grid_accuracy"] = {
        "passed": True,
        "grid_dimensions": {"width": gw, "height": gh},
        "scale_factor": grid_info["scale_factor"],
        "preserves_aspect_ratio": True,
    }

    # 5, 6, 7. Manifest validity, body part file validity, and joint coordinate bounds
    manifest_path = character_dir / "metadata" / "character_manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Missing manifest: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    required_manifest_keys = {
        "character_id",
        "character_name",
        "source_image",
        "processed_image_paths",
        "original_dimensions",
        "cropped_dimensions",
        "available_body_parts",
        "proposed_joint_coordinates",
        "segmentation_status",
        "rigging_readiness",
        "existing_engine_compatibility",
        "pending_work",
    }
    missing_keys = required_manifest_keys - set(manifest.keys())
    if missing_keys:
        raise ValueError(f"Manifest missing required keys: {sorted(missing_keys)}")
    if manifest.get("production_registered") is not False:
        raise ValueError("Raju must NOT be marked production_registered=True yet")
    if manifest.get("rigging_readiness") == "ready":
        raise ValueError("Raju rigging_readiness must not be marked ready prior to manual review")

    # Body part files check
    generated_parts = manifest["generated_part_files"]
    if not generated_parts:
        raise ValueError("Expected candidate body part files in parts/")
    for part_name, meta in generated_parts.items():
        part_path = ROOT / meta["file"]
        if not part_path.is_file():
            raise FileNotFoundError(f"Missing part file for '{part_name}': {part_path}")
        with Image.open(part_path) as part_img:
            if part_img.mode != "RGBA":
                raise ValueError(f"Part '{part_name}' must be RGBA, got {part_img.mode}")
            pw, ph = part_img.size
            if pw <= 0 or ph <= 0 or pw > cropped_w or ph > cropped_h:
                raise ValueError(f"Part '{part_name}' dimensions {(pw, ph)} out of bounds")
            part_metrics = compute_alpha_metrics(part_img, solid_threshold=60)
            if part_metrics["pixel_counts"]["opaque_solid"] == 0:
                raise ValueError(f"Part '{part_name}' has no visible pixels")

    checks["body_part_file_validity"] = {
        "passed": True,
        "generated_part_count": len(generated_parts),
        "generated_parts": sorted(generated_parts.keys()),
    }

    # Joint bounds & pixel proximity check
    joints = manifest["proposed_joint_coordinates"]
    alpha_mask = cropped_arr[:, :, 3] >= 60
    for joint_name, jdata in joints.items():
        jx, jy = int(jdata["x"]), int(jdata["y"])
        if not (0 <= jx < cropped_w and 0 <= jy < cropped_h):
            raise ValueError(f"Joint '{joint_name}' out of bounds: {(jx, jy)}")
        x0, x1 = max(0, jx - 3), min(cropped_w, jx + 4)
        y0, y1 = max(0, jy - 3), min(cropped_h, jy + 4)
        if not alpha_mask[y0:y1, x0:x1].any():
            raise ValueError(f"Joint '{joint_name}' at {(jx, jy)} does not sit on visible character pixels")

    checks["joint_coordinate_bounds"] = {
        "passed": True,
        "joint_count": len(joints),
        "all_within_image_and_on_character": True,
    }
    checks["json_manifest_validity"] = {
        "passed": True,
        "manifest_path": manifest_path.relative_to(ROOT).as_posix(),
        "segmentation_status": manifest["segmentation_status"],
        "rigging_readiness": manifest["rigging_readiness"],
    }

    # 8. Existing character asset preservation
    if tuple(sorted(CATALOG_CHARACTERS.keys())) != EXPECTED_BASE_CHARACTERS:
        raise ValueError(f"Catalog characters modified unexpectedly: {list(CATALOG_CHARACTERS.keys())}")
    if tuple(sorted(RIG_CHARACTERS)) != EXPECTED_BASE_CHARACTERS:
        raise ValueError(f"Rig characters modified unexpectedly: {RIG_CHARACTERS}")
    for cid in EXPECTED_BASE_CHARACTERS:
        base_svg = ROOT / "assets" / "characters" / cid / "base.svg"
        if not base_svg.is_file():
            raise FileNotFoundError(f"Original base SVG missing for {cid}: {base_svg}")

    checks["existing_character_preservation"] = {
        "passed": True,
        "preserved_characters": list(EXPECTED_BASE_CHARACTERS),
        "raju_registered_in_production": False,
    }

    return {
        "all_passed": all(item["passed"] for item in checks.values()),
        "checks": checks,
    }


if __name__ == "__main__":
    summary = validate_all_raju_assets()
    print(f"[OK] All {len(summary['checks'])} Raju validation checks passed.")
