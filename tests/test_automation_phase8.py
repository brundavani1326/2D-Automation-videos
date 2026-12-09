"""Automated test suite for StoryToon Automation Phase 8: Generic End-to-End Video Generation Engine."""

from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT
from storytoon.asset_repository import AssetRepository
from storytoon.automation import verify_all_preserved_mp4_checksums
from storytoon.automation.generic_video_renderer import render_master_timeline_to_mp4
from storytoon.automation.phase3_reports import verify_36_preservation_checkpoint
from storytoon.automation.phase4_reports import PHASE3_DEMO_PATHS
from storytoon.automation.phase5_studio_and_reports import (
    PHASE4_DEMO_PATHS,
    write_sample_scripts,
)
from storytoon.automation.phase7_studio_and_reports import write_cached_demo_script
from storytoon.automation.phase8_studio_and_reports import (
    DEMO_MP4_PATH,
    PHASE8_REPORT_JSON,
    PHASE8_REPORT_MD,
    STUDIO_HTML_PATH,
)
from storytoon.automation.render_checkpoint import (
    PHASE7_MANIFEST_PATH,
    partition_timeline_segments,
)
from storytoon.automation.scene_composer import (
    build_generic_stage_html,
    clamp_safe_camera_pan,
    compose_scene_assets_payload,
    evaluate_deterministic_frame,
)
from storytoon.automation.video_export_validator import (
    register_phase8_video_export,
    validate_rendered_mp4_comprehensive,
)
from storytoon.automation.video_generation_pipeline import run_script_to_video_pipeline
from storytoon.automation.video_generation_pipeline import main as pipeline_cli_main


CACHED_TIMELINE_PATH = ROOT / "output" / "automation_phase7" / "cached_real_speech_demo" / "master_timeline.json"
EN_OFFLINE_TIMELINE_PATH = ROOT / "output" / "automation_phase7" / "english_sample_offline" / "master_timeline.json"


class TestPhase8SceneComposerAndDeterminism(unittest.TestCase):
    def test_scene_composition_zero_props_camera_clamp_and_determinism(self) -> None:
        tl = json.loads(CACHED_TIMELINE_PATH.read_text(encoding="utf-8"))
        assets = compose_scene_assets_payload(tl)
        self.assertEqual(
            sorted(assets["characters"].keys()),
            ["chikki_squirrel", "gajju_elephant", "koko_monkey"],
        )
        self.assertEqual(
            sorted(assets["backgrounds"].keys()),
            ["forest_clearing_v2", "forest_pathway_v2"],
        )
        self.assertEqual(assets["props"], {})

        # Deterministic random seeking: identical frame evaluation regardless of call order
        f_a = evaluate_deterministic_frame(tl, 400)
        f_b = evaluate_deterministic_frame(tl, 400)
        self.assertEqual(f_a, f_b)

        # Narrator & listener mouth suppression + active speaker mouth drive
        nar_ev = tl["dialogue_timings"][0]
        f_nar = evaluate_deterministic_frame(tl, nar_ev["start_frame"] + 10)
        self.assertEqual(f_nar["speaker_id"], "narrator")
        for cstate in f_nar["characters"].values():
            self.assertEqual(cstate["viseme"], "closed")
            self.assertFalse(cstate["is_speaking"])

        spk_ev = tl["dialogue_timings"][1]
        f_spk = evaluate_deterministic_frame(tl, spk_ev["start_frame"] + 15)
        self.assertEqual(f_spk["speaker_id"], "chikki_squirrel")
        self.assertFalse(f_spk["characters"]["gajju_elephant"]["is_speaking"])
        self.assertEqual(f_spk["characters"]["gajju_elephant"]["viseme"], "closed")

        # Camera pan clamping prevents viewport edge exposure at zoom=1.0 and zoom>1.0
        self.assertEqual(clamp_safe_camera_pan(1.0, 45.0, -30.0), (1.0, 0.0, 0.0))
        z2, px2, py2 = clamp_safe_camera_pan(1.10, 500.0, 0.0)
        self.assertEqual(z2, 1.1)
        self.assertLessEqual(px2, round(960.0 * (1.1 - 1.0) / 1.1, 3))

        # Generic Chromium stage HTML renders cleanly into a standalone path
        with tempfile.TemporaryDirectory() as tmp:
            html_p = build_generic_stage_html(tl, Path(tmp) / "stage.html")
            html_txt = html_p.read_text(encoding="utf-8")
            self.assertIn("window.__storyRenderFrame", html_txt)
            self.assertIn("forest_pathway_v2", html_txt)


