"""Unit tests for reusable joint connection framework and facial layers."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from storytoon.character_workspace import create_character_workspace
from storytoon.generic_facial_layers import build_facial_layers
from storytoon.joint_builder import JointValidationError, build_joint_framework


class JointBuilderTests(unittest.TestCase):
    def test_disables_elbow_and_knee_bending_on_single_segment_limbs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            custom_root = Path(tmp) / "custom"
            create_character_workspace("joint_hero", custom_root=custom_root)

            seg = {
                "character_id": "joint_hero",
                "image_width": 300,
                "image_height": 500,
                "joints": {
                    "neck": {"x": 150, "y": 110, "parent_part": "torso", "child_part": "head", "supported": True},
                    "left_shoulder": {"x": 115, "y": 145, "parent_part": "torso", "child_part": "left_arm", "supported": True},
                    "left_elbow": {"x": 90, "y": 210, "parent_part": "left_arm", "child_part": "left_arm", "supported": True},
                    "left_knee": {"x": 130, "y": 360, "parent_part": "left_leg", "child_part": "left_leg", "supported": True},
                    "ground": {"x": 150, "y": 495, "parent_part": None, "child_part": None, "supported": True},
                },
                "parent_child_relationships": {"torso": ["left_arm", "left_leg"]},
                "facial_feature_regions": {},
            }
            extracted = {
                "parts": {
                    "head": {"crop_bbox": [110, 20, 190, 115]},
                    "torso": {"crop_bbox": [105, 115, 195, 270]},
                    "left_arm": {"crop_bbox": [75, 130, 118, 280]},
                    "left_leg": {"crop_bbox": [115, 265, 150, 460]},
                }
            }
            res = build_joint_framework("joint_hero", seg, extracted, custom_root=custom_root, base_root=Path(tmp))
            self.assertFalse(res["articulation_capabilities"]["elbow_left_independent"])
            self.assertFalse(res["articulation_capabilities"]["knee_left_independent"])
            self.assertFalse(res["joints"]["left_elbow"]["supported"])
            self.assertFalse(res["joints"]["left_knee"]["supported"])

            # Multi-segment arm enables elbow articulation
            extracted["parts"]["left_upper_arm"] = {"crop_bbox": [85, 130, 118, 210]}
            extracted["parts"]["left_forearm"] = {"crop_bbox": [75, 205, 105, 280]}
            res2 = build_joint_framework("joint_hero", seg, extracted, custom_root=custom_root, base_root=Path(tmp))
            self.assertTrue(res2["articulation_capabilities"]["elbow_left_independent"])
            self.assertTrue(res2["joints"]["left_elbow"]["supported"])

            # Empty facial_feature_regions disables facial animation cleanly
            facial = build_facial_layers("joint_hero", seg, custom_root=custom_root, base_root=Path(tmp))
            self.assertFalse(facial["facial_animation_enabled"])
            self.assertFalse(facial["blinking_enabled"])
            self.assertFalse(facial["lip_sync_enabled"])

    def test_rejects_out_of_bounds_joint_or_inverted_limits(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            custom_root = Path(tmp) / "custom"
            create_character_workspace("bad_joint", custom_root=custom_root)
            seg = {
                "character_id": "bad_joint",
                "image_width": 200,
                "image_height": 300,
                "joints": {
                    "neck": {"x": 250, "y": 50, "rotation_limits": {"min_deg": 40, "max_deg": 10}},
                },
                "parent_child_relationships": {},
            }
            with self.assertRaises(JointValidationError):
                build_joint_framework("bad_joint", seg, {"parts": {}}, custom_root=custom_root, base_root=Path(tmp), raise_on_error=True)


if __name__ == "__main__":
    unittest.main()
