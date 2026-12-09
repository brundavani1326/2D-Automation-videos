"""Unit tests for custom rig schema validation and isolated dynamic registry."""

from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from storytoon.catalog import CHARACTERS as PRODUCTION_CHARACTERS
from storytoon.character_importer import import_character
from storytoon.custom_character_registry import CustomCharacterRegistry, RegistryError
from storytoon.rig_schema import (
    REQUIRED_SVG_GROUPS,
    RigValidationError,
    adapt_raju_rig_to_schema,
    validate_rig_metadata,
)


def _make_valid_custom_workspace_and_rig(custom_root: Path, cid: str) -> dict:
    src = custom_root.parent / f"{cid}_src.png"
    img = Image.new("RGBA", (200, 320), (0, 0, 0, 0))
    for y in range(20, 300):
        for x in range(60, 140):
            img.putpixel((x, y), (80, 140, 220, 255))
    img.save(src, format="PNG")

    import_character(src, name="Validated Hero", character_id=cid, custom_root=custom_root)
    ws = custom_root / cid
    cropped = ws / "processed" / "character_cropped.png"
    transparent = ws / "processed" / "character_transparent.png"
    img.save(transparent, format="PNG")
    img.crop((60, 20, 140, 300)).save(cropped, format="PNG")

    base_svg = ws / "rig" / "base.svg"
    base_svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 600"></svg>', encoding="utf-8")

    part_paths = {}
    for group in REQUIRED_SVG_GROUPS:
        p = ws / "parts" / f"{group}.png"
        Image.new("RGBA", (40, 40), (100, 150, 200, 255)).save(p, format="PNG")
        part_paths[group] = str(p)

    manifest_path = ws / "metadata" / "character_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["segmentation_status"] = "completed"
    manifest["rigging_status"] = "validated"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    return {
        "schema_version": "1.0",
        "character_id": cid,
        "character_name": "Validated Hero",
        "rig_type": "raster_puppet_in_svg",
        "experimental": False,
        "production_registered": False,
        "base_svg": str(base_svg),
        "source_image_dimensions": {"width": 200, "height": 320},
        "cropped_character_dimensions": {"width": 80, "height": 280},
        "canvas_dimensions": {"width": 400, "height": 600, "view_box": "0 0 400 600"},
        "ground_alignment": {"anchor_x": 200, "ground_y": 540},
        "required_groups": list(REQUIRED_SVG_GROUPS),
        "body_parts": {
            g: {
                "group_id": g,
                "source_file": part_paths[g],
                "anatomical_part": g,
                "anatomical_side": "center",
                "viewer_side": "center",
                "parent": "torso" if g != "torso" else None,
                "z_order": idx + 1,
                "pivot": {"x": 200, "y": 200},
            }
            for idx, g in enumerate(REQUIRED_SVG_GROUPS)
        },
        "pivots": {
            "head": {"x": 200, "y": 150},
            "left_arm": {"x": 150, "y": 240},
            "right_arm": {"x": 250, "y": 240},
            "ground": {"x": 200, "y": 540},
        },
        "layer_order": list(REQUIRED_SVG_GROUPS),
        "parent_child_relationships": {"torso": [g for g in REQUIRED_SVG_GROUPS if g != "torso"]},
        "rotation_limits": {"head": {"min_deg": -20, "max_deg": 20}},
        "anatomical_to_viewer_mapping": {
            g: {"part": g, "anatomical_side": "center", "viewer_side": "center"}
            for g in REQUIRED_SVG_GROUPS
        },
        "facial_expression_assets": {},
        "supported_animations": ["idle", "talking"],
        "supported_mouth_shapes": ["neutral", "closed", "open"],
        "rig_validation_status": "validated",
    }


