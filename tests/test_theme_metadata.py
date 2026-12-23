"""Unit tests for Panchatantra visual theme metadata, asset plan, and preservation checkpoint."""

from __future__ import annotations

import hashlib
import json
import unittest
from pathlib import Path

from storytoon.asset_database import EXPECTED_TABLES, ROOT, list_database_tables
from storytoon.asset_repository import AssetRepository
from storytoon.story_repository import StoryRepository

THEME_JSON_PATH = ROOT / "assets" / "themes" / "panchatantra" / "metadata" / "theme.json"
ASSET_PLAN_PATH = ROOT / "assets" / "themes" / "panchatantra" / "metadata" / "asset_plan.json"
STYLE_GUIDE_PATH = ROOT / "docs" / "panchatantra" / "VISUAL_STYLE_GUIDE.md"
CHECKPOINT_PATH = ROOT / "output" / "audit" / "preservation_checkpoint.json"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


class ThemeMetadataTests(unittest.TestCase):
    def test_theme_json_and_style_guide_contain_required_standards(self) -> None:
        self.assertTrue(THEME_JSON_PATH.is_file())
        self.assertTrue(STYLE_GUIDE_PATH.is_file())
        cfg = json.loads(THEME_JSON_PATH.read_text(encoding="utf-8"))

        self.assertEqual(cfg["theme_id"], "panchatantra_enchanted_forest_v1")
        self.assertEqual(cfg["camera_framing"]["resolution"], {"width": 1920, "height": 1080})

        aud = cfg["audience_and_duration_standards"]
        self.assertEqual(aud["minimum_age"], 4)
        self.assertEqual(aud["maximum_age"], 12)
        self.assertEqual(aud["maximum_duration_seconds"], 300)
        self.assertGreaterEqual(aud["target_duration_seconds"], 180)
        self.assertLessEqual(aud["target_duration_seconds"], 270)

        voices = cfg["voice_standards"]
        self.assertTrue(voices["separate_narrator_and_character_voices"])
        self.assertIn("en", voices["narrator_voice_profiles"])
        self.assertIn("te", voices["narrator_voice_profiles"])

    def test_asset_plan_never_marks_uncreated_assets_as_available(self) -> None:
        self.assertTrue(ASSET_PLAN_PATH.is_file())
        plan = json.loads(ASSET_PLAN_PATH.read_text(encoding="utf-8"))
        self.assertEqual(len(plan["target_stories"]), 3)
        for group_key in (
            "required_characters",
            "required_backgrounds",
            "required_props",
            "required_music",
            "required_sound_effects",
        ):
            self.assertGreater(len(plan[group_key]), 0)
            for item in plan[group_key]:
                if item["exists_on_disk"]:
                    self.assertIn(item["status"], ("pending_visual_review", "approved"))
                    self.assertTrue((ROOT / item["asset_path"]).is_file())
                else:
                    self.assertEqual(item["status"], "planned")
                    self.assertFalse(item["exists_on_disk"])

    def test_live_database_initialized_and_original_assets_preserved(self) -> None:
        tables = set(list_database_tables())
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

        repo = AssetRepository()
        theme = repo.get_theme("panchatantra_enchanted_forest_v1")
        self.assertEqual(theme["maximum_duration_seconds"], 300.0)
        stories = StoryRepository().list_stories(theme_id="panchatantra_enchanted_forest_v1")
        seeded_concepts = [s for s in stories if s.get("origin_type") == "original_panchatantra_inspired_draft"]
        self.assertEqual(len(seeded_concepts), 10)
        self.assertTrue(repo.validate_asset_references()["valid"])

        checkpoint = json.loads(CHECKPOINT_PATH.read_text(encoding="utf-8"))
        for char_id, info in checkpoint["characters"].items():
            self.assertEqual(_sha256(ROOT / info["path"]), info["sha256"], f"Modified character SVG: {char_id}")
        for bg_id, info in checkpoint["backgrounds"].items():
            self.assertEqual(_sha256(ROOT / info["path"]), info["sha256"], f"Modified background SVG: {bg_id}")
        for vid in checkpoint["raju_videos"]:
            self.assertTrue((ROOT / vid["path"]).is_file())


if __name__ == "__main__":
    unittest.main()
