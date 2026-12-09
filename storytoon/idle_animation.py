"""Continuous idle animation for StoryToon characters."""

import math
import argparse
import copy
import xml.etree.ElementTree as ET

from pathlib import Path

from storytoon.character_rig import (
    CharacterRig,
    CHARACTERS,
)

ROOT = Path(__file__).resolve().parent.parent

PREVIEW_DIR = (
    ROOT / "output" / "animation" / "previews"
)

SVG_NS = "http://www.w3.org/2000/svg"

FPS = 30
DURATION = 6

# Initial movement settings for each character.
MOTION_SETTINGS = {
    "leo": {
        "breathing": 0.012,
        "body_sway": 1.8,
        "period": 3.0,
    },
    "maya": {
        "breathing": 0.010,
        "body_sway": 1.4,
        "period": 3.0,
    },
    "pip": {
        "breathing": 0.018,
        "body_sway": 2.5,
        "period": 2.0,
    },
    "professor_oakley": {
        "breathing": 0.008,
        "body_sway": 1.0,
        "period": 6.0,
    },
}


def tag(name):

    return f"{{{SVG_NS}}}{name}"


def get_idle_state(character_id, time_seconds):

    settings = MOTION_SETTINGS[character_id]

    phase = (
        2 * math.pi * time_seconds
        / settings["period"]
    )

    breathing = (
        math.sin(phase) + 1
    ) / 2

    return {
        "scale_x": 1 + (
            breathing * settings["breathing"] * 0.35
        ),
        "scale_y": 1 + (
            breathing * settings["breathing"]
        ),
        "translate_x": (
            math.sin(phase)
            * settings["body_sway"]
        ),
        "translate_y": 0,
    }


def apply_idle_animation(rig, time_seconds):

    rig.reset()

    state = get_idle_state(
        rig.character_id,
        time_seconds
    )

    # Scale around the approximate ground position
    # to keep the character's feet anchored.
    pivot_x = 200
    pivot_y = 560

    wrapper = ET.Element(
        tag("g"),
        {"id": "idle_motion_layer"}
    )

    wrapper.set(
        "transform",
        (
            f"translate({state['translate_x']} 0) "
            f"translate({pivot_x} {pivot_y}) "
            f"scale({state['scale_x']} {state['scale_y']}) "
            f"translate({-pivot_x} {-pivot_y})"
        )
    )

    for child in list(rig.root):

        if child.tag.split("}")[-1] in (
            "defs", "title", "desc", "metadata"
        ):
            continue

        rig.root.remove(child)
        wrapper.append(child)

    rig.root.append(wrapper)

    return rig.root


def generate_idle_frames(
    character_id,
    duration=DURATION,
    fps=FPS,
):

    if duration <= 0 or fps <= 0:
        raise ValueError("Invalid animation settings")

    rig = CharacterRig(character_id)

    count = round(duration * fps)

    directory = (
        ROOT / "output" / "animation"
        / "frames" / "idle" / character_id
    )

    directory.mkdir(
        parents=True,
        exist_ok=True,
    )

    for index in range(count):

        time_seconds = index / fps

        apply_idle_animation(
            rig,
            time_seconds
        )

        destination = (
            directory / f"frame_{index:04d}.svg"
        )

        rig.save(destination)

    print(
        f"[OK] {character_id} | "
        f"{count} animation frames generated"
    )

    return count


def generate_animated_preview(character_id):

    rig = CharacterRig(character_id)

    root = copy.deepcopy(rig.original_root)

    group = ET.Element(
        tag("g"),
        {"id": "idle_preview_layer"}
    )

    settings = MOTION_SETTINGS[character_id]

    for child in list(root):

        if child.tag.split("}")[-1] in (
            "defs", "title", "desc", "metadata"
        ):
            continue

        root.remove(child)
        group.append(child)

    period = str(settings["period"]) + "s"

    sway = settings["body_sway"]

    motion = ET.SubElement(
        group,
        tag("animateTransform"),
        {
            "attributeName": "transform",
            "type": "translate",
            "values": f"0 0;{sway} 0;0 0;{-sway} 0;0 0",
            "dur": period,
            "repeatCount": "indefinite",
        }
    )

    outer = ET.SubElement(
        root,
        tag("g"),
        {
            "transform": "translate(200 560)"
        }
    )

    scaling = ET.SubElement(
        outer,
        tag("g")
    )

    scale_x = 1 + settings["breathing"] * 0.35
    scale_y = 1 + settings["breathing"]

    ET.SubElement(
        scaling,
        tag("animateTransform"),
        {
            "attributeName": "transform",
            "type": "scale",
            "values": f"1 1;{scale_x} {scale_y};1 1",
            "dur": period,
            "repeatCount": "indefinite",
        }
    )

    inner = ET.SubElement(
        scaling,
        tag("g"),
        {
            "transform": "translate(-200 -560)"
        }
    )

    inner.append(group)

    PREVIEW_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    destination = (
        PREVIEW_DIR
        / f"{character_id}_idle.svg"
    )

    ET.ElementTree(root).write(
        destination,
        encoding="utf-8",
        xml_declaration=True,
    )

    ET.parse(destination)

    print(
        f"[OK] Animated preview: {destination.name}"
    )

    return destination


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--frames",
        action="store_true"
    )

    args = parser.parse_args()

    total = 0

    for character_id in CHARACTERS:

        generate_animated_preview(character_id)

        if args.frames:

            total += generate_idle_frames(
                character_id
            )

    print("\n" + "=" * 45)
    print("IDLE ANIMATION SUMMARY")
    print("=" * 45)

    print("Animated characters: 4")

    if args.frames:
        print(f"Total SVG frames: {total}")

    print("[SUCCESS] Idle animations generated")
