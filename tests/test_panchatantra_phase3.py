"""Comprehensive automated unit & integration tests for Panchatantra Phase 3."""

from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from storytoon.asset_database import DEFAULT_DB_PATH, EXPECTED_TABLES
from storytoon.panchatantra_asset_selector import select_assets_for_context
from storytoon.panchatantra_db_resolver import (
    detect_missing_assets_report,
    resolve_story_assets_from_db,
    set_asset_approval_status,
)
from storytoon.panchatantra_duration_estimator import (
    DurationLimitExceededError,
    estimate_story_durations,
)
from storytoon.panchatantra_scene_schema import (
    ScenePlanValidationError,
    build_example_scene_plan_fixture,
    validate_panchatantra_scene_plan,
)
from storytoon.panchatantra_story_builder import write_story_files_and_register
from storytoon.panchatantra_story_planner import compile_story_scene_plan
from storytoon.story_repository import DuplicateStoryError, StoryRepository

ROOT_DIR = Path(__file__).resolve().parent.parent
STORY_DIR = ROOT_DIR / "stories" / "panchatantra" / "the_elephant_who_forgot_his_strength"
PLAN_DIR = ROOT_DIR / "output" / "panchatantra" / "the_elephant_who_forgot_his_strength"
STUDIO_PATH = ROOT_DIR / "assets" / "themes" / "panchatantra" / "previews" / "story_planning_studio.html"


