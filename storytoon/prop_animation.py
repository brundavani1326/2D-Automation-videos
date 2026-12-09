"""Animated story props for StoryToon."""

import math
import json
import re
import xml.etree.ElementTree as ET

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

PROPS_DIR = ROOT / "assets" / "props"

PREVIEW_DIR = (
    ROOT / "output" / "animation"
    / "previews" / "props"
)

MOTION_DIR = (
    ROOT / "assets" / "animations" / "motions"
)

FPS = 30

PROP_MOTIONS = {
    "compass": {
        "period": 4.0,
        "rotation": 45,
        "target": "needle",
    },
    "glowing_gear": {
        "period": 8.0,
        "rotation": 360,
        "target": "gear",
    },
    "weather_tracker": {
        "period": 1.8,
        "rotation": 360,
        "target": "rotor",
    },
    "blueprint": {
        "period": 3.0,
        "distance": 4,
        "target": None,
    },
}


def get_prop_state(
    prop_id,
    time_seconds,
    intensity=1.0,
):

    if prop_id not in PROP_MOTIONS:
        raise ValueError(
            f"Unknown prop: {prop_id}"
        )

    if (
        not math.isfinite(time_seconds)
        or time_seconds < 0
    ):
        raise ValueError("Invalid animation time")

    if (
        not math.isfinite(intensity)
        or not 0 <= intensity <= 1
    ):
        raise ValueError("Invalid intensity")

    settings = PROP_MOTIONS[prop_id]

    phase = (
        2 * math.pi * time_seconds
        / settings["period"]
    )

    state = {
        "rotation": 0.0,
        "translate_x": 0.0,
        "translate_y": 0.0,
        "glow": 0.0,
    }

    if prop_id == "compass":

        state["rotation"] = (
            math.sin(phase)
            * settings["rotation"]
            * intensity
        )

    elif prop_id == "glowing_gear":

        state["rotation"] = (
            time_seconds / settings["period"]
            * 360 * intensity
        ) % 360

        state["glow"] = (
            0.5 + 0.5 * math.sin(
                time_seconds * math.pi
            )
        ) * intensity

    elif prop_id == "weather_tracker":

        state["rotation"] = (
            time_seconds / settings["period"]
            * 360 * intensity
        ) % 360

    elif prop_id == "blueprint":

        state["translate_y"] = (
            -settings["distance"]
            * (0.5 - 0.5 * math.cos(phase))
            * intensity
        )

    return {
        key: round(value, 6)
        for key, value in state.items()
    }


def find_target(root, target):

    if target is None:
        return None

    elements = [
        element
        for element in root.iter()
        if element.get("id")
    ]

    # Prefer an exact ID match.
    for element in elements:

        if element.get("id") == target:
            return target

    # Support descriptive IDs.
    for element in elements:

        element_id = element.get("id")

        if target in element_id.lower():

            return element_id

    available = [
        element.get("id")
        for element in elements
    ]

    raise ValueError(
        f"Animation target '{target}' not found. "
        f"Available IDs: {available}"
    )


