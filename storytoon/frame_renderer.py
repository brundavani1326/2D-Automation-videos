"""Full HD animation frame renderer for StoryToon."""

import argparse
import json
import struct
import time

from pathlib import Path

from playwright.sync_api import sync_playwright

from storytoon.video_config import load_config

ROOT = Path(__file__).resolve().parent.parent

OUTPUT = ROOT / "output"

VIDEO_DIR = OUTPUT / "video"

TIMELINE_DIR = (
    OUTPUT / "animation" / "timelines"
)

PREVIEW_PATH = (
    OUTPUT / "animation" / "previews"
    / "complete_cartoon.html"
)

RENDER_CSS = """
html, body {
    margin: 0 !important;
    padding: 0 !important;
    background: black !important;
    overflow: hidden !important;
}

#viewer {
    position: fixed !important;
    inset: 0 !important;
    width: 100vw !important;
    height: 100vh !important;
    aspect-ratio: auto !important;
    border-radius: 0 !important;
    overflow: hidden !important;
    z-index: 999999 !important;
}

#stage {
    width: 100% !important;
    height: 100% !important;
}

#subtitle {
    font-family:
        "Nirmala UI",
        "Noto Sans Telugu",
        Arial,
        sans-serif !important;

    font-size: 36px !important;
    line-height: 1.5 !important;
    padding: 14px 24px !important;
}
"""


def read_json(path):

    return json.loads(
        path.read_text(encoding="utf-8-sig")
    )


def validate_png(path, width, height):

    with path.open("rb") as file:

        header = file.read(24)

    if len(header) != 24:

        raise ValueError(
            f"Incomplete PNG: {path}"
        )

    if header[:8] != b"\x89PNG\r\n\x1a\n":

        raise ValueError(
            f"Invalid PNG signature: {path}"
        )

    if header[12:16] != b"IHDR":

        raise ValueError(
            f"Invalid PNG header: {path}"
        )

    actual_width, actual_height = struct.unpack(
        ">II",
        header[16:24]
    )

    if (actual_width, actual_height) != (width, height):

        raise ValueError(
            f"Incorrect PNG dimensions: "
            f"{actual_width}x{actual_height}"
        )

    return True


def prepare_browser(browser, config, errors):

    page = browser.new_page(
        viewport={
            "width": config["width"],
            "height": config["height"],
        },
        device_scale_factor=1
    )

    page.on(
        "pageerror",
        lambda error: errors.append(str(error))
    )

    page.goto(
        PREVIEW_PATH.as_uri(),
        wait_until="load"
    )

    page.wait_for_function(
        """() =>
            typeof window.renderStoryFrame === 'function'
            &&
            typeof window.loadStoryScene === 'function'
        """
    )

    page.add_style_tag(content=RENDER_CSS)

    page.evaluate(
        "() => document.fonts.ready"
    )

    return page


def load_scene(page, language, index):

    page.evaluate(
        """([language, index]) => {
            window.loadStoryScene(language, index);
        }""",
        [language, index]
    )

    page.wait_for_function(
        """() => {
            const audio = document.getElementById("audio");

            return audio.readyState >= 1 || audio.error;
        }"""
    )

    if page.evaluate(
        "() => Boolean(document.getElementById('audio').error)"
    ):

        raise RuntimeError(
            "Scene audio failed to load"
        )

    # Verify the background image is accessible.
    page.evaluate(
        """async () => {

            const background =
                document.querySelector("#stage > image");

            if (!background) {

                throw new Error("Background missing");
            }

            const source = background.getAttribute("href");

            const image = new Image();

            image.src = source;

            await image.decode();

            await document.fonts.ready;
        }"""
    )

    if page.locator("#stage svg").count() == 0:

        raise RuntimeError(
            "No character SVGs rendered"
        )


def capture_frame(page, index, destination, config):

    page.evaluate(
        "(index) => window.renderStoryFrame(index)",
        index
    )

    # Allow the browser to update the SVG layout.
    page.evaluate(
        """() => new Promise(resolve => {
            requestAnimationFrame(() => {
                requestAnimationFrame(resolve);
            });
        })"""
    )

    destination.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    page.locator("#viewer").screenshot(
        path=str(destination),
        type="png",
        animations="disabled",
        caret="hide"
    )

    validate_png(
        destination,
        config["width"],
        config["height"]
    )


