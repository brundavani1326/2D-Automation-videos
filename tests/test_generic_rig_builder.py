"""Unit tests for generic SVG puppet rig builder and Raju compatibility."""

from __future__ import annotations

import json
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from storytoon.catalog import CHARACTERS as PRODUCTION_CHARACTERS
from storytoon.generic_rig_builder import GenericRigController
from storytoon.generic_rigging_verification import RAJU_DIR, ROOT
from storytoon.rig_schema import REQUIRED_SVG_GROUPS, validate_rig_metadata


class GenericRigBuilderTests(unittest.TestCase):
    def test_raju_generic_verification_workspace_matches_schema_and_groups(self) -> None:
        gen_ws = ROOT / "output" / "generic_rigging_verification" / "raju_generic_test"
        rig_json_path = gen_ws / "rig" / "rig.json"
        base_svg_path = gen_ws / "rig" / "base.svg"
        self.assertTrue(rig_json_path.is_file(), "Run generic_rigging_verification first")
        self.assertTrue(base_svg_path.is_file())

        rig_meta = json.loads(rig_json_path.read_text(encoding="utf-8"))
        val = validate_rig_metadata(rig_meta, check_asset_files=True, base_root=ROOT)
        self.assertTrue(val["valid"], f"Rig metadata errors: {val['errors']}")
        self.assertFalse(rig_meta["production_registered"])

        svg_root = ET.parse(base_svg_path).getroot()
        ids = {el.get("id") for el in svg_root.iter() if el.get("id")}
        for group in REQUIRED_SVG_GROUPS:
            self.assertIn(group, ids)

        ctrl = GenericRigController(gen_ws)
        ctrl.transform_part("right_arm", rotation=-45)
        with tempfile.TemporaryDirectory() as tmp:
            saved = ctrl.save(Path(tmp) / "posed.svg")
            self.assertTrue(saved.is_file())

    def test_synthetic_fixture_rig_has_non_raju_dimensions_and_disabled_mid_joints(self) -> None:
        syn_ws = ROOT / "output" / "generic_rigging_verification" / "synthetic_wide_bot"
        rig_meta = json.loads((syn_ws / "rig" / "rig.json").read_text(encoding="utf-8"))
        self.assertEqual(rig_meta["cropped_character_dimensions"], {"width": 420, "height": 520})
        self.assertNotEqual(rig_meta["canvas_dimensions"]["width"], 560)
        self.assertFalse(rig_meta["articulation_capabilities"]["elbow_left_independent"])
        self.assertFalse(rig_meta["articulation_capabilities"]["knee_left_independent"])
        self.assertTrue(validate_rig_metadata(rig_meta, check_asset_files=True, base_root=ROOT)["valid"])

    def test_original_production_and_raju_assets_preserved(self) -> None:
        self.assertEqual(set(PRODUCTION_CHARACTERS.keys()), {"leo", "maya", "pip", "professor_oakley"})
        self.assertTrue((RAJU_DIR / "rig" / "base.svg").is_file())
        self.assertTrue((RAJU_DIR / "rig" / "rig.json").is_file())
        self.assertTrue((RAJU_DIR / "previews" / "raju_neutral_pose.png").is_file())


if __name__ == "__main__":
    unittest.main()
