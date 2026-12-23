"""Automated test suite for StoryToon Automation Phase 4: High-Quality Generic Background Engine."""

from __future__ import annotations

import contextlib
import json
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT
from storytoon.asset_repository import AssetRepository
from storytoon.automation import (
    BACKGROUNDS_REGISTRY_PATH,
    CameraShotSpec,
    apply_phase2_db_migration,
    check_character_framing_bounds,
    compute_background_cast_slots,
    compute_background_transition,
    compute_layer_parallax_offsets,
    enforce_walkable_position,
    evaluate_camera_shot,
    evaluate_environmental_layer_transforms,
    evaluate_ground_y,
    find_obstacle_collisions,
    load_all_v2_background_metadata,
    validate_shot_sequence_continuity,
    validate_walk_path,
    verify_all_preserved_mp4_checksums,
)
from storytoon.automation.asset_registry import build_background_configuration_registry
from storytoon.automation.movement_engine import build_background_aware_walk_trajectory
from storytoon.automation.phase3_reports import verify_36_preservation_checkpoint
from storytoon.automation.phase4_gallery_and_demos import (
    COMPARISON_SHEET_PATH,
    DEMOS_DIR,
    GALLERY_HTML_PATH,
    V2_BG_IDS,
    build_bamboo_conversation_demo_timeline,
    build_forest_pathway_demo_timeline,
    build_sunset_hill_demo_timeline,
    build_waterfall_demo_timeline,
)
from storytoon.automation.phase4_registry import register_v2_backgrounds_in_db
from storytoon.automation.phase4_reports import PHASE3_DEMO_PATHS
from storytoon.background_schema import validate_background_metadata
from storytoon.panchatantra_phase5_validator import inspect_mp4_comprehensive


class TestPhase4BackgroundSchemaAndRegistry(unittest.TestCase):
    def test_all_six_v2_backgrounds_valid_with_layers_and_pending_review(self) -> None:
        metas = load_all_v2_background_metadata()
        self.assertEqual(tuple(metas.keys()), V2_BG_IDS)
        for bid, meta in metas.items():
            res = validate_background_metadata(meta, check_svg_file=True, base_root=ROOT, raise_on_error=True)
            self.assertTrue(res["valid"])
            self.assertEqual(meta["version"], 2)
            self.assertEqual(meta["review_status"], "pending_review")
            for required_layer in ("sky", "clouds", "distant_landscape", "distant_trees", "middle_ground", "trees", "ground", "lighting", "foreground"):
                self.assertIn(required_layer, meta["layers"], f"{bid} missing layer {required_layer}")

    def test_sqlite_registration_zero_auto_approval_and_missing_asset_check(self) -> None:
        repo = AssetRepository(db_path=DEFAULT_DB_PATH, base_root=ROOT)
        self.assertTrue(repo.validate_asset_references()["valid"])
        for bid in V2_BG_IDS:
            row = repo.get_background(bid)
            self.assertEqual(row["approval_status"], "pending_review")
            self.assertTrue(row["asset_exists"])

        with sqlite3.connect(DEFAULT_DB_PATH) as conn:
            live_approved = conn.execute("SELECT COUNT(*) FROM backgrounds WHERE approval_status = 'approved';").fetchone()[0]
            live_total = conn.execute("SELECT COUNT(*) FROM backgrounds;").fetchone()[0]
            deer_status = conn.execute("SELECT review_status FROM stories WHERE story_id='panchatantra_010_deer_forest';").fetchone()[0]
        self.assertEqual(live_approved, 0)
        self.assertGreaterEqual(live_total, 10)
        self.assertEqual(deer_status, "concept_draft")

        live_reg = json.loads(BACKGROUNDS_REGISTRY_PATH.read_text(encoding="utf-8"))
        for bid in V2_BG_IDS:
            self.assertIn(bid, live_reg["backgrounds"])

        # Isolated Phase 4 fixture preserves exact historical 10-background count & registry parity
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            iso_db = tmp_dir / "phase4_iso.db"
            iso_reg = tmp_dir / "backgrounds_registry_iso.json"
            phase1_db = ROOT / "backups" / "phase1_checkpoint_20261208_105312" / "database" / "storytoon.db"
            shutil.copy2(phase1_db, iso_db)
            apply_phase2_db_migration(iso_db, base_root=ROOT)
            register_v2_backgrounds_in_db(db_path=iso_db, base_root=ROOT, rebuild_registry_json=False)
            build_background_configuration_registry(db_path=iso_db, output_path=iso_reg)

            with contextlib.closing(sqlite3.connect(iso_db)) as conn:
                approved = conn.execute("SELECT COUNT(*) FROM backgrounds WHERE approval_status = 'approved';").fetchone()[0]
                total = conn.execute("SELECT COUNT(*) FROM backgrounds;").fetchone()[0]
            self.assertEqual(approved, 0)
            self.assertEqual(total, 10)

            reg = json.loads(iso_reg.read_text(encoding="utf-8"))
            self.assertEqual(reg["count"], 10)
            for bid in V2_BG_IDS:
                self.assertIn(bid, reg["backgrounds"])

        # Missing SVG source must be caught cleanly by validate_background_metadata
        broken = json.loads(json.dumps(load_all_v2_background_metadata()["bamboo_forest_v2"]))
        broken["source"] = "assets/themes/panchatantra/backgrounds/nonexistent_bg/base.svg"
        chk = validate_background_metadata(broken, check_svg_file=True, base_root=ROOT, raise_on_error=False)
        self.assertFalse(chk["valid"])


