"""Folder preparation, reuse-aware processing, and manifest generation for Raju."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from PIL import Image

from storytoon.body_segmentation import assess_and_segment_raju
from storytoon.character_analyzer import analyze_character, compute_alpha_metrics, find_original_image

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CHARACTER_DIR = ROOT / "assets" / "characters" / "custom" / "raju"

REQUIRED_SUBFOLDERS = (
    "original",
    "processed",
    "parts",
    "rig",
    "previews",
    "expressions",
    "actions",
    "variants",
    "metadata",
)


def ensure_character_folders(character_dir: Path = DEFAULT_CHARACTER_DIR) -> list[str]:
    """Create the complete custom character folder hierarchy if missing."""
    created_or_verified: list[str] = []
    for folder in REQUIRED_SUBFOLDERS:
        target = character_dir / folder
        target.mkdir(parents=True, exist_ok=True)
        created_or_verified.append(target.relative_to(ROOT).as_posix())
    return created_or_verified


def ensure_processed_assets(character_dir: Path = DEFAULT_CHARACTER_DIR) -> dict[str, Any]:
    """Reuse valid transparent/cropped PNGs, or run background removal if missing."""
    transparent_path = character_dir / "processed" / "raju_transparent.png"
    cropped_path = character_dir / "processed" / "raju_cropped.png"

    def _is_valid_transparent_png(path: Path) -> bool:
        if not path.is_file():
            return False
        try:
            with Image.open(path) as img:
                rgba = img.convert("RGBA")
                metrics = compute_alpha_metrics(rgba)
                return (
                    metrics["alpha_min"] == 0
                    and metrics["alpha_max"] == 255
                    and metrics["solid_core_bbox"] is not None
                )
        except Exception:
            return False

    if _is_valid_transparent_png(transparent_path) and _is_valid_transparent_png(cropped_path):
        return {
            "status": "reused_existing_valid_outputs",
            "reused_existing": True,
            "transparent_path": transparent_path.relative_to(ROOT).as_posix(),
            "cropped_path": cropped_path.relative_to(ROOT).as_posix(),
        }

    # Fallback only when processed assets are missing or invalid
    from storytoon.background_remover import remove_background

    remove_background()
    return {
        "status": "generated_via_rembg",
        "reused_existing": False,
        "transparent_path": transparent_path.relative_to(ROOT).as_posix(),
        "cropped_path": cropped_path.relative_to(ROOT).as_posix(),
    }


def prepare_raju_character(character_dir: Path = DEFAULT_CHARACTER_DIR) -> dict[str, Any]:
    """Execute Steps 2-6 for Raju and write `metadata/character_manifest.json`."""
    folders = ensure_character_folders(character_dir)
    source_path = find_original_image(character_dir / "original")
    bg_status = ensure_processed_assets(character_dir)

    analysis = analyze_character(character_dir)
    segmentation = assess_and_segment_raju(character_dir)

    manifest: dict[str, Any] = {
        "character_id": "raju",
        "character_name": "Raju",
        "asset_type": "custom_raster_png",
        "production_registered": False,
        "folder_structure": folders,
        "source_image": source_path.relative_to(ROOT).as_posix(),
        "processed_image_paths": {
            "transparent": bg_status["transparent_path"],
            "cropped": bg_status["cropped_path"],
            "background_removal_mode": bg_status["status"],
        },
        "original_dimensions": analysis["source_image"]["dimensions"],
        "cropped_dimensions": analysis["cropped_image"]["dimensions"],
        "crop_bbox_in_original": analysis["cropped_image"]["crop_bbox_in_original"],
        "solid_core_dimensions": analysis["cropped_image"]["solid_core_dimensions"],
        "orientation_convention": analysis["orientation_convention"],
        "previews": {
            "coordinate_grid": analysis["previews"]["coordinate_grid"]["preview_path"],
            "transparency_preview": analysis["previews"]["transparency_preview"]["preview_path"],
            "segmentation_annotated": segmentation["annotated_preview"],
            "analysis_json": (
                character_dir / "previews" / "character_analysis.json"
            ).relative_to(ROOT).as_posix(),
        },
        "available_body_parts": segmentation["body_parts"],
        "generated_part_files": segmentation["generated_part_files"],
        "proposed_joint_coordinates": segmentation["joints"],
        "segmentation_status": "preliminary_assessment_completed_manual_cleanup_required",
        "rigging_readiness": "not_ready_pending_manual_review",
        "existing_engine_compatibility": {
            "character_rig.py": {
                "compatible": False,
                "reason": (
                    "Existing CharacterRig expects SVG files at assets/characters/<id>/base.svg "
                    "with required <g id='...'> groups (head, eyes, mouth, torso, left_arm, "
                    "right_arm, left_leg, right_leg) and viewer-relative left/right naming."
                ),
            },
            "expression_engine.py": {
                "compatible": False,
                "reason": (
                    "Existing expression_engine mutates SVG mouth, eyes, and eyebrows groups; "
                    "Raju is a flat raster PNG whose facial features are currently baked into head.png."
                ),
            },
            "action_engine.py": {
                "compatible": False,
                "reason": (
                    "Existing action_engine rotates SVG <g> groups around hardcoded 400x600 SVG "
                    "HUMAN_PIVOTS and assumes viewer-left=left_arm, viewer-right=right_arm."
                ),
            },
            "animation_engine.py": {
                "compatible_with_adapter": True,
                "reason": (
                    "animation_engine outputs frame-level transforms (translate, limb angles, "
                    "eye_openness, mouth_openness); once Raju has a reviewed rig and raster/SVG "
                    "renderer adapter, it can consume the same timeline states."
                ),
            },
            "asset_registry.py": {
                "compatible": False,
                "registered": False,
                "reason": (
                    "Deliberately NOT registered in catalog.py or asset_registry.py until "
                    "manual part cleanup, facial layer extraction, and rig review are complete."
                ),
            },
        },
        "pending_work": [
            "Clean up rembg white-shoe alpha bleed-through and faint outer shadow halo in processed PNGs.",
            "Paint rounded shoulder and hip joint caps on torso, arms, and legs to prevent gaps during limb rotation.",
            "Separate hair, eyes (with blink states), eyebrows, and mouth (with lip-sync viseme states) from head.png with clean skin fill underneath.",
            "Align anatomical left/right part names with StoryToon's SVG rig convention or introduce a raster rig schema in rig/.",
            "Review preliminary joint pivots visually before registering Raju in catalog.py / asset_registry.py.",
        ],
    }

    manifest_path = character_dir / "metadata" / "character_manifest.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


if __name__ == "__main__":
    result = prepare_raju_character()
    print(
        f"[OK] Raju manifest written | Parts generated: {len(result['generated_part_files'])} | "
        f"Joints: {len(result['proposed_joint_coordinates'])} | "
        f"Rigging readiness: {result['rigging_readiness']}"
    )
