"""Complete multilingual animated cartoon preview."""

import json
import os
import re
import html
import xml.etree.ElementTree as ET

from pathlib import Path
from urllib.parse import quote

from storytoon.prop_animation import (
    PROP_MOTIONS,
    find_target,
)

ROOT = Path(__file__).resolve().parent.parent

OUTPUT = ROOT / "output"

TIMELINES = OUTPUT / "animation" / "timelines"

DESTINATION = (
    OUTPUT / "animation" / "previews"
    / "complete_cartoon.html"
)

SVG_NS = "http://www.w3.org/2000/svg"

ET.register_namespace("", SVG_NS)

HEIGHTS = {
    "leo": 650,
    "maya": 630,
    "pip": 420,
    "professor_oakley": 740,
}

POSITIONS = {
    "left": 480,
    "center": 960,
    "right": 1440,
}


def read_json(path):

    return json.loads(
        path.read_text(encoding="utf-8-sig")
    )


def relative_file(path):

    path = Path(path).resolve()

    if not path.is_file():
        raise FileNotFoundError(path)

    relative = Path(
        os.path.relpath(path, DESTINATION.parent)
    ).as_posix()

    return quote(relative, safe="/")


def load_svg(path):

    root = ET.parse(path).getroot()

    return ET.tostring(
        root,
        encoding="unicode"
    )


def get_character_svg(character):

    cid = character["character_id"]

    emotion = character.get("emotion", "neutral")

    directory = (
        ROOT / "assets" / "characters" / cid
    )

    source = (
        directory / "expressions"
        / f"{emotion}.svg"
    )

    if not source.is_file():

        print(
            f"[WARNING] Missing expression: "
            f"{cid}/{emotion}; using base SVG"
        )

        source = directory / "base.svg"

    return load_svg(source)


def prepare_scene(scene):

    background = scene.get("background_asset")

    if background:

        background = ROOT / background

    else:

        background = (
            ROOT / "assets" / "backgrounds"
            / f"{scene['background_id']}.svg"
        )

    result = dict(scene)

    result["background_url"] = relative_file(
        background
    )

    result["audio_url"] = relative_file(
        ROOT / scene["audio_path"]
    )

    characters = []

    for character in scene["characters"]:

        cid = character["character_id"]

        height = HEIGHTS[cid]

        width = height * 400 / 600

        characters.append({
            **character,
            "svg": get_character_svg(character),
            "width": width,
            "height": height,
            "x": POSITIONS[character["position"]] - width / 2,
            "y": 960 - height * 560 / 600,
        })

    result["characters"] = characters

    props = []

    for prop in scene["props"]:

        pid = prop.get("prop_id") or prop.get("id")

        source = ROOT / "assets" / "props" / f"{pid}.svg"

        root = ET.parse(source).getroot()

        target = None

        if pid in PROP_MOTIONS:

            target = find_target(
                root,
                PROP_MOTIONS[pid]["target"]
            )

        width = float(prop["width"])

        height = float(
            prop.get("height", width * 400 / 480)
        )

        props.append({
            **prop,
            "prop_id": pid,
            "width": width,
            "height": height,
            "target": target,
            "svg": ET.tostring(
                root,
                encoding="unicode"
            ),
        })

    result["props"] = props

    return result


def build_preview():

    DESTINATION.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    data = {}

    for language in ("en", "te"):

        timeline = read_json(
            TIMELINES / f"animation_{language}.json"
        )

        timeline["scenes"] = [
            prepare_scene(scene)
            for scene in timeline["scenes"]
        ]

        data[language] = timeline

        print(
            f"[OK] {language.upper()} | "
            f"{timeline['total_scenes']} scenes | "
            f"{timeline['total_frames']} frames"
        )

    payload = json.dumps(
        data,
        ensure_ascii=True,
        separators=(",", ":")
    ).replace("<", "\\u003c")

    page = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport"
      content="width=device-width, initial-scale=1.0">

<title>StoryToon Cartoon Studio</title>

<style>

* { box-sizing: border-box; }

body {
    margin: 0;
    background: #090e1a;
    color: #f8fafc;
    font-family: Arial, "Nirmala UI", sans-serif;
}

