"""Regression tests for Panchatantra Phase 2B 1920x1080 backgrounds, animation, placement & DB."""

from __future__ import annotations

import copy
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
import xml.etree.ElementTree as ET

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT, compute_sha256
from storytoon.asset_repository import AssetRepository
from storytoon.background_animation import (
    apply_background_animation_state,
    apply_foreground_visibility,
    apply_lighting_preset,
    clamp_camera_transform,
    get_background_animation_state,
    load_background,
    swap_flower_state,
)
from storytoon.background_schema import validate_background_metadata
from storytoon.character_placement import (
    compute_character_placement,
    validate_multi_character_placement,
)
from storytoon.panchatantra_db_phase2b import BACKGROUND_IDS, register_phase2b_database_assets

BG_DIR = ROOT / "assets" / "themes" / "panchatantra" / "backgrounds"
PREVIEWS_DIR = ROOT / "assets" / "themes" / "panchatantra" / "previews"
ASSET_PLAN_PATH = ROOT / "assets" / "themes" / "panchatantra" / "metadata" / "asset_plan.json"


class PanchatantraPhase2BBackgroundsTests(unittest.TestCase):
    def test_all_four_backgrounds_validate_strictly_at_1920x1080(self) -> None:
        default_ys = set()
        for bid in BACKGROUND_IDS:
            svg_root, meta = load_background(bid)
            res = validate_background_metadata(meta, check_svg_file=True, base_root=ROOT)
            self.assertTrue(res["valid"], f"{bid} errors: {res['errors']}")
            self.assertEqual(svg_root.get("width"), "1920")
            self.assertEqual(svg_root.get("height"), "1080")
            self.assertEqual(svg_root.get("viewBox"), "0 0 1920 1080")
            self.assertEqual(meta["review_status"], "pending_review")
            self.assertTrue((BG_DIR / bid / "preview.png").is_file())
            self.assertTrue((PREVIEWS_DIR / f"integration_{bid}.png").is_file())
            default_ys.add(meta["ground_anchors"]["default_y"])
        # Environments do not reuse one identical fixed ground plane
        self.assertGreaterEqual(len(default_ys), 4)

    def test_flower_garden_editable_variants_swap_cleanly(self) -> None:
        root, meta = load_background("chikki_flower_garden")
        dmg = swap_flower_state(copy.deepcopy(root), meta, "damaged")
        res = swap_flower_state(copy.deepcopy(root), meta, "restored")
        dmg_xml = ET.tostring(dmg, encoding="unicode")
        res_xml = ET.tostring(res, encoding="unicode")
        self.assertNotEqual(dmg_xml, res_xml)
        self.assertIn("restored_dew_sparkles", res_xml)

    def test_environmental_animation_determinism_lighting_and_camera_limits(self) -> None:
        for bid in BACKGROUND_IDS:
            root, meta = load_background(bid)
            s1 = get_background_animation_state(meta, 2.5, intensity=1.0, enabled=True)
            s2 = get_background_animation_state(meta, 2.5, intensity=1.0, enabled=True)
            self.assertEqual(s1, s2)
            off = get_background_animation_state(meta, 2.5, intensity=1.0, enabled=False)
            for tgt in off["targets"].values():
                self.assertEqual(tgt["tx"], 0.0)
                self.assertEqual(tgt["rotation"], 0.0)

            work = copy.deepcopy(root)
            apply_background_animation_state(work, s1)
            for preset in ("morning", "day", "sunset"):
                apply_lighting_preset(work, meta, preset, intensity=1.1)
            apply_foreground_visibility(work, False)
            ET.fromstring(ET.tostring(work, encoding="unicode"))

            clamped = clamp_camera_transform(meta, zoom=5.0, pan_x=999.0, pan_y=-999.0)
            self.assertEqual(clamped["zoom"], meta["camera_limits"]["max_zoom"])
            self.assertEqual(clamped["pan_x"], meta["camera_limits"]["max_pan_x"])
            self.assertEqual(clamped["pan_y"], -meta["camera_limits"]["max_pan_y"])

    def test_character_placement_ground_alignment_and_scale_ratio(self) -> None:
        for bid in BACKGROUND_IDS:
            _, meta = load_background(bid)
            g = compute_character_placement(meta, "gajju_elephant", slot="left")
            c = compute_character_placement(meta, "chikki_squirrel", slot="right")
            issues = validate_multi_character_placement([g, c], meta)
            self.assertEqual(issues, [], f"{bid} placement issues: {issues}")
            # Custom X clamped safely inside walkable bounds
            custom = compute_character_placement(meta, "chikki_squirrel", slot=None, x=50.0, y=500.0)
            self.assertEqual(custom["ground_x"], meta["walkable_area"]["x_min"])
            self.assertEqual(custom["ground_y"], meta["walkable_area"]["y_min"])

    def test_database_registration_and_no_auto_approval(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdb = Path(tmp) / "test_phase2b.db"
            res = register_phase2b_database_assets(db_path=tdb, base_root=ROOT)
            self.assertEqual(len(res["backgrounds"]), 4)
            self.assertEqual(res["ready_backgrounds"], [])
            self.assertTrue(res["validation"]["valid"])

        repo = AssetRepository(db_path=DEFAULT_DB_PATH, base_root=ROOT)
        self.assertEqual(repo.list_backgrounds(ready_only=True), [])
        for bid in BACKGROUND_IDS:
            row = repo.get_background(bid)
            self.assertEqual(row["approval_status"], "pending_review")
            self.assertTrue(row["asset_exists"])

        with sqlite3.connect(DEFAULT_DB_PATH) as conn:
            approved_bgs = conn.execute(
                "SELECT COUNT(*) FROM backgrounds WHERE approval_status = 'approved';"
            ).fetchone()[0]
            self.assertEqual(approved_bgs, 0)

    def test_asset_plan_marks_only_created_backgrounds_and_galleries_valid(self) -> None:
        plan = json.loads(ASSET_PLAN_PATH.read_text(encoding="utf-8"))
        created_bgs = sorted(
            b["background_id"] for b in plan["required_backgrounds"] if b.get("exists_on_disk")
        )
        self.assertEqual(created_bgs, sorted(BACKGROUND_IDS))
        for b in plan["required_backgrounds"]:
            if b["background_id"] in BACKGROUND_IDS:
                self.assertEqual(b["status"], "pending_visual_review")
            else:
                self.assertEqual(b["status"], "planned")
                self.assertFalse(b["exists_on_disk"])

        self.assertTrue((PREVIEWS_DIR / "background_design_gallery.html").is_file())
        self.assertTrue((PREVIEWS_DIR / "background_comparison_sheet.png").is_file())
        studio_html = (PREVIEWS_DIR / "emotional_voice_animation_studio.html").read_text(encoding="utf-8")
        self.assertIn("chikki_flower_garden", studio_html)
        self.assertIn("enchanted_forest_clearing", studio_html)
        self.assertIn("forest_riverbank", studio_html)
        self.assertIn("forest_pathway", studio_html)


if __name__ == "__main__":
    unittest.main()
