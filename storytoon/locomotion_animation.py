"""Walking and running animation for StoryToon."""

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
    / "locomotion"
)

MOTION_DIR = (
    ROOT / "assets" / "animations" / "motions"
)

FPS = 30

MOTIONS = {
    "walking": {
        "period": 1.2,
        "arm_angle": 18,
        "leg_angle": 22,
        "bounce": 3,
        "speed": 55,
    },
    "running": {
        "period": 0.65,
        "arm_angle": 32,
        "leg_angle": 38,
        "bounce": 9,
        "speed": 110,
    },
}


def get_motion_state(
    motion,
    time_seconds,
    direction=1,
):

    if motion not in MOTIONS:
        raise ValueError("Unsupported motion")

    if direction not in (-1, 1):
        raise ValueError("Invalid direction")

    if not math.isfinite(time_seconds):
        raise ValueError("Invalid time")

    if time_seconds < 0:
        raise ValueError("Invalid time")

    settings = MOTIONS[motion]

    phase = (
        2 * math.pi * time_seconds
        / settings["period"]
    )

    swing = math.sin(phase) * direction

    return {
        "left_arm": (
            swing * settings["arm_angle"]
        ),
        "right_arm": (
            -swing * settings["arm_angle"]
        ),
        "left_leg": (
            -swing * settings["leg_angle"]
        ),
        "right_leg": (
            swing * settings["leg_angle"]
        ),
        "body_y": (
            -abs(math.sin(phase))
            * settings["bounce"]
        ),
        "distance": (
            time_seconds
            * settings["speed"]
            * direction
        ),
    }


