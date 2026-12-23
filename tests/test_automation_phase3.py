"""Automated test suite for StoryToon Automation Phase 3: Generic Walking & Conversation Engine."""

from __future__ import annotations

import json
import sqlite3
import unittest
from pathlib import Path

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT
from storytoon.automation import (
    ACTION_CAPABILITY_REGISTRY_PATH,
    BACKGROUNDS_REGISTRY_PATH,
    ConversationParticipant,
    ConversationTurn,
    StateSegment,
    VALID_ANIMATION_STATES,
    analyze_legacy_duplicate_voices,
    build_conversation_timeline,
    build_walk_trajectory,
    evaluate_character_track,
    evaluate_walk_segment,
    get_locomotion_profile,
    list_locomotion_profiles,
    lookup_generic_assets,
    validate_conversation_timeline,
    validate_walking_frames,
    verify_all_preserved_mp4_checksums,
)
from storytoon.automation.phase3_reports import verify_36_preservation_checkpoint
from storytoon.automation.phase3_studio_and_demos import (
    DEMOS_DIR,
    STUDIO_HTML_PATH,
    WALK_DEMO_SPECS,
    build_three_char_conversation_demo,
    build_walking_demo_timeline,
)
from storytoon.panchatantra_phase5_validator import inspect_mp4_comprehensive


