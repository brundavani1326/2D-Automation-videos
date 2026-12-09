"""Regression and verification tests for Panchatantra Phase 5 Final Video Export."""

from __future__ import annotations

import json
import sqlite3
import unittest
from pathlib import Path

from storytoon.asset_database import DEFAULT_DB_PATH
from storytoon.panchatantra_phase5_renderer import compute_timeline_segments
from storytoon.panchatantra_phase5_validator import (
    RENDER_CONFIG,
    check_export_mode_allowed,
    inspect_mp4_comprehensive,
    verify_phase5_inputs,
)

ROOT_DIR = Path(__file__).resolve().parent.parent
PLAN_DIR = ROOT_DIR / "output" / "panchatantra" / "the_elephant_who_forgot_his_strength"
REVIEW_VIDEO_DIR = PLAN_DIR / "videos" / "review"
GALLERY_PATH = ROOT_DIR / "assets" / "themes" / "panchatantra" / "previews" / "final_video_gallery.html"


class PanchatantraPhase5Tests(unittest.TestCase):
    def test_01_inputs_and_production_approval_gate_enforced(self) -> None:
        info = verify_phase5_inputs()
        self.assertTrue(info["inputs_verified"])
        with self.assertRaises(PermissionError):
            check_export_mode_allowed(production_mode=True)
        self.assertEqual(check_export_mode_allowed(production_mode=False), "review_only")

    def test_02_timeline_segment_partition_matches_exact_frames(self) -> None:
        for lang in ("en", "te"):
            tl = json.loads((PLAN_DIR / "timelines" / f"master_timeline_{lang}.json").read_text(encoding="utf-8"))
            segs = compute_timeline_segments(tl)
            self.assertEqual(len(segs), 11)  # Intro + 10 scenes
            self.assertEqual(sum(s["frame_count"] for s in segs), int(tl["total_frames"]))
            self.assertEqual(segs[0]["start_frame"], 0)
            self.assertEqual(segs[-1]["end_frame"], int(tl["total_frames"]))

    def test_03_checkpoints_and_review_mp4_exports_valid(self) -> None:
        self.assertEqual(RENDER_CONFIG["width"], 1920)
        self.assertEqual(RENDER_CONFIG["height"], 1080)
        self.assertEqual(RENDER_CONFIG["fps"], 30)
        self.assertEqual(RENDER_CONFIG["video_codec"], "libx264")
        self.assertEqual(RENDER_CONFIG["audio_codec"], "aac")

        for lang in ("en", "te"):
            tl = json.loads((PLAN_DIR / "timelines" / f"master_timeline_{lang}.json").read_text(encoding="utf-8"))
            mp4 = REVIEW_VIDEO_DIR / f"the_elephant_who_forgot_his_strength_{lang}.mp4"
            manifest_p = REVIEW_VIDEO_DIR / f"the_elephant_who_forgot_his_strength_{lang}_manifest.json"
            ckpt_p = PLAN_DIR / "videos" / "checkpoints" / lang / "render_checkpoint.json"
            thumb_p = REVIEW_VIDEO_DIR / f"the_elephant_who_forgot_his_strength_{lang}_thumbnail.png"

            self.assertTrue(mp4.is_file(), f"Missing {mp4}")
            self.assertTrue(manifest_p.is_file(), f"Missing {manifest_p}")
            self.assertTrue(ckpt_p.is_file(), f"Missing {ckpt_p}")
            self.assertTrue(thumb_p.is_file(), f"Missing {thumb_p}")

            manifest = json.loads(manifest_p.read_text(encoding="utf-8"))
            self.assertEqual(manifest["approval_status"], "review_only")
            self.assertFalse(manifest["production_approved"])
            self.assertLessEqual(manifest["video_duration_seconds"], 300.0)

            metrics = inspect_mp4_comprehensive(
                mp4,
                expected_frames=int(tl["total_frames"]),
                expected_duration=float(tl["actual_duration_seconds"]),
            )
            self.assertEqual(metrics["decoded_frames"], int(tl["total_frames"]))
            self.assertLessEqual(metrics["av_sync_diff_ms"], 50.0)
            self.assertTrue(metrics["within_300s_limit"])

            ckpt = json.loads(ckpt_p.read_text(encoding="utf-8"))
            self.assertEqual(ckpt["total_frames"], int(tl["total_frames"]))
            self.assertEqual(len(ckpt["segments"]), 11)
            self.assertTrue(all(v["validated"] for v in ckpt["segments"].values()))

    def test_04_gallery_and_database_exports_isolated_from_production(self) -> None:
        self.assertTrue(GALLERY_PATH.is_file())
        txt = GALLERY_PATH.read_text(encoding="utf-8")
        self.assertIn("the_elephant_who_forgot_his_strength_en.mp4", txt)
        self.assertIn("the_elephant_who_forgot_his_strength_te.mp4", txt)
        self.assertIn("REVIEW ONLY", txt)

        conn = sqlite3.connect(DEFAULT_DB_PATH)
        try:
            rows = conn.execute(
                "SELECT export_id, output_path, export_status, duration_validated, actual_duration_seconds FROM video_exports ORDER BY export_id;"
            ).fetchall()
            ids = {r[0]: r for r in rows}
            self.assertIn("review_elephant_strength_en_v1", ids)
            self.assertIn("review_elephant_strength_te_v1", ids)
            for eid in ("review_elephant_strength_en_v1", "review_elephant_strength_te_v1"):
                self.assertIn("videos/review/", ids[eid][1])
                self.assertEqual(ids[eid][2], "validated")
                self.assertEqual(ids[eid][3], 1)
                self.assertLessEqual(ids[eid][4], 300.0)

            # Confirm individual assets remain untouched (still not auto-approved)
            approved_props = conn.execute(
                "SELECT COUNT(*) FROM props WHERE theme_id='panchatantra_enchanted_forest_v1' AND approval_status='approved'"
            ).fetchone()[0]
            self.assertEqual(approved_props, 0)
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
