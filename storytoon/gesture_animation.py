"""Hand and arm gesture animations for StoryToon."""

import math
import json
import html
import re

from pathlib import Path

from storytoon.character_rig import CHARACTERS
from storytoon.blink_animation import generate_blink_preview

ROOT = Path(__file__).resolve().parent.parent

PREVIEW_DIR = (
    ROOT / "output" / "animation" / "previews"
    / "gestures"
)

MOTION_DIR = (
    ROOT / "assets" / "animations" / "motions"
)

FPS = 30

GESTURES = {

    "standing": {
        "left_base": 0,
        "right_base": 0,
        "left_swing": 1.5,
        "right_swing": 1.5,
        "period": 3.0,
    },

    "waving": {
        "left_base": 0,
        "right_base": -135,
        "left_swing": 2,
        "right_swing": 12,
        "period": 0.8,
    },

    "pointing": {
        "left_base": 0,
        "right_base": -80,
        "left_swing": 2,
        "right_swing": 3,
        "period": 2.0,
    },

    "talking": {
        "left_base": 25,
        "right_base": -35,
        "left_swing": 12,
        "right_swing": 15,
        "period": 1.8,
    },

    "thinking": {
        "left_base": 0,
        "right_base": -150,
        "left_swing": 1,
        "right_swing": 3,
        "period": 3.0,
    },

    "excited": {
        "left_base": 135,
        "right_base": -135,
        "left_swing": 10,
        "right_swing": 10,
        "period": 0.9,
    },
}


def get_gesture_state(
    gesture,
    time_seconds,
    direction=1,
    intensity=1.0,
):

    if gesture not in GESTURES:
        raise ValueError(
            f"Unsupported gesture: {gesture}"
        )

    if direction not in (-1, 1):
        raise ValueError("Invalid direction")

    if not math.isfinite(time_seconds):
        raise ValueError("Invalid time")

    if time_seconds < 0:
        raise ValueError("Invalid time")

    if not math.isfinite(intensity):
        raise ValueError("Invalid intensity")

    if not 0 <= intensity <= 1:
        raise ValueError("Intensity must be between 0 and 1")

    settings = GESTURES[gesture]

    phase = (
        2 * math.pi * time_seconds
        / settings["period"]
    )

    left = (
        settings["left_base"]
        + math.sin(phase)
        * settings["left_swing"]
    ) * intensity

    right = (
        settings["right_base"]
        + math.sin(phase + math.pi / 2)
        * settings["right_swing"]
    ) * intensity

    if direction == -1:

        left, right = -right, -left

    return {
        "left_arm": round(left, 6),
        "right_arm": round(right, 6),
        "gesture": gesture,
    }


def select_gesture(action, emotion, speaking=False):

    if action in (
        "waving",
        "pointing",
        "thinking",
    ):
        return action

    if action in (
        "walking",
        "running",
        "jumping",
        "sitting",
    ):
        return "standing"

    if speaking or action == "talking":
        return "talking"

    if emotion == "excited":
        return "excited"

    return "standing"