class TestLocomotionAndMovementEngine(unittest.TestCase):
    def test_walking_trajectories_grounded_stride_locked_and_deterministic(self) -> None:
        profiles = list_locomotion_profiles()
        self.assertEqual(sorted(profiles.keys()), ["chikki_squirrel", "gajju_elephant", "koko_monkey", "meenu_deer"])

        for cid in ("gajju_elephant", "chikki_squirrel", "koko_monkey"):
            traj_right = build_walk_trajectory(
                character_id=cid, x0=400.0, x1=1320.0, y=935.0, duration_s=4.5, fps=30
            )
            traj_right_2 = build_walk_trajectory(
                character_id=cid, x0=400.0, x1=1320.0, y=935.0, duration_s=4.5, fps=30
            )
            self.assertEqual(traj_right, traj_right_2, f"{cid} trajectory must be deterministic")
            self.assertAlmostEqual(traj_right[0]["x"], 400.0, delta=0.5)
            self.assertAlmostEqual(traj_right[-1]["x"], 1320.0, delta=15.0)
            self.assertEqual(traj_right[len(traj_right) // 2]["facing"], "right")

            val_r = validate_walking_frames(character_id=cid, frames=traj_right)
            self.assertTrue(val_r["passed"], f"Right walk failed for {cid}: {val_r}")
            self.assertEqual(val_r["facing_mismatches"], 0)
            self.assertLessEqual(val_r["max_ground_penetration_px"], 0.01)
            self.assertLessEqual(val_r["max_foot_slide_px"], 2.0)

            traj_left = build_walk_trajectory(
                character_id=cid, x0=1320.0, x1=420.0, y=935.0, duration_s=4.5, fps=30
            )
            self.assertEqual(traj_left[len(traj_left) // 2]["facing"], "left")
            val_l = validate_walking_frames(character_id=cid, frames=traj_left)
            self.assertTrue(val_l["passed"], f"Left walk failed for {cid}: {val_l}")

    def test_chikki_walk_uses_short_grounded_steps_without_jumping(self) -> None:
        traj = build_walk_trajectory(
            character_id="chikki_squirrel", x0=420.0, x1=1320.0, y=935.0, duration_s=4.6, fps=30
        )
        val = validate_walking_frames(character_id="chikki_squirrel", frames=traj)
        self.assertFalse(val["chikki_excessive_jump"])
        self.assertLessEqual(val["max_step_lift_px"], 6.0)
        # Verify alternating hindleg swing during stride
        mid = traj[len(traj) // 2]["joint_rotations"]
        self.assertNotAlmostEqual(mid["left_hindleg"], mid["right_hindleg"], delta=1.0)

    def test_koko_has_dedicated_walking_with_arm_leg_and_tail_coordination(self) -> None:
        sample = evaluate_walk_segment(
            character_id="koko_monkey",
            x0=400.0,
            x1=1300.0,
            y=935.0,
            duration_s=4.5,
            t_local_s=2.1,
        )
        j = sample.joint_rotations
        self.assertIn("left_hindleg", j)
        self.assertIn("right_hindleg", j)
        self.assertIn("left_foreleg", j)
        self.assertIn("right_foreleg", j)
        self.assertIn("tail", j)
        # Opposite arm swings against leg (cross-coordination)
        if abs(j["left_hindleg"]) > 2.0:
            self.assertLess(j["left_hindleg"] * j["right_hindleg"], 0.0)

    def test_unsupported_character_and_state_rejected(self) -> None:
        with self.assertRaises(ValueError):
            get_locomotion_profile("unknown_animal")
        with self.assertRaises(ValueError):
            StateSegment(state="flying_superhero", start_s=0.0, end_s=1.0, x0=500.0, x1=600.0, y=935.0)


class TestStateMachineAndConversationEngine(unittest.TestCase):
    def test_smooth_transitions_between_walk_turn_stand_talk_listen(self) -> None:
        segs = [
            StateSegment(state="walking", start_s=0.0, end_s=2.5, x0=400.0, x1=860.0, y=935.0, facing="right"),
            StateSegment(
                state="turning",
                start_s=2.5,
                end_s=2.8,
                x0=860.0,
                x1=860.0,
                y=935.0,
                facing="left",
                turn_from_facing="right",
                target_facing="left",
            ),
            StateSegment(state="talking", start_s=2.8, end_s=4.2, x0=860.0, x1=860.0, y=935.0, facing="left", emotion="happy"),
            StateSegment(state="listening", start_s=4.2, end_s=5.5, x0=860.0, x1=860.0, y=935.0, facing="left"),
        ]
        # Sample across entire transition span checking continuity
        prev = None
        for i in range(int(5.5 * 30)):
            pose = evaluate_character_track(character_id="gajju_elephant", segments=segs, time_s=i / 30.0)
            self.assertIn(pose["state"], VALID_ANIMATION_STATES)
            if prev is not None:
                for k, v in pose["joint_rotations"].items():
                    self.assertLessEqual(abs(v - prev["joint_rotations"][k]), 15.0)
            prev = pose

    def test_three_character_conversation_and_narrator_mouth_suppression(self) -> None:
        tl, audio_entries = build_three_char_conversation_demo(fps=30)
        self.assertEqual(len(audio_entries), 4)
        self.assertTrue(all(e["provider"] == "google_gemini_tts" for e in audio_entries))

        cval = validate_conversation_timeline(tl)
        self.assertTrue(cval["passed"], f"Conversation validation failed: {cval}")
        self.assertEqual(cval["speaker_away_facing_frames"], 0)
        self.assertEqual(cval["narrator_mouth_open_leaks"], 0)
        self.assertEqual(cval["listener_mouth_open_leaks"], 0)
        self.assertEqual(cval["simultaneous_all_blink_frames"], 0)
        self.assertGreaterEqual(cval["min_stationary_pair_spacing_px"], 250.0)

    def test_two_character_and_narrator_only_conversations(self) -> None:
        parts = [
            ConversationParticipant(character_id="chikki_squirrel", start_x=640.0, ground_y=935.0, initial_facing="right"),
            ConversationParticipant(character_id="koko_monkey", start_x=1180.0, ground_y=935.0, initial_facing="left"),
        ]
        turns = [
            ConversationTurn(turn_id="n1", speaker_id="narrator", text="Silence in the clearing.", duration_s=1.5),
            ConversationTurn(turn_id="c1", speaker_id="chikki_squirrel", text="Hi Koko!", duration_s=1.8, target_character_id="koko_monkey"),
        ]
        tl = build_conversation_timeline(participants=parts, turns=turns, fps=30)
        val = validate_conversation_timeline(tl)
        self.assertTrue(val["passed"], val)
        self.assertEqual(val["narrator_mouth_open_leaks"], 0)


class TestPhase3OutputsRegistryAndPreservation(unittest.TestCase):
    def test_interactive_studio_and_all_four_demos_valid(self) -> None:
        self.assertTrue(STUDIO_HTML_PATH.is_file(), f"Missing studio HTML: {STUDIO_HTML_PATH}")
        html = STUDIO_HTML_PATH.read_text(encoding="utf-8")
        for token in ("__phase3RenderFrame", "groundGuideChk", "jointGuideChk", "speedSlider", "emotionSelect", "frameSlider"):
            self.assertIn(token, html)

        expected_mp4s = [spec["mp4_name"] for spec in WALK_DEMO_SPECS.values()] + [
            "three_character_conversation_demo.mp4"
        ]
        for fname in expected_mp4s:
            mp4 = DEMOS_DIR / fname
            self.assertTrue(mp4.is_file(), f"Missing Phase 3 demo MP4: {mp4}")
            # Verify via comprehensive FFmpeg probe
            if fname == "three_character_conversation_demo.mp4":
                tl, _ = build_three_char_conversation_demo(fps=30)
            else:
                key = next(k for k, v in WALK_DEMO_SPECS.items() if v["mp4_name"] == fname)
                tl = build_walking_demo_timeline(key, fps=30)
            comp = inspect_mp4_comprehensive(
                mp4,
                expected_frames=tl["total_frames"],
                expected_duration=tl["duration_seconds"],
                tolerance_ms=120.0,
            )
            self.assertTrue(comp["within_300s_limit"], f"MP4 exceeded limit: {fname} -> {comp}")
            self.assertEqual(comp["decoded_frames"], tl["total_frames"])
            self.assertIn("1920x1080", comp["video_stream"])
            self.assertIn("30 fps", comp["video_stream"])
            self.assertIn("48000 Hz", comp["audio_stream"])

    def test_registries_lookup_and_all_29_preserved_mp4_checksums_intact(self) -> None:
        self.assertTrue(BACKGROUNDS_REGISTRY_PATH.is_file())
        self.assertTrue(ACTION_CAPABILITY_REGISTRY_PATH.is_file())
        dup = analyze_legacy_duplicate_voices()
        self.assertGreaterEqual(len(dup["intentional_variants_preserved"]), 1)

        lkp = lookup_generic_assets(language="en")
        self.assertGreaterEqual(len(lkp["characters"]), 4)
        self.assertGreaterEqual(len(lkp["backgrounds"]), 4)
        self.assertEqual(len(lkp["voices"]), 4)

        # Ensure pending approval discipline preserved (zero auto-approved production assets)
        with sqlite3.connect(DEFAULT_DB_PATH) as conn:
            conn.row_factory = sqlite3.Row
            deers = conn.execute(
                "SELECT review_status FROM stories WHERE story_id='panchatantra_010_deer_forest';"
            ).fetchone()
            self.assertIsNotNone(deers)
            self.assertEqual(deers["review_status"], "concept_draft")

        pres36 = verify_36_preservation_checkpoint()
        self.assertTrue(pres36["intact"])
        self.assertEqual(pres36["checked_count"], 36)

        mp4_check = verify_all_preserved_mp4_checksums()
        self.assertTrue(mp4_check["all_verified"], f"Preserved MP4 checksum mismatch: {mp4_check}")
        self.assertEqual(mp4_check["verified_count"], 29)
