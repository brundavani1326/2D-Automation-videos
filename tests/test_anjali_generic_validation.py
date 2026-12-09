"""Regression tests for real second character validation using Anjali."""

from __future__ import annotations

import json
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from storytoon.catalog import CHARACTERS as PRODUCTION_CHARACTERS
from storytoon.character_workspace import compute_file_sha256, read_manifest
from storytoon.custom_character_registry import CustomCharacterRegistry, RegistryError
from storytoon.custom_character_voices import get_custom_character_voice
from storytoon.generic_character_animation import (
    ALL_STANDARD_ANIMATIONS,
    apply_state_to_generic_rig,
    compute_generic_animation_state,
)
from storytoon.generic_rig_builder import GenericRigController
from storytoon.rig_schema import REQUIRED_SVG_GROUPS, validate_rig_metadata
from storytoon.segmentation_editor import import_reviewed_segmentation
from storytoon.segmentation_schema import SegmentationValidationError, validate_segmentation_metadata

ROOT = Path(__file__).resolve().parent.parent
ANJALI_DIR = ROOT / "assets" / "characters" / "custom" / "anjali"


class AnjaliGenericValidationTests(unittest.TestCase):
    def test_anjali_workspace_dimensions_and_original_preserved(self) -> None:
        manifest = read_manifest("anjali")
        orig_path = ROOT / manifest["original_file"]["path"]
        self.assertTrue(orig_path.is_file())
        self.assertEqual(manifest["original_file"]["dimensions"], {"width": 896, "height": 1200})
        self.assertEqual(compute_file_sha256(orig_path), manifest["original_checksum_sha256"])
        self.assertFalse(manifest["production_registered"])
        self.assertEqual(manifest["segmentation_status"], "pending_review")
        self.assertEqual(manifest["rigging_status"], "not_ready")

    def test_candidate_segmentation_and_human_review_gate_enforced(self) -> None:
        cand_path = ANJALI_DIR / "metadata" / "segmentation_candidate.json"
        self.assertTrue(cand_path.is_file())
        cand = json.loads(cand_path.read_text(encoding="utf-8"))
        self.assertFalse(cand["review_status"]["manually_reviewed"])
        self.assertIn("ponytail", cand["body_parts"])
        self.assertEqual(cand["body_parts"]["ponytail"]["parent"], "head")

        res = validate_segmentation_metadata(cand, check_asset_files=True, base_root=ROOT, require_reviewed=False)
        self.assertTrue(res["valid"], f"Errors: {res['errors']}")

        # Mandatory human review gate must block import with require_reviewed=True
        with self.assertRaises(SegmentationValidationError):
            import_reviewed_segmentation("anjali", cand_path, require_reviewed=True)

    def test_ponytail_layering_and_parent_child_rig_hierarchy(self) -> None:
        rig_json = json.loads((ANJALI_DIR / "rig" / "rig.json").read_text(encoding="utf-8"))
        self.assertNotEqual(rig_json["canvas_dimensions"]["width"], 560)
        self.assertEqual(rig_json["cropped_character_dimensions"], {"width": 806, "height": 1100})
        self.assertEqual(rig_json["rig_validation_status"], "pending_review")
        self.assertFalse(rig_json["production_registered"])
        self.assertTrue(validate_rig_metadata(rig_json, check_asset_files=True, base_root=ROOT)["valid"])

        svg_root = ET.parse(ANJALI_DIR / "rig" / "base.svg").getroot()
        ids = {el.get("id") for el in svg_root.iter() if el.get("id")}
        for grp in REQUIRED_SVG_GROUPS:
            self.assertIn(grp, ids)
        self.assertIn("ponytail", ids)

        # Ponytail and hair must be nested inside <g id="head">, with ponytail before head_img
        head_el = next(el for el in svg_root.iter() if el.get("id") == "head")
        child_ids = [el.get("id") for el in list(head_el) if el.get("id")]
        self.assertLess(child_ids.index("ponytail"), child_ids.index("head_img"))
        self.assertIn("hair", child_ids)

        ctrl = GenericRigController(ANJALI_DIR)
        for anim in ALL_STANDARD_ANIMATIONS:
            st = compute_generic_animation_state(anim, 0.3, ctrl.metadata)
            apply_state_to_generic_rig(ctrl, st)
            for part, lim in ctrl.metadata["rotation_limits"].items():
                self.assertGreaterEqual(st[part], lim["min_deg"])
                self.assertLessEqual(st[part], lim["max_deg"])

    def test_anjali_registry_readiness_blocked_and_voices_isolated(self) -> None:
        reg = CustomCharacterRegistry()
        self.assertTrue(reg.has_character("anjali"))
        entry = reg.get_character("anjali")
        self.assertFalse(entry["approved"])
        self.assertFalse(entry["production_registered"])

        readiness = reg.inspect_readiness("anjali")
        self.assertTrue(readiness["has_en_voice"])
        self.assertTrue(readiness["has_te_voice"])
        self.assertFalse(readiness["ready_for_approval"])
        with self.assertRaises(RegistryError):
            reg.approve_character("anjali")

        en = get_custom_character_voice("anjali", "en")
        te = get_custom_character_voice("anjali", "te")
        self.assertEqual(en["voice"], "en-IN-NeerjaNeural")
        self.assertEqual(te["voice"], "te-IN-ShrutiNeural")

        # Existing production characters and Raju remain preserved
        self.assertEqual(set(PRODUCTION_CHARACTERS.keys()), {"leo", "maya", "pip", "professor_oakley"})
        self.assertTrue(reg.has_character("raju"))
        self.assertEqual(get_custom_character_voice("raju", "en")["voice"], "en-IN-PrabhatNeural")


if __name__ == "__main__":
    unittest.main()
