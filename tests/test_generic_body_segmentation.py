"""Unit tests for reusable polygon/mask body part extraction and interactive editor."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

from storytoon.character_workspace import compute_file_sha256, create_character_workspace
from storytoon.generic_body_segmentation import extract_body_parts
from storytoon.segmentation_editor import generate_segmentation_editor_html, import_reviewed_segmentation
from storytoon.segmentation_schema import SegmentationValidationError


class GenericBodySegmentationTests(unittest.TestCase):
    def test_extracts_transparent_parts_preserves_offsets_and_detects_missing_parts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            custom_root = Path(tmp) / "custom"
            ws = create_character_workspace("part_hero", custom_root=custom_root)
            src = ws / "processed" / "character_cropped.png"

            img = Image.new("RGBA", (220, 320), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            d.ellipse([75, 20, 145, 90], fill=(230, 185, 150, 255))
            d.rectangle([70, 95, 150, 210], fill=(37, 99, 235, 255))
            img.save(src, format="PNG")
            orig_sha = compute_file_sha256(src)

            seg = {
                "schema_version": "1.0",
                "character_id": "part_hero",
                "source_image_path": str(src),
                "source_image_checksum": orig_sha,
                "image_width": 220,
                "image_height": 320,
                "coordinate_system": {"origin": "top_left", "units": "pixels", "axis_y": "down"},
                "anatomical_convention": {"viewer_left": "character_anatomical_right", "viewer_right": "character_anatomical_left"},
                "body_parts": {
                    "torso": {
                        "part_id": "torso",
                        "anatomical_side": "center",
                        "viewer_side": "center",
                        "polygon": [[68, 92], [152, 92], [152, 212], [68, 212]],
                        "parent": "part_hero_body",
                        "layer_order": 1,
                        "coordinate_status": "verified",
                    },
                    "head": {
                        "part_id": "head",
                        "anatomical_side": "center",
                        "viewer_side": "center",
                        "polygon": [[72, 18], [148, 18], [148, 92], [72, 92]],
                        "parent": "torso",
                        "layer_order": 2,
                        "coordinate_status": "verified",
                    },
                },
                "joints": {"neck": {"x": 110, "y": 92, "parent_part": "torso", "child_part": "head", "supported": True, "coordinate_status": "verified"}},
                "parent_child_relationships": {"part_hero_body": ["torso"], "torso": ["head"]},
                "layer_order": ["torso", "head"],
                "review_status": {"manually_reviewed": True, "reviewed_by": "qa"},
            }

            # Missing required humanoid parts raises when require_all_required_parts=True
            with self.assertRaises(SegmentationValidationError):
                extract_body_parts("part_hero", src, seg, custom_root=custom_root, base_root=Path(tmp), require_all_required_parts=True)

            # Partial extraction succeeds and accurately reports missing_required_parts
            summary = extract_body_parts("part_hero", src, seg, custom_root=custom_root, base_root=Path(tmp), require_all_required_parts=False)
            self.assertEqual(summary["parts"]["head"]["crop_offset"], {"x": 75, "y": 20})
            self.assertEqual(summary["parts"]["torso"]["crop_offset"], {"x": 70, "y": 95})
            self.assertIn("left_arm", summary["missing_required_parts"])
            self.assertEqual(compute_file_sha256(src), orig_sha)
            self.assertTrue((ws / "previews" / "parts_contact_sheet.png").is_file())
            self.assertTrue((ws / "previews" / "segmentation_annotated.png").is_file())

    def test_generates_offline_segmentation_editor_and_rejects_unreviewed_cli_import(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            custom_root = Path(tmp) / "custom"
            ws = create_character_workspace("ed_hero", custom_root=custom_root)
            src = ws / "processed" / "character_cropped.png"
            Image.new("RGBA", (180, 260), (20, 40, 60, 255)).save(src, format="PNG")

            html_path = generate_segmentation_editor_html("ed_hero", custom_root=custom_root)
            html_text = html_path.read_text(encoding="utf-8")
            self.assertIn("data:image/png;base64,", html_text)
            self.assertNotIn("https://cdn", html_text)

            bad_json = ws / "metadata" / "unreviewed.json"
            bad_json.write_text(json.dumps({"character_id": "ed_hero"}), encoding="utf-8")
            with self.assertRaises(SegmentationValidationError):
                import_reviewed_segmentation("ed_hero", bad_json, custom_root=custom_root, require_reviewed=True)


if __name__ == "__main__":
    unittest.main()
