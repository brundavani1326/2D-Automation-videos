"""StoryToon Phase 5 animation integration tests."""

import json
import math
import unittest
import wave
import xml.etree.ElementTree as ET

from pathlib import Path

from storytoon.character_rig import (
    CHARACTERS,
    CharacterRig,
    REQUIRED_GROUPS,
)

from storytoon.idle_animation import get_idle_state

from storytoon.blink_animation import (
    get_blink_schedule,
    get_eye_openness,
)

from storytoon.mouth_animation import (
    VISEMES,
    get_viseme,
)

from storytoon.lip_sync import (
    calculate_rms,
    select_mouth_shape,
)

from storytoon.locomotion_animation import (
    MOTIONS,
    get_motion_state,
)

from storytoon.gesture_animation import (
    GESTURES,
    get_gesture_state,
    select_gesture,
)

from storytoon.body_animation import (
    BODY_MOTIONS,
    get_body_state,
)

from storytoon.prop_animation import (
    PROP_MOTIONS,
    get_prop_state,
)

ROOT = Path(__file__).resolve().parent.parent

ANIMATION = ROOT / "output" / "animation"

TIMELINES = ANIMATION / "timelines"

LANGUAGES = ("en", "te")


def read_json(path):

    return json.loads(
        path.read_text(encoding="utf-8-sig")
    )


