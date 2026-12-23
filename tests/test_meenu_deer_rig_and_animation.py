"""Comprehensive validation tests for Meenu the Spotted Deer rigging, animation & 4-cast integration."""

from __future__ import annotations

import copy
import json
from pathlib import Path
import sqlite3
import subprocess
import unittest

from storytoon.animal_animation import get_animal_animation_state, verify_rig_bounds
from storytoon.animal_expressions import apply_expression_to_svg_root, apply_mouth_viseme_to_svg_root
from storytoon.animal_rig import AnimalCharacterRig
from storytoon.animal_rig_schema import EXTENDED_ANIMAL_EMOTIONS, STANDARD_MOUTH_SHAPES, validate_animal_rig_metadata
from storytoon.asset_database import DEFAULT_DB_PATH, ROOT
from storytoon.automation.animation_state_machine import StateSegment, evaluate_character_track
from storytoon.automation.background_engine import compute_background_cast_slots
from storytoon.automation.movement_engine import build_background_aware_walk_trajectory
from storytoon.automation.scene_composer import evaluate_deterministic_frame
from storytoon.automation.script_analyzer import resolve_speaker_identifier
from storytoon.background_animation import load_background
from storytoon.character_placement import compute_character_placement, validate_multi_character_placement
from storytoon.scene_video_encoder import validate_video
from storytoon.video_config import get_ffmpeg

MEENU_DIR = ROOT / "assets" / "themes" / "panchatantra" / "characters" / "meenu_deer"
PREVIEWS_DIR = ROOT / "assets" / "themes" / "panchatantra" / "previews"
DEMO_MP4 = ROOT / "output" / "previews" / "meenu_deer_review" / "meenu_deer_animation_demo.mp4"


