"""Regression tests for emotion_engine and multi-character conversation sync."""

from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
import wave
from pathlib import Path

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT
from storytoon.audio_mixer import SAMPLE_RATE
from storytoon.emotion_engine import (
    SUPPORTED_EMOTIONS,
    load_emotion_profiles,
    resolve_character_animation_plan,
    resolve_emotional_voice_params,
    shape_emotional_text,
)
from storytoon.panchatantra_conversation_engine import build_conversation_timeline

PROFILES_PATH = ROOT / "assets" / "themes" / "panchatantra" / "metadata" / "emotion_profiles.json"


class PanchatantraEmotionEngineTests(unittest.TestCase):
    def test_emotion_profiles_cover_all_8_emotions_and_provisional_v1_gate(self) -> None:
        cfg = load_emotion_profiles(PROFILES_PATH)
        for emo in SUPPORTED_EMOTIONS:
            self.assertIn(emo, cfg["emotions"])
        self.assertEqual(cfg["provisional_voice_policy"]["default_variation"], 1)
        self.assertEqual(cfg["provisional_voice_policy"]["voice_approval_status"], "pending_review")

        for char_id in ("gajju_elephant", "chikki_squirrel", "narrator"):
            for lang in ("en", "te"):
                vp = cfg["provisional_base_voices"][char_id][lang]
                self.assertEqual(vp["voice_profile_id"], f"{char_id.split('_')[0]}_{lang}_v1")
                self.assertEqual(vp["voice_approval_status"], "pending_review")

    def test_exact_emotion_adjustments_and_intensity_scaling(self) -> None:
        cfg = load_emotion_profiles(PROFILES_PATH)
        expected = {
            "neutral": (0, 0),
            "happy": (4, 5),
            "excited": (10, 10),
            "sad": (-12, -8),
            "angry": (5, -4),
            "surprised": (7, 10),
            "scared": (6, 6),
            "curious": (-3, 3),
        }
        for emo, (spd, pit) in expected.items():
            adj = cfg["emotions"][emo]["voice_adjustments"]
            self.assertEqual(adj["speed_pct"], spd)
            self.assertEqual(adj["pitch_hz"], pit)

        zero = resolve_emotional_voice_params("chikki_squirrel", "en", "excited", 0.0)
        self.assertEqual(zero["rate"], zero["base_rate"])
        self.assertEqual(zero["pitch"], zero["base_pitch"])

        full = resolve_emotional_voice_params("chikki_squirrel", "en", "sad", 1.0)
        self.assertNotEqual(full["rate"], full["base_rate"])
        self.assertEqual(full["voice_approval_status"], "pending_review")

        with self.assertRaises(ValueError):
            resolve_emotional_voice_params("gajju_elephant", "en", "excited", 1.2)
        with self.assertRaises(ValueError):
            resolve_emotional_voice_params("gajju_elephant", "en", "invalid_emotion", 0.5)

    def test_character_and_language_overrides_differ_cleanly(self) -> None:
        gajju_en = resolve_emotional_voice_params("gajju_elephant", "en", "excited", 1.0)
        chikki_en = resolve_emotional_voice_params("chikki_squirrel", "en", "excited", 1.0)
        chikki_te = resolve_emotional_voice_params("chikki_squirrel", "te", "excited", 1.0)
        self.assertNotEqual(gajju_en["voice_id"], chikki_en["voice_id"])
        self.assertLess(chikki_te["rate_adjustment_pct"], chikki_en["rate_adjustment_pct"])

    def test_text_shaping_and_animation_plan_binding(self) -> None:
        sad_txt = shape_emotional_text("Wait, Chikki", language="en", emotion="sad", intensity=0.9)
        self.assertIn("...", sad_txt)
        angry_txt = shape_emotional_text("Stop!", language="en", emotion="angry", intensity=0.9)
        self.assertTrue(angry_txt.endswith("."))

        sp = resolve_character_animation_plan("gajju_elephant", "excited", 0.9, is_speaking=True)
        ls = resolve_character_animation_plan("chikki_squirrel", "excited", 0.9, is_speaking=False)
        self.assertEqual(sp["facial_expression"], "excited")
        self.assertTrue(sp["lip_sync_enabled"])
        self.assertFalse(ls["lip_sync_enabled"])
        self.assertEqual(ls["body_animation"], "happy_reaction")

    def test_multi_character_conversation_timeline_sync(self) -> None:
        import math, struct

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            a1 = tmp_dir / "t1.wav"
            a2 = tmp_dir / "t2.wav"
            for idx, p in enumerate((a1, a2)):
                frames = bytearray()
                dur_samples = int(SAMPLE_RATE * (0.6 + idx * 0.2))
                for i in range(dur_samples):
                    amp = int(12000 * math.sin(2 * math.pi * 220 * i / SAMPLE_RATE))
                    frames.extend(struct.pack("<h", amp))
                with wave.open(str(p), "wb") as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(2)
                    wf.setframerate(SAMPLE_RATE)
                    wf.writeframes(bytes(frames))

            turns = [
                {"turn": 1, "speaker": "gajju_elephant", "listener": "chikki_squirrel", "emotion": "sad", "intensity": 0.9, "text": "Oh dear..."},
                {"turn": 2, "speaker": "chikki_squirrel", "listener": "gajju_elephant", "emotion": "excited", "intensity": 0.9, "text": "Look now!"},
            ]
            mixed = tmp_dir / "mixed.mp3"
            tl = build_conversation_timeline(turns, "en", [a1, a2], fps=30, mixed_audio_out=mixed)
            self.assertTrue(mixed.is_file())
            self.assertGreater(tl["total_duration_seconds"], 1.5)
            self.assertEqual(len(tl["turns"]), 2)
            self.assertGreater(tl["turns"][1]["start_seconds"], tl["turns"][0]["end_seconds"])
            self.assertGreater(len(tl["lip_sync_frames"]), 20)

    def test_no_auto_approved_voices_in_database(self) -> None:
        with sqlite3.connect(DEFAULT_DB_PATH) as conn:
            approved = conn.execute(
                "SELECT COUNT(*) FROM voice_profiles WHERE voice_approval_status = 'approved';"
            ).fetchone()[0]
        self.assertEqual(approved, 0)


if __name__ == "__main__":
    unittest.main()