class TestPhase4PlacementObstaclesAndCamera(unittest.TestCase):
    def test_ground_alignment_walkable_bounds_and_obstacle_rejection(self) -> None:
        metas = load_all_v2_background_metadata()
        for bid, meta in metas.items():
            slots = compute_background_cast_slots(meta, ("gajju_elephant", "chikki_squirrel", "koko_monkey"))
            self.assertEqual(len(slots), 3)
            for cid, s in slots.items():
                self.assertFalse(s["clips_top"], f"{bid}:{cid} clips top")
                self.assertFalse(s["clips_bottom"], f"{bid}:{cid} clips bottom")
                hits = find_obstacle_collisions(meta, x=s["x"], y=s["y"])
                self.assertEqual(hits, [], f"{bid}:{cid} spawned inside obstacle: {hits}")

        # River channel & waterfall plunge pool must reject/clamp obstacle intrusion
        wf = metas["forest_waterfall_v2"]
        blocked = validate_walk_path(wf, x0=500.0, x1=1450.0)
        self.assertFalse(blocked["valid"])
        safe_x, safe_y = enforce_walkable_position(wf, x=1450.0)
        self.assertEqual(find_obstacle_collisions(wf, x=safe_x, y=safe_y), [])

        # Sunset hill parabolic crest raises center slightly while remaining within walkable y bounds
        hill = metas["sunset_hill_v2"]
        y_center = evaluate_ground_y(hill, 960.0)
        y_edge = evaluate_ground_y(hill, 340.0)
        self.assertLess(y_center, y_edge)
        traj = build_background_aware_walk_trajectory(metadata=hill, character_id="gajju_elephant", x0=400.0, x1=1400.0, duration_s=4.5)
        self.assertTrue(all(hill["walkable_area"]["y_min"] <= f["y"] <= hill["walkable_area"]["y_max"] for f in traj))

    def test_deterministic_env_animations_keep_walkable_ground_static(self) -> None:
        meta = load_all_v2_background_metadata()["bamboo_forest_v2"]
        s1 = evaluate_environmental_layer_transforms(meta, 2.4, enabled=True)
        s2 = evaluate_environmental_layer_transforms(meta, 2.4, enabled=True)
        self.assertEqual(s1, s2)
        self.assertTrue(s1["ground_static_enforced"])
        self.assertNotIn("ground", s1["targets"])

    def test_camera_bounds_parallax_transitions_and_continuity(self) -> None:
        meta = load_all_v2_background_metadata()["forest_pathway_v2"]
        shot1 = CameraShotSpec(
            shot_id="s1", shot_type="establishing_pan", background_id="forest_pathway_v2",
            start_s=0.0, end_s=5.0, start_zoom=1.0, end_zoom=2.8, start_pan_x=-999.0, end_pan_x=999.0,
        )
        cam_end = evaluate_camera_shot(meta, shot1, 5.0)
        self.assertLessEqual(cam_end["zoom"], meta["camera_limits"]["max_zoom"])
        self.assertLessEqual(abs(cam_end["pan_x"]), meta["camera_limits"]["max_pan_x"])
        self.assertEqual(cam_end["parallax_offsets"]["ground"]["dx"], 0.0)
        self.assertNotEqual(cam_end["parallax_offsets"]["sky"]["dx"], 0.0)

        # Anti-crop protection pulls back extreme close-up if box would clip edge
        tight_box = [{"character_id": "gajju_elephant", "x": 160.0, "y": 420.0, "width": 320.0, "height": 510.0}]
        zoom_check = check_character_framing_bounds(draw_boxes=tight_box, zoom=1.32, pan_x=-120.0, pan_y=0.0)
        self.assertFalse(zoom_check["ok"])
        auto_safe = evaluate_camera_shot(meta, shot1, 5.0, character_boxes=tight_box)
        self.assertLessEqual(auto_safe["zoom"], meta["camera_limits"]["max_zoom"])

        tr = compute_background_transition("forest_pathway_v2", "bamboo_forest_v2", 0.5)
        self.assertAlmostEqual(tr["outgoing_opacity"] + tr["incoming_opacity"], 1.0, places=3)

        seq_bad = [
            CameraShotSpec(shot_id="a", shot_type="static_wide", background_id="forest_pathway_v2", start_s=0, end_s=2, screen_direction="left_to_right"),
            CameraShotSpec(shot_id="b", shot_type="static_wide", background_id="forest_pathway_v2", start_s=2, end_s=4, screen_direction="right_to_left"),
        ]
        self.assertFalse(validate_shot_sequence_continuity(seq_bad)["valid"])