class MeenuDeerRigAndAnimationTests(unittest.TestCase):
    def test_trunkless_quadruped_schema_and_rig_integrity(self) -> None:
        rig_data = json.loads((MEENU_DIR / "rig.json").read_text(encoding="utf-8"))
        res = validate_animal_rig_metadata(rig_data, check_svg_file=True, raise_on_error=True)
        self.assertTrue(res["valid"])
        self.assertEqual(rig_data["character_category"], "quadruped")
        self.assertFalse(rig_data["has_trunk"])
        self.assertFalse(rig_data["appendages"]["antlers"])

        # Gajju must still enforce elephant trunk groups strictly
        gajju_data = json.loads(
            (ROOT / "assets" / "themes" / "panchatantra" / "characters" / "gajju_elephant" / "rig.json").read_text(encoding="utf-8")
        )
        broken_gajju = copy.deepcopy(gajju_data)
        broken_gajju["body_part_groups"] = [g for g in broken_gajju["body_part_groups"] if not g.startswith("trunk_")]
        gajju_chk = validate_animal_rig_metadata(broken_gajju, check_svg_file=False, raise_on_error=False)
        self.assertFalse(gajju_chk["valid"])

        rig = AnimalCharacterRig(MEENU_DIR)
        for part in ("body", "neck", "head", "left_ear", "right_ear", "eyes", "left_eye", "right_eye", "eyebrows", "mouth", "tail", "front_left_leg", "front_right_leg", "back_left_leg", "back_right_leg"):
            self.assertTrue(rig.has_part(part), f"Missing required SVG group: {part}")

    def test_all_9_expressions_and_6_visemes_present_and_applicable(self) -> None:
        rig = AnimalCharacterRig(MEENU_DIR)
        self.assertEqual(len(EXTENDED_ANIMAL_EMOTIONS), 9)
        self.assertIn("shy", EXTENDED_ANIMAL_EMOTIONS)
        for emo in EXTENDED_ANIMAL_EMOTIONS:
            expr_svg = MEENU_DIR / "expressions" / f"{emo}.svg"
            self.assertTrue(expr_svg.is_file(), f"Missing expression SVG: {expr_svg}")
            rig.reset()
            apply_expression_to_svg_root(rig.root, rig.metadata, emo)
        for vis in STANDARD_MOUTH_SHAPES:
            vis_svg = MEENU_DIR / "expressions" / f"mouth_{vis}.svg"
            self.assertTrue(vis_svg.is_file(), f"Missing viseme SVG: {vis_svg}")
            rig.reset()
            apply_mouth_viseme_to_svg_root(rig.root, rig.metadata, vis)

    def test_deer_animations_within_bounds_and_rejects_trunk_movement(self) -> None:
        rig_meta = json.loads((MEENU_DIR / "rig.json").read_text(encoding="utf-8"))
        for anim in rig_meta["supported_movements"]:
            for t in (0.0, 0.25, 0.75, 1.4):
                st = get_animal_animation_state(rig_meta, anim, t, speaking=(anim == "talking"))
                errs = verify_rig_bounds(rig_meta, st)
                self.assertEqual(errs, [], f"Bounds failed for {anim} @ {t}: {errs}")

        with self.assertRaises(ValueError):
            get_animal_animation_state(rig_meta, "trunk_movement", 0.2)

    def test_four_legged_stride_walk_and_turning_kinematics(self) -> None:
        _, bg_meta = load_background("forest_pathway_ai_v3")
        placement = compute_character_placement(bg_meta, "meenu_deer", slot="left")
        samples = build_background_aware_walk_trajectory(
            metadata=bg_meta,
            character_id="meenu_deer",
            x0=420.0,
            x1=1020.0,
            duration_s=3.4,
            fps=30,
            scale=float(placement["svg_scale"]),
        )
        self.assertGreater(len(samples), 60)
        for s in samples:
            self.assertLessEqual(float(s["body_dy"]), 0.0)
            self.assertLessEqual(abs(float(s["estimated_foot_slide_px"])), 2.0)
            self.assertEqual(s["facing"], "right")

        # Verify diagonal alternating gait on mid-stride moving frame
        mid = samples[len(samples) // 3]["joint_rotations"]
        self.assertNotAlmostEqual(mid["front_left_leg"], 0.0, delta=0.5)
        self.assertAlmostEqual(mid["front_left_leg"] * mid["front_right_leg"] < 0, True)
        self.assertAlmostEqual(mid["front_left_leg"] * mid["back_right_leg"] > 0, True)

        # Verify track smoothly transitions from walking -> turning left
        segs = [
            StateSegment("walking", 0.0, 2.0, 420.0, 760.0, 940.0, facing="right", emotion="happy"),
            StateSegment("turning", 2.0, 2.5, 760.0, 760.0, 940.0, facing="left", turn_from_facing="right", target_facing="left", emotion="happy"),
        ]
        p_end = evaluate_character_track(character_id="meenu_deer", segments=segs, time_s=2.48, scale=float(placement["svg_scale"]))
        self.assertEqual(p_end["facing"], "left")

    def test_four_character_placement_across_three_ai_backgrounds(self) -> None:
        cast = ("gajju_elephant", "meenu_deer", "koko_monkey", "chikki_squirrel")
        for bg_id in ("forest_pathway_ai_v3", "peaceful_riverbank_ai_v3", "sunset_hill_ai_v3"):
            _, bg_meta = load_background(bg_id)
            slots = compute_background_cast_slots(bg_meta, list(cast))
            placements = [compute_character_placement(bg_meta, cid, slot=None, x=slots[cid]["x"], y=slots[cid]["y"]) for cid in cast]
            issues = validate_multi_character_placement(placements, bg_meta)
            self.assertEqual(issues, [], f"Placement issues on {bg_id}: {issues}")

            heights = {p["character_id"]: p["target_stage_height_px"] for p in placements}
            self.assertGreater(heights["gajju_elephant"], heights["meenu_deer"])
            self.assertGreater(heights["meenu_deer"], heights["koko_monkey"])
            self.assertGreater(heights["koko_monkey"], heights["chikki_squirrel"])

    def test_speaker_aliases_and_speaker_only_lip_sync_rule(self) -> None:
        self.assertEqual(resolve_speaker_identifier("Meenu"), "meenu_deer")
        self.assertEqual(resolve_speaker_identifier("జింక"), "meenu_deer")
        tl = {
            "total_frames": 1,
            "total_duration_seconds": 1.0,
            "scene_boundaries": [{"scene_id": "s1", "background_id": "forest_pathway_ai_v3", "start_s": 0.0, "end_s": 1.0}],
            "dialogue_timings": [],
            "frames": [{
                "frame_index": 0,
                "time_seconds": 0.2,
                "scene_id": "s1",
                "background_id": "forest_pathway_ai_v3",
                "speaker_id": "meenu_deer",
                "subtitle": "Hello",
                "camera": {"zoom": 1.0, "pan_x": 0.0, "pan_y": 0.0},
                "characters": {
                    "meenu_deer": {"is_speaking": True, "viseme": "open", "mouth_openness": 0.6},
                    "gajju_elephant": {"is_speaking": False, "viseme": "wide", "mouth_openness": 0.5},
                },
            }],
        }
        ev = evaluate_deterministic_frame(tl, 0)
        self.assertEqual(ev["characters"]["meenu_deer"]["viseme"], "open")
        self.assertEqual(ev["characters"]["gajju_elephant"]["viseme"], "closed")
        self.assertEqual(ev["characters"]["gajju_elephant"]["mouth_openness"], 0.0)

    def test_database_registration_pending_review_and_review_artifacts(self) -> None:
        conn = sqlite3.connect(str(DEFAULT_DB_PATH))
        conn.row_factory = sqlite3.Row
        try:
            self.assertEqual(conn.execute("PRAGMA integrity_check;").fetchone()[0], "ok")
            self.assertEqual(conn.execute("PRAGMA foreign_key_check;").fetchall(), [])
            row = conn.execute("SELECT * FROM characters WHERE character_id='meenu_deer';").fetchone()
            self.assertIsNotNone(row)
            self.assertEqual(row["approval_status"], "pending_review")
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM characters WHERE approval_status='approved';").fetchone()[0],
                0,
            )
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM character_expressions WHERE character_id='meenu_deer';").fetchone()[0],
                9,
            )
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM character_expressions WHERE character_id='meenu_deer' AND approval_status='approved';").fetchone()[0],
                0,
            )
        finally:
            conn.close()

        for fname in (
            "meenu_rig_preview.png",
            "meenu_facial_expressions.png",
            "meenu_walking_preview.png",
            "meenu_talking_listening_preview.png",
            "four_character_background_comparison.png",
            "meenu_rig_animation_studio.html",
        ):
            self.assertTrue((PREVIEWS_DIR / fname).is_file(), f"Missing review preview file: {fname}")

        self.assertTrue(DEMO_MP4.is_file(), f"Missing silent demo MP4: {DEMO_MP4}")
        val = validate_video(DEMO_MP4, 360)
        self.assertEqual(val["decoded_frames"], 360)
        probe = subprocess.run(
            [get_ffmpeg(), "-hide_banner", "-i", str(DEMO_MP4)],
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        self.assertIn("1920x1080", probe.stderr)
        self.assertIn("30 fps", probe.stderr)
        self.assertNotIn("Audio:", probe.stderr)
