"""Dynamic multilingual lip-sync previews."""

import json
import re
import os
import html

from pathlib import Path

from storytoon.blink_animation import (
    generate_blink_preview,
)

ROOT = Path(__file__).resolve().parent.parent

TIMELINE_DIR = (
    ROOT / "output" / "animation" / "timelines"
)

PREVIEW_DIR = (
    ROOT / "output" / "animation"
    / "previews" / "lip_sync"
)


def generate_preview(language, scene, dialogue, fps):

    character_id = dialogue["speaker_id"]

    character_name = dialogue["speaker_name"]

    scene_number = scene["scene_number"]

    dialogue_number = dialogue["dialogue_number"]

    source = generate_blink_preview(
        character_id
    )

    svg = source.read_text(
        encoding="utf-8"
    )

    svg = re.sub(
        r"<\?xml[^>]*\?>",
        "",
        svg,
        count=1
    )

    directory = PREVIEW_DIR / language

    directory.mkdir(
        parents=True,
        exist_ok=True
    )

    source_audio = ROOT / dialogue["audio_path"]

    if not source_audio.is_file():

        raise FileNotFoundError(source_audio)

    audio_path = Path(
        os.path.relpath(
            source_audio,
            directory
        )
    ).as_posix()

    frames = dialogue["mouth_frames"]

    if not frames:
        raise ValueError("Missing mouth frames")

    payload = json.dumps({
        "fps": fps,
        "frames": frames,
        "text": dialogue["text"],
        "audio": audio_path,
    }, ensure_ascii=True).replace(
        "<", "\\u003c"
    )

    page = """<!DOCTYPE html>
<html>
<head>
<meta charset="UTF-8">
<meta name="viewport"
      content="width=device-width, initial-scale=1.0">

<title>StoryToon Lip-Sync Studio</title>

<style>

* {
    box-sizing: border-box;
}

body {
    margin: 0;
    padding: 24px;
    background: #0f172a;
    color: #f8fafc;
    font-family: "Nirmala UI", Arial, sans-serif;
}

.panel {
    max-width: 850px;
    margin: auto;
    padding: 25px;
    background: #1e293b;
    border: 1px solid #334155;
    border-radius: 22px;
}

.brand {
    color: #a78bfa;
    font-weight: bold;
    font-size: 25px;
}

.character {
    margin: 20px 0;
    border-radius: 15px;
    overflow: hidden;
    background: linear-gradient(
        135deg, #dbeafe, #bfdbfe
    );
}

.character svg {
    display: block;
    width: 100%;
    height: 460px;
}

audio {
    width: 100%;
    margin-top: 15px;
}

.subtitle {
    padding: 18px;
    background: #0f172a;
    border-radius: 12px;
    text-align: center;
    font-size: 21px;
    line-height: 1.7;
}

.status {
    color: #86efac;
}

.meter {
    height: 12px;
    background: #475569;
    border-radius: 10px;
    overflow: hidden;
}

.level {
    height: 100%;
    background: #22c55e;
    width: 0%;
}

.details {
    display: flex;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 10px;
    color: #94a3b8;
}

</style>
</head>

<body>

<div class="panel">

    <div class="brand">StoryToon Studio</div>

    <h1>__CHARACTER_NAME__</h1>

    <div class="details">

        <span>Language: __LANGUAGE__</span>

        <span>Scene: __SCENE_NUMBER__</span>

        <span>30 FPS Lip-Sync</span>

    </div>

    <div class="character">
        __SVG__
    </div>

    <div class="subtitle" id="subtitle"></div>

    <audio id="audio"
           controls
           preload="metadata"></audio>

    <p class="status" id="status">
        Ready to play
    </p>

    <p>Mouth activity</p>

    <div class="meter">
        <div class="level" id="level"></div>
    </div>

    <p id="frameInfo"></p>

</div>

<script>

const data = __DATA__;

const audio = document.getElementById("audio");

const mouth = document.querySelector(
    ".character svg [id='mouth']"
);

const status = document.getElementById("status");

const level = document.getElementById("level");

const frameInfo = document.getElementById("frameInfo");

if (!mouth) {
    throw new Error("Character mouth group missing");
}

const bounds = mouth.getBBox();

const original = Array.from(
    mouth.childNodes
).map(node => node.cloneNode(true));

const cx = bounds.x + bounds.width / 2;

const cy = bounds.y + bounds.height / 2;

const width = Math.max(bounds.width, 12);

const height = Math.max(
    bounds.height,
    width * 0.60
);

const ns = "http://www.w3.org/2000/svg";

audio.src = data.audio;

document.getElementById("subtitle").textContent =
    data.text;

let lastFrame = -1;

function closeMouth() {

    mouth.replaceChildren(
        ...original.map(
            node => node.cloneNode(true)
        )
    );

    level.style.width = "0%";
}

function renderMouth(state) {

    if (!state || state.openness < 0.08) {

        closeMouth();

        status.textContent = "Listening / Silence";

        return;
    }

    mouth.replaceChildren();

    const widths = {
        narrow: 0.50,
        wide: 1.30,
        rounded: 0.65,
        open: 1.0,
        teeth: 1.10
    };

    const factor = widths[state.mouth_shape] || 1;

    const rx = width * factor / 2;

    const ry = Math.max(
        1.5,
        height * state.openness / 2
    );

    const ellipse = document.createElementNS(
        ns, "ellipse"
    );

    ellipse.setAttribute("cx", cx);

    ellipse.setAttribute("cy", cy);

    ellipse.setAttribute("rx", rx);

    ellipse.setAttribute("ry", ry);

    ellipse.setAttribute("fill", "#632B30");

    ellipse.setAttribute("stroke", "#873535");

    mouth.appendChild(ellipse);

    if (state.openness > 0.40) {

        const tongue = document.createElementNS(
            ns, "ellipse"
        );

        tongue.setAttribute("cx", cx);

        tongue.setAttribute("cy", cy + ry * 0.5);

        tongue.setAttribute("rx", rx * 0.50);

        tongue.setAttribute("ry", ry * 0.22);

        tongue.setAttribute("fill", "#E78587");

        mouth.appendChild(tongue);
    }

    level.style.width =
        state.openness * 100 + "%";

    status.textContent =
        "Speaking | Mouth: " + state.mouth_shape;
}

function update() {

    if (!audio.paused && !audio.ended) {

        const index = Math.floor(
            audio.currentTime * data.fps
        );

        if (index !== lastFrame) {

            renderMouth(data.frames[index]);

            frameInfo.textContent =
                "Frame: " + Math.min(index + 1, data.frames.length)
                + " / " + data.frames.length;

            lastFrame = index;
        }
    }

    requestAnimationFrame(update);
}

audio.addEventListener("play", () => {

    lastFrame = -1;

    status.textContent = "Playing";

});

audio.addEventListener("pause", () => {

    closeMouth();

    lastFrame = -1;

    status.textContent = "Paused";

});

audio.addEventListener("ended", () => {

    closeMouth();

    status.textContent = "Dialogue completed";

});

audio.addEventListener("seeked", () => {

    lastFrame = -1;

});

audio.addEventListener("error", () => {

    status.textContent = "Unable to load audio file";

});

closeMouth();

update();

</script>

</body>
</html>
"""

    replacements = {
        "__CHARACTER_NAME__": html.escape(character_name),
        "__LANGUAGE__": (
            "English" if language == "en" else "Telugu"
        ),
        "__SCENE_NUMBER__": str(scene_number),
        "__SVG__": svg,
        "__DATA__": payload,
    }

    for key, value in replacements.items():

        page = page.replace(key, value)

    destination = directory / (
        f"scene_{scene_number:03d}_"
        f"dialogue_{dialogue_number:03d}_"
        f"{character_id}.html"
    )

    destination.write_text(
        page,
        encoding="utf-8"
    )

    print(
        f"[OK] {language.upper()} | "
        f"Scene {scene_number} | "
        f"{character_name} | "
        f"{len(frames)} frames"
    )

    return destination


def generate_all_previews():

    total = 0

    for language in ("en", "te"):

        path = (
            TIMELINE_DIR
            / f"lip_sync_{language}.json"
        )

        timeline = json.loads(
            path.read_text(encoding="utf-8")
        )

        print(f"\n[LANGUAGE: {language.upper()}]")

        for scene in timeline["scenes"]:

            for dialogue in scene["dialogues"]:

                generate_preview(
                    language,
                    scene,
                    dialogue,
                    timeline["fps"],
                )

                total += 1

    if total == 0:
        raise ValueError("No spoken dialogues found")

    print("\n" + "=" * 45)

    print("DYNAMIC LIP-SYNC PREVIEW SUMMARY")

    print("=" * 45)

    print(f"Total previews: {total}")

    print("[OK] Dynamic character selection")

    print("[OK] English and Telugu support")

    print("[OK] Original character assets preserved")

    print("[SUCCESS] All previews generated")


if __name__ == "__main__":

    generate_all_previews()
