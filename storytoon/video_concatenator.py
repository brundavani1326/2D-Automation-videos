"""Combine StoryToon scenes into complete cartoon videos."""

import argparse
import json
import subprocess
import wave
import re

from pathlib import Path

from storytoon.video_config import (
    load_config,
    get_ffmpeg,
)

from storytoon.scene_video_encoder import (
    validate_video,
)

from storytoon.video_audio_sync import (
    validate_audio_stream,
)

ROOT = Path(__file__).resolve().parent.parent

VIDEO_DIR = ROOT / "output" / "video"

MANIFEST_DIR = VIDEO_DIR / "manifests"

FINAL_DIR = VIDEO_DIR / "final"

TEMP_DIR = VIDEO_DIR / "temp"

LOG_DIR = VIDEO_DIR / "logs"


def read_json(path):

    return json.loads(
        path.read_text(encoding="utf-8-sig")
    )


def safe_filename(title):

    name = re.sub(
        r"[^a-zA-Z0-9]+",
        "_",
        title.lower()
    ).strip("_")

    return name or "storytoon_cartoon"


def concat_path(path):

    # Escape apostrophes for FFmpeg concat syntax.
    return path.resolve().as_posix().replace(
        "'", "'\\''"
    )


def validate_inputs(language, config):

    manifest_path = (
        MANIFEST_DIR
        / f"synced_videos_{language}.json"
    )

    if not manifest_path.is_file():

        raise FileNotFoundError(
            f"Missing manifest: {manifest_path}. "
            "Complete audio-video synchronization first."
        )

    data = read_json(manifest_path)

    if data["language"] != language:

        raise ValueError("Language mismatch")

    for key in ("width", "height", "fps"):

        if data[key] != config[key]:

            raise ValueError(
                f"Configuration mismatch: {key}"
            )

    scenes = sorted(
        data["scenes"],
        key=lambda item: item["scene_number"]
    )

    if not scenes:

        raise ValueError("No scenes available")

    numbers = [
        scene["scene_number"]
        for scene in scenes
    ]

    if numbers != list(
        range(1, len(scenes) + 1)
    ):

        raise ValueError("Invalid scene sequence")

    total_frames = 0

    for scene in scenes:

        path = ROOT / scene["silent_video_path"]

        if not path.is_file():

            raise FileNotFoundError(path)

        validate_video(
            path,
            scene["frame_count"]
        )

        total_frames += scene["frame_count"]

        print(
            f"[OK] Scene {scene['scene_number']} | "
            f"{scene['frame_count']} frames"
        )

    if total_frames != data["total_frames"]:

        raise ValueError("Total frame count mismatch")

    audio_manifest = read_json(
        ROOT / "output" / "audio"
        / "scenes" / language
        / "scene_audio_manifest.json"
    )

    if audio_manifest["language"] != language:
        raise ValueError("Audio language mismatch")

    audio_path = ROOT / audio_manifest["complete_audio"]

    if not audio_path.is_file():

        raise FileNotFoundError(audio_path)

    with wave.open(str(audio_path), "rb") as wav:

        if wav.getframerate() != config["audio_sample_rate"]:

            raise ValueError("Audio sample rate mismatch")

        if wav.getnchannels() != config["audio_channels"]:

            raise ValueError("Audio channels mismatch")

        if (
            wav.getnframes() * config["fps"]
            != total_frames * wav.getframerate()
        ):

            raise ValueError(
                "Complete story audio duration mismatch"
            )

    print("[OK] Complete story audio validated")

    return data, scenes, audio_path, total_frames


