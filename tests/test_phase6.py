"""StoryToon Phase 6 video integration tests."""

import json
import unittest
import wave

from pathlib import Path

from storytoon.video_config import (
    load_config,
    validate_config,
    get_ffmpeg,
)

from storytoon.frame_renderer import validate_png

from storytoon.video_validator import sha256_file

ROOT = Path(__file__).resolve().parent.parent

OUTPUT = ROOT / "output"

VIDEO = OUTPUT / "video"

MANIFESTS = VIDEO / "manifests"

LANGUAGES = ("en", "te")


def read_json(path):

    return json.loads(
        path.read_text(encoding="utf-8-sig")
    )


class TestStoryToonPhase6(unittest.TestCase):

    def test_video_configuration(self):

        config = validate_config(load_config())

        self.assertEqual(config["width"], 1920)

        self.assertEqual(config["height"], 1080)

        self.assertEqual(config["fps"], 30)

        self.assertEqual(
            config["video_codec"],
            "libx264"
        )

    def test_ffmpeg_available(self):

        self.assertTrue(
            Path(get_ffmpeg()).is_file()
        )

    def test_render_preflight(self):

        data = read_json(
            MANIFESTS / "render_preflight.json"
        )

        self.assertEqual(
            data["status"], "ready"
        )

    def test_rendered_frames(self):

        config = load_config()

        for language in LANGUAGES:

            data = read_json(
                MANIFESTS / f"frames_{language}.json"
            )

            total = 0

            for scene in data["scenes"]:

                folder = ROOT / scene["frame_directory"]

                count = scene["frame_count"]

                for index in range(
                    scene["start_number"],
                    scene["start_number"] + count
                ):

                    path = (
                        folder
                        / (scene["frame_pattern"] % index)
                    )

                    self.assertTrue(path.is_file())

                    self.assertTrue(
                        validate_png(
                            path,
                            config["width"],
                            config["height"]
                        )
                    )

                total += count

            self.assertEqual(
                total,
                data["total_frames"]
            )

    def test_silent_videos(self):

        for language in LANGUAGES:

            data = read_json(
                MANIFESTS
                / f"scene_videos_{language}.json"
            )

            for scene in data["scenes"]:

                path = ROOT / scene["video_path"]

                self.assertTrue(path.is_file())

                self.assertGreater(
                    path.stat().st_size, 0
                )

                self.assertFalse(scene["has_audio"])

    def test_synchronized_videos(self):

        for language in LANGUAGES:

            data = read_json(
                MANIFESTS
                / f"synced_videos_{language}.json"
            )

            for scene in data["scenes"]:

                self.assertTrue(scene["has_audio"])

                self.assertTrue(
                    (ROOT / scene["video_path"]).is_file()
                )

                self.assertLessEqual(
                    scene["duration_difference_seconds"],
                    0.05
                )

    def test_complete_videos(self):

        for language in LANGUAGES:

            data = read_json(
                MANIFESTS
                / f"complete_video_{language}.json"
            )

            self.assertTrue(
                (ROOT / data["video_path"]).is_file()
            )

            self.assertEqual(
                data["decoded_frames"],
                data["total_frames"]
            )

    def test_scene_sequence(self):

        for language in LANGUAGES:

            data = read_json(
                MANIFESTS
                / f"complete_video_{language}.json"
            )

            cursor = 0

            for chapter in data["chapters"]:

                self.assertEqual(
                    chapter["start_frame"],
                    cursor
                )

                cursor = chapter["end_frame"]

            self.assertEqual(
                cursor,
                data["total_frames"]
            )

    def test_sound_library(self):

        assets = [
            "music/adventure_theme.wav",
            "ambience/sunny_park.wav",
            "ambience/forest_clearing.wav",
            "ambience/science_lab.wav",
            "sfx/compass_chime.wav",
            "sfx/magical_gear.wav",
            "sfx/tracker_motor.wav",
        ]

        for filename in assets:

            path = (
                ROOT / "assets" / "audio" / filename
            )

            self.assertTrue(path.is_file())

            with wave.open(str(path), "rb") as wav:

                self.assertEqual(
                    wav.getframerate(),
                    48000
                )

                self.assertGreater(
                    wav.getnframes(), 0
                )

    def test_enhanced_audio(self):

        for language in LANGUAGES:

            path = (
                OUTPUT / "audio" / "enhanced"
                / language
                / "enhanced_audio_manifest.json"
            )

            data = read_json(path)

            with wave.open(
                str(ROOT / data["complete_audio"]),
                "rb"
            ) as wav:

                self.assertEqual(
                    wav.getnframes(),
                    data["total_samples"]
                )

    def test_enhanced_videos(self):

        for language in LANGUAGES:

            data = read_json(
                MANIFESTS
                / f"enhanced_video_{language}.json"
            )

            self.assertTrue(
                data["enhanced_audio"]
            )

            self.assertTrue(
                (ROOT / data["video_path"]).is_file()
            )

    def test_multilingual_consistency(self):

        english = read_json(
            MANIFESTS / "complete_video_en.json"
        )

        telugu = read_json(
            MANIFESTS / "complete_video_te.json"
        )

        for field in (
            "title",
            "width",
            "height",
            "fps",
            "total_scenes",
        ):

            self.assertEqual(
                english[field],
                telugu[field]
            )

    def test_export_integrity(self):

        data = read_json(
            OUTPUT / "exports" / "manifests"
            / "latest_export.json"
        )

        self.assertEqual(data["status"], "ready")

        for video in data["videos"]:

            path = ROOT / video["download_path"]

            self.assertTrue(path.is_file())

            self.assertEqual(
                sha256_file(path),
                video["sha256"]
            )

    def test_final_validation_report(self):

        data = read_json(
            MANIFESTS / "final_validation_report.json"
        )

        self.assertEqual(
            data["status"], "passed"
        )

        self.assertEqual(
            data["total_videos_validated"], 4
        )

        for video in data["videos"]:

            self.assertEqual(
                video["status"], "passed"
            )


if __name__ == "__main__":

    unittest.main(verbosity=2)
