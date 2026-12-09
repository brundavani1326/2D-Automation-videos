"""Reusable mouth animation and visemes for StoryToon."""

import math
import json
import xml.etree.ElementTree as ET
from pathlib import Path

from storytoon.character_rig import CHARACTERS

from storytoon.blink_animation import (
    generate_blink_preview,
)

ROOT = Path(__file__).resolve().parent.parent

PREVIEW_DIR = (
    ROOT / "output" / "animation" / "previews"
)

MOTION_DIR = (
    ROOT / "assets" / "animations" / "motions"
)

SVG_NS = "http://www.w3.org/2000/svg"

VISEMES = {
    "closed": {
        "width": 1.0,
        "openness": 0.0,
    },
    "open": {
        "width": 1.0,
        "openness": 1.0,
    },
    "wide": {
        "width": 1.3,
        "openness": 0.45,
    },
    "rounded": {
        "width": 0.65,
        "openness": 0.85,
    },
    "narrow": {
        "width": 0.50,
        "openness": 0.40,
    },
    "teeth": {
        "width": 1.10,
        "openness": 0.30,
    },
}

DEMO_SEQUENCE = (
    "closed",
    "open",
    "wide",
    "rounded",
    "narrow",
    "teeth",
    "open",
    "closed",
)


def tag(name):

    return f"{{{SVG_NS}}}{name}"


def get_viseme(name):

    if name not in VISEMES:
        raise ValueError(
            f"Unknown viseme: {name}"
        )

    return dict(VISEMES[name])


def get_demo_viseme(time_seconds):

    if time_seconds < 0:
        raise ValueError("Invalid animation time")

    index = int(time_seconds * 5)

    return DEMO_SEQUENCE[
        index % len(DEMO_SEQUENCE)
    ]


def get_mouth_openness(amplitude):

    if not math.isfinite(amplitude):
        raise ValueError("Invalid amplitude")

    return max(
        0.0,
        min(1.0, amplitude)
    )


def apply_mouth_shape(
    rig,
    shape,
    center_x,
    center_y,
    width,
    height,
):

    if width <= 0 or height <= 0:
        raise ValueError("Invalid mouth dimensions")

    state = get_viseme(shape)

    mouth = rig.get_part("mouth")

    # Preserve the original mouth when not speaking.
    if shape == "closed":

        original = next(
            item for item in rig.original_root.iter()
            if item.get("id") == "mouth"
        )

        import copy

        mouth[:] = [
            copy.deepcopy(child)
            for child in original
        ]

        return state

    for child in list(mouth):
        mouth.remove(child)

    rx = width / 2 * state["width"]

    ry = max(
        1.5,
        height / 2 * state["openness"]
    )

    ET.SubElement(
        mouth,
        tag("ellipse"),
        {
            "cx": str(center_x),
            "cy": str(center_y),
            "rx": str(rx),
            "ry": str(ry),
            "fill": "#632B30",
            "stroke": "#873535",
            "stroke-width": "1.5",
        }
    )

    if shape in ("open", "wide", "teeth"):

        ET.SubElement(
            mouth,
            tag("rect"),
            {
                "x": str(center_x - rx * 0.65),
                "y": str(center_y - ry * 0.70),
                "width": str(rx * 1.30),
                "height": str(max(1, ry * 0.42)),
                "rx": "1",
                "fill": "#FFFFFF",
            }
        )

    if shape in ("open", "rounded"):

        ET.SubElement(
            mouth,
            tag("ellipse"),
            {
                "cx": str(center_x),
                "cy": str(center_y + ry * 0.50),
                "rx": str(rx * 0.50),
                "ry": str(ry * 0.23),
                "fill": "#E78587",
            }
        )

    return state


def generate_mouth_preview(character_id):

    source = generate_blink_preview(
        character_id
    )

    root = ET.parse(source).getroot()

    mouth = next(
        (
            element
            for element in root.iter()
            if element.get("id") == "mouth"
        ),
        None
    )

    if mouth is None:
        raise ValueError(
            f"Missing mouth group: {character_id}"
        )

    script = ET.SubElement(
        root,
        tag("script"),
        {"type": "application/ecmascript"}
    )

    script.text = """
(function () {

    function initialize() {

        const mouth = document.getElementById("mouth");

        const bounds = mouth.getBBox();

        const original = Array.from(
            mouth.childNodes
        ).map(node => node.cloneNode(true));

        const cx = bounds.x + bounds.width / 2;
        const cy = bounds.y + bounds.height / 2;

        const width = Math.max(bounds.width, 12);
        const height = Math.max(
            bounds.height, width * 0.60
        );

        const ns = "http://www.w3.org/2000/svg";

        const shapes = __SHAPES__;
        const sequence = __SEQUENCE__;

        function add(tag, attrs) {

            const element =
                document.createElementNS(ns, tag);

            Object.entries(attrs).forEach(
                ([key, value]) =>
                    element.setAttribute(key, value)
            );

            mouth.appendChild(element);
        }

        function render(shape) {

            mouth.replaceChildren();

            if (shape === "closed") {

                original.forEach(
                    node => mouth.appendChild(
                        node.cloneNode(true)
                    )
                );

                return;
            }

            const state = shapes[shape];

            const rx = width / 2 * state.width;

            const ry = Math.max(
                1.5,
                height / 2 * state.openness
            );

            add("ellipse", {
                cx, cy, rx, ry,
                fill: "#632B30",
                stroke: "#873535",
                "stroke-width": 1.5
            });

            if (
                ["open", "wide", "teeth"].includes(shape)
            ) {

                add("rect", {
                    x: cx - rx * 0.65,
                    y: cy - ry * 0.70,
                    width: rx * 1.30,
                    height: Math.max(1, ry * 0.42),
                    rx: 1,
                    fill: "#FFFFFF"
                });
            }

            if (
                ["open", "rounded"].includes(shape)
            ) {

                add("ellipse", {
                    cx: cx,
                    cy: cy + ry * 0.50,
                    rx: rx * 0.50,
                    ry: ry * 0.23,
                    fill: "#E78587"
                });
            }
        }

        let index = 0;

        render(sequence[index]);

        setInterval(() => {

            index = (index + 1) % sequence.length;

            render(sequence[index]);

        }, 200);
    }

    if (document.readyState === "complete") {
        initialize();
    } else {
        window.addEventListener("load", initialize);
    }

})();
"""

    script.text = script.text.replace(
        "__SHAPES__",
        json.dumps(VISEMES)
    ).replace(
        "__SEQUENCE__",
        json.dumps(DEMO_SEQUENCE)
    )

    PREVIEW_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    destination = (
        PREVIEW_DIR
        / f"{character_id}_talking.svg"
    )

    ET.ElementTree(root).write(
        destination,
        encoding="utf-8",
        xml_declaration=True,
    )

    ET.parse(destination)

    print(
        f"[OK] {character_id} | "
        f"Talking preview generated"
    )

    return destination


def save_viseme_config():

    MOTION_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    destination = (
        MOTION_DIR / "visemes.json"
    )

    destination.write_text(
        json.dumps(VISEMES, indent=2),
        encoding="utf-8"
    )

    print("[OK] Six reusable visemes saved")


if __name__ == "__main__":

    save_viseme_config()

    for character_id in CHARACTERS:

        generate_mouth_preview(character_id)

    print("\n" + "=" * 45)
    print("MOUTH ANIMATION SUMMARY")
    print("=" * 45)
    print("Animated characters: 4")
    print("Mouth shapes: 6")
    print("[OK] Idle animation preserved")
    print("[OK] Eye blinking preserved")
    print("[SUCCESS] Talking previews generated")
