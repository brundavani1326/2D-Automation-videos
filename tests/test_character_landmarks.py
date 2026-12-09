"""Unit tests for generic silhouette analysis and unapproved landmark estimation."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

from storytoon.character_landmarks import estimate_character_landmarks


def _draw_standing_character(path: Path, width: int, height: int, *, arms_apart: bool = True, legs_apart: bool = True) -> Path:
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    cx = width // 2
    # Head & neck
    hr = int(width * 0.14)
    d.ellipse([cx - hr, int(height * 0.08), cx + hr, int(height * 0.24)], fill=(235, 190, 155, 255))
    d.rectangle([cx - hr // 3, int(height * 0.23), cx + hr // 3, int(height * 0.28)], fill=(235, 190, 155, 255))
    # Torso
    tw = int(width * 0.16)
    d.rectangle([cx - tw, int(height * 0.27), cx + tw, int(height * 0.56)], fill=(40, 130, 210, 255))
    # Arms
    if arms_apart:
        d.polygon([(cx - tw - 4, int(height * 0.28)), (cx - tw, int(height * 0.28)), (cx - tw - int(width * 0.18), int(height * 0.52)), (cx - tw - int(width * 0.24), int(height * 0.52))], fill=(40, 130, 210, 255))
        d.polygon([(cx + tw, int(height * 0.28)), (cx + tw + 4, int(height * 0.28)), (cx + tw + int(width * 0.24), int(height * 0.52)), (cx + tw + int(width * 0.18), int(height * 0.52))], fill=(40, 130, 210, 255))
    # Legs
    if legs_apart:
        d.rectangle([cx - tw, int(height * 0.56), cx - 6, int(height * 0.92)], fill=(30, 64, 175, 255))
        d.rectangle([cx + 6, int(height * 0.56), cx + tw, int(height * 0.92)], fill=(30, 64, 175, 255))
    else:
        d.rectangle([cx - tw, int(height * 0.56), cx + tw, int(height * 0.92)], fill=(30, 64, 175, 255))
    img.save(path, format="PNG")
    return path


class CharacterLandmarksTests(unittest.TestCase):
    def test_estimates_landmarks_for_different_dimensions_and_never_auto_approves(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            for size in ((280, 520), (440, 560)):
                img_path = _draw_standing_character(tmp_path / f"char_{size[0]}x{size[1]}.png", size[0], size[1])
                res = estimate_character_landmarks(
                    img_path,
                    "sample_hero",
                    output_json_path=tmp_path / f"lm_{size[0]}.json",
                    output_preview_path=tmp_path / f"lm_{size[0]}.png",
                )
                self.assertEqual(res["source_image"]["dimensions"], {"width": size[0], "height": size[1]})
                self.assertTrue(res["requires_manual_review"])
                self.assertFalse(res["auto_approved"])
                self.assertFalse(res["manually_reviewed"])
                self.assertIn("neck", res["estimated_landmarks"])
                self.assertTrue((tmp_path / f"lm_{size[0]}.png").is_file())
                self.assertTrue((tmp_path / f"lm_{size[0]}.json").is_file())

    def test_reports_low_confidence_for_ambiguous_merged_silhouette(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            img_path = _draw_standing_character(tmp_path / "merged.png", 260, 480, arms_apart=False, legs_apart=False)
            res = estimate_character_landmarks(img_path, "merged_pose")
            self.assertEqual(res["confidence"], "low")
            self.assertFalse(res["pose_supported_for_heuristic_estimate"])
            self.assertGreaterEqual(len(res["warnings"]), 2)


if __name__ == "__main__":
    unittest.main()
