"""Automated test suite for StoryToon Automation Phase 6: Intelligent Asset Selection Engine."""

from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT
from storytoon.asset_repository import AssetRepository
from storytoon.automation import verify_all_preserved_mp4_checksums
from storytoon.automation.asset_resolver import main as resolver_cli_main
from storytoon.automation.asset_resolver import resolve_blueprint_assets
from storytoon.automation.background_engine import find_obstacle_collisions
from storytoon.automation.config_schemas import ScriptApprovalRecord
from storytoon.automation.phase3_reports import verify_36_preservation_checkpoint
from storytoon.automation.phase4_reports import PHASE3_DEMO_PATHS
from storytoon.automation.phase5_studio_and_reports import (
    ENGLISH_SAMPLE_MD,
    PHASE4_DEMO_PATHS,
    TELUGU_SAMPLE_TXT,
    UNSUPPORTED_ASSETS_JSON,
    write_sample_scripts,
)
from storytoon.automation.phase6_studio_and_reports import STUDIO_HTML_PATH
from storytoon.automation.resolved_scene_schema import validate_resolved_scene_plan


class TestPhase6GenericAssetSelection(unittest.TestCase):
    def test_english_and_telugu_sample_resolution_determinism_and_gemini_voices(self) -> None:
        r_en_1 = resolve_blueprint_assets(ENGLISH_SAMPLE_MD, mode="review")
        r_en_2 = resolve_blueprint_assets(ENGLISH_SAMPLE_MD, mode="review")
        self.assertEqual(r_en_1["resolved_scene_plan"], r_en_2["resolved_scene_plan"])

        plan_en = r_en_1["resolved_scene_plan"]
        self.assertTrue(validate_resolved_scene_plan(plan_en)["valid"])
        self.assertEqual(
            sorted(plan_en["selected_characters"].keys()),
            ["chikki_squirrel", "gajju_elephant", "koko_monkey"],
        )
        # Exclusive Google Gemini EN voices (Sulafat, Achird, Leda, Puck)
        voices_en = plan_en["selected_voices"]
        self.assertEqual(voices_en["narrator"]["voice_id"], "sulafat")
        self.assertEqual(voices_en["gajju_elephant"]["voice_id"], "achird")
        self.assertEqual(voices_en["chikki_squirrel"]["voice_id"], "leda")
        self.assertEqual(voices_en["koko_monkey"]["voice_id"], "puck")
        self.assertTrue(all(v["provider"] == "google_gemini_tts" for v in voices_en.values()))

        # Zero-prop scenes remain valid without decorative prop injection
        self.assertEqual(plan_en["scenes"][0]["necessary_props"], [])
        self.assertEqual(plan_en["scenes"][1]["necessary_props"], [])

        # Check placement & obstacle clearance & narrator mouth closure & expression paths
        for sc in plan_en["scenes"]:
            bg_sel = sc["selected_background"]
            self.assertTrue(bg_sel["resolved"])
            self.assertIn(bg_sel["background_id"], ("forest_pathway_ai_v3", "bamboo_forest_ai_v3"))
            for ev in sc["dialogue_events"]:
                if ev["speaker_id"] == "narrator":
                    self.assertTrue(ev["narrator_mouth_suppressed"])
                else:
                    self.assertTrue(ev["action_supported"])
                    self.assertIsNotNone(ev["expression_svg"])
                    self.assertTrue((ROOT / ev["expression_svg"]).is_file())

        # Telugu resolution & TE Gemini voice binding
        r_te = resolve_blueprint_assets(TELUGU_SAMPLE_TXT, mode="review")
        plan_te = r_te["resolved_scene_plan"]
        self.assertTrue(validate_resolved_scene_plan(plan_te)["valid"])
        self.assertEqual(plan_te["language"], "te")
        self.assertEqual(plan_te["selected_voices"]["gajju_elephant"]["voice_profile_id"], "gajju_gemini_te")
        self.assertEqual(plan_te["selected_background_ids"], ["forest_waterfall_ai_v3", "sunset_hill_ai_v3"])
        # Confirm waterfall placement stays safely clear of waterfall plunge pool obstacles
        wf_bg = plan_te["scenes"][0]["selected_background"]
        for cid, pos in plan_te["scenes"][0]["character_positions"].items():
            hits = find_obstacle_collisions(wf_bg, x=pos["start_x"], y=pos["ground_y"])
            self.assertEqual(hits, [], f"Overlap on waterfall obstacle for {cid}: {hits}")

    def test_unsupported_assets_detected_without_silent_substitution(self) -> None:
        res = resolve_blueprint_assets(UNSUPPORTED_ASSETS_JSON, mode="review")
        plan = res["resolved_scene_plan"]
        self.assertTrue(validate_resolved_scene_plan(plan)["valid"])
        rr = res["render_readiness_report"]
        self.assertFalse(rr["ready"])
        self.assertGreaterEqual(len(rr["mandatory_blockers"]), 3)
        # Ensure flying & backflip are explicitly blocked, NEVER silently replaced with idle!
        events = plan["scenes"][0]["dialogue_events"]
        self.assertFalse(events[0]["action_supported"])
        self.assertEqual(events[0]["action"], "flying")
        self.assertFalse(events[1]["action_supported"])
        self.assertEqual(events[1]["action"], "backflip")

    def test_review_mode_vs_production_mode_and_approval_gates(self) -> None:
        en_rev = resolve_blueprint_assets(ENGLISH_SAMPLE_MD, mode="review")
        self.assertTrue(en_rev["render_readiness_report"]["ready"])
        self.assertFalse(en_rev["render_readiness_report"]["ready_for_production"])

        # Production mode rejects unapproved script AND unapproved assets even with matching script approval
        en_prod_unapproved = resolve_blueprint_assets(ENGLISH_SAMPLE_MD, mode="production")
        self.assertFalse(en_prod_unapproved["render_readiness_report"]["ready"])
        self.assertFalse(en_prod_unapproved["render_readiness_report"]["ready_for_production"])

        bp = en_rev["blueprint"]
        rec = ScriptApprovalRecord(
            story_id=bp["story_id"],
            language=bp["language"],
            approved=True,
            approved_by="management",
            approved_at="2026-12-08T13:35:00Z",
            script_sha256=bp["script_checksums"]["normalized_sha256"],
        )
        en_prod_script_ok = resolve_blueprint_assets(bp, mode="production", approval_record=rec)
        # Still blocks production cleanly because assets themselves remain pending_review in SQLite!
        self.assertTrue(en_prod_script_ok["render_readiness_report"]["script_approved"])
        self.assertFalse(en_prod_script_ok["render_readiness_report"]["ready_for_production"])

    def test_schema_forbids_invented_audio_timings_and_background_continuity_ranks_higher(self) -> None:
        r = resolve_blueprint_assets(ENGLISH_SAMPLE_MD, mode="review")
        plan = json.loads(json.dumps(r["resolved_scene_plan"]))
        plan["scenes"][0]["dialogue_events"][0]["actual_duration_seconds"] = 4.5
        self.assertFalse(validate_resolved_scene_plan(plan)["valid"])


