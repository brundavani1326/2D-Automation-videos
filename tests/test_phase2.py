"""Automated integration tests for StoryToon Phase 2."""

import json
import unittest
from pathlib import Path
import xml.etree.ElementTree as ET

from storytoon.catalog import (
    CHARACTERS,
    BACKGROUNDS,
    ALLOWED_EMOTIONS,
    SUGGESTED_ACTIONS,
)

from storytoon.asset_registry import (
    get_character_asset,
    get_background_asset,
    resolve_story_assets,
)

from storytoon.asset_validator import (
    validate_svg,
    validate_character_assets,
    validate_background_assets,
    validate_scene_files,
    REQUIRED_CHARACTER_GROUPS,
)

from storytoon.expression_engine import generate_expression
from storytoon.action_engine import generate_action
from storytoon.schema import validate_scene_script

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ASSETS_ROOT = PROJECT_ROOT / "assets"


class TestStoryToonPhase2(unittest.TestCase):

    def test_base_character_assets(self):

        for character_id in CHARACTERS:
            with self.subTest(character=character_id):

                path = (
                    ASSETS_ROOT
                    / "characters"
                    / character_id
                    / "base.svg"
                )

                self.assertTrue(
                    validate_svg(
                        path, 400, 600,
                        REQUIRED_CHARACTER_GROUPS,
                    )
                )

    def test_background_assets(self):

        for background_id in BACKGROUNDS:
            with self.subTest(background=background_id):

                path = get_background_asset(background_id)

                self.assertTrue(
                    validate_svg(path, 1920, 1080)
                )

    def test_all_character_assets(self):

        counts = validate_character_assets()

        self.assertEqual(counts["base"], 4)
        self.assertEqual(counts["expressions"], 32)
        self.assertEqual(counts["actions"], 32)

    def test_all_background_assets(self):

        self.assertEqual(
            validate_background_assets(), 5
        )

    def test_expression_generation(self):

        base = (
            ASSETS_ROOT
            / "characters"
            / "leo"
            / "base.svg"
        )

        original = base.read_bytes()

        path = generate_expression("leo", "happy")

        self.assertTrue(path.is_file())

        self.assertTrue(
            validate_svg(
                path, 400, 600,
                REQUIRED_CHARACTER_GROUPS,
            )
        )

        self.assertEqual(base.read_bytes(), original)

    def test_action_generation(self):

        path = generate_action("maya", "waving")

        self.assertTrue(path.is_file())

        self.assertTrue(
            validate_svg(
                path, 400, 600,
                REQUIRED_CHARACTER_GROUPS,
            )
        )

    def test_combined_variant(self):

        path = get_character_asset(
            "leo", "excited", "pointing"
        )

        self.assertEqual(
            path.name,
            "excited_pointing.svg"
        )

        self.assertTrue(
            validate_svg(
                path, 400, 600,
                REQUIRED_CHARACTER_GROUPS,
            )
        )

    def test_unknown_character_rejected(self):

        with self.assertRaises(ValueError):
            get_character_asset("unknown_character")

    def test_unknown_background_rejected(self):

        with self.assertRaises(ValueError):
            get_background_asset("unknown_background")

    def test_unknown_emotion_rejected(self):

        with self.assertRaises(ValueError):
            get_character_asset(
                "leo", "unknown_emotion", "standing"
            )

    def test_unknown_action_rejected_by_engine(self):

        with self.assertRaises(ValueError):
            generate_action("leo", "unknown_action")

    def test_unsupported_action_fallback(self):

        path = get_character_asset(
            "leo", "happy", "unsupported_action"
        )

        self.assertEqual(
            path.name, "happy_standing.svg"
        )

        self.assertTrue(path.is_file())

    def test_story_asset_resolution(self):

        path = PROJECT_ROOT / "output" / "scenes.json"

        story = json.loads(
            path.read_text(encoding="utf-8")
        )

        validate_scene_script(story)

        original = json.dumps(story, sort_keys=True)

        resolved = resolve_story_assets(story)

        self.assertEqual(
            resolved["title"], story["title"]
        )

        self.assertEqual(
            len(resolved["scenes"]),
            len(story["scenes"]),
        )

        for scene in resolved["scenes"]:

            background = (
                PROJECT_ROOT / scene["background_asset"]
            )

            self.assertTrue(background.is_file())

            for character in scene["characters"]:

                asset = (
                    PROJECT_ROOT / character["asset_path"]
                )

                self.assertTrue(asset.is_file())

                self.assertIn(
                    character["resolved_action"],
                    SUGGESTED_ACTIONS,
                )

        self.assertEqual(
            json.dumps(story, sort_keys=True),
            original,
        )

    def test_saved_scene_mapping(self):

        scenes, placements = validate_scene_files()

        self.assertGreater(scenes, 0)
        self.assertGreater(placements, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
