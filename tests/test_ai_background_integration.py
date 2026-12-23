"""Regression tests for AI raster background registration, resolver selection, placement & cached preflight."""

from __future__ import annotations

import contextlib
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT
from storytoon.automation.asset_resolver import resolve_blueprint_assets
from storytoon.automation.asset_scoring import canonicalize_environment_type
from storytoon.automation.background_engine import find_obstacle_collisions
from storytoon.automation.background_relevance import (
    audit_story_backgrounds_relevance,
    inspect_actual_background_features,
)
from storytoon.automation.raster_background_registry import (
    PANCHATANTRA_AI_V3_BACKGROUND_SPECS,
    canonicalize_location_type,
    register_ai_raster_backgrounds,
    validate_raster_background_image,
)
from storytoon.backend.config import BackendSettings
from storytoon.backend.services.generation_worker import SingleGenerationWorker


class TestAIBackgroundIntegration(unittest.TestCase):
    def test_01_five_ai_backgrounds_registered_valid_pending_review_and_truthful_provenance(self) -> None:
        with contextlib.closing(sqlite3.connect(DEFAULT_DB_PATH)) as conn:
            conn.row_factory = sqlite3.Row
            self.assertEqual(conn.execute("PRAGMA integrity_check;").fetchone()[0], "ok")
            self.assertEqual(conn.execute("PRAGMA foreign_key_check;").fetchall(), [])
            rows = {
                r["background_id"]: dict(r)
                for r in conn.execute("SELECT * FROM backgrounds ORDER BY background_id;").fetchall()
            }
            approved_cnt = conn.execute(
                "SELECT COUNT(*) FROM backgrounds WHERE approval_status = 'approved';"
            ).fetchone()[0]

        self.assertEqual(approved_cnt, 0)
        self.assertGreaterEqual(len(rows), 15)

        # Previous v1 and v2 SVG assets remain preserved
        for old_bid in (
            "enchanted_forest_clearing",
            "forest_riverbank",
            "forest_pathway",
            "forest_pathway_v2",
            "peaceful_riverbank_v2",
            "forest_waterfall_v2",
            "bamboo_forest_v2",
            "sunset_hill_v2",
        ):
            self.assertIn(old_bid, rows)
            self.assertTrue(str(rows[old_bid]["asset_path"]).endswith(".svg"))

        # Five newly registered Full HD AI raster assets
        for spec in PANCHATANTRA_AI_V3_BACKGROUND_SPECS:
            bid = spec["background_id"]
            self.assertIn(bid, rows)
            r = rows[bid]
            self.assertEqual(r["approval_status"], "pending_review")
            self.assertEqual(int(r["version"]), 3)
            self.assertEqual(int(r["width"]), 1920)
            self.assertEqual(int(r["height"]), 1080)
            self.assertEqual(int(r["ground_alignment_y"]), int(spec["ground_alignment_y"]))
            self.assertEqual(r["location_type"], canonicalize_location_type(spec["location_type"]))
            self.assertIn("image-generator", str(r["source_attribution"]).lower())
            self.assertNotIn("magnific_ai", str(r["source_attribution"]).lower())

            img_info = validate_raster_background_image(ROOT / r["asset_path"])
            self.assertEqual(img_info["checksum_sha256"], r["checksum_sha256"])

            rel = inspect_actual_background_features(bid)
            self.assertTrue(rel["is_ai_generated_raster"])
            self.assertFalse(rel["is_magnific_ai_artwork"])
            self.assertEqual(rel["missing_visual_details"], [])
            self.assertFalse(rel["replacement_recommended"])

        # Canonical taxonomy alias check
        self.assertEqual(canonicalize_location_type("peaceful_riverbank", db_path=DEFAULT_DB_PATH), "riverbank")
        self.assertEqual(canonicalize_environment_type("peaceful_riverbank"), "riverbank")

    def test_02_idempotent_registration_blocks_duplicates_and_preserves_version(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_copy = Path(tmp) / "dup_check.db"
            db_copy.write_bytes(DEFAULT_DB_PATH.read_bytes())
            res = register_ai_raster_backgrounds(db_path=db_copy, rebuild_registry_json=False)
            self.assertEqual(res["registered_count"], 5)
            self.assertEqual(res["approved_backgrounds_in_db"], 0)
            with contextlib.closing(sqlite3.connect(db_copy)) as conn:
                cnt = conn.execute(
                    "SELECT COUNT(*) FROM backgrounds WHERE background_id LIKE '%_ai_v3';"
                ).fetchone()[0]
            self.assertEqual(cnt, 5)

    def test_03_river_v3_selects_all_five_ai_backgrounds_and_keeps_production_blocked(self) -> None:
        worker = SingleGenerationWorker(settings=BackendSettings(db_path=DEFAULT_DB_PATH))
        pf_rev = worker.run_preflight(
            story_id="river_never_complained_te_video03",
            language="te",
            mode="review",
            audio_mode="cached_only",
            api_authorized=False,
        )
        self.assertTrue(pf_rev["ready_to_generate"])
        self.assertEqual(pf_rev["dialogue_turns_count"], 31)
        self.assertEqual(pf_rev["audio_cache_coverage"]["cached_hits"], 31)
        self.assertEqual(pf_rev["audio_cache_coverage"]["cache_misses"], 0)
        self.assertEqual(pf_rev["missing_assets_report"]["unsupported_actions"], [])
        self.assertFalse(pf_rev["missing_assets_report"]["has_missing_assets"])
        self.assertEqual(
            list(pf_rev["selected_assets"]["backgrounds"].keys()),
            [
                "forest_pathway_ai_v3",
                "peaceful_riverbank_ai_v3",
                "forest_waterfall_ai_v3",
                "bamboo_forest_ai_v3",
                "sunset_hill_ai_v3",
            ],
        )

        # Production mode strictly remains blocked because assets and script are not yet human-approved
        pf_prod = worker.run_preflight(
            story_id="river_never_complained_te_video03",
            language="te",
            mode="production",
            audio_mode="cached_only",
            api_authorized=False,
        )
        self.assertFalse(pf_prod["ready_to_generate"])
        self.assertEqual(pf_prod["blocked_status"], "pending_human_approval")

    def test_04_character_placement_and_waterfall_landmark_clearance(self) -> None:
        with contextlib.closing(sqlite3.connect(DEFAULT_DB_PATH)) as conn:
            script = conn.execute(
                "SELECT original_script FROM stories WHERE story_id = 'river_never_complained_te_video03';"
            ).fetchone()[0]
        resolved = resolve_blueprint_assets(script, mode="review", db_path=DEFAULT_DB_PATH, base_root=ROOT)
        plan = resolved["resolved_scene_plan"]
        self.assertEqual(len(plan["scenes"]), 5)

        for sc in plan["scenes"]:
            bg = sc["selected_background"]
            self.assertEqual(bg["asset_format"], "raster")
            wa = bg["walkable_area"]
            for cid, pos in sc["character_positions"].items():
                gx = float(pos["start_x"])
                gy = float(pos["ground_y"])
                self.assertGreaterEqual(gx, float(wa["x_min"]) - 1e-3)
                self.assertLessEqual(gx, float(wa["x_max"]) + 1e-3)
                self.assertGreaterEqual(gy, float(wa["y_min"]) - 1e-3)
                self.assertLessEqual(gy, float(wa["y_max"]) + 1e-3)
                self.assertEqual(find_obstacle_collisions(bg, x=gx, y=gy), [])

        # In Scene 3 (Forest Waterfall), Gajju stands on the left so the right-side cascade stays clear
        sc3_pos = plan["scenes"][2]["character_positions"]
        self.assertLess(float(sc3_pos["gajju_elephant"]["start_x"]), float(sc3_pos["chikki_squirrel"]["start_x"]))
        self.assertLess(float(sc3_pos["gajju_elephant"]["start_x"]), 700.0)

        rel_rep = audit_story_backgrounds_relevance(plan["selected_background_ids"])
        self.assertEqual(rel_rep["backgrounds_needing_replacement"], 0)
        self.assertEqual(rel_rep["total_missing_visual_details"], 0)


if __name__ == "__main__":
    unittest.main()
