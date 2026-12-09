"""Regression tests for Panchatantra animal rig schema & AnimalCharacterRig."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from storytoon.animal_rig import AnimalCharacterRig, ROOT
from storytoon.animal_rig_schema import validate_animal_rig_metadata

CHARS_DIR = ROOT / "assets" / "themes" / "panchatantra" / "characters"


class AnimalRigTests(unittest.TestCase):
    def test_gajju_and_chikki_rig_metadata_validate_strictly(self) -> None:
        for cid in ("gajju_elephant", "chikki_squirrel"):
            rig_json = CHARS_DIR / cid / "rig.json"
            self.assertTrue(rig_json.is_file(), f"Missing {rig_json}")
            data = json.loads(rig_json.read_text(encoding="utf-8"))
            res = validate_animal_rig_metadata(data, check_svg_file=True, base_root=ROOT)
            self.assertTrue(res["valid"], f"{cid} validation errors: {res['errors']}")

    def test_required_svg_groups_and_unique_ids(self) -> None:
        gajju = AnimalCharacterRig(CHARS_DIR / "gajju_elephant")
        for gid in ("body", "head", "eyes", "left_eye", "right_eye", "eyebrows", "mouth", "trunk_base", "trunk_mid", "trunk_tip", "left_ear", "right_ear", "front_left_leg", "front_right_leg", "back_left_leg", "back_right_leg", "tail"):
            self.assertTrue(gajju.has_part(gid), f"Gajju missing group {gid}")

        chikki = AnimalCharacterRig(CHARS_DIR / "chikki_squirrel")
        for gid in ("body", "head", "eyes", "left_eye", "right_eye", "eyebrows", "mouth", "left_ear", "right_ear", "left_foreleg", "right_foreleg", "left_paw", "right_paw", "left_hindleg", "right_hindleg", "tail", "tail_tip"):
            self.assertTrue(chikki.has_part(gid), f"Chikki missing group {gid}")

        # Unique IDs verified inside SVG DOM
        for rig in (gajju, chikki):
            ids = [el.get("id") for el in rig.root.iter() if el.get("id")]
            self.assertEqual(len(ids), len(set(ids)), f"Duplicate SVG IDs in {rig.metadata['character_id']}")

    def test_transform_and_reset_behavior(self) -> None:
        rig = AnimalCharacterRig(CHARS_DIR / "gajju_elephant")
        rig.transform_part("trunk_base", rotation=-15.0)
        self.assertIn("rotate(-15.0", rig.get_part("trunk_base").get("transform", ""))
        rig.reset()
        self.assertNotIn("transform", rig.get_part("trunk_base").attrib)

    def test_malformed_rig_metadata_rejected(self) -> None:
        data = json.loads((CHARS_DIR / "gajju_elephant" / "rig.json").read_text(encoding="utf-8"))
        bad = dict(data)
        bad["rotation_limits"] = {"head": {"min_deg": 20, "max_deg": -20}}
        res = validate_animal_rig_metadata(bad, check_svg_file=False)
        self.assertFalse(res["valid"])
        self.assertTrue(any("min_deg" in err for err in res["errors"]))


if __name__ == "__main__":
    unittest.main()