class TestStoryToonPhase5(unittest.TestCase):

    def test_character_rigs(self):

        self.assertEqual(len(CHARACTERS), 4)

        for character in CHARACTERS:

            rig = CharacterRig(character)

            for part in REQUIRED_GROUPS:

                self.assertIsNotNone(
                    rig.get_part(part)
                )

    def test_rig_reset(self):

        rig = CharacterRig("leo")

        original = ET.tostring(rig.root)

        rig.transform_part(
            "left_arm",
            rotation=20
        )

        self.assertNotEqual(
            ET.tostring(rig.root),
            original
        )

        rig.reset()

        self.assertEqual(
            ET.tostring(rig.root),
            original
        )

    def test_idle_animation(self):

        for character in CHARACTERS:

            for frame in range(180):

                state = get_idle_state(
                    character,
                    frame / 30
                )

                self.assertGreater(
                    state["scale_x"], 0
                )

                self.assertGreater(
                    state["scale_y"], 0
                )

                self.assertTrue(
                    math.isfinite(state["translate_x"])
                )

    def test_blink_animation(self):

        for character in CHARACTERS:

            events = get_blink_schedule(
                character,
                duration=10
            )

            self.assertTrue(events)

            self.assertEqual(
                get_eye_openness(0, events),
                1
            )

            for event in events:

                middle = (
                    event["start"] + event["end"]
                ) / 2

                self.assertAlmostEqual(
                    get_eye_openness(middle, events),
                    0.04,
                    places=3
                )

    def test_mouth_shapes(self):

        self.assertEqual(len(VISEMES), 6)

        for name in VISEMES:

            state = get_viseme(name)

            self.assertGreater(
                state["width"], 0
            )

            self.assertTrue(
                0 <= state["openness"] <= 1
            )

    def test_audio_amplitude(self):

        self.assertEqual(
            calculate_rms([0, 0, 0]),
            0
        )

        self.assertAlmostEqual(
            calculate_rms([16384, -16384]),
            0.5
        )

        self.assertEqual(
            select_mouth_shape(0),
            "closed"
        )

        self.assertEqual(
            select_mouth_shape(1),
            "open"
        )

    def test_locomotion(self):

        for motion in MOTIONS:

            for frame in range(180):

                state = get_motion_state(
                    motion,
                    frame / 30
                )

                self.assertAlmostEqual(
                    state["left_arm"]
                    + state["right_arm"],
                    0
                )

                self.assertAlmostEqual(
                    state["left_leg"]
                    + state["right_leg"],
                    0
                )

                self.assertLessEqual(
                    state["body_y"], 0
                )

    def test_gesture_animation(self):

        self.assertEqual(len(GESTURES), 6)

        for gesture in GESTURES:

            for frame in range(180):

                state = get_gesture_state(
                    gesture,
                    frame / 30
                )

                self.assertLessEqual(
                    abs(state["left_arm"]), 180
                )

                self.assertLessEqual(
                    abs(state["right_arm"]), 180
                )

        self.assertEqual(
            select_gesture(
                "standing",
                "happy",
                speaking=True
            ),
            "talking"
        )

    def test_body_animation(self):

        for action in BODY_MOTIONS:

            for frame in range(180):

                state = get_body_state(
                    action,
                    frame / 30
                )

                self.assertGreater(
                    state["scale_x"], 0
                )

                self.assertGreater(
                    state["scale_y"], 0
                )

        jump = get_body_state(
            "jumping", 0.72
        )

        self.assertEqual(
            jump["phase"], "airborne"
        )

        self.assertLess(
            jump["body_y"], 0
        )

    def test_prop_animation(self):

        self.assertEqual(
            len(PROP_MOTIONS), 4
        )

        for prop in PROP_MOTIONS:

            for frame in range(180):

                state = get_prop_state(
                    prop,
                    frame / 30
                )

                self.assertTrue(
                    0 <= state["glow"] <= 1
                )

                self.assertTrue(
                    math.isfinite(state["rotation"])
                )

    def test_lip_sync_timelines(self):

        for language in LANGUAGES:

            timeline = read_json(
                TIMELINES / f"lip_sync_{language}.json"
            )

            self.assertEqual(
                timeline["language"], language
            )

            total = 0

            for scene in timeline["scenes"]:

                for dialogue in scene["dialogues"]:

                    frames = dialogue["mouth_frames"]

                    self.assertEqual(
                        len(frames),
                        dialogue["end_frame"]
                        - dialogue["start_frame"]
                    )

                    for index, frame in enumerate(frames):

                        self.assertEqual(
                            frame["frame"], index
                        )

                        self.assertTrue(
                            0 <= frame["openness"] <= 1
                        )

                        self.assertIn(
                            frame["mouth_shape"],
                            VISEMES
                        )

                    total += len(frames)

            self.assertEqual(
                total,
                timeline["total_mouth_frames"]
            )

    def test_animation_timeline(self):

        for language in LANGUAGES:

            timeline = read_json(
                TIMELINES / f"animation_{language}.json"
            )

            self.assertEqual(
                timeline["fps"], 30
            )

            cursor = 0

            for scene in timeline["scenes"]:

                self.assertEqual(
                    scene["global_start_frame"],
                    cursor
                )

                self.assertEqual(
                    len(scene["frames"]),
                    scene["duration_frames"]
                )

                for index, frame in enumerate(
                    scene["frames"]
                ):

                    self.assertEqual(
                        frame["frame"], index
                    )

                    self.assertEqual(
                        frame["global_frame"],
                        cursor + index
                    )

                cursor += scene["duration_frames"]

            self.assertEqual(
                cursor,
                timeline["total_frames"]
            )

    def test_speaker_synchronization(self):

        for language in LANGUAGES:

            timeline = read_json(
                TIMELINES / f"animation_{language}.json"
            )

            for scene in timeline["scenes"]:

                for frame in scene["frames"]:

                    speakers = []

                    for actor in frame["characters"]:

                        if actor["speaking"]:

                            speakers.append(
                                actor["character_id"]
                            )

                        else:

                            self.assertEqual(
                                actor["mouth_openness"],
                                0
                            )

                            self.assertEqual(
                                actor["mouth_shape"],
                                "closed"
                            )

                    self.assertLessEqual(
                        len(speakers), 1
                    )

                    if frame["subtitle"]:

                        self.assertEqual(
                            speakers,
                            [frame["subtitle"]["speaker_id"]]
                        )

                    else:

                        self.assertFalse(speakers)

    def test_audio_video_duration_alignment(self):

        for language in LANGUAGES:

            timeline = read_json(
                TIMELINES / f"animation_{language}.json"
            )

            for scene in timeline["scenes"]:

                path = ROOT / scene["audio_path"]

                self.assertTrue(path.is_file())

                with wave.open(str(path), "rb") as wav:

                    self.assertEqual(
                        wav.getnframes() * timeline["fps"],
                        scene["duration_frames"]
                        * wav.getframerate()
                    )

    def test_multilingual_scene_consistency(self):

        english = read_json(
            TIMELINES / "animation_en.json"
        )

        telugu = read_json(
            TIMELINES / "animation_te.json"
        )

        self.assertEqual(
            len(english["scenes"]),
            len(telugu["scenes"])
        )

        for en, te in zip(
            english["scenes"],
            telugu["scenes"]
        ):

            for key in (
                "scene_number",
                "background_id",
                "characters",
                "props",
            ):

                self.assertEqual(
                    en[key], te[key]
                )

    def test_animated_preview_file(self):

        path = (
            ANIMATION / "previews"
            / "complete_cartoon.html"
        )

        self.assertTrue(path.is_file())

        content = path.read_text(
            encoding="utf-8"
        )

        for value in (
            "StoryToon Studio",
            "English",
            "Telugu",
            "renderStoryFrame",
            "loadStoryScene",
            "requestAnimationFrame",
        ):

            self.assertIn(value, content)


if __name__ == "__main__":

    unittest.main(verbosity=2)
