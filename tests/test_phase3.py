"""Integration tests for StoryToon Phase 3."""

import json
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from storytoon.scene_composer import (
    load_resolved_story,
    get_character_layout,
    create_canvas,
)

from storytoon.dialogue_engine import (
    get_dialogue_frames,
    get_speaker,
    wrap_dialogue,
    add_dialogue,
)

from storytoon.prop_engine import (
    get_prop_asset,
    get_scene_props,
    validate_all_props,
)

from storytoon.batch_renderer import (
    validate_rendered_scene,
)

from storytoon.png_exporter import validate_png

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RENDER_DIR = PROJECT_ROOT / "output" / "rendered"


class TestStoryToonPhase3(unittest.TestCase):

    @classmethod
    def setUpClass(cls):

        cls.story = load_resolved_story()

        cls.manifest = json.loads(
            (RENDER_DIR / "manifest.json").read_text(
                encoding="utf-8"
            )
        )

        cls.png_manifest = json.loads(
            (RENDER_DIR / "png_manifest.json").read_text(
                encoding="utf-8"
            )
        )

    def test_canvas_resolution(self):

        root = create_canvas()

        self.assertEqual(root.get("width"), "1920")
        self.assertEqual(root.get("height"), "1080")
        self.assertEqual(
            root.get("viewBox"), "0 0 1920 1080"
        )

    def test_character_layout(self):

        for scene in self.story["scenes"]:

            for character in scene["characters"]:

                layout = get_character_layout(
                    character
                )

                self.assertGreater(layout["width"], 0)
                self.assertGreater(layout["height"], 0)

                self.assertGreaterEqual(layout["x"], 0)
                self.assertGreaterEqual(layout["y"], 0)

                self.assertLessEqual(
                    layout["x"] + layout["width"],
                    1920,
                )

                self.assertLessEqual(
                    layout["y"] + layout["height"],
                    1080,
                )

    def test_invalid_character_position(self):

        character = {
            "character_id": "leo",
            "position": "unknown",
        }

        with self.assertRaises(ValueError):

            get_character_layout(character)

    def test_dialogue_text_wrapping(self):

        text = "This is a long cartoon dialogue. " * 10

        lines = wrap_dialogue(text, width=36)

        self.assertGreater(len(lines), 1)

        for line in lines:
            self.assertLessEqual(len(line), 36)

    def test_dialogue_frames(self):

        for scene in self.story["scenes"]:

            frames = get_dialogue_frames(scene)

            self.assertGreater(len(frames), 0)

            for frame in frames:

                self.assertTrue(frame["line"])
                self.assertTrue(frame["speaker_id"])
                self.assertTrue(frame["speaker_name"])

    def test_speaker_identification(self):

        for scene in self.story["scenes"]:

            for dialogue in scene["dialogue"]:

                speaker = get_speaker(
                    scene, dialogue
                )

                self.assertEqual(
                    speaker["character_id"],
                    dialogue["speaker_id"],
                )

    def test_dialogue_layers(self):

        scene = self.story["scenes"][0]

        root = create_canvas()

        add_dialogue(root, scene, mode="both")

        ids = {
            item.get("id")
            for item in root.iter()
            if item.get("id")
        }

        self.assertIn("speech_bubble_layer", ids)
        self.assertIn("subtitle_layer", ids)

    def test_clean_scene_mode(self):

        root = create_canvas()

        add_dialogue(
            root,
            self.story["scenes"][0],
            mode="none",
        )

        ids = {
            item.get("id")
            for item in root.iter()
            if item.get("id")
        }

        self.assertNotIn("speech_bubble_layer", ids)
        self.assertNotIn("subtitle_layer", ids)

    def test_all_prop_assets(self):

        self.assertEqual(validate_all_props(), 4)

    def test_invalid_prop_rejected(self):

        with self.assertRaises(ValueError):

            get_prop_asset("unknown_prop")

    def test_sample_story_prop_mapping(self):

        for scene in self.story["scenes"]:

            props = get_scene_props(
                scene,
                self.story["title"],
            )

            self.assertGreater(len(props), 0)

            for prop in props:

                self.assertTrue(
                    get_prop_asset(
                        prop["prop_id"]
                    ).is_file()
                )

    def test_svg_manifest(self):

        self.assertEqual(
            self.manifest["total_scenes"],
            len(self.story["scenes"]),
        )

        self.assertEqual(
            self.manifest["title"],
            self.story["title"],
        )

        total_frames = 0

        for scene in self.manifest["scenes"]:

            self.assertTrue(
                validate_rendered_scene(
                    PROJECT_ROOT / scene["preview"]
                )
            )

            clean = PROJECT_ROOT / scene["clean_scene"]

            self.assertTrue(
                validate_rendered_scene(clean)
            )

            root = ET.parse(clean).getroot()

            ids = {
                item.get("id")
                for item in root.iter()
                if item.get("id")
            }

            self.assertNotIn("speech_bubble_layer", ids)
            self.assertNotIn("subtitle_layer", ids)

            for frame in scene["dialogue_frames"]:

                self.assertTrue(
                    validate_rendered_scene(
                        PROJECT_ROOT / frame["asset_path"]
                    )
                )

                total_frames += 1

        self.assertEqual(
            total_frames,
            self.manifest["total_dialogue_frames"],
        )

    def test_png_images(self):

        count = 0

        for scene in self.png_manifest["scenes"]:

            paths = [
                scene["preview"],
                scene["clean_scene"],
            ]

            paths.extend(
                frame["asset_path"]
                for frame in scene["dialogue_frames"]
            )

            for value in paths:

                path = PROJECT_ROOT / value

                self.assertTrue(path.is_file())

                self.assertEqual(
                    validate_png(path),
                    (1920, 1080),
                )

                count += 1

        self.assertEqual(
            count,
            self.png_manifest["total_png_images"],
        )

    def test_preview_gallery(self):

        path = (
            PROJECT_ROOT
            / "output"
            / "previews"
            / "index.html"
        )

        self.assertTrue(path.is_file())

        content = path.read_text(encoding="utf-8")

        self.assertIn("StoryToon Studio", content)
        self.assertIn("mainImage", content)
        self.assertIn("thumbnails", content)
        self.assertIn("requestFullscreen", content)

        for scene in self.png_manifest["scenes"]:

            filename = Path(scene["preview"]).name

            self.assertIn(filename, content)


if __name__ == "__main__":

    unittest.main(verbosity=2)
