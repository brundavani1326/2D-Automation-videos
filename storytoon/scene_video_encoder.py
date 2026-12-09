"""Encode StoryToon animation frames into MP4 scenes."""

import argparse
import json
import subprocess
import time

from pathlib import Path

from storytoon.video_config import (
    load_config,
    get_ffmpeg,
)

from storytoon.frame_renderer import validate_png

ROOT = Path(__file__).resolve().parent.parent

VIDEO_DIR = ROOT / "output" / "video"

MANIFEST_DIR = VIDEO_DIR / "manifests"

LOG_DIR = VIDEO_DIR / "logs"


def read_json(path):

    return json.loads(
        path.read_text(encoding="utf-8-sig")
    )


def validate_scene_frames(scene, config):

    directory = ROOT / scene["frame_directory"]

    count = scene["frame_count"]

    start = scene["start_number"]

    pattern = scene["frame_pattern"]

    if count <= 0:
        raise ValueError("Invalid frame count")

    if not directory.is_dir():
        raise FileNotFoundError(directory)

    expected = set()

    for index in range(start, start + count):

        name = pattern % index

        expected.add(name)

        frame = directory / name

        if not frame.is_file():
            raise FileNotFoundError(frame)

        validate_png(
            frame,
            config["width"],
            config["height"]
        )

    actual = {
        file.name
        for file in directory.glob("frame_*.png")
    }

    if actual != expected:
        raise ValueError(
            f"Missing or unexpected frames: {directory}"
        )

    return directory


def validate_video(path, expected_frames):

    if not path.is_file():
        raise FileNotFoundError(path)

    if path.stat().st_size == 0:
        raise ValueError("Empty MP4 file")

    ffmpeg = get_ffmpeg()

    command = [
        ffmpeg,
        "-hide_banner",
        "-v", "error",
        "-xerror",
        "-i", str(path),
        "-map", "0:v:0",
        "-an",
        "-progress", "pipe:1",
        "-nostats",
        "-f", "null",
        "-"
    ]

    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace"
    )

    if result.returncode != 0:

        raise RuntimeError(
            f"Video validation failed:\n{result.stderr}"
        )

    decoded_frames = 0

    for line in result.stdout.splitlines():

        if line.startswith("frame="):

            decoded_frames = int(
                line.split("=", 1)[1].strip()
            )

    if decoded_frames != expected_frames:

        raise ValueError(
            f"Frame count mismatch: "
            f"{decoded_frames} != {expected_frames}"
        )

    return {
        "decoded_frames": decoded_frames,
        "file_size_bytes": path.stat().st_size,
    }


def encode_scene(language, scene, config):

    number = scene["scene_number"]

    frame_count = scene["frame_count"]

    directory = validate_scene_frames(
        scene,
        config
    )

    destination_dir = (
        VIDEO_DIR / "scenes" / language
    )

    destination_dir.mkdir(
        parents=True,
        exist_ok=True
    )

    LOG_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    destination = (
        destination_dir
        / f"scene_{number:03d}_silent.mp4"
    )

    temporary = destination.with_suffix(
        ".tmp.mp4"
    )

    log_path = (
        LOG_DIR
        / f"encode_{language}_scene_{number:03d}.log"
    )

    command = [
        get_ffmpeg(),

        "-hide_banner",
        "-y",

        "-framerate", str(config["fps"]),

        "-start_number",
        str(scene["start_number"]),

        "-i",
        str(directory / scene["frame_pattern"]),

        "-frames:v", str(frame_count),

        "-c:v", config["video_codec"],

        "-preset", config["preset"],

        "-crf", str(config["crf"]),

        "-pix_fmt", config["pixel_format"],

        "-r", str(config["fps"]),

        "-an",

        "-movflags", "+faststart",

        str(temporary),
    ]

    print(
        f"\n[ENCODING] {language.upper()} "
        f"| Scene {number} "
        f"| {frame_count} frames",
        flush=True
    )

    started = time.perf_counter()

    try:

        with log_path.open(
            "w",
            encoding="utf-8"
        ) as log:

            result = subprocess.run(
                command,
                stdout=log,
                stderr=subprocess.STDOUT
            )

        if result.returncode != 0:

            raise RuntimeError(
                f"FFmpeg failed. Check: {log_path}"
            )

        validation = validate_video(
            temporary,
            frame_count
        )

        temporary.replace(destination)

    finally:

        temporary.unlink(missing_ok=True)

    duration = frame_count / config["fps"]

    size_mb = (
        destination.stat().st_size
        / 1024 ** 2
    )

    print("[OK] MP4 encoding completed")

    print(
        f"[OK] Decoded frames: "
        f"{validation['decoded_frames']}"
    )

    print(f"[OK] Duration: {duration:.3f}s")

    print(f"[OK] File size: {size_mb:.3f} MiB")

    print(
        f"[OK] Encoding time: "
        f"{time.perf_counter() - started:.1f}s"
    )

    return {
        "scene_number": number,

        "video_path": destination.relative_to(
            ROOT
        ).as_posix(),

        "audio_path": scene["audio_path"],

        "frame_count": frame_count,

        "duration_seconds": duration,

        "width": config["width"],

        "height": config["height"],

        "fps": config["fps"],

        "video_codec": config["video_codec"],

        "has_audio": False,

        "file_size_bytes": destination.stat().st_size,
    }


