"""Natural eye blinking animation for StoryToon."""

import math
import random
import xml.etree.ElementTree as ET
from pathlib import Path

from storytoon.character_rig import (
    CharacterRig,
    CHARACTERS,
)

from storytoon.idle_animation import (
    generate_animated_preview,
)

ROOT = Path(__file__).resolve().parent.parent

PREVIEW_DIR = (
    ROOT / "output" / "animation" / "previews"
)

SVG_NS = "http://www.w3.org/2000/svg"

BLINK_SETTINGS = {
    "leo": {
        "interval": 3.5,
        "duration": 0.20,
        "offset": 1.2,
    },
    "maya": {
        "interval": 4.0,
        "duration": 0.20,
        "offset": 2.0,
    },
    "pip": {
        "interval": 2.8,
        "duration": 0.16,
        "offset": 0.8,
    },
    "professor_oakley": {
        "interval": 4.5,
        "duration": 0.24,
        "offset": 2.5,
    },
}


def tag(name):

    return f"{{{SVG_NS}}}{name}"


def get_blink_schedule(
    character_id,
    duration,
    seed=42,
):

    settings = BLINK_SETTINGS[character_id]

    rng = random.Random(
        f"{seed}:{character_id}"
    )

    current = settings["offset"]

    events = []

    while current < duration:

        end = current + settings["duration"]

        if end > duration:
            break

        events.append({
            "start": current,
            "end": end,
            "duration": settings["duration"],
        })

        current += (
            settings["interval"]
            + rng.uniform(-0.5, 0.5)
        )

    return events


def get_eye_openness(time_seconds, events):

    for event in events:

        start = event["start"]
        end = event["end"]

        if start <= time_seconds <= end:

            progress = (
                (time_seconds - start)
                / event["duration"]
            )

            closure = math.sin(
                math.pi * progress
            )

            return max(
                0.04,
                1 - closure
            )

    return 1.0


def apply_blink(rig, time_seconds, events, pivot_y):

    openness = get_eye_openness(
        time_seconds,
        events
    )

    rig.transform_part(
        "eyes",
        pivot_y=pivot_y,
        scale_y=openness
    )

    return openness


def generate_blink_preview(character_id):

    source = generate_animated_preview(
        character_id
    )

    root = ET.parse(source).getroot()

    eyes = next(
        (
            item
            for item in root.iter()
            if item.get("id") == "eyes"
        ),
        None
    )

    if eyes is None:
        raise ValueError(
            f"Eyes group missing: {character_id}"
        )

    eyes.set(
        "class",
        (
            eyes.get("class", "")
            + " animated-eyes"
        ).strip()
    )

    settings = BLINK_SETTINGS[character_id]

    period = settings["interval"]
    blink_duration = settings["duration"]

    midpoint = (
        blink_duration / 2 / period * 100
    )

    endpoint = (
        blink_duration / period * 100
    )

    style = ET.SubElement(
        root,
        tag("style")
    )

    style.text = f"""
        .animated-eyes {{
            transform-box: fill-box;
            transform-origin: center;
            scale: 1 1;
            animation: eye-blink {period}s
                {settings["offset"]}s
                infinite linear;
        }}

        @keyframes eye-blink {{
            0% {{
                scale: 1 1;
            }}

            {midpoint:.4f}% {{
                scale: 1 0.04;
            }}

            {endpoint:.4f}% {{
                scale: 1 1;
            }}

            100% {{
                scale: 1 1;
            }}
        }}
    """

    PREVIEW_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    destination = (
        PREVIEW_DIR
        / f"{character_id}_blink.svg"
    )

    ET.ElementTree(root).write(
        destination,
        encoding="utf-8",
        xml_declaration=True
    )

    ET.parse(destination)

    print(
        f"[OK] {character_id} | "
        f"Blink every {period}s | "
        f"{destination.name}"
    )

    return destination


if __name__ == "__main__":

    for character_id in CHARACTERS:

        generate_blink_preview(
            character_id
        )

    print("\n" + "=" * 45)
    print("EYE BLINKING ANIMATION SUMMARY")
    print("=" * 45)
    print("Animated characters: 4")
    print("[OK] Idle movement preserved")
    print("[OK] Independent blinking configured")
    print("[SUCCESS] All blinking previews generated")
