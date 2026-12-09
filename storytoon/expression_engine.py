"""Generate facial expression variations from StoryToon SVG characters."""

from pathlib import Path
import xml.etree.ElementTree as ET

from storytoon.catalog import ALLOWED_EMOTIONS

SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ASSETS_ROOT = PROJECT_ROOT / "assets"

CHARACTERS = {
    "leo": {
        "mouth": (200, 195),
        "eye_centers": (165, 235),
        "brow_y": 125,
        "brow_color": "#493022",
        "mouth_color": "#8B3535",
    },
    "maya": {
        "mouth": (200, 195),
        "eye_centers": (165, 235),
        "brow_y": 116,
        "brow_color": "#3D2926",
        "mouth_color": "#913F48",
    },
    "pip": {
        "mouth": (200, 305),
        "eye_centers": (160, 240),
        "brow_y": 214,
        "brow_color": "#A84C19",
        "mouth_color": "#57382D",
    },
    "professor_oakley": {
        "mouth": (200, 209),
        "eye_centers": (165, 235),
        "brow_y": 121,
        "brow_color": "#F5F5F5",
        "mouth_color": "#8B3535",
    },
}


def tag(name):
    return f"{{{SVG_NS}}}{name}"


def find_group(root, group_id):
    for element in root.iter():
        if element.get("id") == group_id:
            return element

    return None


def clear_group(group):
    for child in list(group):
        group.remove(child)


def add_shape(group, name, **attributes):
    attributes = {
        key.replace("_", "-"): str(value)
        for key, value in attributes.items()
    }

    return ET.SubElement(
        group,
        tag(name),
        attributes,
    )


def update_mouth(group, emotion, config, character_id):
    clear_group(group)

    x, y = config["mouth"]
    color = config["mouth_color"]

    width = 18 if character_id == "professor_oakley" else 24

    if emotion == "neutral":
        add_shape(
            group, "path",
            d=f"M{x-width} {y} H{x+width}",
            fill="none",
            stroke=color,
            stroke_width=4,
            stroke_linecap="round",
        )

    elif emotion in ("happy", "excited"):
        depth = 27 if emotion == "excited" else 18

        add_shape(
            group, "path",
            d=f"M{x-width} {y-5} Q{x} {y+depth} {x+width} {y-5} Z",
            fill=color,
        )

        add_shape(
            group, "path",
            d=f"M{x-width+5} {y-3} H{x+width-5}",
            stroke="#FFFFFF",
            stroke_width=4,
        )

    elif emotion in ("sad", "angry"):
        add_shape(
            group, "path",
            d=f"M{x-width} {y+8} Q{x} {y-16} {x+width} {y+8}",
            fill="none",
            stroke=color,
            stroke_width=4,
            stroke_linecap="round",
        )

    elif emotion in ("surprised", "scared"):
        add_shape(
            group, "ellipse",
            cx=x,
            cy=y,
            rx=12,
            ry=15 if emotion == "surprised" else 11,
            fill=color,
        )

    elif emotion == "curious":
        add_shape(
            group, "path",
            d=f"M{x-width} {y} Q{x} {y+12} {x+width} {y-5}",
            fill="none",
            stroke=color,
            stroke_width=4,
            stroke_linecap="round",
        )


def update_eyes(group, emotion):
    scale = {
        "neutral": 1.0,
        "happy": 0.9,
        "sad": 0.9,
        "angry": 0.65,
        "surprised": 1.2,
        "curious": 1.0,
        "scared": 1.15,
        "excited": 1.1,
    }[emotion]

    for element in group.iter():
        if element.tag == tag("ellipse"):
            if element.get("ry"):
                original = float(element.get("ry"))
                element.set("ry", str(original * scale))

        if (
            emotion == "scared"
            and element.tag == tag("circle")
            and element.get("fill") not in ("#FFFFFF", "#fff")
        ):
            if element.get("r"):
                original = float(element.get("r"))
                element.set("r", str(original * 0.8))


def update_eyebrows(root, emotion, config):
    group = find_group(root, "eyebrows")

    if group is None:
        return

    clear_group(group)

    y = config["brow_y"]
    color = config["brow_color"]

    for index, x in enumerate(config["eye_centers"]):

        if emotion == "angry":
            start = y-7 if index == 0 else y+7
            end = y+7 if index == 0 else y-7
            d = f"M{x-16} {start} L{x+16} {end}"

        elif emotion == "sad":
            start = y+7 if index == 0 else y-7
            end = y-7 if index == 0 else y+7
            d = f"M{x-16} {start} L{x+16} {end}"

        elif emotion in ("surprised", "scared", "excited"):
            d = f"M{x-16} {y-8} Q{x} {y-22} {x+16} {y-8}"

        elif emotion == "curious":
            offset = 8 if index == 0 else 0
            d = f"M{x-16} {y-offset} Q{x} {y-10-offset} {x+16} {y-offset}"

        else:
            d = f"M{x-16} {y} Q{x} {y-10} {x+16} {y}"

        add_shape(
            group, "path",
            d=d,
            fill="none",
            stroke=color,
            stroke_width=6,
            stroke_linecap="round",
        )


def generate_expression(character_id, emotion):
    if character_id not in CHARACTERS:
        raise ValueError(
            f"Unknown character: {character_id}"
        )

    if emotion not in ALLOWED_EMOTIONS:
        raise ValueError(
            f"Unsupported emotion: {emotion}"
        )

    character_dir = (
        ASSETS_ROOT / "characters" / character_id
    )

    base_path = character_dir / "base.svg"

    if not base_path.is_file():
        raise FileNotFoundError(base_path)

    tree = ET.parse(base_path)
    root = tree.getroot()

    mouth = find_group(root, "mouth")
    eyes = find_group(root, "eyes")

    if mouth is None or eyes is None:
        raise ValueError(
            f"Missing facial groups in {base_path}"
        )

    config = CHARACTERS[character_id]

    update_mouth(
        mouth, emotion, config, character_id
    )

    update_eyes(eyes, emotion)
    update_eyebrows(root, emotion, config)

    output_dir = character_dir / "expressions"
    output_dir.mkdir(parents=True, exist_ok=True)

    output_path = output_dir / f"{emotion}.svg"

    tree.write(
        output_path,
        encoding="utf-8",
        xml_declaration=True,
    )

    return output_path


def generate_all_expressions():
    generated = []

    for character_id in CHARACTERS:
        for emotion in ALLOWED_EMOTIONS:
            path = generate_expression(
                character_id, emotion
            )

            generated.append(path)

            print(
                f"[OK] {character_id}/{emotion}.svg"
            )

    return generated


if __name__ == "__main__":
    files = generate_all_expressions()

    print(
        f"\n[SUCCESS] Generated {len(files)} expression assets."
    )