class PanchatantraPhase3Tests(unittest.TestCase):
    def test_01_story_files_and_bilingual_parity(self) -> None:
        required = (
            "story_en.txt",
            "story_te.txt",
            "story_en.json",
            "story_te.json",
            "story_metadata.json",
            "storyboard.md",
        )
        for name in required:
            self.assertTrue((STORY_DIR / name).is_file(), f"Missing {name}")

        en_doc = json.loads((STORY_DIR / "story_en.json").read_text(encoding="utf-8"))
        te_doc = json.loads((STORY_DIR / "story_te.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(en_doc["scene_count"], 8)
        self.assertLessEqual(en_doc["scene_count"], 12)
        self.assertEqual(en_doc["scene_count"], te_doc["scene_count"])
        self.assertGreaterEqual(en_doc["word_count"], 300)
        self.assertLessEqual(en_doc["word_count"], 450)
        self.assertGreater(te_doc["word_count"], 200)

        # Ensure all 8 emotions appear naturally across scenes
        emotions_used = {
            dl["emotion"]
            for sc in en_doc["scenes"]
            for dl in sc["dialogue"]
        }
        self.assertEqual(
            emotions_used,
            {"neutral", "happy", "excited", "sad", "angry", "surprised", "scared", "curious"},
        )

    def test_02_duplicate_detection_title_and_checksum(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_db = Path(tmp) / "dup_test.db"
            # Initialize and seed minimal theme row first
            from storytoon.asset_database import initialize_database
            from storytoon.asset_repository import AssetRepository

            initialize_database(tmp_db)
            AssetRepository(tmp_db).register_theme(theme_id="panchatantra_enchanted_forest_v1", theme_name="Test Theme")
            srepo = StoryRepository(tmp_db)
            srepo.register_story(
                story_id="orig_01",
                title="The Elephant Who Forgot His Strength",
                moral="Kindness wins.",
                theme_id="panchatantra_enchanted_forest_v1",
                original_script="Once upon a time Gajju helped Chikki.",
            )
            with self.assertRaises(DuplicateStoryError):
                srepo.register_story(
                    story_id="dup_01",
                    title="the   elephant who forgot his strength!",
                    moral="Different moral.",
                    theme_id="panchatantra_enchanted_forest_v1",
                    original_script="Different script.",
                )
            with self.assertRaises(DuplicateStoryError):
                srepo.register_story(
                    story_id="dup_02",
                    title="Another Totally Different Title",
                    moral="Same script.",
                    theme_id="panchatantra_enchanted_forest_v1",
                    original_script="  Once upon a time   Gajju helped Chikki.  ",
                )

    def test_03_scene_schema_validation_and_fixture(self) -> None:
        fixture = build_example_scene_plan_fixture()
        self.assertEqual(validate_panchatantra_scene_plan(fixture), [])

        bad = json.loads(json.dumps(fixture))
        bad["scenes"][0]["dialogue_sequence"][0]["emotion"] = "furious_nonexistent"
        with self.assertRaises(ScenePlanValidationError):
            validate_panchatantra_scene_plan(bad)

    def test_04_duration_estimation_and_300s_hard_limit(self) -> None:
        en_doc = json.loads((STORY_DIR / "story_en.json").read_text(encoding="utf-8"))
        te_doc = json.loads((STORY_DIR / "story_te.json").read_text(encoding="utf-8"))
        est_en = estimate_story_durations(en_doc["scenes"], language="en")
        est_te = estimate_story_durations(te_doc["scenes"], language="te")

        self.assertGreaterEqual(est_en["total_estimated_seconds"], 180.0)
        self.assertLessEqual(est_en["total_estimated_seconds"], 270.0)
        self.assertGreaterEqual(est_te["total_estimated_seconds"], 180.0)
        self.assertLessEqual(est_te["total_estimated_seconds"], 270.0)
        self.assertEqual(est_en["duration_basis"], "pre_synthesis_estimated_not_actual_tts")

        bloated = [dict(sc, scene_number=idx + 1, scene_id=f"s_{idx}") for idx, sc in enumerate(en_doc["scenes"] * 2)]
        with self.assertRaises(DurationLimitExceededError):
            estimate_story_durations(bloated, language="en")

    def test_05_db_resolution_overrides_missing_detection_and_approval_gate(self) -> None:
        en_doc = json.loads((STORY_DIR / "story_en.json").read_text(encoding="utf-8"))

        # Preview mode resolves existing pending assets with warnings and zero missing mandatory assets
        res_preview = resolve_story_assets_from_db(en_doc["scenes"], production_mode=False)
        self.assertTrue(res_preview["all_mandatory_assets_available"])
        self.assertGreater(len(res_preview["warnings"]), 0)

        # Strict production gate blocks unapproved assets without bypassing
        res_prod = resolve_story_assets_from_db(en_doc["scenes"], production_mode=True)
        self.assertFalse(res_prod["all_mandatory_assets_available"])
        self.assertGreater(len(res_prod["missing_mandatory_assets"]), 0)

        # Manual override works deterministically
        res_ov = resolve_story_assets_from_db(
            en_doc["scenes"][:1],
            production_mode=False,
            overrides={"scene_01": {"music_track": "gentle_sadness", "ambience": "flowing_river"}},
        )
        self.assertEqual(res_ov["scenes"][0]["music_track"], "gentle_sadness")
        self.assertEqual(res_ov["scenes"][0]["ambience_track"], "flowing_river")

        # Missing nonexistent asset is detected cleanly with alternative suggestion
        fake_scene = [dict(en_doc["scenes"][0], background_id="crystal_palace_moon", props=[{"prop_id": "magic_flying_carpet", "state": "normal"}])]
        res_missing = resolve_story_assets_from_db(fake_scene, production_mode=False)
        report = detect_missing_assets_report(res_missing)
        self.assertTrue(report["additional_mandatory_assets_required"])
        self.assertGreaterEqual(report["missing_mandatory_count"], 2)

    def test_06_explicit_approval_workflow_isolated_temp_db(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            import shutil

            tmp_db = Path(tmp) / "approval.db"
            shutil.copy2(DEFAULT_DB_PATH, tmp_db)
            out = set_asset_approval_status(
                asset_type="prop",
                asset_id="watering_pot",
                status="needs_refinement",
                reviewer="qa_tester",
                notes="Check spout tilt angle",
                db_path=tmp_db,
            )
            self.assertEqual(out["workflow_status"], "needs_refinement")
            self.assertEqual(out["db_status"], "draft")
            conn = sqlite3.connect(tmp_db)
            try:
                st = conn.execute("SELECT approval_status FROM props WHERE prop_id='watering_pot'").fetchone()[0]
                self.assertEqual(st, "draft")
            finally:
                conn.close()

    def test_07_saved_plans_storyboards_db_and_studio_html(self) -> None:
        for fname in (
            "scene_plan_en.json",
            "scene_plan_te.json",
            "resolved_assets_en.json",
            "resolved_assets_te.json",
            "missing_assets_report.json",
            "required_asset_approval_checklist.json",
            "duration_estimates.json",
            "storyboard_contact_sheet.png",
        ):
            self.assertTrue((PLAN_DIR / fname).is_file(), f"Missing output {fname}")

        plan_en = json.loads((PLAN_DIR / "scene_plan_en.json").read_text(encoding="utf-8"))
        plan_te = json.loads((PLAN_DIR / "scene_plan_te.json").read_text(encoding="utf-8"))
        self.assertEqual(validate_panchatantra_scene_plan(plan_en), [])
        self.assertEqual(validate_panchatantra_scene_plan(plan_te), [])
        self.assertEqual(plan_en["placement_validation_issues"], [])
        self.assertEqual(plan_te["placement_validation_issues"], [])

        # Confirm every scene has a 1920x1080 storyboard PNG
        for sc in plan_en["scenes"]:
            sb_png = PLAN_DIR / "storyboard" / f"{sc['scene_id']}.png"
            self.assertTrue(sb_png.is_file(), f"Missing storyboard {sb_png}")

        # Verify DB persistence without breaking 16 schema tables or auto-approving assets
        conn = sqlite3.connect(DEFAULT_DB_PATH)
        try:
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name != 'sqlite_sequence'").fetchall()}
            self.assertTrue(set(EXPECTED_TABLES).issubset(tables))
            self.assertTrue(
                (tables - set(EXPECTED_TABLES)).issubset(
                    {
                        "schema_migrations",
                        "story_blueprints",
                        "generation_jobs",
                        "generation_job_events",
                        "gemini_quota_limits",
                        "gemini_api_request_ledger",
                        "gemini_model_daily_state",
                        "generation_job_quota_state",
                    }
                )
            )
            proj_cnt = conn.execute(
                "SELECT COUNT(*) FROM projects WHERE story_id='panchatantra_001_elephant_strength'"
            ).fetchone()[0]
            self.assertEqual(proj_cnt, 2)
            scene_cnt = conn.execute(
                "SELECT COUNT(*) FROM scenes WHERE project_id='panchatantra_001_elephant_strength_en_phase3'"
            ).fetchone()[0]
            self.assertEqual(scene_cnt, 10)
            # Confirm characters & props remain unapproved
            approved_props = conn.execute(
                "SELECT COUNT(*) FROM props WHERE theme_id='panchatantra_enchanted_forest_v1' AND approval_status='approved'"
            ).fetchone()[0]
            self.assertEqual(approved_props, 0)
        finally:
            conn.close()

        # Verify planning studio HTML paths
        self.assertTrue(STUDIO_PATH.is_file())
        studio_txt = STUDIO_PATH.read_text(encoding="utf-8")
        self.assertIn("story_planning_studio", studio_txt.lower().replace("story planning studio", "story_planning_studio"))
        self.assertIn("storyboard/scene_01.png", studio_txt)
        self.assertIn("Export Modified Plan JSON", studio_txt)


if __name__ == "__main__":
    unittest.main()
