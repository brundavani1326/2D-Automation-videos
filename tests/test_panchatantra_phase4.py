"""Regression and verification tests for Panchatantra Phase 4."""

from __future__ import annotations

import json
import sqlite3
import unittest
from pathlib import Path

from storytoon.asset_database import DEFAULT_DB_PATH
from storytoon.panchatantra_audio_library import verify_mp3_with_ffmpeg
from storytoon.panchatantra_phase4_voices import REMAINING_EMOTIONS

ROOT_DIR = Path(__file__).resolve().parent.parent
PLAN_DIR = ROOT_DIR / "output" / "panchatantra" / "the_elephant_who_forgot_his_strength"
EMOTIONAL_AUDIO_DIR = ROOT_DIR / "assets" / "themes" / "panchatantra" / "audio" / "emotional_showcase"
FULL_STUDIO_PATH = ROOT_DIR / "assets" / "themes" / "panchatantra" / "previews" / "full_story_animation_studio.html"


class PanchatantraPhase4Tests(unittest.TestCase):
    def test_01_all_24_remaining_emotions_synthesized_and_preserved(self) -> None:
        for cid in ("gajju_elephant", "chikki_squirrel", "narrator"):
            for lang in ("en", "te"):
                for emo in ("excited", "sad", "angry", *REMAINING_EMOTIONS):
                    p = EMOTIONAL_AUDIO_DIR / f"{cid}_{lang}_{emo}.mp3"
                    self.assertTrue(verify_mp3_with_ffmpeg(p), f"Invalid emotion MP3: {p}")

    def test_02_dialogue_audio_and_300s_actual_duration_limits(self) -> None:
        dl_manifest = json.loads((PLAN_DIR / "audio" / "dialogue_manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(dl_manifest["en_dialogue_synthesized"], dl_manifest["en_dialogue_total"])
        self.assertEqual(dl_manifest["te_dialogue_synthesized"], dl_manifest["te_dialogue_total"])
        dur_ver = json.loads((PLAN_DIR / "validation" / "duration_verification.json").read_text(encoding="utf-8"))
        self.assertTrue(dur_ver["en_within_300s"])
        self.assertTrue(dur_ver["te_within_300s"])
        self.assertLessEqual(dur_ver["en_actual_seconds"], 300.0)
        self.assertLessEqual(dur_ver["te_actual_seconds"], 300.0)

    def test_03_master_timelines_continuity_narrator_and_lipsync(self) -> None:
        for lang in ("en", "te"):
            tl = json.loads((PLAN_DIR / "timelines" / f"master_timeline_{lang}.json").read_text(encoding="utf-8"))
            self.assertEqual(len(tl["scenes"]), 10)
            self.assertTrue(tl["within_300s_limit"])
            self.assertGreater(tl["intro"]["end_seconds"], tl["intro"]["start_seconds"])

            prev_end = tl["intro"]["end_seconds"]
            for sc in tl["scenes"]:
                self.assertGreaterEqual(sc["start_seconds"], prev_end - 0.01)
                self.assertGreater(sc["end_seconds"], sc["start_seconds"])
                prev_end = sc["end_seconds"]
                self.assertTrue(verify_mp3_with_ffmpeg(ROOT_DIR / sc["scene_mixed_audio"]))

            # Ensure narrator NEVER triggers character lip_sync_frames
            speakers_in_lipsync = {f["speaker_id"] for f in tl["lip_sync_frames"]}
            self.assertNotIn("narrator", speakers_in_lipsync)
            self.assertTrue(speakers_in_lipsync.issubset({"gajju_elephant", "chikki_squirrel"}))

            # Full mixed story MP3 valid & non-clipping
            self.assertTrue(verify_mp3_with_ffmpeg(ROOT_DIR / tl["audio"]["complete_mixed_path"]))
            self.assertEqual(tl["audio"]["mix_stats"]["final_clipped_samples"], 0)

    def test_04_full_story_studio_and_rendering_hooks(self) -> None:
        self.assertTrue(FULL_STUDIO_PATH.is_file())
        txt = FULL_STUDIO_PATH.read_text(encoding="utf-8")
        self.assertIn('preload="metadata"', txt)
        self.assertIn("window.__storyRenderAtTime", txt)
        self.assertIn("masterAudio", txt)
        self.assertIn("en_complete_mixed.mp3", txt)
        self.assertIn("te_complete_mixed.mp3", txt)

    def test_05_database_durations_and_approval_gate_preserved(self) -> None:
        conn = sqlite3.connect(DEFAULT_DB_PATH)
        try:
            en_dur = conn.execute(
                "SELECT actual_duration_seconds FROM projects WHERE project_id='panchatantra_001_elephant_strength_en_phase3'"
            ).fetchone()[0]
            te_dur = conn.execute(
                "SELECT actual_duration_seconds FROM projects WHERE project_id='panchatantra_001_elephant_strength_te_phase3'"
            ).fetchone()[0]
            self.assertIsNotNone(en_dur)
            self.assertIsNotNone(te_dur)
            self.assertLessEqual(en_dur, 300.0)
            self.assertLessEqual(te_dur, 300.0)
            # No automatic approval occurred!
            approved_props = conn.execute(
                "SELECT COUNT(*) FROM props WHERE theme_id='panchatantra_enchanted_forest_v1' AND approval_status='approved'"
            ).fetchone()[0]
            self.assertEqual(approved_props, 0)
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