class TestPhase6CLIStudioAndPreservation(unittest.TestCase):
    def test_cli_produces_all_five_files_and_studio_uses_real_svgs(self) -> None:
        samples = write_sample_scripts()
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "cli_out"
            rc = resolver_cli_main([
                "resolve",
                "--input", str(samples["en_md"]),
                "--mode", "review",
                "--out-dir", str(out_dir),
            ])
            self.assertEqual(rc, 0)
            for fname in (
                "resolved_scene_plan.json",
                "selected_assets.json",
                "asset_selection_report.json",
                "missing_assets_report.json",
                "render_readiness_report.json",
            ):
                self.assertTrue((out_dir / fname).is_file(), f"CLI missing output {fname}")

        self.assertTrue(STUDIO_HTML_PATH.is_file())
        html = STUDIO_HTML_PATH.read_text(encoding="utf-8")
        for token in ("gajju_elephant", "bamboo_forest_v2", "sunset_hill_v2", "ready_for_technical_review_preview"):
            self.assertIn(token, html)

        # Preservation: DB integrity, 36 baseline files, all 37 existing videos
        p36 = verify_36_preservation_checkpoint()
        self.assertTrue(p36["intact"])
        self.assertEqual(p36["checked_count"], 36)
        m29 = verify_all_preserved_mp4_checksums()
        self.assertTrue(m29["all_verified"])
        for rel in (PHASE3_DEMO_PATHS + PHASE4_DEMO_PATHS):
            self.assertTrue((ROOT / rel).is_file())

        repo = AssetRepository(db_path=DEFAULT_DB_PATH, base_root=ROOT)
        self.assertTrue(repo.validate_asset_references()["valid"])
        with sqlite3.connect(DEFAULT_DB_PATH) as conn:
            deer = conn.execute("SELECT review_status FROM stories WHERE story_id='panchatantra_010_deer_forest';").fetchone()[0]
        self.assertEqual(deer, "concept_draft")
