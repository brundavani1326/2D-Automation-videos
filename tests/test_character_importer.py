"""Unit tests for custom character import, generalized background removal, and analysis."""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

from storytoon.background_remover import process_character_background
from storytoon.character_analyzer import analyze_custom_character
from storytoon.character_importer import import_character, validate_source_image
from storytoon.character_workspace import compute_file_sha256


def _create_cartoon_fixture(path: Path, fmt: str, *, transparent: bool = False) -> Path:
    mode = "RGBA" if transparent else "RGB"
    bg = (0, 0, 0, 0) if transparent else (245, 245, 245)
    img = Image.new(mode, (240, 360), bg)
    draw = ImageDraw.Draw(img)
    body_fill = (52, 120, 210, 255) if transparent else (52, 120, 210)
    head_fill = (240, 195, 160, 255) if transparent else (240, 195, 160)
    draw.ellipse([85, 35, 155, 105], fill=head_fill)
    draw.rectangle([75, 110, 165, 230], fill=body_fill)
    draw.rectangle([80, 230, 112, 325], fill=body_fill)
    draw.rectangle([128, 230, 160, 325], fill=body_fill)
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, format=fmt)
    return path


class CharacterImporterTests(unittest.TestCase):
    def test_imports_png_jpg_and_webp_and_preserves_original_and_status(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            custom_root = tmp_path / "custom"

            cases = [
                ("hero_png", "PNG", "hero.png", True),
                ("hero_jpg", "JPEG", "hero.jpg", False),
                ("hero_webp", "WEBP", "hero.webp", True),
            ]
            for cid, fmt, filename, transparent in cases:
                src = _create_cartoon_fixture(tmp_path / filename, fmt, transparent=transparent)
                src_sha = compute_file_sha256(src)

                manifest = import_character(
                    src,
                    name=f"Hero {fmt}",
                    character_id=cid,
                    description="Test custom hero",
                    custom_root=custom_root,
                )
                self.assertEqual(manifest["character_id"], cid)
                self.assertEqual(manifest["lifecycle_status"], "imported")
                self.assertEqual(manifest["segmentation_status"], "pending_review")
                self.assertEqual(manifest["rigging_status"], "not_ready")
                self.assertFalse(manifest["production_registered"])

                copied_orig = Path(manifest["original_file"]["path"])
                self.assertTrue(copied_orig.is_file())
                self.assertEqual(compute_file_sha256(copied_orig), src_sha)
                self.assertTrue(Path(manifest["normalized_image"]["path"]).is_file())

    def test_rejects_corrupt_unsupported_oversized_and_duplicate_inputs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            custom_root = tmp_path / "custom"

            # Unsupported extension
            txt_file = tmp_path / "notes.txt"
            txt_file.write_text("not an image", encoding="utf-8")
            with self.assertRaises(ValueError):
                validate_source_image(txt_file)

            # Corrupt/spoofed extension
            fake_png = tmp_path / "fake.png"
            fake_png.write_bytes(b"definitely-not-a-valid-png")
            with self.assertRaises(ValueError):
                validate_source_image(fake_png)

            # Undersized image
            tiny = tmp_path / "tiny.png"
            Image.new("RGBA", (32, 32), (255, 0, 0, 255)).save(tiny, format="PNG")
            with self.assertRaises(ValueError):
                validate_source_image(tiny, min_dim=64)

            # Valid image + duplicate import rejection
            valid = _create_cartoon_fixture(tmp_path / "valid.png", "PNG", transparent=True)
            import_character(valid, name="Duplicate Hero", character_id="dup_hero", custom_root=custom_root)
            with self.assertRaises(FileExistsError):
                import_character(valid, name="Duplicate Hero", character_id="dup_hero", custom_root=custom_root)

            # File byte limit enforcement
            with self.assertRaises(ValueError):
                validate_source_image(valid, max_file_bytes=16)

    def test_generalized_background_preservation_and_analysis_without_fake_rigging(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            custom_root = tmp_path / "custom"
            src = _create_cartoon_fixture(tmp_path / "transparent_hero.png", "PNG", transparent=True)
            orig_sha = compute_file_sha256(src)

            imp = import_character(
                src,
                name="Alpha Hero",
                character_id="alpha_hero",
                custom_root=custom_root,
            )
            bg = process_character_background("alpha_hero", custom_root=custom_root)
            self.assertTrue(bg["used_existing_alpha"])
            self.assertLess(bg["cropped_dimensions"]["width"], 240)
            self.assertLess(bg["cropped_dimensions"]["height"], 360)

            analysis = analyze_custom_character("alpha_hero", custom_root=custom_root)
            self.assertEqual(analysis["character_id"], "alpha_hero")
            self.assertTrue((custom_root / "alpha_hero" / "previews" / "coordinate_grid.png").is_file())
            self.assertTrue((custom_root / "alpha_hero" / "previews" / "transparency_preview.png").is_file())
            self.assertTrue((custom_root / "alpha_hero" / "previews" / "character_analysis.json").is_file())
            self.assertIn("suitable_for_manual_rigging", analysis["suitability"])

            # Original remains bit-identical and statuses do NOT falsely mark rigged/approved
            self.assertEqual(compute_file_sha256(Path(imp["original_file"]["path"])), orig_sha)
            manifest_data = __import__("storytoon.character_workspace", fromlist=["read_manifest"]).read_manifest(
                "alpha_hero", custom_root=custom_root
            )
            self.assertEqual(manifest_data["lifecycle_status"], "analyzed")
            self.assertEqual(manifest_data["segmentation_status"], "pending_review")
            self.assertEqual(manifest_data["rigging_status"], "not_ready")
            self.assertFalse(manifest_data["production_registered"])


if __name__ == "__main__":
    unittest.main()
