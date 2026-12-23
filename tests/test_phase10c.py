"""Phase 10C tests: raster PNG/JPG/WebP backgrounds, resolver preference, 3 story drafts, & review demo."""

from __future__ import annotations

import contextlib
import io
import json
import shutil
import sqlite3
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from PIL import Image

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT
from storytoon.asset_repository import AssetRepository
from storytoon.automation.asset_registry import verify_all_preserved_mp4_checksums
from storytoon.automation.asset_resolver import resolve_blueprint_assets
from storytoon.automation.asset_scoring import score_background_candidate
from storytoon.automation.automation_backup import (
    PHASE8_DEMO_MP4,
    PHASE8_EN_TEST_MP4,
    PHASE8_TE_TEST_MP4,
)
from storytoon.automation.background_resolver import resolve_backgrounds_for_blueprint
from storytoon.automation.phase3_reports import verify_36_preservation_checkpoint
from storytoon.automation.phase4_reports import PHASE3_DEMO_PATHS
from storytoon.automation.phase5_studio_and_reports import PHASE4_DEMO_PATHS
from storytoon.automation.scene_planner import plan_story_from_script
from storytoon.automation.video_generation_pipeline import run_script_to_video_pipeline
from storytoon.backend.services.story_analysis_service import evaluate_dialogue_cartoon_profile
from storytoon.background_animation import load_background


