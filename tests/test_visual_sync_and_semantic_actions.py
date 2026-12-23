"""Tests for semantic action mapping, background relevance auditing, & synchronized timeline playback."""

from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT
from storytoon.automation.asset_resolver import resolve_blueprint_assets
from storytoon.automation.background_relevance import (
    audit_story_backgrounds_relevance,
    inspect_actual_background_features,
)
from storytoon.automation.master_timeline_builder import build_master_timeline_bundle
from storytoon.automation.production_preflight import run_production_preflight
from storytoon.backend.config import BackendSettings
from storytoon.backend.services.generation_worker import SingleGenerationWorker
from storytoon.automation.scene_planner import plan_story_from_script
from storytoon.automation.semantic_action_mapper import (
    UNREPRESENTABLE_VISUAL_REQUIREMENTS,
    resolve_semantic_action,
)
from storytoon.automation.audio_validation import validate_master_timeline_integrity


class TestVisualSyncAndSemanticActions(unittest.TestCase):
    def test_01_semantic_mapper_separates_intent_and_never_fakes_physical_actions(self) -> None:
        m_talk = resolve_semantic_action("gajju_elephant", "explaining_calmly")
        self.assertTrue(m_talk["supported"])
        self.assertEqual(m_talk["mapping_type"], "semantic_mapped")
        self.assertEqual(m_talk["semantic_action"], "explaining_calmly")
        self.assertEqual(m_talk["executable_action"], "talking")
        self.assertEqual(m_talk["gesture"], "calm")

        m_turn = resolve_semantic_action("koko_monkey", "looking_at_gajju")
        self.assertTrue(m_turn["supported"])
        self.assertEqual(m_turn["executable_action"], "turning")
        self.assertEqual(m_turn["target_partner_id"], "gajju_elephant")

        m_water = resolve_semantic_action("koko_monkey", "watching_waterfall")
        self.assertTrue(m_water["supported"])
        self.assertEqual(m_water["executable_action"], "reacting")
        self.assertEqual(m_water["look_target_landmark"], "waterfall")

        # Every unrepresentable physical limb/prop/dust interaction MUST remain blocked
        for blocked_act in (
            "pointing_toward_river",
            "pointing_at_rocks",
            "raising_hand",
            "showing_tail",
            "stepping_on_stone",
            "stepping_over_twig",
            "brushing_off_dust",
        ):
            self.assertIn(blocked_act, UNREPRESENTABLE_VISUAL_REQUIREMENTS)
            res = resolve_semantic_action("koko_monkey", blocked_act)
            self.assertFalse(res["supported"], f"{blocked_act} must remain unsupported")
            self.assertEqual(res["mapping_type"], "unrepresentable_requirement")
            self.assertTrue(bool(res.get("suggested_supported_action")))

    def test_02_background_relevance_inspects_actual_svg_features(self) -> None:
        rep = audit_story_backgrounds_relevance(
            [
                "forest_pathway_v2",
                "peaceful_riverbank_v2",
                "forest_waterfall_v2",
                "bamboo_forest_v2",
                "sunset_hill_v2",
            ]
        )
        self.assertEqual(rep["backgrounds_checked"], 5)
        self.assertFalse(rep["magnific_ai_artwork_present"])
        by_id = {x["background_id"]: x for x in rep["items"]}
        self.assertEqual(by_id["forest_pathway_v2"]["asset_format"], "programmatic_layered_svg")
        self.assertTrue(any("walking path" in d.lower() for d in by_id["bamboo_forest_v2"]["missing_visual_details"]))
        self.assertTrue(any("golden ribbon river" in d.lower() for d in by_id["sunset_hill_v2"]["missing_visual_details"]))
        self.assertTrue(inspect_actual_background_features("forest_waterfall_v2")["replacement_recommended"])

    def test_03_per_turn_walking_turning_gestures_and_camera_sync_timeline(self) -> None:
        script = (
            "# Sync Check Story\n"
            "Moral: Patience brings joy.\n\n"
            "## Scene 1: Waterfall Trail\n"
            "[Background: forest_waterfall_v2]\n"
            "Narrator: Three friends arrive near the forest waterfall.\n"
            "Koko (excited, watching_waterfall): Look at that bright cascade!\n"
            "Gajju (happy, explaining_calmly): The water flows calmly around every boulder.\n"
            "Koko (happy, following_gajju): Let us walk smoothly along the clearing!\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "sync_tl"
            cache_dir = Path(tmp) / "cache"
            bundle = build_master_timeline_bundle(
                script,
                plan_mode="review",
                audio_mode="offline_fixture",
                cache_dir=cache_dir,
                out_dir=out_dir,
                api_authorized=False,
            )
            self.assertTrue(bundle["completed"])
            tl = bundle["master_timeline"]
            val = validate_master_timeline_integrity(tl)
            self.assertTrue(val["valid"], val["issues"])

            frames = tl["frames"]
            # Narrator frames must have all mouths closed
            narr_frames = [f for f in frames if f["speaker_id"] == "narrator"]
            self.assertTrue(narr_frames)
            for nf in narr_frames:
                for c in nf["characters"].values():
                    self.assertEqual(c["viseme"], "closed")
                    self.assertFalse(c["is_speaking"])

            # Verify following_gajju beat produces genuine non-zero walking velocity on Koko during that turn
            t_walk = next(e for e in tl["dialogue_timings"] if e["turn_id"] == "s1_t4")
            walk_frames = [
                f for f in frames
                if t_walk["start_frame"] <= f["frame"] < t_walk["end_frame"]
                and f["characters"]["koko_monkey"]["state"] == "walking"
            ]
            self.assertTrue(len(walk_frames) > 0, "Expected turn-synchronized walking frames on following_gajju")

            # Verify explaining_calmly beat executes talking cleanly without carrying earlier state into next turn
            t_exp = next(e for e in tl["dialogue_timings"] if e["turn_id"] == "s1_t3")
            # Start after frame quantization boundary (+1 frame) to verify interior turn state cleanly
            exp_frames = [f for f in frames if (t_exp["start_frame"] + 1) <= f["frame"] < t_exp["end_frame"]]
            gajju_states = {f["characters"]["gajju_elephant"]["state"] for f in exp_frames}
            self.assertIn("talking", gajju_states)
            self.assertTrue(gajju_states.issubset({"turning", "talking"}))
            self.assertEqual(exp_frames[-1]["characters"]["gajju_elephant"]["state"], "talking")

            # Verify camera pan/zoom responds cleanly without static 1.0 across entire scene
            pans = {round(float(f["camera"]["pan_x"]), 2) for f in frames}
            self.assertGreater(len(pans), 1)

    def test_04_river_v3_repaired_script_reuses_all_31_cached_clips_zero_api_calls(self) -> None:
        with sqlite3.connect(DEFAULT_DB_PATH) as conn:
            conn.row_factory = sqlite3.Row
            s2 = conn.execute(
                "SELECT original_script FROM stories WHERE story_id='river_never_complained_te_video02';"
            ).fetchone()
            s3 = conn.execute(
                "SELECT original_script, story_version, review_status FROM stories WHERE story_id='river_never_complained_te_video03';"
            ).fetchone()
            orig_job = conn.execute(
                "SELECT status, video_export_id, output_file_path FROM generation_jobs WHERE job_id='job_23d3d56744fd';"
            ).fetchone()

        self.assertIsNotNone(s2)
        self.assertIsNotNone(s3)
        self.assertIsNotNone(orig_job)
        self.assertEqual(orig_job["status"], "completed")
        self.assertEqual(s3["review_status"], "script_draft")

        bp2 = plan_story_from_script(s2["original_script"], language="te", db_path=DEFAULT_DB_PATH)
        bp3 = plan_story_from_script(s3["original_script"], language="te", db_path=DEFAULT_DB_PATH)
        self.assertEqual(len(bp3["scenes"]), 5)
        turns2 = [t for sc in bp2["scenes"] for t in sc["turns"]]
        turns3 = [t for sc in bp3["scenes"] for t in sc["turns"]]
        self.assertEqual(len(turns3), 31)
        # All 31 Telugu spoken lines & emotions remain verbatim preserved
        self.assertEqual([(t["speaker_id"], t["emotion"], t["text"]) for t in turns2],
                         [(t["speaker_id"], t["emotion"], t["text"]) for t in turns3])
        self.assertEqual(bp3["capability_report"]["unsupported_actions"], [])
        self.assertGreaterEqual(len(bp3["capability_report"]["semantic_action_mappings"]), 15)

        pf = SingleGenerationWorker(settings=BackendSettings(db_path=DEFAULT_DB_PATH)).run_preflight(
            story_id="river_never_complained_te_video03",
            language="te",
            mode="review",
            audio_mode="cached_only",
            api_authorized=False,
        )
        self.assertTrue(pf["ready_to_generate"])
        self.assertEqual(pf["audio_cache_coverage"]["cached_hits"], 31)
        self.assertEqual(pf["audio_cache_coverage"]["cache_misses"], 0)
        self.assertEqual(pf["blockers"], [])
        self.assertFalse(pf["missing_assets_report"]["has_missing_assets"])
        self.assertEqual(pf["missing_assets_report"]["unsupported_actions"], [])


if __name__ == "__main__":
    unittest.main()