.container {
    max-width: 1250px;
    margin: auto;
    padding: 25px;
}

.brand {
    font-size: 27px;
    font-weight: bold;
    color: #a78bfa;
}

.muted {
    color: #94a3b8;
    font-size: 14px;
}

.panel {
    background: #151e30;
    border: 1px solid #334155;
    border-radius: 20px;
    padding: 20px;
}

.toolbar {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 12px;
    margin: 16px 0;
}

.spacer { flex: 1; }

button, select {
    background: #263248;
    color: white;
    border: 1px solid #475569;
    border-radius: 9px;
    padding: 12px 18px;
    font-size: 14px;
    cursor: pointer;
}

button:hover { background: #3b4960; }

button:disabled {
    opacity: .4;
    cursor: default;
}

.primary {
    background: #7c3aed;
    border-color: #a78bfa;
}

.viewer {
    position: relative;
    width: 100%;
    aspect-ratio: 16 / 9;
    overflow: hidden;
    border-radius: 12px;
    background: #000;
}

#stage {
    width: 100%;
    height: 100%;
    display: block;
}

.subtitle {
    position: absolute;
    bottom: 2.5%;
    left: 8%;
    width: 84%;
    padding: 10px 18px;
    border-radius: 10px;
    background: rgba(0,0,0,.85);
    color: white;
    text-align: center;
    font-family:
        "Nirmala UI", "Noto Sans Telugu", Arial, sans-serif;
    font-size: clamp(14px, 2vw, 26px);
    line-height: 1.6;
}

.subtitle:empty { display: none; }

#progress {
    width: 100%;
    accent-color: #a78bfa;
}

#status { color: #86efac; }

#sceneButtons {
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
}

.active {
    background: #493080;
    border-color: #a78bfa;
}

</style>
</head>

<body>

<div class="container">

    <div class="brand">StoryToon Studio</div>

    <h1 id="title"></h1>

    <p class="muted">
        Multilingual Animated Cartoon Player
    </p>

    <div class="panel">

        <div class="toolbar">

            <strong id="sceneTitle"></strong>

            <div class="spacer"></div>

            <select id="language">
                <option value="en">English</option>
                <option value="te">Telugu</option>
            </select>

        </div>

        <div class="viewer" id="viewer">

            <svg id="stage"
                 xmlns="http://www.w3.org/2000/svg"
                 viewBox="0 0 1920 1080">
            </svg>

            <div class="subtitle" id="subtitle"></div>

        </div>

        <div class="toolbar">

            <button id="previous">Previous</button>

            <button id="play" class="primary">Play</button>

            <button id="next">Next</button>

            <button id="restart">Restart Story</button>

            <button id="fullscreen">Full Screen</button>

        </div>

        <input id="progress" type="range"
               min="0" max="1000" value="0">

        <div class="toolbar">

            <span id="time"></span>

            <div class="spacer"></div>

            <span id="frameInfo" class="muted"></span>

        </div>

        <p id="status">Ready</p>

        <div id="sceneButtons"></div>

        <audio id="audio" preload="metadata"></audio>

    </div>

</div>

<script>

const DATA = __DATA__;

const NS = "http://www.w3.org/2000/svg";

const get = id => document.getElementById(id);

const stage = get("stage");

const audio = get("audio");

let language = "en";

let sceneIndex = 0;

let actors = [];

let props = [];

let lastFrame = -1;


function svgElement(tag, attrs = {}) {

    const element = document.createElementNS(NS, tag);

    for (const [key, value] of Object.entries(attrs)) {

        element.setAttribute(key, value);

    }

    return element;
}


function currentStory() {

    return DATA[language];
}


function currentScene() {

    return currentStory().scenes[sceneIndex];
}


