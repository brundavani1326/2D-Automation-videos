"""Validate StoryToon visual assets and resolved scene data."""

import json
import sys
from pathlib import Path
import xml.etree.ElementTree as ET

from storytoon.catalog import (
    CHARACTERS,
    BACKGROUNDS,
    ALLOWED_EMOTIONS,
    SUGGESTED_ACTIONS,
)

from storytoon.schema import validate_scene_script

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ASSETS_ROOT = PROJECT_ROOT / "assets"

SVG_NS = "http://www.w3.org/2000/svg"

REQUIRED_CHARACTER_GROUPS = {
    "head",
    "eyes",
    "mouth",
    "torso",
    "left_arm",
    "right_arm",
    "left_leg",
    "right_leg",
}


def validate_svg(path, width, height, required_groups=None):

    if not path.is_file():
        raise FileNotFoundError(f"Missing asset: {path}")

    root = ET.parse(path).getroot()

    if root.tag != f"{{{SVG_NS}}}svg":
        raise ValueError(f"Invalid SVG root: {path}")

    if root.get("width") != str(width):
        raise ValueError(f"Incorrect SVG width: {path}")

    if root.get("height") != str(height):
        raise ValueError(f"Incorrect SVG height: {path}")

    ids = [
        element.get("id")
        for element in root.iter()
        if element.get("id")
    ]

    if len(ids) != len(set(ids)):
        raise ValueError(f"Duplicate SVG IDs: {path}")

    if required_groups:
        missing = required_groups - set(ids)

        if missing:
            raise ValueError(
                f"Missing groups in {path}: {sorted(missing)}"
            )

    return True


def validate_character_assets():

    counts = {
        "base": 0,
        "expressions": 0,
        "actions": 0,
        "variants": 0,
    }

    for character_id in CHARACTERS:

        directory = (
            ASSETS_ROOT / "characters" / character_id
        )

        validate_svg(
            directory / "base.svg",
            400,
            600,
            REQUIRED_CHARACTER_GROUPS,
        )

        counts["base"] += 1

        for emotion in ALLOWED_EMOTIONS:

            validate_svg(
                directory / "expressions" / f"{emotion}.svg",
                400,
                600,
                REQUIRED_CHARACTER_GROUPS,
            )

            counts["expressions"] += 1

        for action in SUGGESTED_ACTIONS:

            validate_svg(
                directory / "actions" / f"{action}.svg",
                400,
                600,
                REQUIRED_CHARACTER_GROUPS,
            )

            counts["actions"] += 1

        for variant in (directory / "variants").glob("*.svg"):

            validate_svg(
                variant,
                400,
                600,
                REQUIRED_CHARACTER_GROUPS,
            )

            counts["variants"] += 1

        print(f"[OK] Character assets: {character_id}")

    return counts


def validate_background_assets():

    count = 0

    for background_id in BACKGROUNDS:

        path = (
            ASSETS_ROOT
            / "backgrounds"
            / f"{background_id}.svg"
        )

        validate_svg(path, 1920, 1080)

        count += 1

        print(f"[OK] Background: {background_id}")

    return count


def validate_resolved_asset_path(relative_path):

    path = (PROJECT_ROOT / relative_path).resolve()

    if not path.is_relative_to(ASSETS_ROOT.resolve()):
        raise ValueError(
            f"Asset path outside assets directory: {relative_path}"
        )

    if not path.is_file():
        raise FileNotFoundError(
            f"Resolved asset not found: {relative_path}"
        )

    if path.suffix.lower() != ".svg":
        raise ValueError(f"Unsupported asset format: {path}")

    return path


def validate_scene_files():

    original_path = PROJECT_ROOT / "output" / "scenes.json"

    resolved_path = (
        PROJECT_ROOT / "output" / "resolved_scenes.json"
    )

    original = json.loads(
        original_path.read_text(encoding="utf-8")
    )

    validate_scene_script(original)

    print("[OK] Original scene JSON validated")

    resolved = json.loads(
        resolved_path.read_text(encoding="utf-8")
    )

    if original["title"] != resolved["title"]:
        raise ValueError("Story title mismatch")

    if len(original["scenes"]) != len(resolved["scenes"]):
        raise ValueError("Scene count mismatch")

    placements = 0

    for source, scene in zip(
        original["scenes"],
        resolved["scenes"],
    ):

        if source["scene_number"] != scene["scene_number"]:
            raise ValueError("Scene number mismatch")

        if source["background_id"] != scene["background_id"]:
            raise ValueError("Background ID mismatch")

        background = validate_resolved_asset_path(
            scene["background_asset"]
        )

        expected_background = (
            ASSETS_ROOT
            / "backgrounds"
            / f"{scene['background_id']}.svg"
        ).resolve()

        if background != expected_background:
            raise ValueError("Incorrect background mapping")

        validate_svg(background, 1920, 1080)

        if source["dialogue"] != scene["dialogue"]:
            raise ValueError("Scene dialogue mismatch")

        if len(source["characters"]) != len(scene["characters"]):
            raise ValueError("Character count mismatch")

        for original_character, character in zip(
            source["characters"],
            scene["characters"],
        ):

            for key, value in original_character.items():

                if character.get(key) != value:
                    raise ValueError(
                        f"Character field mismatch: {key}"
                    )

            action = character["action"]

            expected_action = (
                action if action in SUGGESTED_ACTIONS
                else "standing"
            )

            if character["resolved_action"] != expected_action:
                raise ValueError("Resolved action mismatch")

            asset = validate_resolved_asset_path(
                character["asset_path"]
            )

            expected = (
                ASSETS_ROOT
                / "characters"
                / character["character_id"]
                / "variants"
                / (
                    character["emotion"]
                    + "_"
                    + expected_action
                    + ".svg"
                )
            ).resolve()

            if asset != expected:
                raise ValueError("Incorrect character mapping")

            validate_svg(
                asset,
                400,
                600,
                REQUIRED_CHARACTER_GROUPS,
            )

            placements += 1

        print(
            f"[OK] Scene {scene['scene_number']} asset mapping"
        )

    return len(resolved["scenes"]), placements


def validate_all_assets():

    print("STORYTOON ASSET VALIDATION")
    print("=" * 45)

    characters = validate_character_assets()
    backgrounds = validate_background_assets()

    scenes, placements = validate_scene_files()

    total = sum(characters.values()) + backgrounds

    print("\nVALIDATION SUMMARY")
    print("=" * 45)

    print(f"Base characters: {characters['base']}")
    print(f"Expressions: {characters['expressions']}")
    print(f"Actions: {characters['actions']}")
    print(f"Combined variants: {characters['variants']}")
    print(f"Backgrounds: {backgrounds}")
    print(f"Total SVG assets: {total}")
    print(f"Resolved scenes: {scenes}")
    print(f"Character placements: {placements}")

    print("\n[SUCCESS] All asset validation checks passed.")

    return True


if __name__ == "__main__":

    try:
        validate_all_assets()

    except Exception as error:
        print(f"[ERROR] {error}", file=sys.stderr)
        raise SystemExit(1)
