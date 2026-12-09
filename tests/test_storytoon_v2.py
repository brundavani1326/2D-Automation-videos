"""Automated test suite for StoryToon Version 2 quality upgrades & Gemini TTS."""

from __future__ import annotations

import copy
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from storytoon import gemini_tts_provider as gtts
from storytoon.character_orientation import (
    build_stage_placement_transform,
    compute_eye_gaze_offset,
    compute_facing_direction,
    transform_joint_to_world,
    validate_speaker_facing,
)
from storytoon.panchatantra_phase5_validator import inspect_mp4_comprehensive
from storytoon.v2_animal_acting import evaluate_character_acting
from storytoon.v2_story_planner import (
    build_full_story_blueprint,
    build_quality_demo_script,
    validate_v2_scene_plan,
)

ROOT_DIR = Path(__file__).resolve().parent.parent
V2_DEMO_DIR = ROOT_DIR / "output" / "panchatantra_v2" / "quality_demo"


class TestStoryToonV2GeminiTTS(unittest.TestCase):
    def test_sanitize_spoken_text_removes_stage_brackets(self) -> None:
        cleaned = gtts.sanitize_spoken_text("[excited] Gajju, look at this glowing seed!")
        self.assertEqual(cleaned, "Gajju, look at this glowing seed!")
        with self.assertRaises(ValueError):
            gtts.sanitize_spoken_text("[whisper only]")

    def test_rejects_non_gemini_model_and_never_falls_back_to_edge_tts(self) -> None:
        with self.assertRaises(ValueError):
            gtts.synthesize_gemini_tts(
                text="Hello world",
                voice_name="achird",
                model="edge-tts",
                use_cache=False,
            )

        with patch.object(gtts, "validate_prebuilt_voice", return_value="achird"), patch.object(
            gtts, "_create_client"
        ) as mock_client:
            mock_client.return_value.models.generate_content.side_effect = RuntimeError("429 quota")
            with self.assertRaises(gtts.GeminiTTSUnavailableError):
                gtts.synthesize_gemini_tts(
                    text="Hello Gajju",
                    voice_name="achird",
                    cache_dir=V2_DEMO_DIR / "_test_cache_ignore",
                    use_cache=False,
                    max_retries=1,
                )

    def test_audition_manifest_uses_gemini_tts_only(self) -> None:
        manifest_p = ROOT_DIR / "output" / "panchatantra_v2" / "auditions" / "auditions_manifest.json"
        if manifest_p.is_file():
            manifest = json.loads(manifest_p.read_text(encoding="utf-8"))
            self.assertEqual(manifest["provider"], "google_gemini_tts")
            self.assertGreaterEqual(len(manifest["samples"]), 10)
            for sample in manifest["samples"]:
                self.assertEqual(sample["provider"], "google_gemini_tts")
                self.assertIn(sample["model_used"], gtts.ALLOWED_GEMINI_TTS_MODELS)
                self.assertGreater(sample["duration_seconds"], 0.2)


