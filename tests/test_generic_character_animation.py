"""Unit tests for generic data-driven animation engine and capability gating."""

from __future__ import annotations

import json
import unittest

from storytoon.generic_character_animation import (
    ALL_STANDARD_ANIMATIONS,
    apply_state_to_generic_rig,
    compute_generic_animation_state,
    get_character_animation_capabilities,
)
from storytoon.generic_rig_builder import GenericRigController
from storytoon.generic_rigging_verification import ROOT


class GenericCharacterAnimationTests(unittest.TestCase):
    def test_respects_rotation_limits_and_supports_all_enabled_animations_for_raju(self) -> None:
        gen_ws = ROOT / "output" / "generic_rigging_verification" / "raju_generic_test"
        ctrl = GenericRigController(gen_ws)
        limits = ctrl.metadata["rotation_limits"]

        for anim in ALL_STANDARD_ANIMATIONS:
            st = compute_generic_animation_state(anim, 0.35, ctrl.metadata)
            apply_state_to_generic_rig(ctrl, st)
            for part, lim in limits.items():
                self.assertGreaterEqual(st[part], lim["min_deg"])
                self.assertLessEqual(st[part], lim["max_deg"])

        self.assertTrue((gen_ws / "previews" / "character_animation_preview.html").is_file())
        self.assertTrue((gen_ws / "previews" / "neutral_pose.png").is_file())
        self.assertTrue((gen_ws / "previews" / "animation_pose_sheet.png").is_file())

    def test_disables_unsupported_animations_gracefully(self) -> None:
        minimal_rig = {
            "character_id": "torso_only_bot",
            "body_parts": {"torso": {}, "head": {}},
            "rotation_limits": {"head": {"min_deg": -10, "max_deg": 10}},
            "facial_capabilities": {
                "facial_animation_enabled": False,
                "blinking_enabled": False,
                "lip_sync_enabled": False,
            },
            "supported_mouth_shapes": [],
        }
        caps = get_character_animation_capabilities(minimal_rig)
        self.assertTrue(caps["idle"]["supported"])
        self.assertTrue(caps["head_movement"]["supported"])
        self.assertFalse(caps["blinking"]["supported"])
        self.assertFalse(caps["walking"]["supported"])
        self.assertFalse(caps["waving"]["supported"])

        with self.assertRaises(ValueError):
            compute_generic_animation_state("walking", 0.2, minimal_rig)
        with self.assertRaises(ValueError):
            compute_generic_animation_state("blinking", 0.5, minimal_rig)


if __name__ == "__main__":
    unittest.main()
