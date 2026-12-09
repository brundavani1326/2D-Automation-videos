"""Regression tests for reusable Panchatantra animal animation engine and pose gallery."""

from __future__ import annotations

import unittest
import xml.etree.ElementTree as ET

from storytoon.animal_animation import (
    apply_animal_state,
    get_animal_animation_state,
    verify_rig_bounds,
)
from storytoon.animal_rig import AnimalCharacterRig, ROOT

CHARS_DIR = ROOT / "assets" / "themes" / "panchatantra" / "characters"
PREVIEWS_DIR = ROOT / "assets" / "themes" / "panchatantra" / "previews"


class AnimalAnimationTests(unittest.TestCase):
    def test_all_supported_animations_stay_within_rotation_and_ground_bounds(self) -> None:
        for cid in ("gajju_elephant", "chikki_squirrel"):
            rig = AnimalCharacterRig(CHARS_DIR / cid)
            for anim in rig.metadata["supported_movements"]:
                for t in (0.0, 0.25, 0.75, 1.35):
                    state = get_animal_animation_state(rig.metadata, anim, t)
                    violations = verify_rig_bounds(rig.metadata, state)
                    self.assertEqual(violations, [], f"{cid} {anim}@{t}: {violations}")
                    apply_animal_state(rig, state, emotion="happy")
                    ET.fromstring(rig.to_unicode())

    def test_chikki_jump_stays_above_or_on_ground_with_shadow_sync(self) -> None:
        rig = AnimalCharacterRig(CHARS_DIR / "chikki_squirrel")
        st = get_animal_animation_state(rig.metadata, "jumping", 0.37)
        wrap_ty = st["parts"]["chikki_squirrel_body"]["translate_y"]
        self.assertLess(wrap_ty, 0.0)
        self.assertLess(st["shadow_scale_x"], 1.0)

    def test_gallery_files_exist(self) -> None:
        for fname in (
            "character_design_gallery.html",
            "character_animation_gallery.html",
            "gajju_character_preview.png",
            "chikki_character_preview.png",
            "character_style_comparison.png",
            "character_scale_comparison.png",
            "gajju_facial_expressions.png",
            "chikki_facial_expressions.png",
            "mouth_visemes_comparison.png",
            "gajju_pose_sheet.png",
            "chikki_pose_sheet.png",
        ):
            self.assertTrue((PREVIEWS_DIR / fname).is_file(), f"Missing preview asset: {fname}")
        anim_html = (PREVIEWS_DIR / "character_animation_gallery.html").read_text(encoding="utf-8")
        self.assertNotIn("../../../assets/", anim_html)
        self.assertNotIn("assets/assets/", anim_html)
        self.assertIn("../audio/voice_audition/", anim_html)
        self.assertIn('type="audio/mpeg"', anim_html)


if __name__ == "__main__":
    unittest.main()
