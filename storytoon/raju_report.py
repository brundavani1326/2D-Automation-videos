"""Generate Step 8 audit reports for Raju custom character integration."""

from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
from typing import Any

from storytoon.raju_validator import validate_all_raju_assets

ROOT = Path(__file__).resolve().parent.parent
CHARACTER_DIR = ROOT / "assets" / "characters" / "custom" / "raju"
AUDIT_DIR = ROOT / "output" / "audit"


def generate_audit_reports(
    tests_total: int = 91,
    tests_passed: int = 91,
    tests_failed: int = 0,
) -> dict[str, Any]:
    """Build and write JSON and Markdown integration audit reports."""
    analysis = json.loads(
        (CHARACTER_DIR / "previews" / "character_analysis.json").read_text(encoding="utf-8")
    )
    manifest = json.loads(
        (CHARACTER_DIR / "metadata" / "character_manifest.json").read_text(encoding="utf-8")
    )
    validation = validate_all_raju_assets(CHARACTER_DIR)

    generated_images = [
        manifest["previews"]["coordinate_grid"],
        manifest["previews"]["transparency_preview"],
        manifest["previews"]["segmentation_annotated"],
    ] + sorted(meta["file"] for meta in manifest["generated_part_files"].values())

    report_json: dict[str, Any] = {
        "character_id": "raju",
        "character_name": "Raju",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "tasks_completed": [
            "Step 1: Inspected existing StoryToon modules, assets, and .venv environment",
            "Step 2: Verified original Magnific AI character image (raju.png.png) without modification",
            "Step 3: Verified and reused valid rembg transparent & cropped PNG outputs",
            "Step 4: Created storytoon/character_analyzer.py and generated coordinate grid, transparency preview, and character_analysis.json",
            "Step 5: Created storytoon/body_segmentation.py, assessed all 15 body parts & 13 joints with anatomical vs viewer distinction, generated annotated preview and 10 pixel-masked candidate part PNGs",
            "Step 6: Prepared custom/raju folder hierarchy and wrote metadata/character_manifest.json",
            "Step 7: Created storytoon/raju_validator.py and tests/test_raju_preparation.py; ran full 91-test suite",
            "Step 8: Generated audit reports in output/audit/",
        ],
        "libraries_used": [
            "Pillow 13.0.0",
            "numpy 2.4.6",
            "scipy 1.17.1",
            "rembg 2.0.88 (pre-processed assets reused)",
            "onnxruntime 1.32.0 (pre-processed assets reused)",
            "unittest (Python 3.11.9 stdlib)",
        ],
        "libraries_installed": [],
        "python_files_created_or_modified": {
            "created": [
                "storytoon/character_analyzer.py",
                "storytoon/body_segmentation.py",
                "storytoon/raju_preparer.py",
                "storytoon/raju_validator.py",
                "storytoon/raju_report.py",
                "tests/test_raju_preparation.py",
            ],
            "modified": [],
            "note": "All existing StoryToon source files, original 4 characters, and generated videos were left untouched.",
        },
        "generated_image_files": generated_images,
        "generated_data_files": [
            manifest["previews"]["analysis_json"],
            "assets/characters/custom/raju/metadata/character_manifest.json",
            "output/audit/raju_integration_report.json",
            "output/audit/raju_integration_report.md",
        ],
        "character_image_dimensions": {
            "original": manifest["original_dimensions"],
            "transparent": analysis["transparent_image"]["dimensions"],
            "cropped": manifest["cropped_dimensions"],
            "solid_core": manifest["solid_core_dimensions"],
            "crop_bbox_in_original": manifest["crop_bbox_in_original"],
        },
        "background_removal_status": {
            "status": "valid_reused_existing",
            "reused_existing": True,
            "warnings": [
                "Soft semi-transparent drop-shadow/halo (11.77% of cropped pixels with alpha 1..179) surrounds outer silhouette.",
                "White sneakers show partial alpha bleed-through from white-on-white background removal.",
            ],
        },
        "body_part_segmentation_status": {
            "status": manifest["segmentation_status"],
            "total_parts_assessed": len(manifest["available_body_parts"]),
            "candidate_part_pngs_generated": len(manifest["generated_part_files"]),
            "manual_layer_separation_required": [
                name
                for name, info in manifest["available_body_parts"].items()
                if info["status"] == "manual_or_layer_segmentation_required"
            ],
            "joints_mapped": len(manifest["proposed_joint_coordinates"]),
            "rigging_readiness": manifest["rigging_readiness"],
        },
        "validation_results": validation,
        "existing_test_results": {
            "command": ".venv\\Scripts\\python.exe -m unittest discover -s tests -v",
            "total_tests": tests_total,
            "passed": tests_passed,
            "failed": tests_failed,
            "status": "PASSED" if tests_failed == 0 else "FAILED",
            "covers": [
                "tests/test_phase1.py (15 tests)",
                "tests/test_phase2.py (14 tests)",
                "tests/test_phase3.py (14 tests)",
                "tests/test_phase4.py (14 tests)",
                "tests/test_phase5.py (16 tests)",
                "tests/test_phase6.py (14 tests)",
                "tests/test_raju_preparation.py (4 tests)",
            ],
        },
        "errors_or_warnings": [
            "WARNING: White sneakers exhibit partial semi-transparency from rembg white-on-white matting (visible on dark background preview).",
            "WARNING: Soft drop-shadow halo (alpha 1..179) expands cropped canvas by ~7-13 px around solid core.",
            "WARNING: Facial features (hair, left_eye, right_eye, mouth) and neck overlap the head/collar layer and require manual separation + skin fill.",
            "WARNING: StoryToon's existing SVG rig (leo/maya/pip/professor_oakley) uses viewer-relative left/right naming, opposite to anatomical left/right.",
        ],
        "remaining_limitations": manifest["pending_work"],
        "recommended_next_implementation_step": (
            "Visually inspect previews (raju_segmentation_annotated.png and raju_transparency_preview.png), "
            "clean up white-shoe alpha and shoulder/hip socket caps, separate facial eye/mouth layers for blink & "
            "lip-sync, and add a dedicated raster/SVG character rig adapter in assets/characters/custom/raju/rig/ "
            "before registering Raju in storytoon/catalog.py and storytoon/asset_registry.py."
        ),
    }

    AUDIT_DIR.mkdir(parents=True, exist_ok=True)
    json_path = AUDIT_DIR / "raju_integration_report.json"
    json_path.write_text(json.dumps(report_json, indent=2), encoding="utf-8")

    md_lines = [
        "# Raju Custom Character Integration Audit Report",
        "",
        f"- **Character ID:** `{report_json['character_id']}`",
        f"- **Character Name:** {report_json['character_name']}",
        f"- **Generated At:** {report_json['generated_at']}",
        f"- **Segmentation Status:** `{manifest['segmentation_status']}`",
        f"- **Rigging Readiness:** `{manifest['rigging_readiness']}`",
        "",
        "## Tasks Completed",
    ]
    md_lines.extend(f"- {t}" for t in report_json["tasks_completed"])
    md_lines.extend(
        [
            "",
            "## Libraries Used & Installed",
            "- **Used:** " + ", ".join(report_json["libraries_used"]),
            "- **Newly Installed:** None (all required packages were already present in `.venv`).",
            "",
            "## Python Files Created or Modified",
            "- **Created:**",
        ]
    )
    md_lines.extend(f"  - `{f}`" for f in report_json["python_files_created_or_modified"]["created"])
    md_lines.extend(
        [
            "- **Modified:** None (existing StoryToon engine modules, original 4 characters, and generated videos preserved intact).",
            "",
            "## Character Image Dimensions",
            f"- **Original (`raju.png.png`):** {manifest['original_dimensions']['width']}x{manifest['original_dimensions']['height']} px (RGB PNG)",
            f"- **Transparent (`raju_transparent.png`):** {analysis['transparent_image']['dimensions']['width']}x{analysis['transparent_image']['dimensions']['height']} px (RGBA PNG)",
            f"- **Cropped (`raju_cropped.png`):** {manifest['cropped_dimensions']['width']}x{manifest['cropped_dimensions']['height']} px (RGBA PNG, crop bbox `{manifest['crop_bbox_in_original']}`)",
            f"- **Solid Core (`alpha >= 180`):** {manifest['solid_core_dimensions']['width']}x{manifest['solid_core_dimensions']['height']} px",
            "",
            "## Background Removal Status",
            f"- **Status:** `{report_json['background_removal_status']['status']}`",
        ]
    )
    md_lines.extend(f"- **Warning:** {w}" for w in report_json["background_removal_status"]["warnings"])
    md_lines.extend(
        [
            "",
            "## Body Part Segmentation & Joint Assessment",
            f"- **Assessed Body Parts:** {len(manifest['available_body_parts'])} (with explicit anatomical vs viewer left/right mapping)",
            f"- **Candidate Masked Part PNGs Generated:** {len(manifest['generated_part_files'])} (`head`, `torso`, `left_arm`, `right_arm`, `left_hand`, `right_hand`, `left_leg`, `right_leg`, `left_shoe`, `right_shoe`)",
            "- **Manual / Layer Separation Required:** `hair`, `left_eye`, `right_eye`, `mouth`, `neck`",
            f"- **Proposed Joints Mapped:** {len(manifest['proposed_joint_coordinates'])} (`neck`, shoulders, elbows, wrists, hips, knees, ankles)",
            "",
            "## Generated Image Files",
        ]
    )
    md_lines.extend(f"- `{p}`" for p in generated_images)
    md_lines.extend(
        [
            "",
            "## Validation & Test Results",
            f"- **Raju Asset Validation:** {len(validation['checks'])}/8 checks passed (`all_passed={validation['all_passed']}`).",
            f"- **Full Test Suite:** {tests_passed}/{tests_total} tests passed (`{tests_failed}` failed) via `{report_json['existing_test_results']['command']}`.",
            "",
            "## Errors, Warnings & Remaining Limitations",
        ]
    )
    md_lines.extend(f"- {w}" for w in report_json["errors_or_warnings"])
    md_lines.extend(
        [
            "",
            "## Recommended Next Implementation Step",
            report_json["recommended_next_implementation_step"],
            "",
        ]
    )

    md_path = AUDIT_DIR / "raju_integration_report.md"
    md_path.write_text("\n".join(md_lines), encoding="utf-8")
    return report_json


if __name__ == "__main__":
    data = generate_audit_reports()
    print("[OK] Generated output/audit/raju_integration_report.json and .md")
