"""Multilingual audio-enabled StoryToon preview."""

import json
import html
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

OUTPUT = ROOT / "output"
AUDIO = OUTPUT / "audio"
PREVIEW = OUTPUT / "previews" / "audio_preview.html"


def read_json(path):

    return json.loads(
        path.read_text(encoding="utf-8-sig")
    )


def relative_file(value):

    path = ROOT / value

    if not path.is_file():
        raise FileNotFoundError(path)

    return Path(
        os.path.relpath(path, PREVIEW.parent)
    ).as_posix()


def build_preview():

    png_manifest = read_json(
        OUTPUT / "rendered" / "png_manifest.json"
    )

    images = {
        scene["scene_number"]: scene["clean_scene"]
        for scene in png_manifest["scenes"]
    }

    data = {}

    for language in ("en", "te"):

        timeline = read_json(
            AUDIO / "timing" / f"timeline_{language}.json"
        )

        audio_manifest = read_json(
            AUDIO / "scenes" / language
            / "scene_audio_manifest.json"
        )

        tracks = {
            scene["scene_number"]: scene
            for scene in audio_manifest["scenes"]
        }

        scenes = []

        for scene in timeline["scenes"]:

            number = scene["scene_number"]
            track = tracks[number]

            scenes.append({
                "number": number,
                "image": relative_file(images[number]),
                "audio": relative_file(track["audio_path"]),
                "duration": scene["duration_seconds"],
                "dialogues": [
                    {
                        "speaker": item["speaker_name"],
                        "text": item["text"],
                        "start": item["start_seconds"],
                        "end": item["end_seconds"]
                    }
                    for item in scene["dialogues"]
                ]
            })

        data[language] = scenes

        print(
            f"[OK] {language.upper()}: "
            f"{len(scenes)} scenes loaded"
        )

    title = html.escape(png_manifest["title"])

    payload = json.dumps(
        data, ensure_ascii=True
    ).replace("<", "\\u003c")

    page = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport"
content="width=device-width, initial-scale=1.0">

<title>StoryToon Audio Studio</title>

<style>

* { box-sizing: border-box; }

body {
    margin: 0;
    background: #090e1a;
    color: #f8fafc;
    font-family: Arial, "Nirmala UI", sans-serif;
}

.container {
    max-width: 1200px;
    margin: auto;
    padding: 28px;
}

.brand {
    color: #a78bfa;
    font-size: 26px;
    font-weight: bold;
}

.muted {
    color: #94a3b8;
    font-size: 14px;
}

.panel {
    padding: 20px;
    border: 1px solid #334155;
    border-radius: 18px;
    background: #151e30;
    margin-top: 24px;
}

.toolbar {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 12px;
    margin: 15px 0;
}

.spacer { flex: 1; }

button, select {
    background: #263248;
    color: white;
    border: 1px solid #475569;
    border-radius: 9px;
    padding: 12px 17px;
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
    background: black;
}

.viewer img {
    width: 100%;
    height: 100%;
    object-fit: contain;
    display: block;
}

.subtitle {
    position: absolute;
    bottom: 3%;
    left: 8%;
    width: 84%;
    padding: 12px 18px;
    border-radius: 10px;
    text-align: center;
    background: rgba(0,0,0,.85);
    color: white;
    font-family: "Nirmala UI", "Noto Sans Telugu", Arial, sans-serif;
    font-size: clamp(14px, 2vw, 26px);
    line-height: 1.6;
}

.subtitle:empty { display: none; }

.progress {
    width: 100%;
    accent-color: #8b5cf6;
    cursor: pointer;
}

.thumbnails {
    display: grid;
    grid-template-columns:
        repeat(auto-fit, minmax(160px, 1fr));
    gap: 12px;
}

.thumbnail {
    padding: 7px;
    text-align: left;
}

.thumbnail img {
    width: 100%;
    display: block;
    border-radius: 7px;
    margin-bottom: 8px;
}

.thumbnail.active {
    border: 2px solid #a78bfa;
    background: #38266b;
}

.status {
    color: #86efac;
    font-size: 14px;
    min-height: 24px;
}

@media(max-width:600px) {
    .container { padding: 12px; }
    .panel { padding: 10px; }
}

</style>
</head>

<body>

<div class="container">

    <div class="brand">StoryToon Studio</div>

    <h1>__TITLE__</h1>

    <div class="muted">
        Multilingual Cartoon Audio Preview
    </div>

    <div class="panel">

        <div class="toolbar">

            <strong id="sceneTitle"></strong>

            <div class="spacer"></div>

            <label for="language">Language</label>

            <select id="language">
                <option value="en">English</option>
                <option value="te">Telugu</option>
            </select>

        </div>

        <div class="viewer" id="viewer">

            <img id="sceneImage" alt="Cartoon scene">

            <div class="subtitle" id="subtitle"></div>

        </div>

        <div class="toolbar">

            <button id="previous">Previous</button>

            <button id="play" class="primary">Play</button>

            <button id="next">Next</button>

            <button id="restart">Restart Story</button>

            <button id="fullscreen">Full Screen</button>

        </div>

        <input id="progress" class="progress"
               type="range" min="0" max="1000"
               value="0">

        <div class="toolbar">

            <span id="time">0:00 / 0:00</span>

            <div class="spacer"></div>

            <span id="storyTime" class="muted"></span>

        </div>

        <p id="status" class="status">Ready</p>

        <div id="thumbnails" class="thumbnails"></div>

        <audio id="audio" preload="metadata"></audio>

    </div>