class TestCharacterOrientationAndActing(unittest.TestCase):
    def test_left_right_facing_and_svg_mirror_transform(self) -> None:
        self.assertEqual(compute_facing_direction(actor_x=1150, partner_x=540), "left")
        self.assertEqual(compute_facing_direction(actor_x=540, partner_x=1150), "right")

        left_tf = build_stage_placement_transform(
            ground_x=1150, ground_y=834, scale=0.48, anchor_x=265, anchor_y=516, facing_direction="left"
        )
        self.assertIn("scale(-0.4800 0.4800)", left_tf)

        right_tf = build_stage_placement_transform(
            ground_x=540, ground_y=830, scale=0.62, anchor_x=355, anchor_y=668, facing_direction="right"
        )
        self.assertIn("scale(0.6200 0.6200)", right_tf)

        # Paw local X=355 (forward of anchor_x=265) must project LEFT (<1150) when facing left!
        wx_left, _ = transform_joint_to_world(
            355, 334, ground_x=1150, ground_y=834, scale=0.48, anchor_x=265, anchor_y=516, facing_direction="left"
        )
        wx_right, _ = transform_joint_to_world(
            355, 334, ground_x=1150, ground_y=834, scale=0.48, anchor_x=265, anchor_y=516, facing_direction="right"
        )
        self.assertLess(wx_left, 1150.0)
        self.assertGreater(wx_right, 1150.0)

    def test_speaker_facing_validator_rejects_away_facing_chikki(self) -> None:
        bad = validate_speaker_facing(
            speaker_id="chikki_squirrel", speaker_x=1160, facing_direction="right", partner_x=540
        )
        self.assertFalse(bad["ok"])
        good = validate_speaker_facing(
            speaker_id="chikki_squirrel", speaker_x=1160, facing_direction="left", partner_x=540
        )
        self.assertTrue(good["ok"])

        gaze_x, gaze_y = compute_eye_gaze_offset(
            actor_x=1160, actor_y=834, facing_direction="left", target_x=540, target_y=680
        )
        self.assertGreater(gaze_x, 0.0)  # +x in local mirrored space = looking toward Gajju
        self.assertLessEqual(abs(gaze_y), 3.5)

    def test_v2_animal_acting_script_synced_poses(self) -> None:
        apologetic = evaluate_character_acting("gajju_elephant", action="bend_head_apologetic", progress=0.5, time_s=12.0, emotion="sad")
        celebrate = evaluate_character_acting("gajju_elephant", action="excited_celebrate", progress=0.5, time_s=24.0, emotion="happy")
        self.assertGreater(apologetic["joint_rotations"]["head"], 5.0)
        self.assertLess(celebrate["joint_rotations"]["trunk_base"], -10.0)

        pick = evaluate_character_acting("chikki_squirrel", action="bend_and_pick_seed", progress=0.4, time_s=7.0, emotion="happy")
        scold = evaluate_character_acting("chikki_squirrel", action="scold_controlled_angry", progress=0.5, time_s=17.0, emotion="angry")
        self.assertGreater(pick["joint_rotations"]["left_paw"], 5.0)
        self.assertLess(scold["joint_rotations"]["left_foreleg"], -15.0)


class TestV2StoryContinuityAndDemoOutputs(unittest.TestCase):
    def test_story_blueprints_and_continuity_validation(self) -> None:
        for lang in ("en", "te"):
            bp = build_full_story_blueprint(lang)
            val = validate_v2_scene_plan(bp)
            self.assertTrue(val["valid"], msg=val["errors"])
            self.assertGreaterEqual(bp["total_estimated_duration_seconds"], 120.0)
            self.assertLessEqual(bp["total_estimated_duration_seconds"], 180.0)

        # Negative test: duplicating golden_seed at overlapping timestamps must fail
        broken = copy.deepcopy(build_full_story_blueprint("en"))
        broken["scenes"][1]["props"][2]["visible_window"] = [5.0, 20.0]
        res_dup = validate_v2_scene_plan(broken)
        self.assertFalse(res_dup["valid"])
        self.assertTrue(any("duplicated simultaneously" in e for e in res_dup["errors"]))

        # Negative test: injecting unnecessary wooden_basket must fail
        broken2 = copy.deepcopy(build_full_story_blueprint("en"))
        broken2["scenes"][0]["props"].append({"instance_id": "extra", "prop_id": "wooden_basket"})
        res_prop = validate_v2_scene_plan(broken2)
        self.assertFalse(res_prop["valid"])

    def test_quality_demo_scripts_and_rendered_outputs(self) -> None:
        for lang in ("en", "te"):
            script = build_quality_demo_script(lang)
            self.assertEqual(script["background_id"], "chikki_flower_garden")
            self.assertEqual(script["allowed_props"], ["golden_seed", "soil_pile", "growing_plant"])

            tl_path = V2_DEMO_DIR / f"demo_timeline_{lang}.json"
            mp4_path = V2_DEMO_DIR / f"quality_demo_{lang}.mp4"
            if tl_path.is_file() and mp4_path.is_file():
                tl = json.loads(tl_path.read_text(encoding="utf-8"))
                self.assertEqual(tl["tts_provider"], "google_gemini_tts")
                dur = float(tl["actual_duration_seconds"])
                self.assertGreaterEqual(dur, 25.0)
                self.assertLessEqual(dur, 40.0)

                # Verify narrator leaves mouths closed and Chikki faces left toward Gajju
                for fr in tl["frames"]:
                    self.assertEqual(fr["chikki"]["facing"], "left")
                    self.assertEqual(fr["gajju"]["facing"], "right")
                    if fr["speaker_id"] == "narrator":
                        self.assertEqual(fr["gajju"]["viseme"], "closed")
                        self.assertEqual(fr["chikki"]["viseme"], "closed")

                comp = inspect_mp4_comprehensive(
                    mp4_path,
                    expected_frames=int(tl["total_frames"]),
                    expected_duration=dur,
                    tolerance_ms=80.0,
                )
                self.assertIn("1920x1080", comp["video_stream"])
                self.assertLess(comp["av_sync_diff_ms"], 150.0)