def generate_prop_preview(prop_id):

    source = PROPS_DIR / f"{prop_id}.svg"

    if not source.is_file():
        raise FileNotFoundError(source)

    root = ET.parse(source).getroot()

    settings = PROP_MOTIONS[prop_id]

    target_id = find_target(
        root,
        settings["target"]
    )

    svg = source.read_text(encoding="utf-8")

    svg = re.sub(
        r"<\?xml[^>]*\?>",
        "",
        svg,
        count=1
    )

    payload = json.dumps({
        "prop_id": prop_id,
        "target": target_id,
        "settings": settings,
    })

    page = """<!DOCTYPE html>
<html>
<head>
<meta charset="UTF-8">
<meta name="viewport"
content="width=device-width, initial-scale=1.0">

<title>StoryToon Prop Studio</title>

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
    max-width: 850px;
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
    display: flex;
    justify-content: center;
    align-items: center;
    height: 420px;
    border-radius: 15px;
    background: #dbeafe;
    overflow: hidden;
    margin: 20px 0;
}

.stage svg {
    width: 85%;
    height: 85%;
    overflow: visible;
}

.toolbar {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 12px;
    margin: 16px 0;
}

button {
    background: #334155;
    color: white;
    border: 1px solid #64748b;
    border-radius: 9px;
    padding: 12px 18px;
    cursor: pointer;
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

    <div class="brand">StoryToon Prop Studio</div>

    <h1>__TITLE__</h1>

    <div class="stage">
        __SVG__
    </div>

    <div class="toolbar">

        <button id="play">Pause</button>

        <button id="reset">Reset</button>

    </div>

    <div class="toolbar">

        <label>Animation speed:</label>

        <input id="speed" type="range"
               min="0.25" max="2"
               step="0.25" value="1">

        <span id="speedLabel">1x</span>

    </div>

    <div class="toolbar">

        <label>Animation intensity:</label>

        <input id="intensity" type="range"
               min="0" max="1"
               step="0.05" value="1">

        <span id="intensityLabel">100%</span>

    </div>

    <p id="status">Animation active</p>

    <p id="details"></p>

</div>

<script>

const data = __DATA__;

const get = id => document.getElementById(id);

const svg = document.querySelector(".stage svg");

const target = data.target
    ? svg.getElementById(data.target)
    : svg;

if (!target) {
    throw new Error("Animation target missing");
}

const original =
    target.getAttribute("transform") || "";

const originalFilter = target.style.filter;

const bounds = target.getBBox();

const cx = bounds.x + bounds.width / 2;
const cy = bounds.y + bounds.height / 2;

let playing = true;

let elapsed = 0;

let previous = null;

function render() {

    const intensity = Number(
        get("intensity").value
    );

    const period = data.settings.period;

    const phase =
        elapsed * 2 * Math.PI / period;

    let rotation = 0;

    let y = 0;

    let glow = 0;

    if (data.prop_id === "compass") {

        rotation =
            Math.sin(phase) * 45 * intensity;

    } else if (
        data.prop_id === "glowing_gear"
    ) {

        rotation =
            (elapsed / period * 360 * intensity) % 360;

        glow = (
            0.5 + 0.5 * Math.sin(elapsed * Math.PI)
        ) * intensity;

    } else if (
        data.prop_id === "weather_tracker"
    ) {

        rotation =
            (elapsed / period * 360 * intensity) % 360;

    } else if (
        data.prop_id === "blueprint"
    ) {

        y = -4 * (0.5 - 0.5 * Math.cos(phase))
            * intensity;
    }

    if (data.prop_id === "blueprint") {

        svg.style.transform =
            "translateY(" + y + "px)";

    } else {

        target.setAttribute(
            "transform",
            original
            + " rotate("
            + rotation + " "
            + cx + " "
            + cy + ")"
        );
    }

    if (data.prop_id === "glowing_gear") {

        target.style.filter = glow > 0
            ? "drop-shadow(0 0 "
              + (glow * 18)
              + "px #34d399)"
            : originalFilter;
    }

    get("details").textContent =
        "Rotation: " + rotation.toFixed(1)
        + " degrees | Movement: "
        + y.toFixed(1)
        + " | Glow: "
        + Math.round(glow * 100) + "%";
}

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

        elapsed += delta * Number(
            get("speed").value
        );

        render();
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

    render();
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

    render();
};

render();

requestAnimationFrame(update);

</script>

</body>
</html>
"""

    page = page.replace(
        "__TITLE__",
        prop_id.replace("_", " ").title()
    )

    page = page.replace("__SVG__", svg)

    page = page.replace("__DATA__", payload)

    PREVIEW_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    destination = (
        PREVIEW_DIR / f"{prop_id}_animated.html"
    )

    destination.write_text(
        page,
        encoding="utf-8"
    )

    print(
        f"[OK] {prop_id} | "
        f"Target: {target_id or 'complete prop'}"
    )

    return destination


def save_prop_config():

    MOTION_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    destination = (
        MOTION_DIR / "prop_motions.json"
    )

    destination.write_text(
        json.dumps(PROP_MOTIONS, indent=2),
        encoding="utf-8"
    )

    print("[OK] Prop motion settings saved")


if __name__ == "__main__":

    save_prop_config()

    failures = []

    total = 0

    for prop_id in PROP_MOTIONS:

        try:

            generate_prop_preview(prop_id)

            total += 1

        except Exception as error:

            failures.append(prop_id)

            print(
                f"[ERROR] {prop_id}: {error}"
            )

    print("\n" + "=" * 45)
    print("PROP ANIMATION SUMMARY")
    print("=" * 45)

    print(f"Animated props: {total}")
    print(f"Failed props: {len(failures)}")

    if failures:

        print("Failed:", ", ".join(failures))

        raise SystemExit(1)

    print("[SUCCESS] Prop animations generated")