class TestPhase8PipelineGatesAndResume(unittest.TestCase):
    def test_blocking_gates_unsupported_production_and_300s_limit(self) -> None:
        samples = write_sample_scripts()
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)

            # Unsupported actions/backgrounds must block before audio synthesis & rendering
            bad_res = run_script_to_video_pipeline(
                samples["unsupported_json"],
                out_dir=tmp_p / "bad",
                mode="review",
                audio_mode="offline_fixture",
                cache_dir=tmp_p / "bad_c",
            )
            self.assertFalse(bad_res["completed"])
            self.assertEqual(bad_res["state"]["blocked_stage"], "capability_validation")
            self.assertEqual(bad_res["state"]["stages"]["audio_synthesis"]["status"], "pending")
            self.assertEqual(bad_res["state"]["stages"]["scene_rendering"]["status"], "pending")

            # Production mode must block unapproved EN script & assets
            prod_res = run_script_to_video_pipeline(
                samples["en_md"],
                out_dir=tmp_p / "prod",
                mode="production",
                audio_mode="cached_only",
                cache_dir=tmp_p / "prod_c",
            )
            self.assertFalse(prod_res["completed"])
            self.assertEqual(prod_res["state"]["blocked_stage"], "approval_validation")

            # Direct timeline > 300s fails schema validation cleanly without truncation
            tl_over = json.loads(CACHED_TIMELINE_PATH.read_text(encoding="utf-8"))
            tl_over["total_duration_seconds"] = 305.0
            over_res = run_script_to_video_pipeline(
                tl_over,
                out_dir=tmp_p / "over300",
                mode="review",
                dry_run=True,
            )
            self.assertFalse(over_res["completed"])
            self.assertEqual(over_res["state"]["blocked_stage"], "master_timeline")

    def test_render_checkpoint_partition_and_resume_behavior(self) -> None:
        tl = json.loads(EN_OFFLINE_TIMELINE_PATH.read_text(encoding="utf-8"))
        segs = partition_timeline_segments(tl, selected_scenes=["scene_01"], max_frames=12)
        self.assertEqual(len(segs), 1)
        self.assertEqual(segs[0]["frame_count"], 12)

        # Render small 12-frame clip inside workspace-relative tmp dir (required by HTTP root)
        rel_tmp_dir = ROOT / "output" / "automation_phase8" / "_unit_resume_test"
        try:
            mp4_out = rel_tmp_dir / "clip.mp4"
            work_dir = rel_tmp_dir / "work"
            r1 = render_master_timeline_to_mp4(
                tl,
                mp4_out,
                selected_scenes=["scene_01"],
                max_frames=12,
                resume=True,
                workers=1,
                work_dir=work_dir,
            )
            self.assertEqual(r1["newly_rendered_frames"], 12)
            self.assertEqual(r1["skipped_resumed_frames"], 0)
            vchk = validate_rendered_mp4_comprehensive(
                mp4_out,
                tl,
                expected_frames=12,
                expected_duration=12 / 30.0,
            )
            self.assertTrue(vchk["valid"])

            # Resume second call MUST reuse verified checkpointed segment with 0 newly rendered frames!
            r2 = render_master_timeline_to_mp4(
                tl,
                mp4_out,
                selected_scenes=["scene_01"],
                max_frames=12,
                resume=True,
                workers=1,
                work_dir=work_dir,
            )
            self.assertEqual(r2["newly_rendered_frames"], 0)
            self.assertEqual(r2["skipped_resumed_frames"], 12)
        finally:
            import shutil

            if rel_tmp_dir.exists():
                shutil.rmtree(rel_tmp_dir, ignore_errors=True)


class TestPhase8DemoCLIPreservationAndExports(unittest.TestCase):
    def test_cached_demo_mp4_studio_reports_and_preservation(self) -> None:
        tl = json.loads(CACHED_TIMELINE_PATH.read_text(encoding="utf-8"))
        self.assertTrue(DEMO_MP4_PATH.is_file())
        demo_val = validate_rendered_mp4_comprehensive(DEMO_MP4_PATH, tl)
        self.assertTrue(demo_val["valid"])
        self.assertEqual(demo_val["mp4_inspection"]["decoded_frames"], 1036)
        self.assertLessEqual(demo_val["mp4_inspection"]["av_sync_diff_ms"], 50.0)

        # CLI dry-run on EN sample works without invoking browser rendering
        samples = write_sample_scripts()
        with tempfile.TemporaryDirectory() as tmp:
            rc = pipeline_cli_main([
                "generate",
                "--input", str(samples["en_md"]),
                "--mode", "review",
                "--audio-mode", "offline_fixture",
                "--cache-dir", str(Path(tmp) / "c"),
                "--out-dir", str(Path(tmp) / "o"),
                "--dry-run",
            ])
            self.assertEqual(rc, 0)
            st = json.loads((Path(tmp) / "o" / "pipeline_state.json").read_text(encoding="utf-8"))
            self.assertTrue(st["completed"])

        # Automated pipeline must refuse production_approved export self-marking
        with self.assertRaises(PermissionError):
            register_phase8_video_export(
                export_id="illegal_prod_export",
                story_id="forest_morning_and_mango_promise",
                title="Test",
                moral="Test",
                language="en",
                script_checksum="a" * 64,
                timeline_checksum="b" * 64,
                audio_source="cached_only",
                selected_assets={},
                mp4_validation=demo_val,
                render_metrics={"render_wall_seconds": 1.0, "stage_html": "x/y.html"},
                review_mode="production_approved",
            )

        # Verify Review Studio, Audit Reports & Preservation invariants
        self.assertTrue(STUDIO_HTML_PATH.is_file())
        studio_html = STUDIO_HTML_PATH.read_text(encoding="utf-8")
        for tok in ("<video", "generic_cached_speech_demo", "english_sample_test_only", "telugu_sample_test_only"):
            self.assertIn(tok, studio_html)

        self.assertTrue(PHASE8_REPORT_JSON.is_file())
        self.assertTrue(PHASE8_REPORT_MD.is_file())
        self.assertTrue(PHASE7_MANIFEST_PATH.is_file())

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
            deer = conn.execute(
                "SELECT review_status FROM stories WHERE story_id='panchatantra_010_deer_forest';"
            ).fetchone()[0]
            exp_row = conn.execute(
                "SELECT export_status, resolution, fps FROM video_exports WHERE export_id='phase8_generic_cached_speech_demo_en';"
            ).fetchone()
            # Previous 25 exports still intact
            exp_count = conn.execute("SELECT COUNT(*) FROM video_exports;").fetchone()[0]
        self.assertEqual(deer, "concept_draft")
        self.assertIsNotNone(exp_row)
        self.assertEqual((exp_row[0], exp_row[1], exp_row[2]), ("validated", "1920x1080", 30))
        self.assertGreaterEqual(exp_count, 26)


if __name__ == "__main__":
    unittest.main()