def render_language(
    page,
    language,
    config,
    errors,
    test_only=False,
):

    timeline = read_json(
        TIMELINE_DIR / f"animation_{language}.json"
    )

    if timeline["language"] != language:
        raise ValueError("Language mismatch")

    if timeline["fps"] != config["fps"]:
        raise ValueError("FPS mismatch")

    result = {
        "title": timeline["title"],
        "language": language,
        "width": config["width"],
        "height": config["height"],
        "fps": config["fps"],
        "scenes": [],
    }

    total_frames = 0

    for index, scene in enumerate(timeline["scenes"]):

        number = scene["scene_number"]

        frame_count = scene["duration_frames"]

        print(
            f"\n[RENDERING] {language.upper()} "
            f"| Scene {number} "
            f"| {frame_count} frames",
            flush=True
        )

        load_scene(page, language, index)

        if errors:

            raise RuntimeError(
                "Browser errors: " + "; ".join(errors)
            )

        if test_only:

            directory = (
                VIDEO_DIR / "test_frames" / language
            )

            # Prefer a frame with active speech.
            speech_frames = [
                frame["frame"]
                for frame in scene["frames"]
                if frame.get("subtitle")
            ]

            frame_index = (
                speech_frames[len(speech_frames) // 2]
                if speech_frames
                else frame_count // 2
            )

            destination = (
                directory / f"scene_{number:03d}_test.png"
            )

            capture_frame(
                page,
                frame_index,
                destination,
                config
            )

            if errors:

                raise RuntimeError(
                    "Browser errors: " + "; ".join(errors)
                )

            print(
                f"[OK] Test frame: {destination.name}",
                flush=True
            )

            total_frames += 1

            continue

        directory = (
            VIDEO_DIR / "frames" / language
            / f"scene_{number:03d}"
        )

        directory.mkdir(
            parents=True,
            exist_ok=True
        )

        expected_names = set()

        started = time.perf_counter()

        for frame_index in range(frame_count):

            name = f"frame_{frame_index:06d}.png"

            expected_names.add(name)

            destination = directory / name

            capture_frame(
                page,
                frame_index,
                destination,
                config
            )

            if errors:

                raise RuntimeError(
                    "Browser errors: " + "; ".join(errors)
                )

            if (
                (frame_index + 1) % 30 == 0
                or frame_index + 1 == frame_count
            ):

                percentage = (
                    (frame_index + 1)
                    / frame_count * 100
                )

                print(
                    f"  [PROGRESS] "
                    f"{frame_index + 1}/{frame_count} "
                    f"({percentage:.1f}%)",
                    flush=True
                )

        actual_names = {
            file.name
            for file in directory.glob("frame_*.png")
        }

        if actual_names != expected_names:

            raise ValueError(
                f"Unexpected frame files in {directory}. "
                "Check for stale frames."
            )

        elapsed = time.perf_counter() - started

        total_frames += frame_count

        result["scenes"].append({
            "scene_number": number,
            "frame_directory": directory.relative_to(
                ROOT
            ).as_posix(),
            "frame_pattern": "frame_%06d.png",
            "start_number": 0,
            "frame_count": frame_count,
            "duration_seconds": frame_count / config["fps"],
            "audio_path": scene["audio_path"],
        })

        print(
            f"[OK] Scene {number}: "
            f"{frame_count} PNG frames "
            f"| Render time: {elapsed:.1f}s",
            flush=True
        )

    result["total_frames"] = total_frames

    if not test_only:

        if total_frames != timeline["total_frames"]:

            raise ValueError(
                "Total rendered frame count mismatch"
            )

        result["total_duration_seconds"] = (
            total_frames / config["fps"]
        )

        manifest_path = (
            VIDEO_DIR / "manifests"
            / f"frames_{language}.json"
        )

        manifest_path.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        manifest_path.write_text(
            json.dumps(result, indent=2),
            encoding="utf-8"
        )

        print(
            f"[OK] Manifest: {manifest_path}"
        )

    print(
        f"\n[OK] {language.upper()} "
        f"| Total rendered images: {total_frames}"
    )

    return total_frames


def render_all(language="all", test_only=False):

    config = load_config()

    if not PREVIEW_PATH.is_file():

        raise FileNotFoundError(
            PREVIEW_PATH
        )

    languages = (
        ("en", "te")
        if language == "all"
        else (language,)
    )

    errors = []

    total = 0

    started = time.perf_counter()

    with sync_playwright() as p:

        browser = p.chromium.launch(
            headless=True
        )

        try:

            page = prepare_browser(
                browser,
                config,
                errors
            )

            for item in languages:

                total += render_language(
                    page,
                    item,
                    config,
                    errors,
                    test_only=test_only
                )

        finally:

            browser.close()

    if errors:

        raise RuntimeError(
            "; ".join(errors)
        )

    print("\n" + "=" * 50)

    print("FRAME RENDERING SUMMARY")

    print("=" * 50)

    print(
        "Mode:",
        "TEST" if test_only else "FULL"
    )

    print(
        f"Resolution: "
        f"{config['width']}x{config['height']}"
    )

    print(f"FPS: {config['fps']}")

    print(f"Total PNG images: {total}")

    print(
        f"Rendering time: "
        f"{time.perf_counter() - started:.1f}s"
    )

    print("[OK] PNG dimensions validated")

    print("[OK] No JavaScript errors detected")

    print("[SUCCESS] Frame rendering completed")


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--language",
        choices=["en", "te", "all"],
        default="all"
    )

    parser.add_argument(
        "--test",
        action="store_true"
    )

    args = parser.parse_args()

    render_all(
        language=args.language,
        test_only=args.test
    )