def generate_gesture_preview(character_id):

    source = generate_blink_preview(
        character_id
    )

    svg = source.read_text(encoding="utf-8")

    svg = re.sub(
        r"<\?xml[^>]*\?>",
        "",
        svg,
        count=1
    )

    page = """<!DOCTYPE html>
<html>
<head>
<meta charset="UTF-8">
<meta name="viewport"
content="width=device-width, initial-scale=1.0">

<title>StoryToon Gesture Studio</title>

<style>

* {
    box-sizing: border-box;
}

body {
    margin: 0;
    padding: 24px;
    background: #0f172a;
    color: white;
    font-family: Arial, sans-serif;
}

.panel {
    max-width: 900px;
    margin: auto;
    padding: 24px;
    background: #1e293b;
    border: 1px solid #334155;
    border-radius: 20px;
}

.brand {
    color: #a78bfa;
    font-size: 25px;
    font-weight: bold;
}

.stage {
    background: linear-gradient(
        135deg, #dbeafe, #bfdbfe
    );
    border-radius: 15px;
    overflow: hidden;
    margin: 20px 0;
}

.stage svg {
    display: block;
    width: 100%;
    height: 480px;
    overflow: visible;
}

.toolbar {
    display: flex;
    flex-wrap: wrap;
    gap: 12px;
    align-items: center;
    margin: 16px 0;
}

button, select {
    background: #334155;
    color: white;
    border: 1px solid #64748b;
    border-radius: 9px;
    padding: 12px 18px;
    cursor: pointer;
    font-size: 15px;
}

button:hover {
    background: #475569;
}

input[type=range] {
    accent-color: #a78bfa;
}

#status {
    color: #86efac;
}

</style>
</head>

<body>

<div class="panel">

    <div class="brand">StoryToon Gesture Studio</div>

    <h1>__CHARACTER__</h1>

    <div class="stage">
        __SVG__
    </div>

    <div class="toolbar">

        <label>Gesture:</label>

        <select id="gesture">

            <option value="standing">Standing</option>
            <option value="waving">Waving</option>
            <option value="pointing">Pointing</option>
            <option value="talking">Talking</option>
            <option value="thinking">Thinking</option>
            <option value="excited">Excited</option>

        </select>

        <button id="play">Pause</button>
        <button id="reset">Reset</button>

    </div>

    <div class="toolbar">

        <label>Gesture intensity:</label>

        <input id="intensity"
               type="range"
               min="0"
               max="1"
               step="0.05"
               value="1">

        <span id="intensityLabel">100%</span>

    </div>

    <div class="toolbar">

        <label>Speed:</label>

        <input id="speed"
               type="range"
               min="0.25"
               max="2"
               step="0.25"
               value="1">

        <span id="speedLabel">1x</span>

    </div>

    <div class="toolbar">

        <label>Gesture direction:</label>

        <select id="direction">

            <option value="1">Right</option>
            <option value="-1">Left</option>

        </select>

    </div>

    <p id="status">Gesture animation active</p>

</div>

<script>

const gestures = __GESTURES__;

const get = id => document.getElementById(id);

const svg = document.querySelector(".stage svg");

const parts = {};

for (const name of ["left_arm", "right_arm"]) {

    const element = svg.querySelector(
        "[id='" + name + "']"
    );

    if (!element) {

        throw new Error(
            "Missing body part: " + name
        );
    }

    const bounds = element.getBBox();

    parts[name] = {
        element,
        original: element.getAttribute("transform") || "",
        x: bounds.x + bounds.width / 2,
        y: bounds.y + bounds.height * 0.12
    };
}

function rotatePart(name, angle) {

    const part = parts[name];

    part.element.setAttribute(
        "transform",
        part.original
        + " rotate("
        + angle + " "
        + part.x + " "
        + part.y + ")"
    );
}

let playing = true;
let elapsed = 0;
let previous = null;

let currentLeft = 0;
let currentRight = 0;

function update(timestamp) {

    if (previous === null) {

        previous = timestamp;
    }

    const delta = Math.min(
        (timestamp - previous) / 1000,
        0.05
    );

    previous = timestamp;

    if (playing) {

        const speed = Number(get("speed").value);

        const intensity =
            Number(get("intensity").value);

        const direction =
            Number(get("direction").value);

        const gesture = get("gesture").value;

        const settings = gestures[gesture];

        elapsed += delta * speed;

        const phase = (
            elapsed * 2 * Math.PI
            / settings.period
        );

        let left = (
            settings.left_base
            + Math.sin(phase)
            * settings.left_swing
        ) * intensity;

        let right = (
            settings.right_base
            + Math.sin(phase + Math.PI / 2)
            * settings.right_swing
        ) * intensity;

        if (direction === -1) {

            [left, right] = [-right, -left];

        }

        // Smooth transitions between gesture poses.
        const smoothing =
            1 - Math.exp(-delta * 12);

        currentLeft +=
            (left - currentLeft) * smoothing;

        currentRight +=
            (right - currentRight) * smoothing;

        rotatePart("left_arm", currentLeft);
        rotatePart("right_arm", currentRight);

    }

    requestAnimationFrame(update);
}

get("play").onclick = () => {

    playing = !playing;

    get("play").textContent =
        playing ? "Pause" : "Play";

    get("status").textContent =
        playing ? "Gesture animation active" : "Paused";
};

get("reset").onclick = () => {

    elapsed = 0;

    currentLeft = 0;
    currentRight = 0;

    get("gesture").value = "standing";

    rotatePart("left_arm", 0);
    rotatePart("right_arm", 0);

    get("status").textContent = "Standing";
};

get("gesture").onchange = () => {

    elapsed = 0;

    get("status").textContent =
        get("gesture").value + " gesture selected";
};

get("intensity").oninput = () => {

    get("intensityLabel").textContent =
        Math.round(
            Number(get("intensity").value) * 100
        ) + "%";
};

get("speed").oninput = () => {

    get("speedLabel").textContent =
        get("speed").value + "x";
};

requestAnimationFrame(update);

</script>

</body>
</html>
"""

    page = page.replace(
        "__CHARACTER__",
        html.escape(
            character_id.replace("_", " ").title()
        )
    )

    page = page.replace("__SVG__", svg)

    page = page.replace(
        "__GESTURES__",
        json.dumps(GESTURES)
    )

    PREVIEW_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    destination = (
        PREVIEW_DIR
        / f"{character_id}_gestures.html"
    )

    destination.write_text(
        page,
        encoding="utf-8"
    )

    print(
        f"[OK] {character_id}: "
        f"{destination.name}"
    )

    return destination


def save_gesture_config():

    MOTION_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    destination = (
        MOTION_DIR / "gestures.json"
    )

    destination.write_text(
        json.dumps(GESTURES, indent=2),
        encoding="utf-8"
    )

    print("[OK] Gesture settings saved")


if __name__ == "__main__":

    save_gesture_config()

    for character_id in CHARACTERS:

        generate_gesture_preview(character_id)

    print("\n" + "=" * 45)
    print("GESTURE ANIMATION SUMMARY")
    print("=" * 45)

    print(f"Characters: {len(CHARACTERS)}")
    print(f"Gesture types: {len(GESTURES)}")

    print("[OK] Smooth gesture transitions")
    print("[OK] Adjustable gesture intensity")
    print("[OK] Gesture direction control")
    print("[OK] Idle and blinking preserved")

    print("[SUCCESS] Gesture previews generated")