def generate_motion_preview(character_id):

    source = generate_blink_preview(character_id)

    svg = source.read_text(encoding="utf-8")

    svg = re.sub(
        r"<\?xml[^>]*\?>",
        "",
        svg,
        count=1,
    )

    page = """<!DOCTYPE html>
<html>
<head>
<meta charset="UTF-8">
<meta name="viewport"
      content="width=device-width, initial-scale=1.0">

<title>StoryToon Motion Studio</title>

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
    max-width: 1050px;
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
    height: 490px;
    overflow: hidden;
    background: linear-gradient(
        #b9e1ff 0%,
        #e6f5ff 78%,
        #a4c98e 78%,
        #a4c98e 100%
    );
    border-radius: 15px;
    margin: 20px 0;
}

.actor {
    position: absolute;
    width: 270px;
    height: 405px;
    bottom: 18px;
    left: 50%;
    transform: translateX(-50%);
}

.actor svg {
    width: 100%;
    height: 100%;
    overflow: visible;
}

.toolbar {
    display: flex;
    flex-wrap: wrap;
    gap: 12px;
    align-items: center;
    margin: 14px 0;
}

button, select {
    padding: 12px 18px;
    background: #334155;
    border: 1px solid #64748b;
    border-radius: 9px;
    color: white;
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

    <div class="brand">StoryToon Motion Studio</div>

    <h1>__CHARACTER__</h1>

    <div class="stage" id="stage">

        <div class="actor" id="actor">
            __SVG__
        </div>

    </div>

    <div class="toolbar">

        <label>Action:</label>

        <select id="motion">
            <option value="walking">Walking</option>
            <option value="running">Running</option>
            <option value="idle">Idle</option>
        </select>

        <button id="play">Pause</button>
        <button id="reset">Reset</button>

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

        <label>Direction:</label>

        <select id="direction">
            <option value="1">Right</option>
            <option value="-1">Left</option>
        </select>

        <label>
            <input type="checkbox" id="travel">
            Move across screen
        </label>

    </div>

    <p id="status">Walking animation active</p>

</div>

<script>

const motions = __MOTIONS__;

const get = id => document.getElementById(id);

const svg = document.querySelector(".actor svg");

const actor = get("actor");

const partNames = [
    "left_arm",
    "right_arm",
    "left_leg",
    "right_leg"
];

const parts = {};

partNames.forEach(name => {

    const element = svg.querySelector(
        "[id='" + name + "']"
    );

    if (!element) {
        throw new Error("Missing body part: " + name);
    }

    const bounds = element.getBBox();

    parts[name] = {
        element: element,

        original: element.getAttribute("transform") || "",

        x: bounds.x + bounds.width / 2,

        y: bounds.y + bounds.height * 0.12
    };
});

function rotatePart(name, angle) {

    const part = parts[name];

    const original = part.original;

    part.element.setAttribute(
        "transform",
        original
        + " rotate("
        + angle + " "
        + part.x + " "
        + part.y + ")"
    );
}

let playing = true;
let elapsed = 0;
let previous = null;

function update(timestamp) {

    if (previous === null) {
        previous = timestamp;
    }

    const delta = Math.min(
        (timestamp - previous) / 1000,
        0.05
    );

    previous = timestamp;

    const motion = get("motion").value;

    const speed = Number(get("speed").value);

    const direction = Number(get("direction").value);

    if (playing) {

        elapsed += delta * speed;

        if (motion === "idle") {

            partNames.forEach(
                name => rotatePart(name, 0)
            );

            actor.style.transform =
                "translateX(-50%)";

        } else {

            const settings = motions[motion];

            const phase = (
                elapsed * 2 * Math.PI
                / settings.period
            );

            const swing =
                Math.sin(phase) * direction;

            rotatePart(
                "left_arm",
                swing * settings.arm_angle
            );

            rotatePart(
                "right_arm",
                -swing * settings.arm_angle
            );

            rotatePart(
                "left_leg",
                -swing * settings.leg_angle
            );

            rotatePart(
                "right_leg",
                swing * settings.leg_angle
            );

            const bounce = (
                -Math.abs(Math.sin(phase))
                * settings.bounce
            );

            let x = 0;

            if (get("travel").checked) {

                const available = Math.max(
                    0,
                    (
                        get("stage").clientWidth
                        - actor.offsetWidth
                    ) / 2
                );

                x = Math.sin(
                    elapsed * settings.speed
                    / Math.max(available, 1)
                ) * available * direction;
            }

            actor.style.transform =
                "translateX(calc(-50% + "
                + x + "px)) "
                + "translateY("
                + bounce + "px)";
        }
    }

    requestAnimationFrame(update);
}

get("play").onclick = () => {

    playing = !playing;

    get("play").textContent =
        playing ? "Pause" : "Play";

    get("status").textContent =
        playing ? "Animation active" : "Paused";
};

get("reset").onclick = () => {

    elapsed = 0;

    partNames.forEach(
        name => rotatePart(name, 0)
    );

    actor.style.transform = "translateX(-50%)";
};

get("motion").onchange = () => {

    elapsed = 0;

    get("status").textContent =
        get("motion").value + " animation selected";
};

get("speed").oninput = () => {

    get("speedLabel").textContent =
        get("speed").value + "x";
};

get("travel").onchange = () => {
    elapsed = 0;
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
        "__MOTIONS__",
        json.dumps(MOTIONS)
    )

    PREVIEW_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    destination = (
        PREVIEW_DIR
        / f"{character_id}_locomotion.html"
    )

    destination.write_text(
        page,
        encoding="utf-8",
    )

    print(f"[OK] {character_id}: {destination.name}")

    return destination


def save_motion_config():

    MOTION_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    destination = (
        MOTION_DIR / "locomotion.json"
    )

    destination.write_text(
        json.dumps(MOTIONS, indent=2),
        encoding="utf-8",
    )

    print("[OK] Walking and running settings saved")


if __name__ == "__main__":

    save_motion_config()

    for character_id in CHARACTERS:

        generate_motion_preview(character_id)

    print("\n" + "=" * 45)
    print("LOCOMOTION ANIMATION SUMMARY")
    print("=" * 45)
    print("Characters: 4")
    print("Motion types: Walking and Running")
    print("[OK] Adjustable speed")
    print("[OK] Direction control")
    print("[OK] Screen movement")
    print("[SUCCESS] Locomotion previews generated")
