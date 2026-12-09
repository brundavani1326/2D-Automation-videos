"""Compatibility and regression tests for Raju refinement, SVG rig, and animation."""

import base64
from io import BytesIO
import json
import math
from pathlib import Path
import sys
import unittest
import xml.etree.ElementTree as ET

from PIL import Image

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from storytoon.catalog import CHARACTERS as CATALOG_CHARACTERS
from storytoon.character_analyzer import compute_alpha_metrics
from storytoon.character_rig import CHARACTERS as RIG_CHARACTERS
from storytoon.custom_character_animation import (
    SUPPORTED_ANIMATIONS,
    apply_state_to_rig,
    get_raju_animation_state,
)
from storytoon.custom_character_rig import (
    CHAR_OFFSET_X,
    CHAR_OFFSET_Y,
    REQUIRED_GROUPS,
    VIEWBOX_HEIGHT,
    VIEWBOX_WIDTH,
    CustomCharacterRig,
)

RAJU_DIR = PROJECT_ROOT / "assets" / "characters" / "custom" / "raju"


class TestRajuCustomCharacterRig(unittest.TestCase):
    """Verify Raju refinement, raster-in-SVG rig, animations, and regression safety."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.rig = CustomCharacterRig(RAJU_DIR)
        cls.rig_json = cls.rig.metadata
        cls.svg_root = ET.parse(RAJU_DIR / "rig" / "base.svg").getroot()

    def test_rig_svg_validity(self) -> None:
        self.assertEqual(self.svg_root.get("viewBox"), f"0 0 {VIEWBOX_WIDTH} {VIEWBOX_HEIGHT}")
        self.assertEqual(self.svg_root.get("width"), str(VIEWBOX_WIDTH))
        self.assertEqual(self.svg_root.get("height"), str(VIEWBOX_HEIGHT))

    def test_required_and_optional_groups_present(self) -> None:
        ids = {el.get("id") for el in self.svg_root.iter() if el.get("id")}
        for group_id in REQUIRED_GROUPS:
            self.assertIn(group_id, ids)
        for opt_id in (
            "raju_body",
            "neck",
            "hair",
            "eyebrows",
            "left_eye",
            "right_eye",
            "left_hand",
            "right_hand",
            "left_shoe",
            "right_shoe",
        ):
            self.assertIn(opt_id, ids)

    def test_embedded_png_images_valid(self) -> None:
        images = [el for el in self.svg_root.iter() if el.tag.endswith("}image")]
        self.assertGreaterEqual(len(images), 15)
        for img_el in images:
            href = img_el.get("href", "")
            self.assertTrue(href.startswith("data:image/png;base64,"))
            raw = base64.b64decode(href.split(",", 1)[1])
            with Image.open(BytesIO(raw)) as pil_im:
                self.assertEqual(pil_im.format, "PNG")
                self.assertEqual(pil_im.mode, "RGBA")
                self.assertGreater(pil_im.size[0], 0)
                self.assertGreater(pil_im.size[1], 0)

    def test_joint_coordinate_bounds_and_raju_dimensions(self) -> None:
        # Must use Raju's actual refined offset + viewBox, not hardcoded 400x600 Leo/Maya pivots
        self.assertEqual(self.rig_json["dimensions"]["refined"], {"width": 301, "height": 646})
        for joint_name, pt in self.rig_json["pivots"].items():
            self.assertGreaterEqual(pt["x"], CHAR_OFFSET_X, f"{joint_name} x too small")
            self.assertLessEqual(pt["x"], VIEWBOX_WIDTH - CHAR_OFFSET_X, f"{joint_name} x out of bounds")
            self.assertGreaterEqual(pt["y"], CHAR_OFFSET_Y, f"{joint_name} y too small")
            self.assertLessEqual(pt["y"], VIEWBOX_HEIGHT, f"{joint_name} y out of bounds")

    def test_parent_child_hierarchy_in_svg(self) -> None:
        def _child_ids(parent_id: str) -> set[str]:
            parent_el = self.rig.get_part(parent_id)
            return {el.get("id") for el in parent_el if el.get("id")}

        self.assertIn("left_hand", _child_ids("left_arm"))
        self.assertIn("right_hand", _child_ids("right_arm"))
        self.assertIn("left_shoe", _child_ids("left_leg"))
        self.assertIn("right_shoe", _child_ids("right_leg"))
        self.assertIn("eyes", _child_ids("head"))
        self.assertIn("mouth", _child_ids("head"))
        self.assertIn("hair", _child_ids("head"))
        self.assertIn("left_eye", _child_ids("eyes"))
        self.assertIn("right_eye", _child_ids("eyes"))

    def test_animation_state_generation_and_rig_application(self) -> None:
        limits = self.rig_json["rotation_limits"]
        for anim in SUPPORTED_ANIMATIONS:
            for t in (0.0, 0.25, 0.72, 1.15):
                state = get_raju_animation_state(anim, t, self.rig_json)
                for key, val in state.items():
                    if isinstance(val, (int, float)):
                        self.assertTrue(math.isfinite(val))
                for part, lim in limits.items():
                    self.assertGreaterEqual(state[part], lim["min_deg"])
                    self.assertLessEqual(state[part], lim["max_deg"])
                apply_state_to_rig(self.rig, state)
                self.assertIn("transform", self.rig.get_part("raju_body").attrib)

    def test_refinement_and_neutral_pose_previews_valid(self) -> None:
        refined_path = RAJU_DIR / "refined" / "raju_refined.png"
        neutral_render = RAJU_DIR / "previews" / "raju_neutral_pose.png"
        pose_sheet = RAJU_DIR / "previews" / "raju_pose_sheet.png"
        recon_preview = RAJU_DIR / "previews" / "raju_reconstructed_neutral.png"

        for p in (refined_path, neutral_render, pose_sheet, recon_preview):
            self.assertTrue(p.is_file(), f"Missing preview/refined file: {p}")

        with Image.open(refined_path) as ref_im:
            ref_metrics = compute_alpha_metrics(ref_im)
            self.assertLess(ref_metrics["pixel_percentages"]["semi_transparent_halo"], 2.0)

        with Image.open(neutral_render) as neut_im:
            self.assertEqual(neut_im.mode, "RGBA")
            neut_metrics = compute_alpha_metrics(neut_im)
            self.assertEqual(neut_metrics["alpha_min"], 0)
            self.assertEqual(neut_metrics["alpha_max"], 255)
            self.assertIsNotNone(neut_metrics["solid_core_bbox"])

    def test_anatomical_left_right_mapping_explicit(self) -> None:
        mapping = self.rig_json["coordinate_adapter"]["mapping"]
        self.assertEqual(mapping["left_arm"]["part"], "right_arm")
        self.assertEqual(mapping["left_arm"]["anatomical_side"], "anatomical_right")
        self.assertEqual(mapping["left_arm"]["viewer_side"], "viewer_left")
        self.assertEqual(mapping["right_arm"]["part"], "left_arm")
        self.assertEqual(mapping["right_arm"]["anatomical_side"], "anatomical_left")
        self.assertEqual(mapping["right_arm"]["viewer_side"], "viewer_right")

    def test_existing_characters_and_production_registry_preserved(self) -> None:
        expected = ("leo", "maya", "pip", "professor_oakley")
        self.assertEqual(tuple(sorted(CATALOG_CHARACTERS.keys())), expected)
        self.assertEqual(tuple(RIG_CHARACTERS), expected)
        self.assertFalse(self.rig_json["production_registered"])
        for cid in expected:
            self.assertTrue((PROJECT_ROOT / "assets" / "characters" / cid / "base.svg").is_file())


if __name__ == "__main__":
    unittest.main(verbosity=2)
