"""Unit tests for StoryToon generic segmentation schema and validator."""

from __future__ import annotations

import copy
import unittest

from storytoon.segmentation_schema import (
    REQUIRED_HUMANOID_PARTS,
    SegmentationValidationError,
    validate_segmentation_metadata,
)


def _sample_valid_segmentation() -> dict:
    body_parts = {
        pid: {
            "part_id": pid,
            "anatomical_side": "center",
            "viewer_side": "center",
            "polygon": [[20, 20], [80, 20], [80, 80], [20, 80]],
            "parent": "torso" if pid != "torso" else "hero_body",
            "layer_order": idx + 1,
            "coordinate_status": "verified",
        }
        for idx, pid in enumerate(REQUIRED_HUMANOID_PARTS)
    }
    return {
        "schema_version": "1.0",
        "character_id": "hero_test",
        "source_image_path": "assets/characters/custom/hero_test/processed/character_cropped.png",
        "source_image_checksum": "a" * 64,
        "image_width": 200,
        "image_height": 300,
        "coordinate_system": {"origin": "top_left", "units": "pixels", "axis_y": "down"},
        "anatomical_convention": {
            "viewer_left": "character_anatomical_right",
            "viewer_right": "character_anatomical_left",
        },
        "body_parts": body_parts,
        "joints": {
            "neck": {"x": 100, "y": 90, "parent_part": "torso", "child_part": "head", "supported": True, "rotation_limits": {"min_deg": -15, "max_deg": 15}, "coordinate_status": "verified"},
            "ground": {"x": 100, "y": 295, "parent_part": None, "child_part": None, "supported": True, "coordinate_status": "verified"},
        },
        "parent_child_relationships": {
            "hero_body": ["torso"],
            "torso": ["neck", "head", "left_arm", "right_arm", "left_leg", "right_leg"],
            "left_arm": ["left_hand"],
            "right_arm": ["right_hand"],
            "left_leg": ["left_shoe"],
            "right_leg": ["right_shoe"],
        },
        "layer_order": list(REQUIRED_HUMANOID_PARTS),
        "review_status": {"manually_reviewed": True, "reviewed_by": "qa"},
        "metadata_confidence": "verified",
    }


class SegmentationSchemaTests(unittest.TestCase):
    def test_accepts_valid_segmentation_metadata(self) -> None:
        doc = _sample_valid_segmentation()
        res = validate_segmentation_metadata(doc, require_reviewed=True)
        self.assertTrue(res["valid"])
        self.assertEqual(res["errors"], [])

    def test_rejects_out_of_bounds_polygon_and_joint_coordinates(self) -> None:
        doc = _sample_valid_segmentation()
        doc["body_parts"]["head"]["polygon"] = [[20, 20], [250, 20], [250, 80], [20, 80]]
        with self.assertRaises(SegmentationValidationError):
            validate_segmentation_metadata(doc, raise_on_error=True)

        doc2 = _sample_valid_segmentation()
        doc2["joints"]["neck"]["y"] = 450
        res = validate_segmentation_metadata(doc2)
        self.assertFalse(res["valid"])

    def test_rejects_missing_required_parts_and_parent_cycles(self) -> None:
        doc = _sample_valid_segmentation()
        del doc["body_parts"]["left_shoe"]
        res = validate_segmentation_metadata(doc, require_all_required_parts=True)
        self.assertFalse(res["valid"])

        cyc = _sample_valid_segmentation()
        cyc["body_parts"]["head"]["parent"] = "neck"
        cyc["body_parts"]["neck"]["parent"] = "head"
        res_cyc = validate_segmentation_metadata(cyc)
        self.assertFalse(res_cyc["valid"])

    def test_requires_manual_review_when_enforced(self) -> None:
        doc = copy.deepcopy(_sample_valid_segmentation())
        doc["review_status"]["manually_reviewed"] = False
        res = validate_segmentation_metadata(doc, require_reviewed=True)
        self.assertFalse(res["valid"])


if __name__ == "__main__":
    unittest.main()
