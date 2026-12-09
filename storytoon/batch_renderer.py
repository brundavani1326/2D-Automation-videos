"""Batch rendering of StoryToon cartoon scenes."""

import json
import shutil
from pathlib import Path
import xml.etree.ElementTree as ET

from storytoon.scene_composer import (
    compose_scene,
    load_resolved_story,
)

from storytoon.dialogue_engine import get_dialogue_frames

from storytoon.asset_validator import validate_scene_files

PROJECT_ROOT = Path(__file__).resolve().parent.parent

RENDER_DIR = (
    PROJECT_ROOT / "output" / "rendered"
)

SVG_DIR = RENDER_DIR / "svg"
CLEAN_DIR = RENDER_DIR / "clean"
MANIFEST_PATH = RENDER_DIR / "manifest.json"


def validate_rendered_scene(path):

    root = ET.parse(path).getroot()

    if root.get("width") != "1920":
        raise ValueError(f"Incorrect width: {path}")

    if root.get("height") != "1080":
        raise ValueError(f"Incorrect height: {path}")

    ids = [
        element.get("id")
        for element in root.iter()
        if element.get("id")
    ]

    if len(ids) != len(set(ids)):
        raise ValueError(f"Duplicate SVG IDs: {path}")

    required = {
        "background_layer",
        "character_layer",
        "prop_layer",
    }

    missing = required - set(ids)

    if missing:
        raise ValueError(
            f"Missing rendering layers: {missing}"
        )

    return True


def relative_path(path):

    return path.relative_to(
        PROJECT_ROOT
    ).as_posix()


def render_all_scenes():

    validate_scene_files()

    story = load_resolved_story()

    SVG_DIR.mkdir(parents=True, exist_ok=True)
    CLEAN_DIR.mkdir(parents=True, exist_ok=True)

    manifest = {
        "title": story["title"],
        "resolution": {
            "width": 1920,
            "height": 1080,
        },
        "scenes": [],
    }

    total_frames = 0

    for scene in story["scenes"]:

        number = scene["scene_number"]

        print("\n" + "=" * 45)
        print(f"RENDERING SCENE {number}")
        print("=" * 45)

        # Generate clean scene for future animation.
        clean_source = compose_scene(
            scene,
            dialogue_mode="none",
            story_title=story["title"],
        )

        clean_path = (
            CLEAN_DIR / f"scene_{number:03d}.svg"
        )

        shutil.copy2(clean_source, clean_path)

        validate_rendered_scene(clean_path)

        print(
            f"[OK] Clean scene: {clean_path.name}"
        )

        # Generate the main scene preview.
        preview = compose_scene(
            scene,
            dialogue_index=0,
            dialogue_mode="both",
            story_title=story["title"],
        )

        validate_rendered_scene(preview)

        frames = get_dialogue_frames(scene)

        scene_manifest = {
            "scene_number": number,
            "background_id": scene["background_id"],
            "preview": relative_path(preview),
            "clean_scene": relative_path(clean_path),
            "dialogue_frames": [],
        }

        # Generate an individual image for each dialogue.
        for index, dialogue in enumerate(frames):

            frame_path = compose_scene(
                scene,
                dialogue_index=index,
                dialogue_mode="both",
                frame_output=True,
                story_title=story["title"],
            )

            validate_rendered_scene(frame_path)

            scene_manifest["dialogue_frames"].append({
                "frame_number": index + 1,
                "speaker_id": dialogue["speaker_id"],
                "speaker_name": dialogue["speaker_name"],
                "line": dialogue["line"],
                "asset_path": relative_path(frame_path),
            })

            total_frames += 1

            print(
                f"[OK] Dialogue frame {index + 1}: "
                f"{dialogue['speaker_name']}"
            )

        manifest["scenes"].append(scene_manifest)

    manifest["total_scenes"] = len(
        manifest["scenes"]
    )

    manifest["total_dialogue_frames"] = total_frames

    MANIFEST_PATH.write_text(
        json.dumps(
            manifest,
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    print("\n" + "=" * 45)
    print("BATCH RENDERING SUMMARY")
    print("=" * 45)

    print(f"Story: {story['title']}")
    print(f"Main scenes: {len(manifest['scenes'])}")
    print(f"Clean scenes: {len(manifest['scenes'])}")
    print(f"Dialogue frames: {total_frames}")

    print(
        f"Total generated images: "
        f"{len(manifest['scenes']) * 2 + total_frames}"
    )

    print(f"Manifest: {MANIFEST_PATH}")

    print("\n[SUCCESS] All cartoon scenes rendered.")

    return manifest


if __name__ == "__main__":

    render_all_scenes()
