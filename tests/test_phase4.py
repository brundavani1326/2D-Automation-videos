"""Integration tests for StoryToon multilingual audio."""

import json
import unittest
import wave
from pathlib import Path

from storytoon.audio_engine import (
    load_voice_profiles,
    get_voice_profile,
    get_audio_duration,
)

ROOT = Path(__file__).resolve().parent.parent

AUDIO = ROOT / "output" / "audio"

LANGUAGES = ("en", "te")

CHARACTERS = {
    "leo",
    "maya",
    "pip",
    "professor_oakley",
}


def read_json(path):

    return json.loads(
        path.read_text(encoding="utf-8-sig")
    )


class TestStoryToonPhase4(unittest.TestCase):

    def test_english_voice_profiles(self):

        profiles = load_voice_profiles("en")

        self.assertEqual(set(profiles), CHARACTERS)

        for profile in profiles.values():

            self.assertTrue(
                profile["voice"].startswith("en-")
            )

    def test_telugu_voice_profiles(self):

        profiles = load_voice_profiles("te")

        self.assertEqual(set(profiles), CHARACTERS)

        for profile in profiles.values():

            self.assertTrue(
                profile["voice"].startswith("te-IN-")
            )

    def test_invalid_language(self):

        with self.assertRaises(ValueError):

            load_voice_profiles("invalid")

    def test_invalid_character(self):

        with self.assertRaises(ValueError):

            get_voice_profile("unknown", "en")

    def test_english_voice_samples(self):

        for character in CHARACTERS:

            path = (
                AUDIO / "samples"
                / f"{character}.mp3"
            )

            self.assertTrue(path.is_file())

            self.assertGreater(
                get_audio_duration(path), 0
            )

    def test_telugu_voice_samples(self):

        for character in CHARACTERS:

            path = (
                AUDIO / "samples" / "telugu"
                / f"{character}.mp3"
            )

            self.assertTrue(path.is_file())

            self.assertGreater(
                get_audio_duration(path), 0
            )

    def test_telugu_story_structure(self):

        english = read_json(
            ROOT / "output/resolved_scenes.json"
        )

        telugu = read_json(
            ROOT / "output/resolved_scenes_te.json"
        )

        self.assertEqual(
            len(english["scenes"]),
            len(telugu["scenes"])
        )

        for en, te in zip(
            english["scenes"], telugu["scenes"]
        ):

            self.assertEqual(
                en["scene_number"],
                te["scene_number"]
            )

            self.assertEqual(
                en["background_id"],
                te["background_id"]
            )

            self.assertEqual(
                en["characters"],
                te["characters"]
            )

            self.assertEqual(
                len(en["dialogue"]),
                len(te["dialogue"])
            )

            for a, b in zip(
                en["dialogue"], te["dialogue"]
            ):

                self.assertEqual(
                    a["speaker_id"],
                    b["speaker_id"]
                )

                self.assertTrue(
                    any(
                        0x0C00 <= ord(char) <= 0x0C7F
                        for char in b["line"]
                    )
                )

    def test_audio_manifests(self):

        for language in LANGUAGES:

            manifest = read_json(
                AUDIO / f"audio_manifest_{language}.json"
            )

            self.assertEqual(
                manifest["language"], language
            )

            self.assertEqual(
                manifest["total_scenes"], 4
            )

            self.assertGreater(
                manifest["total_duration_seconds"], 0
            )

    def test_dialogue_audio_files(self):

        for language in LANGUAGES:

            manifest = read_json(
                AUDIO / f"audio_manifest_{language}.json"
            )

            for scene in manifest["scenes"]:

                for dialogue in scene["dialogues"]:

                    path = ROOT / dialogue["audio_path"]

                    self.assertTrue(path.is_file())

                    self.assertGreater(
                        get_audio_duration(path), 0
                    )

    def test_animation_timelines(self):

        for language in LANGUAGES:

            timeline = read_json(
                AUDIO / "timing"
                / f"timeline_{language}.json"
            )

            self.assertEqual(timeline["fps"], 30)

            cursor = 0

            for scene in timeline["scenes"]:

                self.assertEqual(
                    scene["global_start_frame"],
                    cursor
                )

                previous_end = 0

                for dialogue in scene["dialogues"]:

                    self.assertGreaterEqual(
                        dialogue["start_frame"],
                        previous_end
                    )

                    self.assertGreater(
                        dialogue["end_frame"],
                        dialogue["start_frame"]
                    )

                    self.assertLessEqual(
                        dialogue["end_frame"],
                        scene["duration_frames"]
                    )

                    previous_end = dialogue["end_frame"]

                cursor += scene["duration_frames"]

                self.assertEqual(
                    scene["global_end_frame"],
                    cursor
                )

            self.assertEqual(
                cursor,
                timeline["total_frames"]
            )

    def test_scene_audio_tracks(self):

        for language in LANGUAGES:

            manifest = read_json(
                AUDIO / "scenes" / language
                / "scene_audio_manifest.json"
            )

            self.assertEqual(
                len(manifest["scenes"]), 4
            )

            for scene in manifest["scenes"]:

                path = ROOT / scene["audio_path"]

                with wave.open(str(path), "rb") as wav:

                    self.assertEqual(
                        wav.getframerate(), 48000
                    )

                    self.assertEqual(
                        wav.getnchannels(), 1
                    )

                    self.assertEqual(
                        wav.getsampwidth(), 2
                    )

                    self.assertEqual(
                        wav.getnframes(),
                        scene["duration_frames"] * 1600
                    )

    def test_complete_story_audio(self):

        for language in LANGUAGES:

            path = (
                AUDIO / "scenes" / language
                / "complete_story.wav"
            )

            timeline = read_json(
                AUDIO / "timing"
                / f"timeline_{language}.json"
            )

            with wave.open(str(path), "rb") as wav:

                expected_samples = (
                    timeline["total_frames"] * 1600
                )

                self.assertEqual(
                    wav.getnframes(),
                    expected_samples
                )

    def test_audio_preview_gallery(self):

        path = (
            ROOT / "output" / "previews"
            / "audio_preview.html"
        )

        self.assertTrue(path.is_file())

        content = path.read_text(encoding="utf-8")

        for value in (
            "StoryToon Studio",
            "English",
            "Telugu",
            "timeupdate",
            "subtitle",
            "requestFullscreen",
        ):

            self.assertIn(value, content)

    def test_preview_asset_references(self):

        manifest = read_json(
            ROOT / "output/rendered/png_manifest.json"
        )

        for scene in manifest["scenes"]:

            self.assertTrue(
                (ROOT / scene["clean_scene"]).is_file()
            )


if __name__ == "__main__":

    unittest.main(verbosity=2)