</div>

<script>

const data = __DATA__;

const get = id => document.getElementById(id);

const audio = get("audio");

let language = "en";
let current = 0;

function scenes() {
    return data[language];
}

function formatTime(seconds) {

    seconds = Math.floor(seconds || 0);

    return Math.floor(seconds / 60)
        + ":"
        + String(seconds % 60).padStart(2, "0");
}

function updateProgress() {

    const scene = scenes()[current];
    const time = audio.currentTime || 0;

    get("progress").value =
        Math.min(1000, time / scene.duration * 1000);

    get("time").textContent =
        formatTime(time) + " / "
        + formatTime(scene.duration);

    const dialogue = scene.dialogues.find(
        item => time >= item.start && time < item.end
    );

    get("subtitle").textContent = dialogue
        ? dialogue.speaker + ": " + dialogue.text
        : "";

    const elapsed = scenes()
        .slice(0, current)
        .reduce((sum, item) => sum + item.duration, 0)
        + time;

    const total = scenes().reduce(
        (sum, item) => sum + item.duration, 0
    );

    get("storyTime").textContent =
        "Story: " + formatTime(elapsed)
        + " / " + formatTime(total);
}

async function playAudio() {

    try {
        await audio.play();
    } catch (error) {
        get("status").textContent =
            "Playback error: " + error.message;
    }
}

function renderThumbnails() {

    const container = get("thumbnails");
    container.replaceChildren();

    scenes().forEach((scene, index) => {

        const button = document.createElement("button");

        button.className = "thumbnail"
            + (index === current ? " active" : "");

        const image = document.createElement("img");

        image.src = scene.image;
        image.alt = "Scene " + scene.number;

        const label = document.createElement("span");

        label.textContent =
            "Scene " + scene.number
            + " - " + scene.duration.toFixed(1) + "s";

        button.append(image, label);

        button.onclick = () => {
            const playing = !audio.paused;
            loadScene(index, playing);
        };

        container.appendChild(button);

    });
}

function loadScene(index, autoplay = false) {

    audio.pause();

    current = index;

    const scene = scenes()[current];

    get("sceneImage").src = scene.image;

    audio.src = scene.audio;
    audio.load();

    get("subtitle").textContent = "";

    get("sceneTitle").textContent =
        "Scene " + scene.number
        + " of " + scenes().length;

    get("previous").disabled = current === 0;

    get("next").disabled =
        current === scenes().length - 1;

    get("status").textContent = "Ready";

    renderThumbnails();
    updateProgress();

    if (autoplay) playAudio();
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

    if (current > 0)
        loadScene(current - 1, !audio.paused);
};

get("next").onclick = () => {

    if (current < scenes().length - 1)
        loadScene(current + 1, !audio.paused);
};

get("restart").onclick = () => {
    loadScene(0, true);
};

get("language").onchange = event => {

    const playing = !audio.paused;

    language = event.target.value;

    loadScene(0, playing);
};

get("progress").oninput = event => {

    if (Number.isFinite(audio.duration)) {

        audio.currentTime =
            Number(event.target.value)
            / 1000 * audio.duration;
    }

    updateProgress();
};

get("fullscreen").onclick = () => {

    if (get("viewer").requestFullscreen)
        get("viewer").requestFullscreen();
};

audio.addEventListener("timeupdate", updateProgress);

audio.addEventListener("loadedmetadata", updateProgress);

audio.addEventListener("play", () => {

    get("play").textContent = "Pause";
    get("status").textContent = "Playing";

});

audio.addEventListener("pause", () => {

    get("play").textContent = "Play";
    get("status").textContent = "Paused";

});

audio.addEventListener("ended", () => {

    if (current < scenes().length - 1) {

        loadScene(current + 1, true);

    } else {

        get("play").textContent = "Play";
        get("status").textContent = "Story completed";
        get("subtitle").textContent = "";

    }
});

audio.addEventListener("error", () => {

    get("status").textContent = "Unable to load audio file";

});

loadScene(0);

</script>

</body>
</html>
"""

    page = page.replace("__TITLE__", title)
    page = page.replace("__DATA__", payload)

    PREVIEW.parent.mkdir(
        parents=True, exist_ok=True
    )

    PREVIEW.write_text(page, encoding="utf-8")

    print("[OK] English and Telugu playback configured")
    print("[OK] Automatic scene switching configured")
    print("[OK] Synchronized subtitles configured")
    print("[OK] All referenced files exist")

    print(f"[SUCCESS] Preview generated: {PREVIEW}")

    return PREVIEW


if __name__ == "__main__":

    build_preview()
