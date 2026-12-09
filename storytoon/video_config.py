"""Central video rendering configuration for StoryToon."""

import json
import shutil
import subprocess
import wave

from pathlib import Path

import imageio_ffmpeg

ROOT = Path(__file__).resolve().parent.parent

OUTPUT = ROOT / "output"

VIDEO_DIR = OUTPUT / "video"

CONFIG_PATH = (
    ROOT / "assets" / "video"
    / "video_settings.json"
)

ANIMATION_DIR = (
    OUTPUT / "animation" / "timelines"
)

PREVIEW_PATH = (
    OUTPUT / "animation" / "previews"
    / "complete_cartoon.html"
)

DEFAULT_CONFIG = {
    "width": 1920,
    "height": 1080,
    "fps": 30,
    "video_format": "mp4",
    "video_codec": "libx264",
    "pixel_format": "yuv420p",
    "crf": 18,
    "preset": "medium",
    "audio_codec": "aac",
    "audio_bitrate": "192k",
    "audio_sample_rate": 48000,
    "audio_channels": 1,
    "frame_format": "png",
    "languages": ["en", "te"],
}


def validate_config(config):

    width = config["width"]
    height = config["height"]
    fps = config["fps"]

    if width <= 0 or height <= 0:
        raise ValueError("Invalid video resolution")

    if width % 2 or height % 2:
        raise ValueError("Video dimensions must be even")

    if fps != 30:
        raise ValueError(
            "Current animation timelines require 30 FPS"
        )

    if not 0 <= config["crf"] <= 51:
        raise ValueError("Invalid CRF value")

    if config["audio_sample_rate"] != 48000:
        raise ValueError("Expected 48000 Hz audio")

    if config["video_format"] != "mp4":
        raise ValueError("Unsupported video format")

    if config["video_codec"] != "libx264":
        raise ValueError("Expected H.264 encoder")

    if set(config["languages"]) != {"en", "te"}:
        raise ValueError("Expected English and Telugu")

    return config


def save_config():

    CONFIG_PATH.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    if not CONFIG_PATH.exists():

        CONFIG_PATH.write_text(
            json.dumps(
                DEFAULT_CONFIG,
                indent=2
            ),
            encoding="utf-8"
        )

        print(f"[CREATED] {CONFIG_PATH}")

    else:

        print("[OK] Existing video settings preserved")

    return load_config()


def load_config():

    if not CONFIG_PATH.exists():
        return dict(DEFAULT_CONFIG)

    config = json.loads(
        CONFIG_PATH.read_text(
            encoding="utf-8-sig"
        )
    )

    return validate_config(config)


def get_ffmpeg():

    executable = (
        imageio_ffmpeg.get_ffmpeg_exe()
    )

    if not Path(executable).is_file():

        resolved = shutil.which(executable)

        if not resolved:
            raise FileNotFoundError(executable)

        executable = resolved

    return str(executable)


def validate_ffmpeg(config):

    ffmpeg = get_ffmpeg()

    version = subprocess.run(
        [ffmpeg, "-version"],
        capture_output=True,
        text=True,
        check=True
    )

    print("[OK]", version.stdout.splitlines()[0])

    encoders = subprocess.run(
        [ffmpeg, "-hide_banner", "-encoders"],
        capture_output=True,
        text=True,
        check=True
    )

    for codec in (
        config["video_codec"],
        config["audio_codec"],
    ):

        if codec not in encoders.stdout:

            raise RuntimeError(
                f"Missing FFmpeg encoder: {codec}"
            )

        print(f"[OK] Encoder available: {codec}")

    return ffmpeg


def validate_browser():

    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:

        browser = p.chromium.launch(
            headless=True
        )

        try:

            page = browser.new_page(
                viewport={
                    "width": 1920,
                    "height": 1080
                },
                device_scale_factor=1
            )

            page.set_content(
                "<html><body>StoryToon</body></html>"
            )

            assert page.evaluate(
                "() => window.innerWidth"
            ) == 1920

            print("[OK] Chromium rendering available")

        finally:

            browser.close()


