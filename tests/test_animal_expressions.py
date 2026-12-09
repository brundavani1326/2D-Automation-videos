"""Regression tests for data-driven animal facial expressions and mouth visemes."""

from __future__ import annotations

import unittest
import xml.etree.ElementTree as ET

from storytoon.animal_expressions import (
    apply_expression_to_svg_root,
    apply_mouth_viseme_to_svg_root,
)
from storytoon.animal_rig import AnimalCharacterRig, ROOT
from storytoon.animal_rig_schema import STANDARD_ANIMAL_EMOTIONS, STANDARD_MOUTH_SHAPES

CHARS_DIR = ROOT / "assets" / "themes" / "panchatantra" / "characters"


class AnimalExpressionsTests(unittest.TestCase):
    def test_all_8_expressions_render_and_export(self) -> None:
        for cid in ("gajju_elephant", "chikki_squirrel"):
            rig = AnimalCharacterRig(CHARS_DIR / cid)
            for emotion in STANDARD_ANIMAL_EMOTIONS:
                rig.reset()
                apply_expression_to_svg_root(rig.root, rig.metadata, emotion)
                xml_str = rig.to_unicode()
                ET.fromstring(xml_str)
                expr_file = CHARS_DIR / cid / "expressions" / f"{emotion}.svg"
                self.assertTrue(expr_file.is_file(), f"Missing exported expression SVG: {expr_file}")
                ET.parse(expr_file)

    def test_all_6_mouth_visemes_switch_cleanly_for_both_characters(self) -> None:
        for cid in ("gajju_elephant", "chikki_squirrel"):
            rig = AnimalCharacterRig(CHARS_DIR / cid)
            rendered = set()
            for viseme in STANDARD_MOUTH_SHAPES:
                rig.reset()
                apply_mouth_viseme_to_svg_root(rig.root, rig.metadata, viseme)
                mouth_el = rig.get_part("mouth")
                rendered.add(ET.tostring(mouth_el, encoding="unicode"))
                v_file = CHARS_DIR / cid / "expressions" / f"mouth_{viseme}.svg"
                self.assertTrue(v_file.is_file(), f"Missing viseme SVG: {v_file}")
            self.assertEqual(len(rendered), len(STANDARD_MOUTH_SHAPES))

    def test_unsupported_emotion_and_viseme_raise(self) -> None:
        rig = AnimalCharacterRig(CHARS_DIR / "chikki_squirrel")
        with self.assertRaises(ValueError):
            apply_expression_to_svg_root(rig.root, rig.metadata, "nonexistent_mood")
        with self.assertRaises(ValueError):
            apply_mouth_viseme_to_svg_root(rig.root, rig.metadata, "bogus_viseme")


if __name__ == "__main__":
    unittest.main()
