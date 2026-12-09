"""Automated validation tests for Raju custom character preparation."""

from pathlib import Path
import sys
import unittest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from storytoon.raju_preparer import prepare_raju_character
from storytoon.raju_validator import validate_all_raju_assets


class TestRajuCharacterPreparation(unittest.TestCase):
    """Verify Raju image processing, analysis, segmentation, manifest, and safety."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.manifest = prepare_raju_character()
        cls.validation = validate_all_raju_assets()

    def test_all_raju_validation_checks_pass(self) -> None:
        self.assertTrue(self.validation["all_passed"])
        self.assertEqual(len(self.validation["checks"]), 8)

    def test_dimensions_and_reused_processed_assets(self) -> None:
        self.assertEqual(self.manifest["original_dimensions"], {"width": 1280, "height": 720})
        self.assertEqual(self.manifest["cropped_dimensions"], {"width": 322, "height": 656})
        self.assertEqual(
            self.manifest["processed_image_paths"]["background_removal_mode"],
            "reused_existing_valid_outputs",
        )

    def test_anatomical_vs_viewer_orientation_distinguished(self) -> None:
        joints = self.manifest["proposed_joint_coordinates"]
        # Viewer left (smaller x) must be anatomical right; viewer right (larger x) must be anatomical left
        self.assertLess(joints["right_shoulder"]["x"], joints["left_shoulder"]["x"])
        self.assertEqual(joints["right_shoulder"]["anatomical_side"], "anatomical_right")
        self.assertEqual(joints["right_shoulder"]["viewer_side"], "viewer_left")
        self.assertEqual(joints["left_shoulder"]["anatomical_side"], "anatomical_left")
        self.assertEqual(joints["left_shoulder"]["viewer_side"], "viewer_right")

    def test_manual_cleanup_and_not_production_ready(self) -> None:
        self.assertFalse(self.manifest["production_registered"])
        self.assertEqual(self.manifest["rigging_readiness"], "not_ready_pending_manual_review")
        # Overlapping facial features must not be claimed as cleanly segmented parts
        for facial_part in ("hair", "left_eye", "right_eye", "mouth", "neck"):
            self.assertEqual(
                self.manifest["available_body_parts"][facial_part]["status"],
                "manual_or_layer_segmentation_required",
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
