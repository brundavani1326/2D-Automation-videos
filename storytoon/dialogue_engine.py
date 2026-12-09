"""Speech bubbles and subtitles for StoryToon scenes."""

import textwrap
import xml.etree.ElementTree as ET

SVG_NS = "http://www.w3.org/2000/svg"

CANVAS_WIDTH = 1920
CANVAS_HEIGHT = 1080

POSITIONS = {
    "left": 480,
    "center": 960,
    "right": 1440,
}

SPEAKER_COLORS = {
    "leo": "#DC2626",
    "maya": "#2563EB",
    "pip": "#EA8C36",
    "professor_oakley": "#64748B",
}


def tag(name):
    return f"{{{SVG_NS}}}{name}"


def add_text(parent, text, x, y, size=36,
             color="#263238", weight="normal",
             anchor="middle"):

    element = ET.SubElement(
        parent,
        tag("text"),
        {
            "x": str(x),
            "y": str(y),
            "font-family": "Arial, sans-serif",
            "font-size": str(size),
            "font-weight": weight,
            "fill": color,
            "text-anchor": anchor,
        },
    )

    element.text = text

    return element


def get_speaker(scene, dialogue):

    speaker_id = dialogue["speaker_id"]

    for character in scene["characters"]:

        if character["character_id"] == speaker_id:
            return character

    raise ValueError(
        f"Speaker not found in scene: {speaker_id}"
    )


def wrap_dialogue(text, width=36):

    return textwrap.wrap(
        text,
        width=width,
        break_long_words=True,
        break_on_hyphens=False,
    ) or [""]


def get_dialogue_frames(scene):

    frames = []

    for dialogue in scene.get("dialogue", []):

        lines = wrap_dialogue(
            dialogue["line"], width=36
        )

        # Maximum three lines per dialogue frame.
        for index in range(0, len(lines), 3):

            frames.append({
                **dialogue,
                "line": " ".join(
                    lines[index:index + 3]
                ),
            })

    return frames


def add_speech_bubble(root, scene, dialogue):

    speaker = get_speaker(scene, dialogue)

    speaker_id = dialogue["speaker_id"]
    speaker_name = dialogue["speaker_name"]

    lines = wrap_dialogue(dialogue["line"])

    center_x = POSITIONS[speaker["position"]]

    bubble_width = 940
    bubble_height = 100 + len(lines) * 48

    x = max(
        40,
        min(
            center_x - bubble_width / 2,
            CANVAS_WIDTH - bubble_width - 40,
        ),
    )

    y = 40

    layer = ET.SubElement(
        root,
        tag("g"),
        {"id": "speech_bubble_layer"},
    )

    color = SPEAKER_COLORS.get(
        speaker_id, "#475569"
    )

    bottom = y + bubble_height

    tail_x = max(
        x + 45,
        min(center_x, x + bubble_width - 45),
    )

    # Speech bubble tail.
    ET.SubElement(
        layer,
        tag("path"),
        {
            "d": (
                f"M {tail_x - 28} {bottom - 5} "
                f"L {center_x} {bottom + 46} "
                f"L {tail_x + 28} {bottom - 5} Z"
            ),
            "fill": "#FFFFFF",
            "stroke": "#374151",
            "stroke-width": "4",
            "stroke-linejoin": "round",
        },
    )

    # Main bubble panel.
    ET.SubElement(
        layer,
        tag("rect"),
        {
            "x": str(x),
            "y": str(y),
            "width": str(bubble_width),
            "height": str(bubble_height),
            "rx": "32",
            "fill": "#FFFFFF",
            "stroke": "#374151",
            "stroke-width": "4",
        },
    )

    # Cover the border across the tail connection.
    ET.SubElement(
        layer,
        tag("rect"),
        {
            "x": str(tail_x - 23),
            "y": str(bottom - 7),
            "width": "46",
            "height": "10",
            "fill": "#FFFFFF",
        },
    )

    add_text(
        layer,
        speaker_name,
        x + bubble_width / 2,
        y + 48,
        size=30,
        color=color,
        weight="bold",
    )

    for index, line in enumerate(lines):

        add_text(
            layer,
            line,
            x + bubble_width / 2,
            y + 100 + index * 48,
            size=38,
        )

    return layer


def add_subtitles(root, dialogue):

    text = (
        dialogue["speaker_name"]
        + ": "
        + dialogue["line"]
    )

    lines = wrap_dialogue(text, width=65)

    panel_width = 1640
    panel_height = 36 + len(lines) * 43

    x = (CANVAS_WIDTH - panel_width) / 2
    y = CANVAS_HEIGHT - panel_height - 20

    layer = ET.SubElement(
        root,
        tag("g"),
        {"id": "subtitle_layer"},
    )

    ET.SubElement(
        layer,
        tag("rect"),
        {
            "x": str(x),
            "y": str(y),
            "width": str(panel_width),
            "height": str(panel_height),
            "rx": "18",
            "fill": "#111827",
            "opacity": "0.85",
        },
    )

    for index, line in enumerate(lines):

        add_text(
            layer,
            line,
            CANVAS_WIDTH / 2,
            y + 44 + index * 43,
            size=34,
            color="#FFFFFF",
        )

    return layer


def add_dialogue(
    root,
    scene,
    dialogue_index=0,
    mode="both",
):

    if mode not in (
        "bubble", "subtitles", "both", "none"
    ):
        raise ValueError(
            f"Unsupported dialogue mode: {mode}"
        )

    frames = get_dialogue_frames(scene)

    if not frames or mode == "none":
        return None

    if not 0 <= dialogue_index < len(frames):
        raise IndexError("Invalid dialogue frame index")

    dialogue = frames[dialogue_index]

    if mode in ("bubble", "both"):

        add_speech_bubble(
            root, scene, dialogue
        )

    if mode in ("subtitles", "both"):

        add_subtitles(root, dialogue)

    return dialogue