class CustomCharacterRegistryTests(unittest.TestCase):
    def test_raju_rig_adapts_cleanly_to_general_schema(self) -> None:
        adapted = adapt_raju_rig_to_schema()
        self.assertEqual(adapted["character_id"], "raju")
        self.assertEqual(adapted["rig_validation_status"], "experimental_rig_ready")
        self.assertFalse(adapted["production_registered"])
        for req in REQUIRED_SVG_GROUPS:
            self.assertIn(req, adapted["body_parts"])

    def test_rig_schema_rejects_broken_metadata(self) -> None:
        adapted = adapt_raju_rig_to_schema()

        missing_group = copy.deepcopy(adapted)
        del missing_group["body_parts"]["left_arm"]
        res = validate_rig_metadata(missing_group)
        self.assertFalse(res["valid"])

        bad_rot = copy.deepcopy(adapted)
        bad_rot["rotation_limits"]["head"] = {"min_deg": 40, "max_deg": -10}
        with self.assertRaises(RigValidationError):
            validate_rig_metadata(bad_rot, raise_on_error=True)

        bad_ground = copy.deepcopy(adapted)
        bad_ground["ground_alignment"]["ground_y"] = 5000
        self.assertFalse(validate_rig_metadata(bad_ground)["valid"])

    def test_registry_lifecycle_isolation_and_approval_gating(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            custom_root = tmp_path / "custom"
            registry = CustomCharacterRegistry(
                registry_path=custom_root / "registry.json",
                custom_root=custom_root,
                voice_store_path=custom_root / "voice_profiles_custom.json",
            )

            # 1. Production IDs strictly blocked
            with self.assertRaises(ValueError):
                registry.register_character("leo")

            # 2. Unrigged imported character cannot be approved
            src = tmp_path / "raw_hero.png"
            Image.new("RGBA", (150, 260), (0, 0, 0, 0)).save(src, format="PNG")
            import_character(src, name="Raw Hero", character_id="raw_hero", custom_root=custom_root)
            registry.register_character("raw_hero")
            readiness = registry.inspect_readiness("raw_hero")
            self.assertFalse(readiness["ready_for_approval"])
            with self.assertRaises(RegistryError):
                registry.approve_character("raw_hero")

            # 3. Duplicate registration fails cleanly
            with self.assertRaises(RegistryError):
                registry.register_character("raw_hero")

            # 4. Validated custom rig + EN & TE voices can be renamed, disabled, enabled, and approved
            rig = _make_valid_custom_workspace_and_rig(custom_root, "val_hero")
            registry.register_character(
                "val_hero",
                rig_metadata=rig,
                en_voice={"voice": "en-IN-NeerjaNeural", "display_name": "Val Hero", "rate": "+0%", "pitch": "+0Hz"},
                te_voice={"voice": "te-IN-ShrutiNeural", "display_name": "Val Hero", "rate": "+0%", "pitch": "+0Hz"},
            )
            registry.rename_character("val_hero", "Valiant Hero")
            self.assertEqual(registry.get_character("val_hero")["name"], "Valiant Hero")

            registry.disable_character("val_hero")
            enabled_ids = [c["character_id"] for c in registry.list_characters(include_disabled=False)]
            self.assertNotIn("val_hero", enabled_ids)
            registry.enable_character("val_hero")

            approved_entry = registry.approve_character("val_hero")
            self.assertTrue(approved_entry["approved"])
            self.assertEqual(approved_entry["lifecycle_status"], "approved")
            self.assertFalse(approved_entry["production_registered"])

            approved_ids = [c["character_id"] for c in registry.list_characters(approved_only=True)]
            self.assertEqual(approved_ids, ["val_hero"])

    def test_live_raju_registry_entry_and_production_catalog_unchanged(self) -> None:
        self.assertEqual(set(PRODUCTION_CHARACTERS.keys()), {"leo", "maya", "pip", "professor_oakley"})
        live_registry = CustomCharacterRegistry()
        self.assertTrue(live_registry.has_character("raju"))
        raju = live_registry.get_character("raju")
        self.assertEqual(raju["lifecycle_status"], "experimental_rig_ready")
        self.assertFalse(raju["approved"])
        self.assertFalse(raju["production_registered"])


if __name__ == "__main__":
    unittest.main()
