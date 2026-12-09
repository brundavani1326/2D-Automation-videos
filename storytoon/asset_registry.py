"""Resolve StoryToon scene data to reusable visual assets."""

from pathlib import Path

from storytoon.catalog import (
    CHARACTERS,
    BACKGROUNDS,
    ALLOWED_EMOTIONS,
    SUGGESTED_ACTIONS,
)

from storytoon.action_engine import generate_action
from storytoon.expression_engine import generate_expression

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ASSETS_ROOT = PROJECT_ROOT / "assets"


def require_file(path):
    if not path.is_file():
        raise FileNotFoundError(
            f"Asset not found: {path}"
        )
    return path


def relative_asset_path(path):
    return path.relative_to(PROJECT_ROOT).as_posix()


def get_background_asset(background_id):

    if background_id not in BACKGROUNDS:
        raise ValueError(
            f"Unknown background: {background_id}"
        )

    path = (
        ASSETS_ROOT
        / "backgrounds"
        / f"{background_id}.svg"
    )

    return require_file(path)


def get_character_asset(
    character_id,
    emotion="neutral",
    action="standing",
):

    if character_id not in CHARACTERS:
        raise ValueError(
            f"Unknown character: {character_id}"
        )

    if emotion not in ALLOWED_EMOTIONS:
        raise ValueError(
            f"Unknown emotion: {emotion}"
        )

    character_dir = (
        ASSETS_ROOT / "characters" / character_id
    )

    require_file(character_dir / "base.svg")

    # Actions in Phase 1 JSON are not restricted
    # to the suggested catalog values.
    # Unsupported actions use the standing pose.
    resolved_action = (
        action
        if action in SUGGESTED_ACTIONS
        else "standing"
    )

    expression_path = (
        character_dir
        / "expressions"
        / f"{emotion}.svg"
    )

    if not expression_path.is_file():
        generate_expression(
            character_id,
            emotion,
        )

    variant_path = (
        character_dir
        / "variants"
        / f"{emotion}_{resolved_action}.svg"
    )

    if not variant_path.is_file():
        generate_action(
            character_id,
            resolved_action,
            emotion,
        )

    return require_file(variant_path)


def resolve_scene_assets(scene):

    background = get_background_asset(
        scene["background_id"]
    )

    characters = []

    for character in scene["characters"]:

        asset = get_character_asset(
            character["character_id"],
            character["emotion"],
            character["action"],
        )

        resolved_action = (
            character["action"]
            if character["action"] in SUGGESTED_ACTIONS
            else "standing"
        )

        characters.append({
            **character,
            "resolved_action": resolved_action,
            "asset_path": relative_asset_path(asset),
        })

    return {
        **scene,
        "background_asset": relative_asset_path(
            background
        ),
        "characters": characters,
    }


def resolve_story_assets(story):

    return {
        **story,
        "scenes": [
            resolve_scene_assets(scene)
            for scene in story["scenes"]
        ],
    }