// Namespace SVG IDs to avoid collisions between characters.
function importSVG(markup, prefix) {

    const doc = new DOMParser().parseFromString(
        markup, "image/svg+xml"
    );

    if (doc.querySelector("parsererror")) {

        throw new Error("Invalid SVG asset");
    }

    const root = document.importNode(
        doc.documentElement, true
    );

    const ids = new Map();

    const nodes = [
        root, ...root.querySelectorAll("*")
    ];

    for (const element of nodes) {

        if (element.id) {

            const old = element.id;

            ids.set(old, prefix + old);

            element.setAttribute("data-part", old);

            element.id = prefix + old;
        }
    }

    for (const element of nodes) {

        for (const attr of Array.from(element.attributes)) {

            let value = attr.value;

            value = value.replace(
                /url\\(#([^\\)]+)\\)/g,
                (match, id) => ids.has(id)
                    ? "url(#" + ids.get(id) + ")"
                    : match
            );

            if (attr.localName === "href"
                && value.startsWith("#")
                && ids.has(value.slice(1))) {

                value = "#" + ids.get(value.slice(1));
            }

            if (value !== attr.value) {

                element.setAttributeNS(
                    attr.namespaceURI,
                    attr.name,
                    value
                );
            }
        }

        if (element.localName === "style") {

            let css = element.textContent;

            for (const [old, replacement] of ids) {

                const escaped = old.replace(
                    /[.*+?^${}()|[\\]\\\\]/g,
                    "\\\\$&"
                );

                css = css.replace(
                    new RegExp(
                        "#" + escaped + "(?![\\\\w-])",
                        "g"
                    ),
                    "#" + replacement
                );
            }

            element.textContent = css;
        }
    }

    root.querySelectorAll(
        "script, animate, animateTransform, animateMotion"
    ).forEach(node => node.remove());

    return root;
}


function findPart(root, name) {

    return Array.from(
        root.querySelectorAll("[data-part]")
    ).find(
        element => element.getAttribute("data-part") === name
    );
}


function describePart(element, pivot = 0.12) {

    if (!element) return null;

    const b = element.getBBox();

    return {
        element,
        original: element.getAttribute("transform") || "",
        x: b.x + b.width / 2,
        y: b.y + b.height * pivot,
        bounds: b,
    };
}


function createActor(character, index) {

    const position = svgElement("g", {
        transform: `translate(${character.x} ${character.y})`
    });

    const movement = svgElement("g");

    const root = importSVG(
        character.svg,
        "char_" + index + "_"
    );

    root.setAttribute("x", 0);
    root.setAttribute("y", 0);
    root.setAttribute("width", character.width);
    root.setAttribute("height", character.height);
    root.setAttribute("overflow", "visible");

    position.appendChild(movement);

    movement.appendChild(root);

    stage.appendChild(position);

    const parts = {};

    for (const name of [
        "left_arm", "right_arm",
        "left_leg", "right_leg",
        "eyes", "mouth"
    ]) {

        parts[name] = describePart(
            findPart(root, name),
            name === "eyes" || name === "mouth"
                ? 0.5 : 0.12
        );

        if (!parts[name]) {

            throw new Error(
                character.character_id
                + ": missing " + name
            );
        }
    }

    const mouth = parts.mouth.element;

    return {
        id: character.character_id,
        movement,
        parts,
        scale: character.height / 600,
        width: character.width,
        height: character.height,
        originalMouth: Array.from(
            mouth.childNodes
        ).map(node => node.cloneNode(true))
    };
}


function rotatePart(part, angle) {

    part.element.setAttribute(
        "transform",
        part.original
        + ` rotate(${angle} ${part.x} ${part.y})`
    );
}


function renderMouth(actor, state) {

    const part = actor.parts.mouth;

    const mouth = part.element;

    mouth.replaceChildren();

    if (!state.speaking || state.mouth_openness < 0.08) {

        mouth.replaceChildren(
            ...actor.originalMouth.map(
                node => node.cloneNode(true)
            )
        );

        return;
    }

    const width = Math.max(part.bounds.width, 12);

    const height = Math.max(
        part.bounds.height, width * 0.60
    );

    const factors = {
        narrow: 0.50,
        wide: 1.30,
        rounded: 0.65,
        open: 1.0,
        teeth: 1.10
    };

    const rx = width
        * (factors[state.mouth_shape] || 1) / 2;

    const ry = Math.max(
        1.5,
        height * state.mouth_openness / 2
    );

    mouth.appendChild(
        svgElement("ellipse", {
            cx: part.x,
            cy: part.y,
            rx,
            ry,
            fill: "#632B30",
            stroke: "#873535"
        })
    );

    if (state.mouth_openness > 0.4) {

        mouth.appendChild(
            svgElement("ellipse", {
                cx: part.x,
                cy: part.y + ry * 0.5,
                rx: rx * 0.5,
                ry: ry * 0.22,
                fill: "#E78587"
            })
        );
    }
}


function renderActor(actor, state) {

    const x = state.translate_x * actor.scale;

    const y = state.translate_y * actor.scale;

    const px = actor.width / 2;

    const py = actor.height * 560 / 600;

    actor.movement.setAttribute(
        "transform",
        `translate(${x} ${y}) `
        + `translate(${px} ${py}) `
        + `scale(${state.scale_x} ${state.scale_y}) `
        + `translate(${-px} ${-py})`
    );

    for (const name of [
        "left_arm", "right_arm",
        "left_leg", "right_leg"
    ]) {

        rotatePart(actor.parts[name], state[name]);
    }

    const eyes = actor.parts.eyes;

    eyes.element.setAttribute(
        "transform",
        eyes.original
        + ` translate(${eyes.x} ${eyes.y})`
        + ` scale(1 ${state.eye_openness})`
        + ` translate(${-eyes.x} ${-eyes.y})`
    );

    renderMouth(actor, state);
}


function createProp(prop, index) {

    const position = svgElement("g", {
        transform: `translate(${prop.x} ${prop.y})`
    });

    const movement = svgElement("g");

    const root = importSVG(
        prop.svg,
        "prop_" + index + "_"
    );

    root.setAttribute("width", prop.width);
    root.setAttribute("height", prop.height);
    root.setAttribute("overflow", "visible");

    position.appendChild(movement);

    movement.appendChild(root);

    stage.appendChild(position);

    const element = prop.target
        ? findPart(root, prop.target)
        : null;

    if (prop.target && !element) {

        throw new Error("Missing prop target: " + prop.target);
    }

    return {
        id: prop.prop_id,
        movement,
        target: describePart(element, 0.5)
    };
}


function renderProp(prop, state) {

    prop.movement.setAttribute(
        "transform",
        `translate(${state.translate_x} ${state.translate_y})`
    );

    if (prop.target) {

        rotatePart(
            prop.target,
            state.rotation
        );

        prop.target.element.style.filter =
            state.glow > 0
            ? `drop-shadow(0 0 ${state.glow * 12}px #34d399)`
            : "";
    }
}


function renderFrame(index) {

    const scene = currentScene();

    index = Math.max(
        0,
        Math.min(index, scene.frames.length - 1)
    );

    const frame = scene.frames[index];

    frame.characters.forEach((state, i) => {

        renderActor(actors[i], state);

    });

    frame.props.forEach((state, i) => {

        renderProp(props[i], state);

    });

    get("subtitle").textContent = frame.subtitle

        ? frame.subtitle.speaker_name
            + ": " + frame.subtitle.text

        : "";

    get("frameInfo").textContent =
        "Frame " + (index + 1)
        + " / " + scene.duration_frames;

    lastFrame = index;
}


// Reusable deterministic rendering entry point
// for the future video exporter.
window.renderStoryFrame = function(index) {

    audio.pause();

    renderFrame(index);
};


function formatTime(seconds) {

    seconds = Math.floor(seconds || 0);

    return Math.floor(seconds / 60)
        + ":"
        + String(seconds % 60).padStart(2, "0");
}


function updateProgress() {

    const scene = currentScene();

    const t = audio.currentTime || 0;

    const fps = currentStory().fps;

    const index = Math.floor(t * fps);

    if (index !== lastFrame) {

        renderFrame(index);
    }

    get("progress").value = Math.min(
        1000, t / scene.duration_seconds * 1000
    );

    get("time").textContent =
        formatTime(t)
        + " / "
        + formatTime(scene.duration_seconds);
}


async function playAudio() {

    try {

        await audio.play();

    } catch (error) {

        get("status").textContent =
            "Playback error: " + error.message;
    }
}


function loadScene(index, autoplay = false) {

    audio.pause();

    sceneIndex = index;

    const scene = currentScene();

    stage.replaceChildren();

    actors = [];

    props = [];

    stage.appendChild(
        svgElement("image", {
            href: scene.background_url,
            x: 0,
            y: 0,
            width: 1920,
            height: 1080
        })
    );

    scene.characters.forEach((character, i) => {

        actors.push(createActor(character, i));

    });

    scene.props.forEach((prop, i) => {

        props.push(createProp(prop, i));

    });

    audio.src = scene.audio_url;

    audio.load();

    get("title").textContent = currentStory().title;

    get("sceneTitle").textContent =
        "Scene " + scene.scene_number
        + " of " + currentStory().scenes.length;

    get("previous").disabled = index === 0;

    get("next").disabled =
        index === currentStory().scenes.length - 1;

    get("sceneButtons").replaceChildren();

    currentStory().scenes.forEach((item, i) => {

        const button = document.createElement("button");

        button.textContent = "Scene " + item.scene_number;

        button.className = i === index ? "active" : "";

        button.onclick = () => {

            loadScene(i, !audio.paused);

        };

        get("sceneButtons").appendChild(button);

    });

    lastFrame = -1;

    renderFrame(0);

    updateProgress();

    get("status").textContent = "Ready";

    if (autoplay) playAudio();
}


// Select a specific scene for future frame exporting.
window.loadStoryScene = function(lang, index) {

    language = lang;

    get("language").value = lang;

    loadScene(index, false);
};


function animationLoop() {

    if (!audio.paused && !audio.ended) {

        updateProgress();
    }

    requestAnimationFrame(animationLoop);
}


get("play").onclick = () => {

    if (audio.paused) {

        if (audio.ended) {

            loadScene(0, true);

        } else {

            playAudio();
        }

    } else {

        audio.pause();
    }
};


get("previous").onclick = () => {

    if (sceneIndex > 0) {

        loadScene(sceneIndex - 1, !audio.paused);
    }
};


get("next").onclick = () => {

    if (sceneIndex < currentStory().scenes.length - 1) {

        loadScene(sceneIndex + 1, !audio.paused);
    }
};


get("restart").onclick = () => {

    loadScene(0, true);
};


get("language").onchange = event => {

    const wasPlaying = !audio.paused;

    language = event.target.value;

    loadScene(0, wasPlaying);
};


get("progress").oninput = event => {

    if (Number.isFinite(audio.duration)) {

        audio.currentTime =
            Number(event.target.value)
            / 1000 * audio.duration;

        updateProgress();
    }
};


get("fullscreen").onclick = () => {

    if (get("viewer").requestFullscreen) {

        get("viewer").requestFullscreen().catch(
            error => get("status").textContent = error.message
        );
    }
};


audio.addEventListener("play", () => {

    get("play").textContent = "Pause";

    get("status").textContent = "Playing";
});


audio.addEventListener("pause", () => {

    get("play").textContent = "Play";

    get("status").textContent = "Paused";
});


audio.addEventListener("seeked", () => {

    lastFrame = -1;

    updateProgress();
});


audio.addEventListener("ended", () => {

    if (sceneIndex < currentStory().scenes.length - 1) {

        loadScene(sceneIndex + 1, true);

    } else {

        renderFrame(currentScene().duration_frames - 1);

        get("status").textContent = "Story completed";

        get("play").textContent = "Play";
    }
});


audio.addEventListener("error", () => {

    get("status").textContent = "Unable to load scene audio";
});


loadScene(0);

animationLoop();

</script>
</body>
</html>
"""

    page = page.replace("__DATA__", payload)

    DESTINATION.write_text(
        page,
        encoding="utf-8"
    )

    print("\n" + "=" * 45)
    print("ANIMATED CARTOON PREVIEW SUMMARY")
    print("=" * 45)

    print("[OK] English animation loaded")
    print("[OK] Telugu animation loaded")
    print("[OK] Character SVG assets loaded")
    print("[OK] Backgrounds and props loaded")
    print("[OK] Scene audio references validated")
    print("[OK] Frame rendering interface created")

    print(f"Output: {DESTINATION}")

    print("[SUCCESS] Complete cartoon preview generated")

    return DESTINATION


if __name__ == "__main__":

    build_preview()
