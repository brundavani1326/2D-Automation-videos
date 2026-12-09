"""Full-body cartoon animations for StoryToon."""

import math
import json
import re

from pathlib import Path

from storytoon.character_rig import CHARACTERS
from storytoon.blink_animation import generate_blink_preview

ROOT = Path(__file__).resolve().parent.parent

PREVIEW_DIR = (
    ROOT / "output" / "animation"
    / "previews" / "body"
)

MOTION_DIR = (
    ROOT / "assets" / "animations" / "motions"
)

FPS = 30

BODY_MOTIONS = {
    "standing": {
        "period": 3.0,
        "height": 0,
    },
    "jumping": {
        "period": 1.6,
        "height": 65,
    },
    "sitting": {
        "period": 3.0,
        "height": 0,
    },
    "excited": {
        "period": 0.8,
        "height": 22,
    },
    "surprised": {
        "period": 2.0,
        "height": 12,
    },
}


def get_body_state(
    action,
    time_seconds,
    intensity=1.0,
):

    if action not in BODY_MOTIONS:
        raise ValueError("Unsupported body action")

    if not math.isfinite(time_seconds):
        raise ValueError("Invalid time")

    if time_seconds < 0:
        raise ValueError("Invalid time")

    if not math.isfinite(intensity):
        raise ValueError("Invalid intensity")

    if not 0 <= intensity <= 1:
        raise ValueError("Invalid intensity")

    settings = BODY_MOTIONS[action]

    phase = (
        time_seconds % settings["period"]
        / settings["period"]
    )

    state = {
        "body_y": 0.0,
        "scale_x": 1.0,
        "scale_y": 1.0,
        "left_arm": 0.0,
        "right_arm": 0.0,
        "left_leg": 0.0,
        "right_leg": 0.0,
        "phase": "idle",
    }

    if action == "jumping":

        if phase < 0.15:

            amount = math.sin(
                math.pi * phase / 0.15
            )

            state["scale_y"] = 1 - 0.08 * amount
            state["scale_x"] = 1 + 0.04 * amount
            state["phase"] = "preparing"

        elif phase < 0.75:

            p = (phase - 0.15) / 0.60

            height = 4 * p * (1 - p)

            state["body_y"] = (
                -settings["height"] * height
            )

            state["scale_y"] = 1 + 0.04 * height
            state["scale_x"] = 1 - 0.02 * height

            state["left_arm"] = 25 * height
            state["right_arm"] = -25 * height

            state["left_leg"] = 10 * height
            state["right_leg"] = -10 * height

            state["phase"] = "airborne"

        elif phase < 0.90:

            p = (phase - 0.75) / 0.15

            amount = math.sin(math.pi * p)

            state["scale_y"] = 1 - 0.10 * amount
            state["scale_x"] = 1 + 0.05 * amount

            state["phase"] = "landing"

    elif action == "sitting":

        state["body_y"] = 35
        state["left_leg"] = 60
        state["right_leg"] = -60
        state["left_arm"] = -12
        state["right_arm"] = 12

        state["phase"] = "seated"

    elif action == "excited":

        bounce = math.sin(math.pi * phase) ** 2

        state["body_y"] = (
            -settings["height"] * bounce
        )

        state["left_arm"] = 125 + 8 * bounce
        state["right_arm"] = -125 - 8 * bounce

        state["phase"] = "excited"

    elif action == "surprised":

        reaction = math.sin(math.pi * phase) ** 4

        state["body_y"] = (
            -settings["height"] * reaction
        )

        state["scale_y"] = 1 + 0.03 * reaction
        state["left_arm"] = 35 * reaction
        state["right_arm"] = -35 * reaction

        state["phase"] = "reacting"

    for key in (
        "body_y",
        "left_arm",
        "right_arm",
        "left_leg",
        "right_leg",
    ):

        state[key] = round(
            state[key] * intensity, 6
        )

    for key in ("scale_x", "scale_y"):

        state[key] = round(
            1 + (state[key] - 1) * intensity,
            6
        )

    return state


def select_body_action(action, emotion):

    if action in ("jumping", "sitting"):
        return action

    if action in ("walking", "running"):
        return "standing"

    if emotion == "excited":
        return "excited"

    if emotion == "surprised":
        return "surprised"

    return "standing"


