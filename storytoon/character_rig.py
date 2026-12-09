"""StoryToon SVG character animation rig."""

import json
import copy
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

CHARACTERS_DIR = ROOT / "assets" / "characters"

RIGS_DIR = (
    ROOT / "assets" / "animations" / "rigs"
)

SVG_NS = "http://www.w3.org/2000/svg"

ET.register_namespace("", SVG_NS)

CHARACTERS = (
    "leo",
    "maya",
    "pip",
    "professor_oakley",
)

REQUIRED_GROUPS = (
    "head",
    "eyes",
    "mouth",
    "torso",
    "left_arm",
    "right_arm",
    "left_leg",
    "right_leg",
)

OPTIONAL_GROUPS = (
    "eyebrows",
    "tail",
    "left_ear",
    "right_ear",
    "shoes",
)


def get_groups(root):

    return {
        element.get("id"): element
        for element in root.iter()
        if element.get("id")
    }


def create_rig(character_id):

    if character_id not in CHARACTERS:
        raise ValueError(
            f"Unknown character: {character_id}"
        )

    source = (
        CHARACTERS_DIR
        / character_id
        / "base.svg"
    )

    root = ET.parse(source).getroot()

    groups = get_groups(root)

    missing = [
        name
        for name in REQUIRED_GROUPS
        if name not in groups
    ]

    if missing:
        raise ValueError(
            f"{character_id}: Missing groups {missing}"
        )

    rig = {
        "character_id": character_id,

        "source": source.relative_to(
            ROOT
        ).as_posix(),

        "view_box": root.get("viewBox"),

        "body_parts": {},

        "supported_animations": [
            "idle",
            "blinking",
            "talking",
            "walking",
            "waving",
            "pointing",
            "jumping",
            "thinking",
            "sitting",
        ],
    }

    for name in (
        REQUIRED_GROUPS + OPTIONAL_GROUPS
    ):

        if name not in groups:
            continue

        element = groups[name]

        rig["body_parts"][name] = {

            "group_id": name,

            "element_type": (
                element.tag.split("}")[-1]
            ),

            "original_transform": (
                element.get("transform", "")
            ),

            "rotation": 0,

            "translation": {
                "x": 0,
                "y": 0,
            },

            "scale": {
                "x": 1,
                "y": 1,
            },

        }

    RIGS_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    destination = (
        RIGS_DIR / f"{character_id}.json"
    )

    destination.write_text(
        json.dumps(rig, indent=2),
        encoding="utf-8",
    )

    print(
        f"[OK] {character_id} | "
        f"{len(rig['body_parts'])} controllable parts"
    )

    return rig


class CharacterRig:

    def __init__(self, character_id, source=None):

        self.character_id = character_id

        if character_id not in CHARACTERS:
            raise ValueError(
                f"Unknown character: {character_id}"
            )

        path = (
            RIGS_DIR / f"{character_id}.json"
        )

        if not path.exists():
            create_rig(character_id)

        self.metadata = json.loads(
            path.read_text(encoding="utf-8")
        )

        source = (
            Path(source)
            if source is not None
            else ROOT / self.metadata["source"]
        )

        self.original_root = (
            ET.parse(source).getroot()
        )

        self.reset()


    def reset(self):

        self.root = copy.deepcopy(
            self.original_root
        )

        self.groups = get_groups(self.root)


    def get_part(self, name):

        if name not in self.groups:
            raise ValueError(
                f"Unknown body part: {name}"
            )

        return self.groups[name]


    def transform_part(
        self,
        name,
        rotation=0,
        pivot_x=0,
        pivot_y=0,
        translate_x=0,
        translate_y=0,
        scale_x=1,
        scale_y=1,
    ):

        element = self.get_part(name)

        transform = (
            f"translate({translate_x} {translate_y}) "
            f"rotate({rotation} {pivot_x} {pivot_y}) "
            f"translate({pivot_x} {pivot_y}) "
            f"scale({scale_x} {scale_y}) "
            f"translate({-pivot_x} {-pivot_y})"
        )

        original = get_groups(
            self.original_root
        )[name].get("transform", "")

        element.set(
            "transform",
            f"{transform} {original}".strip()
        )


    def save(self, destination):

        destination = Path(destination)

        destination.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        ET.ElementTree(self.root).write(
            destination,
            encoding="utf-8",
            xml_declaration=True,
        )

        ET.parse(destination)

        return destination


def generate_all_rigs():

    rigs = []

    for character_id in CHARACTERS:

        rigs.append(
            create_rig(character_id)
        )

    print("\n" + "=" * 45)
    print("CHARACTER RIG SUMMARY")
    print("=" * 45)

    print(f"Characters: {len(rigs)}")

    print(
        "Total controllable body parts:",
        sum(
            len(rig["body_parts"])
            for rig in rigs
        )
    )

    print("[SUCCESS] All character rigs generated")

    return rigs


if __name__ == "__main__":

    generate_all_rigs()