def encode_language(language, config):

    manifest_path = (
        MANIFEST_DIR
        / f"frames_{language}.json"
    )

    if not manifest_path.is_file():

        raise FileNotFoundError(
            f"Frame manifest missing: {manifest_path}. "
            "Complete frame rendering first."
        )

    source = read_json(manifest_path)

    if source["language"] != language:
        raise ValueError("Language mismatch")

    for key in ("width", "height", "fps"):

        if source[key] != config[key]:
            raise ValueError(
                f"Configuration mismatch: {key}"
            )

    result = {
        "title": source["title"],
        "language": language,
        "width": config["width"],
        "height": config["height"],
        "fps": config["fps"],
        "scenes": [],
    }

    for scene in source["scenes"]:

        encoded = encode_scene(
            language,
            scene,
            config
        )

        result["scenes"].append(encoded)

    total_frames = sum(
        scene["frame_count"]
        for scene in result["scenes"]
    )

    if total_frames != source["total_frames"]:

        raise ValueError(
            "Total encoded frame count mismatch"
        )

    result["total_scenes"] = len(
        result["scenes"]
    )

    result["total_frames"] = total_frames

    result["total_duration_seconds"] = (
        total_frames / config["fps"]
    )

    result["total_size_bytes"] = sum(
        scene["file_size_bytes"]
        for scene in result["scenes"]
    )

    destination = (
        MANIFEST_DIR
        / f"scene_videos_{language}.json"
    )

    temporary = destination.with_suffix(".tmp")

    temporary.write_text(
        json.dumps(
            result,
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )

    temporary.replace(destination)

    print("\n" + "=" * 45)
    print("SCENE VIDEO SUMMARY")
    print("=" * 45)

    print(f"Language: {language.upper()}")

    print(f"Scenes: {result['total_scenes']}")

    print(f"Frames: {total_frames}")

    print(
        f"Duration: "
        f"{result['total_duration_seconds']:.3f}s"
    )

    print(f"Manifest: {destination}")

    return result


def encode_all(language="all"):

    config = load_config()

    languages = (
        ("en", "te")
        if language == "all"
        else (language,)
    )

    total_scenes = 0

    total_frames = 0

    total_bytes = 0

    for item in languages:

        result = encode_language(
            item,
            config
        )

        total_scenes += result["total_scenes"]

        total_frames += result["total_frames"]

        total_bytes += result["total_size_bytes"]

    print("\n" + "=" * 50)
    print("MULTILINGUAL VIDEO ENCODING SUMMARY")
    print("=" * 50)

    print(f"Languages: {len(languages)}")

    print(f"Total MP4 clips: {total_scenes}")

    print(f"Total encoded frames: {total_frames}")

    print(
        f"Total file size: "
        f"{total_bytes / 1024 ** 2:.3f} MiB"
    )

    print("[OK] All MP4 clips decoded successfully")

    print("[OK] Frame counts validated")

    print("[SUCCESS] Scene video generation completed")


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--language",
        choices=["en", "te", "all"],
        default="all"
    )

    args = parser.parse_args()

    encode_all(args.language)
