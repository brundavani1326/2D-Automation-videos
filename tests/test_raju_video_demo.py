"""Integration tests for the isolated Raju English & Telugu MP4 video demo."""

import json
from pathlib import Path
import sys
import unittest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from storytoon.audio_engine import get_audio_duration, load_voice_profiles
from storytoon.catalog import CHARACTERS as CATALOG_CHARACTERS
from storytoon.character_rig import CHARACTERS as RIG_CHARACTERS
from storytoon.frame_renderer import validate_png
from storytoon.raju_demo_video import _check_audio_has_speech
from storytoon.scene_video_encoder import validate_video
from storytoon.video_audio_sync import validate_audio_stream
from storytoon.video_config import load_config
from storytoon.video_validator import inspect_video

DEMO_DIR = PROJECT_ROOT / "output" / "custom_character_demo" / "raju"


class TestRajuVideoDemo(unittest.TestCase):
    """Validate isolated Raju audio, lip-sync, frames, MP4s, and production isolation."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.config = load_config()
        cls.validation_report = json.loads(
            (DEMO_DIR / "manifests" / "video_validation_report.json").read_text(encoding="utf-8")
        )

    def test_isolated_voice_profiles_and_mp3_audio_valid(self) -> None:
        for lang, fname in (("en", "raju_voice_profiles.json"), ("te", "raju_voice_profiles_te.json")):
            prof = json.loads((DEMO_DIR / "scripts" / fname).read_text(encoding="utf-8"))
            self.assertIn("raju", prof)
            manifest = json.loads(
                (DEMO_DIR / "audio" / lang / f"audio_manifest_{lang}.json").read_text(encoding="utf-8")
            )
            self.assertEqual(len(manifest["scenes"]), 3)
            for scene in manifest["scenes"]:
                mp3 = PROJECT_ROOT / scene["dialogues"][0]["audio_path"]
                self.assertTrue(mp3.is_file())
                self.assertGreater(get_audio_duration(mp3), 1.0)

        # Production voice profiles must remain untouched
        for lang in ("en", "te"):
            prod_profiles = load_voice_profiles(lang)
            self.assertNotIn("raju", prod_profiles)
            self.assertEqual(tuple(sorted(prod_profiles.keys())), ("leo", "maya", "pip", "professor_oakley"))

    def test_timelines_and_lipsync_valid(self) -> None:
        valid_mouths = {"neutral", "closed", "open", "wide", "rounded", "narrow"}
        for lang in ("en", "te"):
            lip = json.loads((DEMO_DIR / "timelines" / f"lip_sync_{lang}.json").read_text(encoding="utf-8"))
            anim = json.loads((DEMO_DIR / "timelines" / f"animation_{lang}.json").read_text(encoding="utf-8"))
            self.assertEqual(lip["fps"], 30)
            self.assertEqual(anim["fps"], 30)
            self.assertEqual(len(anim["scenes"]), 3)

            observed_mouths = set()
            observed_actions = set()
            for sc in anim["scenes"]:
                for fr in sc["frames"]:
                    observed_mouths.add(fr["mouth_shape"])
                    observed_actions.add(fr["active_action"])
            self.assertTrue(observed_mouths.issubset(valid_mouths))
            self.assertGreaterEqual(len(observed_mouths), 4)
            self.assertTrue({"waving", "walking", "pointing", "talking", "jumping"}.issubset(observed_actions))

    def test_html_preview_and_rendered_frames_valid(self) -> None:
        html_path = DEMO_DIR / "previews" / "raju_complete_cartoon.html"
        self.assertTrue(html_path.is_file())
        html_text = html_path.read_text(encoding="utf-8")
        self.assertIn("renderRajuDemoFrame", html_text)
        self.assertIn("Hello, friends! My name is Raju.", html_text)
        telugu_escaped = json.dumps("హలో స్నేహితులారా!", ensure_ascii=True).strip('"')
        self.assertTrue(
            "హలో స్నేహితులారా!" in html_text or telugu_escaped in html_text,
            "Telugu dialogue missing from HTML preview payload",
        )

        for lang in ("en", "te"):
            f_manifest = json.loads((DEMO_DIR / "manifests" / f"frames_{lang}.json").read_text(encoding="utf-8"))
            self.assertEqual(f_manifest["width"], 1920)
            self.assertEqual(f_manifest["height"], 1080)
            self.assertEqual(f_manifest["js_errors"], [])
            for sc in f_manifest["scenes"]:
                folder = PROJECT_ROOT / sc["frame_directory"]
                first_png = folder / (sc["frame_pattern"] % sc["start_number"])
                last_png = folder / (sc["frame_pattern"] % (sc["start_number"] + sc["frame_count"] - 1))
                self.assertTrue(validate_png(first_png, 1920, 1080))
                self.assertTrue(validate_png(last_png, 1920, 1080))

    def test_all_four_mp4_videos_valid_and_synced(self) -> None:
        for lang in ("en", "te"):
            f_manifest = json.loads((DEMO_DIR / "manifests" / f"frames_{lang}.json").read_text(encoding="utf-8"))
            total_frames = f_manifest["total_frames"]
            total_dur = f_manifest["total_duration_seconds"]

            for variant, fname in (
                ("dialogue", f"raju_demo_{lang}.mp4"),
                ("enhanced", f"raju_demo_{lang}_enhanced.mp4"),
            ):
                mp4_path = DEMO_DIR / "videos" / fname
                self.assertTrue(mp4_path.is_file(), f"Missing MP4: {mp4_path}")
                self.assertGreater(mp4_path.stat().st_size, 100_000)

                stream_info = inspect_video(mp4_path, self.config)
                self.assertEqual(stream_info["width"], 1920)
                self.assertEqual(stream_info["height"], 1080)
                self.assertEqual(stream_info["video_codec"], "h264")
                self.assertEqual(stream_info["audio_codec"], "aac")

                vcheck = validate_video(mp4_path, total_frames)
                self.assertEqual(vcheck["decoded_frames"], total_frames)

                acheck = validate_audio_stream(mp4_path, total_dur, self.config)
                self.assertLessEqual(acheck["duration_difference"], 0.08)

                energy = _check_audio_has_speech(mp4_path, self.config)
                self.assertGreater(energy["rms"], 0.01)

    def test_production_registry_and_existing_characters_untouched(self) -> None:
        expected = ("leo", "maya", "pip", "professor_oakley")
        self.assertEqual(tuple(sorted(CATALOG_CHARACTERS.keys())), expected)
        self.assertEqual(tuple(RIG_CHARACTERS), expected)


if __name__ == "__main__":
    unittest.main(verbosity=2)
