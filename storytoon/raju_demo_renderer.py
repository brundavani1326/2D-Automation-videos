"""Step 7: Full HD 1920x1080 Playwright Chromium frame renderer for Raju demo."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import time
from typing import Any

from playwright.sync_api import sync_playwright

from storytoon.frame_renderer import RENDER_CSS, validate_png

ROOT = Path(__file__).resolve().parent.parent
DEMO_DIR = ROOT / "output" / "custom_character_demo" / "raju"

FULLHD_WIDTH = 1920
FULLHD_HEIGHT = 1080


def _prepare_page(browser, preview_url: str, js_errors: list[str]):
    page = browser.new_page(
        viewport={"width": FULLHD_WIDTH, "height": FULLHD_HEIGHT},
        device_scale_factor=1,
    )
    page.on("pageerror", lambda err: js_errors.append(f"pageerror: {err}"))
    page.on(
        "console",
        lambda msg: js_errors.append(f"console.{msg.type}: {msg.text}")
        if msg.type == "error"
        else None,
    )
    page.goto(preview_url, wait_until="load")
    page.add_style_tag(content=RENDER_CSS)
    page.wait_for_timeout(120)
    return page


def render_test_frames(demo_dir: Path = DEMO_DIR) -> dict[str, Any]:
    """Render a small representative batch of 1920x1080 test frames for visual inspection."""
    preview_path = demo_dir / "previews" / "raju_complete_cartoon.html"
    if not preview_path.is_file():
        raise FileNotFoundError(f"HTML preview missing: {preview_path}")

    anim_en = json.loads((demo_dir / "timelines" / "animation_en.json").read_text(encoding="utf-8"))
    anim_te = json.loads((demo_dir / "timelines" / "animation_te.json").read_text(encoding="utf-8"))

    # Pick key frames across both languages and all 3 scenes
    s1_en_mid = anim_en["scenes"][0]["global_start_frame"] + 45
    s2_en_walk = anim_en["scenes"][1]["global_start_frame"] + 35
    s2_en_point = anim_en["scenes"][1]["global_end_frame"] - 45
    s3_en_talk = anim_en["scenes"][2]["global_start_frame"] + 45
    s3_en_jump = anim_en["scenes"][2]["global_end_frame"] - 28
    s1_te_mid = anim_te["scenes"][0]["global_start_frame"] + 45
    s2_te_point = anim_te["scenes"][1]["global_end_frame"] - 45

    samples = [
        ("en_s1_waving.png", "en", s1_en_mid),
        ("en_s2_walking.png", "en", s2_en_walk),
        ("en_s2_pointing.png", "en", s2_en_point),
        ("en_s3_talking.png", "en", s3_en_talk),
        ("en_s3_jumping.png", "en", s3_en_jump),
        ("te_s1_waving.png", "te", s1_te_mid),
        ("te_s2_pointing.png", "te", s2_te_point),
    ]

    test_dir = demo_dir / "previews" / "test_frames"
    test_dir.mkdir(parents=True, exist_ok=True)
    js_errors: list[str] = []
    rendered: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = _prepare_page(browser, preview_path.resolve().as_uri(), js_errors)
            for fname, lang, g_frame in samples:
                page.evaluate(f"window.renderRajuDemoFrame({json.dumps(lang)}, {g_frame})")
                out_png = test_dir / fname
                page.screenshot(path=str(out_png), type="png")
                validate_png(out_png, FULLHD_WIDTH, FULLHD_HEIGHT)
                rendered.append(out_png.relative_to(ROOT).as_posix())
        finally:
            browser.close()

    if js_errors:
        raise RuntimeError("JavaScript errors during test frame rendering:\n" + "\n".join(js_errors))

    print(f"[OK] Rendered & validated {len(rendered)} Full HD test frames (0 JS errors)")
    return {"test_frames": rendered, "js_errors": js_errors}


def render_language_frames(language: str, demo_dir: Path = DEMO_DIR) -> dict[str, Any]:
    """Render every frame for `language` ('en' or 'te') at 1920x1080 PNG."""
    if language not in ("en", "te"):
        raise ValueError(f"Unsupported language: {language}")

    preview_path = demo_dir / "previews" / "raju_complete_cartoon.html"
    anim = json.loads((demo_dir / "timelines" / f"animation_{language}.json").read_text(encoding="utf-8"))

    js_errors: list[str] = []
    scene_manifests = []
    total_rendered = 0
    started = time.perf_counter()

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = _prepare_page(browser, preview_path.resolve().as_uri(), js_errors)
            for scene in anim["scenes"]:
                s_num = scene["scene_number"]
                f_dir = demo_dir / "frames" / language / f"scene_{s_num:03d}"
                f_dir.mkdir(parents=True, exist_ok=True)
                # Clean any stale frames in this scene directory
                for old in f_dir.glob("frame_*.png"):
                    old.unlink()

                count = scene["duration_frames"]
                for idx, fr in enumerate(scene["frames"], start=1):
                    page.evaluate(f"window.renderRajuDemoFrame({json.dumps(language)}, {fr['global_frame']})")
                    frame_path = f_dir / f"frame_{idx:05d}.png"
                    page.screenshot(path=str(frame_path), type="png")
                    validate_png(frame_path, FULLHD_WIDTH, FULLHD_HEIGHT)
                    total_rendered += 1

                scene_manifests.append(
                    {
                        "scene_number": s_num,
                        "background_id": scene["background_id"],
                        "frame_directory": f_dir.relative_to(ROOT).as_posix(),
                        "frame_pattern": "frame_%05d.png",
                        "start_number": 1,
                        "frame_count": count,
                        "duration_seconds": scene["duration_seconds"],
                    }
                )
                print(
                    f"[OK] {language.upper()} Scene {s_num} | {count} frames rendered ({scene['duration_seconds']:.2f}s)"
                )
        finally:
            browser.close()

    if js_errors:
        raise RuntimeError(f"JavaScript errors during {language} rendering:\n" + "\n".join(js_errors))

    elapsed = round(time.perf_counter() - started, 2)
    manifest = {
        "language": language,
        "width": FULLHD_WIDTH,
        "height": FULLHD_HEIGHT,
        "fps": anim["fps"],
        "total_scenes": len(scene_manifests),
        "total_frames": total_rendered,
        "total_duration_seconds": anim["total_duration_seconds"],
        "render_elapsed_seconds": elapsed,
        "js_errors": js_errors,
        "scenes": scene_manifests,
    }
    manifest_path = demo_dir / "manifests" / f"frames_{language}.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    log_path = demo_dir / "logs" / "render_log.txt"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as lf:
        lf.write(f"[{language.upper()}] rendered {total_rendered} frames in {elapsed}s (0 JS errors)\n")

    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["test", "en", "te", "all"], default="test")
    args = parser.parse_args()

    if args.mode == "test":
        render_test_frames()
    elif args.mode in ("en", "te"):
        render_language_frames(args.mode)
    else:
        render_language_frames("en")
        render_language_frames("te")