def generate_body_preview(character_id):

    source = generate_blink_preview(character_id)

    svg = source.read_text(encoding="utf-8")

    svg = re.sub(
        r"<\?xml[^>]*\?>",
        "",
        svg,
        count=1
    )

    # Generate frame states using the Python engine.
    animations = {}

    for action, settings in BODY_MOTIONS.items():

        count = round(settings["period"] * FPS)

        animations[action] = [
            get_body_state(action, index / FPS)
            for index in range(count)
        ]

    payload = json.dumps(animations)

    page = """<!DOCTYPE html>
<html>
<head>
<meta charset="UTF-8">
<meta name="viewport"
content="width=device-width, initial-scale=1.0">

<title>StoryToon Body Animation Studio</title>

<style>

* { box-sizing: border-box; }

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
    position: relative;
    height: 520px;
    overflow: hidden;
    border-radius: 15px;
    background: linear-gradient(
        #dbeafe 0%,
        #dbeafe 84%,
        #a4c98e 84%,
        #a4c98e 100%
    );
}

.actor {
    position: absolute;
    width: 290px;
    height: 435px;
    bottom: 35px;
    left: 50%;
    transform-origin: center bottom;
}

.actor svg {
    width: 100%;
    height: 100%;
    overflow: visible;
}

.toolbar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 12px;
    margin: 16px 0;
}

button, select {
    background: #334155;
    border: 1px solid #64748b;
    color: white;
    border-radius: 9px;
    padding: 12px 18px;
    font-size: 15px;
    cursor: pointer;
}

input[type=range] {
    accent-color: #a78bfa;
}

#status { color: #86efac; }

</style>
</head>

<body>

<div class="panel">

    <div class="brand">StoryToon Body Studio</div>

    <h1>__CHARACTER__</h1>

    <div class="stage">

        <div class="actor" id="actor">
            __SVG__
        </div>

    </div>

    <div class="toolbar">

        <label>Body action:</label>

        <select id="action">
            <option value="standing">Standing</option>
            <option value="jumping" selected>Jumping</option>
            <option value="sitting">Sitting</option>
            <option value="excited">Excited</option>
            <option value="surprised">Surprised</option>
        </select>

        <button id="play">Pause</button>
        <button id="reset">Reset</button>

    </div>

    <div class="toolbar">

        <label>Speed:</label>

        <input type="range" id="speed"
               min="0.25" max="2"
               step="0.25" value="1">

        <span id="speedLabel">1x</span>

    </div>

    <div class="toolbar">

        <label>Intensity:</label>

        <input type="range" id="intensity"
               min="0" max="1"
               step="0.05" value="1">

        <span id="intensityLabel">100%</span>

    </div>

    <p id="status">Animation active</p>

    <p id="frameInfo"></p>

</div>

<script>

const animations = __ANIMATIONS__;

const fps = 30;

const get = id => document.getElementById(id);

const actor = get("actor");

const svg = actor.querySelector("svg");

const names = [
    "left_arm",
    "right_arm",
    "left_leg",
    "right_leg"
];

const parts = {};

for (const name of names) {

    const element = svg.querySelector(
        "[id='" + name + "']"
    );

    if (!element) {
        throw new Error("Missing part: " + name);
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

function render(state) {

    const intensity = Number(get("intensity").value);

    for (const name of names) {

        rotatePart(
            name,
            state[name] * intensity
        );
    }

    const sx = 1 + (state.scale_x - 1) * intensity;

    const sy = 1 + (state.scale_y - 1) * intensity;

    const y = state.body_y * intensity;

    actor.style.transform =
        "translateX(-50%) "
        + "translateY(" + y + "px) "
        + "scale(" + sx + "," + sy + ")";

    get("status").textContent =
        "Body phase: " + state.phase;
}

let elapsed = 0;
let previous = null;
let playing = true;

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

        elapsed += delta * Number(get("speed").value);

        const action = get("action").value;

        const frames = animations[action];

        const index =
            Math.floor(elapsed * fps) % frames.length;

        render(frames[index]);

        get("frameInfo").textContent =
            "Frame " + (index + 1)
            + " / " + frames.length;
    }

    requestAnimationFrame(update);
}

get("action").onchange = () => {

    elapsed = 0;

    render(
        animations[get("action").value][0]
    );
};

get("play").onclick = () => {

    playing = !playing;

    get("play").textContent =
        playing ? "Pause" : "Play";

    get("status").textContent =
        playing ? "Animation active" : "Paused";
};

get("reset").onclick = () => {

    elapsed = 0;

    get("action").value = "standing";

    render(animations.standing[0]);
};

get("speed").oninput = () => {

    get("speedLabel").textContent =
        get("speed").value + "x";
};

get("intensity").oninput = () => {

    get("intensityLabel").textContent =
        Math.round(
            Number(get("intensity").value) * 100
        ) + "%";
};

requestAnimationFrame(update);

</script>

</body>
</html>
"""

    page = page.replace(
        "__CHARACTER__",
        character_id.replace("_", " ").title()
    )

    page = page.replace("__SVG__", svg)

    page = page.replace(
        "__ANIMATIONS__",
        payload
    )

    PREVIEW_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    destination = (
        PREVIEW_DIR
        / f"{character_id}_body.html"
    )

    destination.write_text(
        page,
        encoding="utf-8"
    )

    print(f"[OK] {character_id}: {destination.name}")

    return destination


def save_body_config():

    MOTION_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    destination = (
        MOTION_DIR / "body_motions.json"
    )

    destination.write_text(
        json.dumps(BODY_MOTIONS, indent=2),
        encoding="utf-8"
    )

    print("[OK] Body motion settings saved")


if __name__ == "__main__":

    save_body_config()

    for character_id in CHARACTERS:

        generate_body_preview(character_id)

    print("\n" + "=" * 45)
    print("BODY ANIMATION SUMMARY")
    print("=" * 45)

    print(f"Characters: {len(CHARACTERS)}")
    print(f"Body actions: {len(BODY_MOTIONS)}")

    print("[OK] Jumping and landing")
    print("[OK] Squash and stretch")
    print("[OK] Sitting pose")
    print("[OK] Emotion-based body reactions")
    print("[OK] Idle and blinking preserved")

    print("[SUCCESS] Body animation previews generated")
