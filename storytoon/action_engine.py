"""Generate reusable StoryToon SVG character poses."""

from pathlib import Path
import xml.etree.ElementTree as ET

from storytoon.catalog import (
    CHARACTERS,
    SUGGESTED_ACTIONS,
    ALLOWED_EMOTIONS,
)

SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ASSETS_ROOT = PROJECT_ROOT / "assets"

HUMAN_PIVOTS = {
    "left_arm": (116, 275),
    "right_arm": (284, 275),
    "left_leg": (169, 390),
    "right_leg": (231, 390),
    "head": (200, 220),
}

PIVOTS = {
    "leo": HUMAN_PIVOTS,
    "maya": HUMAN_PIVOTS,
    "professor_oakley": HUMAN_PIVOTS,
    "pip": {
        "left_arm": (124, 350),
        "right_arm": (276, 350),
        "left_leg": (172, 470),
        "right_leg": (228, 470),
        "head": (200, 320),
        "tail": (260, 480),
    },
}

POSES = {
    "standing": {},
    "walking": {
        "left_arm": -25,
        "right_arm": 25,
        "left_leg": 22,
        "right_leg": -22,
    },
    "waving": {
        "right_arm": -145,
        "head": -5,
    },
    "pointing": {
        "right_arm": -85,
        "head": -3,
    },
    "talking": {
        "right_arm": -45,
        "left_arm": 12,
        "head": -3,
    },
    "sitting": {
        "left_leg": 70,
        "right_leg": -70,
    },
    "thinking": {
        "right_arm": -150,
        "head": -8,
    },
    "jumping": {
        "left_arm": 105,
        "right_arm": -105,
        "left_leg": 18,
        "right_leg": -18,
    },
}


def find_group(root, group_id):
    for element in root.iter():
        if element.get("id") == group_id:
            return element
    return None


def append_transform(element, transform):
    existing = element.get("transform", "")
    element.set(
        "transform",
        f"{transform} {existing}".strip(),
    )


def rotate_group(root, group_id, angle, pivot):
    group = find_group(root, group_id)

    if group is None:
        raise ValueError(
            f"Missing SVG group: {group_id}"
        )

    x, y = pivot

    append_transform(
        group,
        f"rotate({angle} {x} {y})",
    )


def attach_leo_shoes(root):
    shoes = find_group(root, "shoes")

    if shoes is None:
        return

    left_leg = find_group(root, "left_leg")
    right_leg = find_group(root, "right_leg")

    for element in list(shoes):
        x = float(element.get("x", "0"))
        shoes.remove(element)

        if x < 200:
            left_leg.append(element)
        else:
            right_leg.append(element)

    for parent in root.iter():
        if shoes in list(parent):
            parent.remove(shoes)
            break


def translate_body(root, dy):
    namespace = f"{{{SVG_NS}}}"

    body = ET.Element(
        namespace + "g",
        {
            "id": "posed_body",
            "transform": f"translate(0 {dy})",
        },
    )

    for element in list(root):

        # Preserve the ground shadow and definitions.
        if element.tag in (
            namespace + "defs",
            namespace + "ellipse",
        ):
            continue

        root.remove(element)
        body.append(element)

    root.append(body)


def generate_action(character_id, action, emotion=None):

    if character_id not in CHARACTERS:
        raise ValueError(
            f"Unknown character: {character_id}"
        )

    if action not in SUGGESTED_ACTIONS:
        raise ValueError(
            f"Unsupported action: {action}"
        )

    if emotion is not None:
        if emotion not in ALLOWED_EMOTIONS:
            raise ValueError(
                f"Unsupported emotion: {emotion}"
            )

    character_dir = (
        ASSETS_ROOT / "characters" / character_id
    )

    if emotion is None:
        source = character_dir / "base.svg"

        output_dir = character_dir / "actions"
        filename = f"{action}.svg"

    else:
        source = (
            character_dir
            / "expressions"
            / f"{emotion}.svg"
        )

        output_dir = character_dir / "variants"
        filename = f"{emotion}_{action}.svg"

    if not source.is_file():
        raise FileNotFoundError(source)

    tree = ET.parse(source)
    root = tree.getroot()

    # Leo has shoes in a separate SVG group.
    # Attach them to his legs before posing.
    if character_id == "leo":
        attach_leo_shoes(root)

    for group_id, angle in POSES[action].items():

        pivot = PIVOTS[character_id][group_id]

        rotate_group(
            root,
            group_id,
            angle,
            pivot,
        )

    if character_id == "pip":
        if action in ("walking", "jumping", "waving"):
            rotate_group(
                root,
                "tail",
                -12,
                PIVOTS[character_id]["tail"],
            )

    if action == "jumping":
        translate_body(root, -35)

    elif action == "sitting":
        translate_body(
            root,
            35 if character_id == "pip" else 70,
        )

    output_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    output_path = output_dir / filename

    tree.write(
        output_path,
        encoding="utf-8",
        xml_declaration=True,
    )

    # Verify that generated XML can be parsed.
    ET.parse(output_path)

    return output_path


def generate_all_actions():
    generated = []

    for character_id in CHARACTERS:
        for action in SUGGESTED_ACTIONS:

            path = generate_action(
                character_id,
                action,
            )

            generated.append(path)

            print(
                f"[OK] {character_id}/{action}.svg"
            )

    return generated


if __name__ == "__main__":

    files = generate_all_actions()

    print(
        f"\n[SUCCESS] Generated {len(files)} action assets."
    )
