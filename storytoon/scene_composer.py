"""Compose complete StoryToon cartoon scenes."""

import json
from storytoon.prop_engine import add_props

from storytoon.dialogue_engine import (
    add_dialogue,
    get_dialogue_frames,
)
import base64
import xml.etree.ElementTree as ET
from pathlib import Path

from storytoon.asset_validator import (
    validate_resolved_asset_path,
    validate_scene_files,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent

OUTPUT_DIR = (
    PROJECT_ROOT / "output" / "rendered" / "svg"
)

SVG_NS = "http://www.w3.org/2000/svg"

ET.register_namespace("", SVG_NS)

CANVAS_WIDTH = 1920
CANVAS_HEIGHT = 1080

GROUND_Y = 960

POSITIONS = {
    "left": 480,
    "center": 960,
    "right": 1440,
}

CHARACTER_HEIGHTS = {
    "leo": 650,
    "maya": 630,
    "pip": 420,
    "professor_oakley": 740,
}


def tag(name):
    return f"{{{SVG_NS}}}{name}"


def svg_data_uri(path):

    content = path.read_bytes()

    encoded = base64.b64encode(
        content
    ).decode("ascii")

    return (
        "data:image/svg+xml;base64,"
        + encoded
    )


def create_canvas():

    root = ET.Element(
        tag("svg"),
        {
            "width": str(CANVAS_WIDTH),
            "height": str(CANVAS_HEIGHT),
            "viewBox": (
                f"0 0 {CANVAS_WIDTH} {CANVAS_HEIGHT}"
            ),
        },
    )

    ET.SubElement(
        root,
        tag("rect"),
        {
            "width": str(CANVAS_WIDTH),
            "height": str(CANVAS_HEIGHT),
            "fill": "#FFFFFF",
        },
    )

    return root


def add_background(root, scene):

    path = validate_resolved_asset_path(
        scene["background_asset"]
    )

    layer = ET.SubElement(
        root,
        tag("g"),
        {"id": "background_layer"},
    )

    ET.SubElement(
        layer,
        tag("image"),
        {
            "id": "scene_background",
            "x": "0",
            "y": "0",
            "width": str(CANVAS_WIDTH),
            "height": str(CANVAS_HEIGHT),
            "href": svg_data_uri(path),
            "preserveAspectRatio": "none",
        },
    )

    return layer


def get_character_layout(character):

    character_id = character["character_id"]
    position = character["position"]

    if position not in POSITIONS:
        raise ValueError(
            f"Invalid character position: {position}"
        )

    height = CHARACTER_HEIGHTS.get(
        character_id, 650
    )

    # Preserve the original 400:600 aspect ratio.
    width = height * (400 / 600)

    center_x = POSITIONS[position]

    x = center_x - width / 2

    # Character assets have bottom padding.
    # Align the approximate shadow baseline.
    ground_ratio = 560 / 600

    y = GROUND_Y - height * ground_ratio

    return {
        "x": round(x, 2),
        "y": round(y, 2),
        "width": round(width, 2),
        "height": height,
    }


def add_characters(root, scene):

    layer = ET.SubElement(
        root,
        tag("g"),
        {"id": "character_layer"},
    )

    for index, character in enumerate(
        scene["characters"]
    ):

        character_id = character["character_id"]

        path = validate_resolved_asset_path(
            character["asset_path"]
        )

        layout = get_character_layout(
            character
        )

        group = ET.SubElement(
            layer,
            tag("g"),
            {
                "id": f"character_{index}_{character_id}",
                "data-character": character_id,
                "data-position": character["position"],
                "data-emotion": character["emotion"],
                "data-action": character["resolved_action"],
            },
        )

        character_svg = ET.parse(path).getroot()

        # Namespace internal IDs to avoid conflicts
        # between multiple characters in one scene.
        prefix = f"char_{index}_{character_id}_"

        id_map = {
            element.get("id"): prefix + element.get("id")
            for element in character_svg.iter()
            if element.get("id")
        }

        for element in character_svg.iter():

            if element.get("id") in id_map:
                element.set(
                    "id",
                    id_map[element.get("id")]
                )

            for key, value in list(element.attrib.items()):
                if key == "id":
                    continue

                for original_id, new_id in id_map.items():

                    value = value.replace(
                        f"url(#{original_id})",
                        f"url(#{new_id})"
                    )

                    if value == f"#{original_id}":
                        value = f"#{new_id}"

                element.set(key, value)

        character_svg.set("x", str(layout["x"]))
        character_svg.set("y", str(layout["y"]))
        character_svg.set("width", str(layout["width"]))
        character_svg.set("height", str(layout["height"]))
        character_svg.set("overflow", "visible")
        character_svg.set(
            "preserveAspectRatio",
            "xMidYMid meet"
        )

        group.append(character_svg)

        print(
            f"  [CHARACTER] "
            f"{character_id} | "
            f"{character['position']} | "
            f"{character['emotion']} | "
            f"{character['resolved_action']}"
        )

    return layer


def compose_scene(
    scene,
    dialogue_index=0,
    dialogue_mode="both",
    frame_output=False,
    story_title=None,
):

    number = scene["scene_number"]

    root = create_canvas()

    title = ET.SubElement(
        root,
        tag("title"),
    )

    title.text = f"StoryToon Scene {number}"

    add_background(root, scene)

    add_characters(root, scene)

    if story_title is None:
        story_title = load_resolved_story()["title"]

    add_props(
        root,
        scene,
        story_title=story_title,
    )

    dialogue = add_dialogue(
        root,
        scene,
        dialogue_index=dialogue_index,
        mode=dialogue_mode,
    )

    if dialogue:
        print(
            f"  [DIALOGUE] "
            f"{dialogue['speaker_name']}: "
            f"{dialogue['line']}"
        )

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    if frame_output:

        filename = (
            f"scene_{number:03d}"
            f"_dialogue_{dialogue_index + 1:03d}"
            f"_{dialogue_mode}.svg"
        )

    else:

        filename = f"scene_{number:03d}.svg"

    output_path = OUTPUT_DIR / filename

    tree = ET.ElementTree(root)

    tree.write(
        output_path,
        encoding="utf-8",
        xml_declaration=True,
    )

    ET.parse(output_path)

    print(f"[OK] Rendered: {output_path.name}")

    return output_path


def load_resolved_story():

    path = (
        PROJECT_ROOT
        / "output"
        / "resolved_scenes.json"
    )

    return json.loads(
        path.read_text(encoding="utf-8")
    )


def compose_story():

    validate_scene_files()

    story = load_resolved_story()

    outputs = []

    for scene in story["scenes"]:

        print(
            f"\n[SCENE] {scene['scene_number']}"
        )

        output = compose_scene(scene)

        outputs.append(output)

    return outputs


if __name__ == "__main__":

    print("STORYTOON SCENE COMPOSITION ENGINE")
    print("=" * 45)

    validate_scene_files()

    story = load_resolved_story()

    # Initial visual test: render Scene 1 only.
    scene = story["scenes"][0]

    output = compose_scene(scene)

    print("\n[SUCCESS] First cartoon scene generated.")
    print(f"[OUTPUT] {output}")
    print("[RESOLUTION] 1920 x 1080")
