"""Automated test suite for 'Koko and the Mango Promise' assets, acting, TTS, and MP4 output."""

from __future__ import annotations

import json
from pathlib import Path
import unittest

import numpy as np

from storytoon.animal_rig_schema import validate_animal_rig_metadata
from storytoon.koko_story_builder import (
    KOKO_OUT_DIR,
    build_koko_story_blueprint,
    evaluate_koko_story_acting,
)
from storytoon.koko_tts_and_timeline import split_audio_by_text_proportions
from storytoon.panchatantra_phase5_validator import inspect_mp4_comprehensive

ROOT_DIR = Path(__file__).resolve().parent.parent


class TestKokoAssetsAndActing(unittest.TestCase):
    def test_koko_rig_and_mango_tree_prop_valid(self) -> None:
        koko_rig = json.loads(
            (ROOT_DIR / "assets" / "themes" / "panchatantra" / "characters" / "koko_monkey" / "rig.json").read_text(
                encoding="utf-8"
            )
        )
        validate_animal_rig_metadata(koko_rig, check_svg_file=True, base_root=ROOT_DIR, raise_on_error=True)
        expr_dir = ROOT_DIR / "assets" / "themes" / "panchatantra" / "characters" / "koko_monkey" / "expressions"
        self.assertTrue((expr_dir / "selfish.svg").is_file())
        for emo in ("neutral", "happy", "excited", "sad", "angry", "surprised", "scared", "curious"):
            self.assertTrue((expr_dir / f"{emo}.svg").is_file())

        tree_prop = json.loads(
            (ROOT_DIR / "assets" / "themes" / "panchatantra" / "props" / "mango_tree" / "prop.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(tree_prop["states"], ["full_of_mangoes", "half_plucked", "few_left"])

    def test_all_required_character_actions_distinct(self) -> None:
        g_lift = evaluate_koko_story_acting("gajju_elephant", action="trunk_lifting_mangoes", progress=0.8, time_s=10.0)
        g_sit = evaluate_koko_story_acting("gajju_elephant", action="sitting", progress=0.5, time_s=20.0)
        self.assertLess(g_lift["joint_rotations"]["trunk_tip"], 0.0)
        self.assertGreater(g_sit["body_dy"], 12.0)
        self.assertLess(g_sit["tilt_deg"], -1.0)

        c_run = evaluate_koko_story_acting("chikki_squirrel", action="running", progress=0.5, time_s=1.2)
        self.assertIn("left_hindleg", c_run["joint_rotations"])

        k_climb = evaluate_koko_story_acting("koko_monkey", action="climbing", progress=0.5, time_s=5.0)
        k_apology = evaluate_koko_story_acting("koko_monkey", action="apologizing", progress=0.5, time_s=15.0)
        self.assertLess(k_climb["tilt_deg"], -1.0)
        self.assertGreater(k_apology["joint_rotations"]["head"], 10.0)

    def test_silence_valley_splitter_splits_cleanly(self) -> None:
        sr = 48000
        tone = 0.25 * np.sin(2.0 * np.pi * 440.0 * np.arange(int(2.2 * sr)) / sr).astype(np.float32)
        gap = np.zeros(int(0.45 * sr), dtype=np.float32)
        wave_arr = np.concatenate([tone, gap, tone * 0.9, gap, tone * 1.1])
        clips = split_audio_by_text_proportions(wave_arr, ["first short phrase", "second phrase", "third phrase"], sr=sr)
        self.assertEqual(len(clips), 3)
        for c in clips:
            self.assertGreater(len(c) / sr, 1.8)


class TestKokoBlueprintAndExports(unittest.TestCase):
    def test_blueprints_cover_8_scenes_and_moral(self) -> None:
        for lang in ("en", "te"):
            bp = build_koko_story_blueprint(lang)
            self.assertEqual(len(bp["scenes"]), 8)
            self.assertEqual(bp["tts_provider"], "google_gemini_tts")
            self.assertTrue(any(d["speaker_id"] == "koko_monkey" for sc in bp["scenes"] for d in sc["dialogue"]))

    def test_rendered_timelines_and_mp4s_when_present(self) -> None:
        for lang in ("en", "te"):
            tl_p = KOKO_OUT_DIR / f"koko_timeline_{lang}.json"
            mp4_p = KOKO_OUT_DIR / f"koko_and_the_mango_promise_{lang}.mp4"
            if tl_p.is_file() and mp4_p.is_file():
                tl = json.loads(tl_p.read_text(encoding="utf-8"))
                dur = float(tl["actual_duration_seconds"])
                self.assertGreaterEqual(dur, 180.0)
                self.assertLessEqual(dur, 240.0)
                self.assertEqual(tl["tts_provider"], "google_gemini_tts")
                for fr in tl["frames"]:
                    if fr["speaker_id"] == "narrator":
                        for cid in ("gajju_elephant", "chikki_squirrel", "koko_monkey"):
                            self.assertEqual(fr["characters"][cid]["viseme"], "closed")
                comp = inspect_mp4_comprehensive(
                    mp4_p,
                    expected_frames=int(tl["total_frames"]),
                    expected_duration=dur,
                    tolerance_ms=90.0,
                )
                self.assertIn("1920x1080", comp["video_stream"])