def concatenate_language(language, config):

    print("\n" + "=" * 50)

    print(f"BUILDING COMPLETE {language.upper()} CARTOON")

    print("=" * 50)

    data, scenes, audio_path, total_frames = (
        validate_inputs(language, config)
    )

    for directory in (
        FINAL_DIR,
        TEMP_DIR,
        LOG_DIR,
        MANIFEST_DIR,
    ):

        directory.mkdir(
            parents=True,
            exist_ok=True
        )

    concat_file = (
        TEMP_DIR
        / f"concat_{language}.txt"
    )

    lines = ["ffconcat version 1.0"]

    for scene in scenes:

        source = (
            ROOT / scene["silent_video_path"]
        )

        lines.append(
            f"file '{concat_path(source)}'"
        )

    concat_file.write_text(
        "\n".join(lines) + "\n",
        encoding="utf-8"
    )

    filename = (
        safe_filename(data["title"])
        + f"_{language}.mp4"
    )

    destination = FINAL_DIR / filename

    temporary = destination.with_suffix(
        ".tmp.mp4"
    )

    log_path = (
        LOG_DIR
        / f"concat_{language}.log"
    )

    command = [
        get_ffmpeg(),

        "-hide_banner",
        "-y",

        "-f", "concat",

        "-safe", "0",

        "-i", str(concat_file),

        "-i", str(audio_path),

        "-map", "0:v:0",

        "-map", "1:a:0",

        "-c:v", "copy",

        "-c:a", config["audio_codec"],

        "-b:a", config["audio_bitrate"],

        "-ar", str(config["audio_sample_rate"]),

        "-ac", str(config["audio_channels"]),

        "-movflags", "+faststart",

        str(temporary),
    ]

    duration = total_frames / config["fps"]

    try:

        with log_path.open(
            "w",
            encoding="utf-8"
        ) as log:

            process = subprocess.run(
                command,
                stdout=log,
                stderr=subprocess.STDOUT
            )

        if process.returncode != 0:

            raise RuntimeError(
                f"FFmpeg failed. Check: {log_path}"
            )

        validation = validate_video(
            temporary,
            total_frames
        )

        audio_validation = validate_audio_stream(
            temporary,
            duration,
            config
        )

        temporary.replace(destination)

    finally:

        temporary.unlink(missing_ok=True)

    chapters = []

    cursor = 0

    for scene in scenes:

        start = cursor

        cursor += scene["frame_count"]

        chapters.append({
            "scene_number": scene["scene_number"],
            "start_frame": start,
            "end_frame": cursor,
            "start_seconds": start / config["fps"],
            "end_seconds": cursor / config["fps"],
            "duration_seconds": (
                scene["frame_count"] / config["fps"]
            ),
        })

    result = {
        "title": data["title"],
        "language": language,

        "video_path": destination.relative_to(
            ROOT
        ).as_posix(),

        "audio_path": audio_path.relative_to(
            ROOT
        ).as_posix(),

        "width": config["width"],
        "height": config["height"],
        "fps": config["fps"],
        "video_codec": config["video_codec"],
        "audio_codec": config["audio_codec"],
        "audio_sample_rate": config["audio_sample_rate"],
        "transition": "cut",
        "has_audio": True,
        "total_scenes": len(scenes),
        "total_frames": total_frames,
        "duration_seconds": duration,
        "decoded_frames": validation["decoded_frames"],

        "decoded_audio_duration": (
            audio_validation["decoded_audio_duration"]
        ),

        "audio_duration_difference": (
            audio_validation["duration_difference"]
        ),

        "file_size_bytes": destination.stat().st_size,

        "chapters": chapters,
    }

    manifest = (
        MANIFEST_DIR
        / f"complete_video_{language}.json"
    )

    temp_manifest = manifest.with_suffix(".tmp")

    temp_manifest.write_text(
        json.dumps(
            result,
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )

    temp_manifest.replace(manifest)

    print("\n[OK] All scenes joined successfully")

    print("[OK] Original video quality preserved")

    print("[OK] Complete audio stream validated")

    print(f"[OK] Total frames: {total_frames}")

    print(f"[OK] Duration: {duration:.3f}s")

    print(
        f"[OK] File size: "
        f"{destination.stat().st_size / 1024 ** 2:.3f} MiB"
    )

    print(f"[SAVED] {destination}")

    return result


def concatenate_all(language="all"):

    config = load_config()

    languages = (
        ("en", "te")
        if language == "all"
        else (language,)
    )

    results = []

    for item in languages:

        results.append(
            concatenate_language(item, config)
        )

    print("\n" + "=" * 50)

    print("COMPLETE CARTOON GENERATION SUMMARY")

    print("=" * 50)

    print(f"Languages: {len(results)}")

    print(f"Complete MP4 videos: {len(results)}")

    print(
        "Total frames:",
        sum(item["total_frames"] for item in results)
    )

    for result in results:

        print(
            f"[OK] {result['language'].upper()} | "
            f"{result['duration_seconds']:.3f}s | "
            f"{result['video_path']}"
        )

    print("[SUCCESS] Complete cartoon videos generated")


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--language",
        choices=["en", "te", "all"],
        default="all"
    )

    args = parser.parse_args()

    concatenate_all(args.language)