class TestPhase4OutputsAndPreservation(unittest.TestCase):
    def test_gallery_contact_sheet_and_all_four_phase4_demos_valid(self) -> None:
        self.assertTrue(GALLERY_HTML_PATH.is_file())
        html = GALLERY_HTML_PATH.read_text(encoding="utf-8")
        for tok in V2_BG_IDS + ("groundGuidesChk", "envAnimChk", "cameraSelect", "lightingSelect"):
            self.assertIn(tok, html)
        self.assertTrue(COMPARISON_SHEET_PATH.is_file())

        tl_path, _ = build_forest_pathway_demo_timeline(fps=30)
        tl_bamboo = build_bamboo_conversation_demo_timeline(fps=30)
        tl_wf = build_waterfall_demo_timeline(fps=30)
        tl_sun = build_sunset_hill_demo_timeline(fps=30)
        demo_tls = {
            "forest_pathway_demo.mp4": tl_path,
            "bamboo_forest_demo.mp4": tl_bamboo,
            "waterfall_background_demo.mp4": tl_wf,
            "sunset_hill_demo.mp4": tl_sun,
        }
        for fname, tl in demo_tls.items():
            mp4 = DEMOS_DIR / fname
            self.assertTrue(mp4.is_file(), f"Missing Phase 4 demo MP4: {mp4}")
            comp = inspect_mp4_comprehensive(
                mp4, expected_frames=tl["total_frames"], expected_duration=tl["duration_seconds"], tolerance_ms=130.0
            )
            self.assertTrue(comp["within_300s_limit"])
            self.assertEqual(comp["decoded_frames"], tl["total_frames"])
            self.assertIn("1920x1080", comp["video_stream"])

    def test_all_36_original_29_legacy_and_4_phase3_demos_preserved(self) -> None:
        p36 = verify_36_preservation_checkpoint()
        self.assertTrue(p36["intact"])
        self.assertEqual(p36["checked_count"], 36)

        m29 = verify_all_preserved_mp4_checksums()
        self.assertTrue(m29["all_verified"])
        self.assertEqual(m29["verified_count"], 29)

        for rel in PHASE3_DEMO_PATHS:
            self.assertTrue((ROOT / rel).is_file(), f"Missing preserved Phase 3 demo: {rel}")
