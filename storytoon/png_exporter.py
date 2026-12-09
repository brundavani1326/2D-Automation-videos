"""Export StoryToon SVG scenes to Full HD PNG images."""

import json
import struct
from pathlib import Path

from playwright.sync_api import sync_playwright

PROJECT_ROOT = Path(__file__).resolve().parent.parent

RENDER_DIR = PROJECT_ROOT / "output" / "rendered"

SVG_DIR = RENDER_DIR / "svg"
CLEAN_DIR = RENDER_DIR / "clean"

PNG_DIR = RENDER_DIR / "png"
MANIFEST_PATH = RENDER_DIR / "manifest.json"

PNG_MANIFEST_PATH = RENDER_DIR / "png_manifest.json"

WIDTH = 1920
HEIGHT = 1080


def validate_png(path):

    with path.open("rb") as file:

        header = file.read(24)

    if len(header) != 24:
        raise ValueError(f"Invalid PNG header: {path}")

    if header[:8] != bytes.fromhex("89504E470D0A1A0A"):
        raise ValueError(f"Invalid PNG signature: {path}")

    if header[12:16] != b"IHDR":
        raise ValueError(f"Invalid PNG structure: {path}")

    width, height = struct.unpack(
        ">II", header[16:24]
    )

    if (width, height) != (WIDTH, HEIGHT):

        raise ValueError(
            f"Incorrect PNG resolution: "
            f"{width} x {height}"
        )

    return width, height


def export_svg(page, source, destination):

    if not source.is_file():
        raise FileNotFoundError(source)

    destination.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    page.goto(
        source.resolve().as_uri(),
        wait_until="load",
    )

    page.evaluate("document.fonts.ready")

    svg = page.locator("svg").first

    svg.wait_for(state="visible")

    svg.screenshot(
        path=str(destination),
        type="png",
        animations="disabled",
        scale="css",
        timeout=30000,
    )

    width, height = validate_png(destination)

    print(
        f"[OK] {destination.name} "
        f"| {width} x {height} "
        f"| {destination.stat().st_size:,} bytes"
    )

    return destination


def relative_path(path):

    return path.relative_to(
        PROJECT_ROOT
    ).as_posix()


def export_all_scenes():

    manifest = json.loads(
        MANIFEST_PATH.read_text(
            encoding="utf-8"
        )
    )

    output = {
        "title": manifest["title"],
        "resolution": {
            "width": WIDTH,
            "height": HEIGHT,
        },
        "scenes": [],
    }

    total_images = 0

    PNG_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    with sync_playwright() as playwright:

        browser = playwright.chromium.launch(
            headless=True
        )

        try:

            page = browser.new_page(
                viewport={
                    "width": WIDTH,
                    "height": HEIGHT,
                },
                device_scale_factor=1,
            )

            # Scene files are self-contained.
            # Prevent external network requests.
            page.route(
                "http://**/*",
                lambda route: route.abort(),
            )

            page.route(
                "https://**/*",
                lambda route: route.abort(),
            )

            for scene in manifest["scenes"]:

                number = scene["scene_number"]

                print(
                    f"\n[EXPORTING SCENE {number}]"
                )

                preview_source = (
                    PROJECT_ROOT / scene["preview"]
                )

                preview_destination = (
                    PNG_DIR
                    / "scenes"
                    / f"scene_{number:03d}.png"
                )

                export_svg(
                    page,
                    preview_source,
                    preview_destination,
                )

                total_images += 1

                clean_source = (
                    PROJECT_ROOT
                    / scene["clean_scene"]
                )

                clean_destination = (
                    PNG_DIR
                    / "clean"
                    / f"scene_{number:03d}.png"
                )

                export_svg(
                    page,
                    clean_source,
                    clean_destination,
                )

                total_images += 1

                scene_output = {
                    "scene_number": number,
                    "preview": relative_path(
                        preview_destination
                    ),
                    "clean_scene": relative_path(
                        clean_destination
                    ),
                    "dialogue_frames": [],
                }

                for frame in scene["dialogue_frames"]:

                    source = (
                        PROJECT_ROOT
                        / frame["asset_path"]
                    )

                    destination = (
                        PNG_DIR
                        / "dialogue"
                        / (
                            source.stem + ".png"
                        )
                    )

                    export_svg(
                        page,
                        source,
                        destination,
                    )

                    scene_output[
                        "dialogue_frames"
                    ].append({
                        **frame,
                        "asset_path": relative_path(
                            destination
                        ),
                    })

                    total_images += 1

                output["scenes"].append(
                    scene_output
                )

        finally:

            browser.close()

    output["total_scenes"] = len(
        output["scenes"]
    )

    output["total_png_images"] = total_images

    PNG_MANIFEST_PATH.write_text(
        json.dumps(
            output,
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    print("\n" + "=" * 45)
    print("PNG EXPORT SUMMARY")
    print("=" * 45)

    print(f"Story: {output['title']}")
    print(f"Resolution: {WIDTH} x {HEIGHT}")
    print(f"Scenes: {output['total_scenes']}")
    print(f"Total PNG images: {total_images}")
    print(f"Manifest: {PNG_MANIFEST_PATH}")

    print("\n[SUCCESS] All PNG images exported.")

    return output


if __name__ == "__main__":

    export_all_scenes()
