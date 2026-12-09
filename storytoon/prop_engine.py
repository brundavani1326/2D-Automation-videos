"""Reusable prop placement for StoryToon scenes."""

import base64
import xml.etree.ElementTree as ET
from pathlib import Path

from storytoon.asset_validator import validate_svg

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROPS_DIR = PROJECT_ROOT / "assets" / "props"

SVG_NS = "http://www.w3.org/2000/svg"

ALLOWED_PROPS = {
    "compass",
    "glowing_gear",
    "weather_tracker",
    "blueprint",
}

# Initial mapping for The Mysterious Compass.
SAMPLE_STORY_PROPS = {
    1: [
        {
            "prop_id": "compass",
            "x": 860,
            "y": 790,
            "width": 190,
        },
    ],
    2: [
        {
            "prop_id": "compass",
            "x": 690,
            "y": 810,
            "width": 170,
        },
    ],
    3: [
        {
            "prop_id": "glowing_gear",
            "x": 690,
            "y": 780,
            "width": 210,
        },
    ],
    4: [
        {
            "prop_id": "weather_tracker",
            "x": 1150,
            "y": 690,
            "width": 230,
        },
        {
            "prop_id": "blueprint",
            "x": 650,
            "y": 810,
            "width": 160,
        },
    ],
}


def tag(name):
    return f"{{{SVG_NS}}}{name}"


def get_prop_asset(prop_id):

    if prop_id not in ALLOWED_PROPS:
        raise ValueError(
            f"Unknown prop: {prop_id}"
        )

    path = PROPS_DIR / f"{prop_id}.svg"

    validate_svg(path, 480, 400)

    return path


def get_scene_props(scene, story_title=""):

    # Explicit props override sample story mapping.
    if "props" in scene:
        return scene["props"]

    if story_title.strip().casefold() == "the mysterious compass":

        return SAMPLE_STORY_PROPS.get(
            scene["scene_number"], []
        )

    return []


def prop_data_uri(path):

    encoded = base64.b64encode(
        path.read_bytes()
    ).decode("ascii")

    return "data:image/svg+xml;base64," + encoded


def add_props(root, scene, story_title=""):

    props = get_scene_props(
        scene, story_title
    )

    layer = ET.SubElement(
        root,
        tag("g"),
        {"id": "prop_layer"},
    )

    for index, prop in enumerate(props):

        prop_id = prop["prop_id"]

        path = get_prop_asset(prop_id)

        x = float(prop["x"])
        y = float(prop["y"])
        width = float(prop["width"])

        # Preserve original prop aspect ratio.
        height = width * (400 / 480)

        if width <= 0:
            raise ValueError("Invalid prop width")

        if (
            x < 0 or y < 0
            or x + width > 1920
            or y + height > 1080
        ):
            raise ValueError(
                f"Prop outside canvas: {prop_id}"
            )

        ET.SubElement(
            layer,
            tag("image"),
            {
                "id": f"prop_{index}_{prop_id}",
                "data-prop": prop_id,
                "x": str(x),
                "y": str(y),
                "width": str(width),
                "height": str(height),
                "href": prop_data_uri(path),
                "preserveAspectRatio": "xMidYMid meet",
            },
        )

        print(
            f"  [PROP] {prop_id} "
            f"| x={x} | y={y}"
        )

    return layer


def validate_all_props():

    for prop_id in sorted(ALLOWED_PROPS):

        get_prop_asset(prop_id)

        print(f"[OK] Prop: {prop_id}")

    return len(ALLOWED_PROPS)


if __name__ == "__main__":

    count = validate_all_props()

    print(
        f"[SUCCESS] {count} prop assets validated."
    )