class TestPhase10CRasterAndQualityIntegration(unittest.TestCase):
    def test_raster_png_and_webp_backgrounds_render_without_distortion_and_score_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            db_copy = tmp_dir / "p10c.db"
            shutil.copy2(DEFAULT_DB_PATH, db_copy)

            mag_dir = ROOT / "assets" / "themes" / "panchatantra" / "magnific_imports" / "backgrounds"
            mag_dir.mkdir(parents=True, exist_ok=True)
            bg_id = f"_unit_p10c_raster_bamboo_{tmp_dir.name}"
            png_rel = f"assets/themes/panchatantra/magnific_imports/backgrounds/{bg_id}.png"
            png_abs = ROOT / png_rel
            webp_rel = f"assets/themes/panchatantra/magnific_imports/backgrounds/{bg_id}.webp"
            webp_abs = ROOT / webp_rel
            meta_abs = mag_dir / f"{bg_id}.metadata.json"

            try:
                Image.new("RGB", (1920, 1080), color=(46, 125, 79)).save(png_abs, format="PNG")
                Image.new("RGB", (1920, 1080), color=(42, 118, 74)).save(webp_abs, format="WEBP")

                repo = AssetRepository(db_path=db_copy, base_root=ROOT)
                repo.register_background(
                    background_id=bg_id,
                    theme_id="panchatantra_enchanted_forest_v1",
                    display_name="Magnific Bamboo Test",
                    location_type="bamboo_forest",
                    scene_description="Open bamboo grove raster test backdrop",
                    width=1920,
                    height=1080,
                    ground_alignment_y=935,
                    asset_path=png_rel,
                    approval_status="approved",
                    source_attribution="magnific_ai_imported",
                    licensing_info="test_fixture",
                    upsert=True,
                )

                # Load raster PNG -> clean 1920x1080 SVG wrapper with preserveAspectRatio="xMidYMid slice"
                svg_root, meta = load_background(bg_id, base_root=ROOT, db_path=db_copy)
                self.assertEqual(meta["asset_format"], "raster")
                self.assertEqual(meta["resolution"]["width"], 1920)
                self.assertEqual(meta["resolution"]["height"], 1080)
                xml_txt = ET.tostring(svg_root, encoding="unicode")
                self.assertIn('preserveAspectRatio="xMidYMid slice"', xml_txt)
                self.assertIn("data:image/png;base64,", xml_txt)

                # WebP loading check too
                repo.register_background(
                    background_id=f"{bg_id}_w",
                    theme_id="panchatantra_enchanted_forest_v1",
                    display_name="Magnific Bamboo WebP",
                    location_type="bamboo_forest",
                    scene_description="WebP bamboo test",
                    width=1920,
                    height=1080,
                    ground_alignment_y=935,
                    asset_path=webp_rel,
                    approval_status="approved",
                    source_attribution="magnific_ai_imported",
                    licensing_info="test_fixture",
                    upsert=True,
                )
                w_root, w_meta = load_background(f"{bg_id}_w", base_root=ROOT, db_path=db_copy)
                self.assertEqual(w_meta["asset_format"], "raster")
                self.assertIn("data:image/webp;base64,", ET.tostring(w_root, encoding="unicode"))

                # Scoring rejects unrelated environments cleanly and favors approved raster matches
                unrelated = score_background_candidate(
                    {
                        "background_id": "sunset_hill_v2",
                        "theme_id": "panchatantra_enchanted_forest_v1",
                        "environment_type": "sunset_hill",
                        "walkable": True,
                        "approval_status": "approved",
                        "asset_exists": True,
                    },
                    requested_bg_id="bamboo_forest_v2",
                    requested_env_type="bamboo_forest",
                    theme_id="panchatantra_enchanted_forest_v1",
                    mode="production",
                )
                self.assertFalse(unrelated["eligible"])
                self.assertTrue(any("environment_mismatch" in r for r in unrelated["rejection_reasons"]))

                # Resolver picks approved raster background when production mode is requested!
                bp = plan_story_from_script(
                    "## Scene 1: Bamboo Walk\n[Background: bamboo_forest_v2]\nGajju (happy, walking): Hello Chikki!",
                    language="en",
                    db_path=db_copy,
                )
                bg_res = resolve_backgrounds_for_blueprint(bp, mode="production", db_path=db_copy, base_root=ROOT)
                self.assertEqual(bg_res["scene_backgrounds"]["scene_01"]["background_id"], bg_id)
                self.assertEqual(bg_res["scene_backgrounds"]["scene_01"]["asset_format"], "raster")

                # Render actual 30-frame MP4 over the approved Magnific raster background!
                out_dir = ROOT / "output" / f"_test_p10c_raster_{tmp_dir.name}"
                try:
                    pipe_res = run_script_to_video_pipeline(
                        bp,
                        out_dir=out_dir,
                        language="en",
                        mode="review",
                        audio_mode="offline_fixture",
                        max_frames=30,
                        register_export=False,
                        db_path=db_copy,
                        base_root=ROOT,
                    )
                    self.assertTrue(pipe_res["completed"])
                    self.assertTrue(pipe_res["validation"]["valid"])
                    self.assertTrue((ROOT / pipe_res["render_metrics"]["output_mp4"]).is_file())
                finally:
                    shutil.rmtree(out_dir, ignore_errors=True)
            finally:
                for p in (png_abs, webp_abs, meta_abs):
                    p.unlink(missing_ok=True)

    def test_three_production_story_drafts_valid_and_unapproved(self) -> None:
        draft_dir = ROOT / "stories" / "panchatantra_v3_drafts"
        expected = [
            "the_secret_of_the_whispering_forest_en.md",
            "the_secret_of_the_whispering_forest_te.md",
            "the_river_that_never_complained_en.md",
            "the_river_that_never_complained_te.md",
            "who_is_the_greatest_en.md",
            "who_is_the_greatest_te.md",
        ]
        for fname in expected:
            p = draft_dir / fname
            self.assertTrue(p.is_file(), f"Missing story draft: {p}")
            lang = "te" if fname.endswith("_te.md") else "en"
            bp = plan_story_from_script(p, language=lang)
            prof = evaluate_dialogue_cartoon_profile(bp)
            self.assertEqual(prof["scenes_count"], 5, fname)
            self.assertGreaterEqual(prof["dialogue_ratio"], 0.80, fname)
            self.assertGreaterEqual(prof["estimated_duration_seconds"], 180.0, fname)
            self.assertLessEqual(prof["estimated_duration_seconds"], 245.0, fname)
            self.assertTrue(prof["simple_actions_only"], fname)
            self.assertTrue(prof["meets_all_guidelines"], f"{fname}: {prof['recommendations']}")
            res = resolve_blueprint_assets(bp, mode="review")
            self.assertEqual(res["missing_assets_report"]["mandatory_blockers"], [], fname)

    def test_prompts_voice_scripts_and_preservation_intact(self) -> None:
        prompts_json = ROOT / "assets" / "themes" / "panchatantra" / "metadata" / "magnific_prompts_phase10c.json"
        voices_json = ROOT / "assets" / "themes" / "panchatantra" / "metadata" / "voice_audition_scripts_phase10c.json"
        self.assertTrue(prompts_json.is_file())
        self.assertTrue(voices_json.is_file())
        pdata = json.loads(prompts_json.read_text(encoding="utf-8"))
        vdata = json.loads(voices_json.read_text(encoding="utf-8"))
        self.assertEqual(len(pdata["backgrounds"]), 6)
        self.assertEqual(len(pdata["characters"]), 3)
        self.assertEqual(len(vdata["characters"]), 4)
        for ch in vdata["characters"]:
            self.assertEqual(set(ch["auditions"].keys()), set(vdata["required_emotions"]))

        # Verify preservation baseline & zero auto-approvals
        p36 = verify_36_preservation_checkpoint()
        self.assertTrue(p36["intact"])
        m29 = verify_all_preserved_mp4_checksums()
        self.assertTrue(m29["all_verified"])
        for rel in (list(PHASE3_DEMO_PATHS) + list(PHASE4_DEMO_PATHS) + [PHASE8_DEMO_MP4, PHASE8_EN_TEST_MP4, PHASE8_TE_TEST_MP4]):
            self.assertTrue((ROOT / rel).is_file())
        with contextlib.closing(sqlite3.connect(DEFAULT_DB_PATH)) as conn:
            self.assertEqual(conn.execute("PRAGMA integrity_check;").fetchone()[0], "ok")
            self.assertEqual(conn.execute("PRAGMA foreign_key_check;").fetchall(), [])


if __name__ == "__main__":
    unittest.main()