def validate_preview():

    if not PREVIEW_PATH.is_file():

        raise FileNotFoundError(
            f"Animated preview missing: {PREVIEW_PATH}"
        )

    content = PREVIEW_PATH.read_text(
        encoding="utf-8"
    )

    for function in (
        "renderStoryFrame",
        "loadStoryScene",
    ):

        if function not in content:

            raise ValueError(
                f"Missing renderer: {function}"
            )

    print("[OK] Animation rendering interface found")


def validate_animation(language, config):

    path = (
        ANIMATION_DIR
        / f"animation_{language}.json"
    )

    if not path.is_file():
        raise FileNotFoundError(path)

    data = json.loads(
        path.read_text(encoding="utf-8")
    )

    if data["language"] != language:
        raise ValueError("Language mismatch")

    if data["fps"] != config["fps"]:
        raise ValueError("Frame rate mismatch")

    total_frames = 0

    for scene in data["scenes"]:

        frames = scene["duration_frames"]

        if frames <= 0:
            raise ValueError("Invalid scene duration")

        if len(scene["frames"]) != frames:
            raise ValueError("Missing animation frames")

        audio_path = ROOT / scene["audio_path"]

        if not audio_path.is_file():
            raise FileNotFoundError(audio_path)

        with wave.open(
            str(audio_path), "rb"
        ) as audio:

            if audio.getframerate() != config["audio_sample_rate"]:
                raise ValueError("Audio sample rate mismatch")

            if (
                audio.getnframes() * config["fps"]
                != frames * audio.getframerate()
            ):

                raise ValueError(
                    f"Audio duration mismatch: {audio_path}"
                )

        total_frames += frames

    if total_frames != data["total_frames"]:
        raise ValueError("Total frames mismatch")

    duration = total_frames / config["fps"]

    print(
        f"[OK] {language.upper()} | "
        f"{len(data['scenes'])} scenes | "
        f"{total_frames} frames | "
        f"{duration:.3f}s"
    )

    return {
        "language": language,
        "scenes": len(data["scenes"]),
        "frames": total_frames,
        "duration_seconds": round(duration, 6),
    }


def run_preflight():

    config = save_config()

    validate_config(config)

    print("[OK] Video configuration validated")

    validate_ffmpeg(config)

    validate_browser()

    validate_preview()

    languages = []

    for language in config["languages"]:

        languages.append(
            validate_animation(
                language,
                config
            )
        )

    total_frames = sum(
        item["frames"] for item in languages
    )

    VIDEO_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    free_bytes = shutil.disk_usage(
        VIDEO_DIR
    ).free

    free_gb = free_bytes / 1024 ** 3

    raw_bytes = (
        total_frames
        * config["width"]
        * config["height"]
        * 3
    )

    raw_gb = raw_bytes / 1024 ** 3

    print(
        f"[INFO] Available storage: "
        f"{free_gb:.2f} GiB"
    )

    print(
        f"[INFO] Uncompressed RGB equivalent: "
        f"{raw_gb:.2f} GiB"
    )

    if free_gb < 5:

        print(
            "[WARNING] Low disk space. "
            "Consider freeing storage before rendering."
        )

    result = {
        "status": "ready",
        "configuration": config,
        "languages": languages,
        "total_frames": total_frames,
        "free_disk_gib": round(free_gb, 3),
    }

    destination = (
        VIDEO_DIR / "manifests"
        / "render_preflight.json"
    )

    destination.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    destination.write_text(
        json.dumps(result, indent=2),
        encoding="utf-8"
    )

    print("\n" + "=" * 45)
    print("VIDEO RENDERING PREFLIGHT SUMMARY")
    print("=" * 45)

    print(
        f"Resolution: "
        f"{config['width']} x {config['height']}"
    )

    print(f"Frame rate: {config['fps']} FPS")
    print(f"Video format: {config['video_format']}")
    print(f"Total animation frames: {total_frames}")
    print(f"Languages: {len(languages)}")

    print(f"Manifest: {destination}")

    print("[SUCCESS] Video rendering environment ready")

    return result


if __name__ == "__main__":

    run_preflight()
