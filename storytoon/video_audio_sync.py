"""Synchronize StoryToon animated videos with character voices."""

import argparse
import json
import subprocess
import wave

from pathlib import Path

from storytoon.video_config import (
    load_config,
    get_ffmpeg,
)

from storytoon.scene_video_encoder import (
    validate_video,
)

ROOT = Path(__file__).resolve().parent.parent

VIDEO_DIR = ROOT / "output" / "video"

MANIFEST_DIR = VIDEO_DIR / "manifests"

LOG_DIR = VIDEO_DIR / "logs"


def read_json(path):

    return json.loads(
        path.read_text(encoding="utf-8-sig")
    )


def validate_source_audio(path, frame_count, config):

    if not path.is_file():
        raise FileNotFoundError(path)

    with wave.open(str(path), "rb") as audio:

        sample_rate = audio.getframerate()

        sample_count = audio.getnframes()

        channels = audio.getnchannels()

        if sample_rate != config["audio_sample_rate"]:
            raise ValueError("Audio sample rate mismatch")

        if channels != config["audio_channels"]:
            raise ValueError("Audio channel mismatch")

        if (
            sample_count * config["fps"]
            != frame_count * sample_rate
        ):

            raise ValueError(
                f"Audio and video duration mismatch: {path}"
            )

        return sample_count / sample_rate


def validate_audio_stream(path, expected_duration, config):

    command = [
        get_ffmpeg(),
        "-hide_banner",
        "-v", "error",
        "-xerror",
        "-i", str(path),
        "-map", "0:a:0",
        "-vn",
        "-ac", str(config["audio_channels"]),
        "-ar", str(config["audio_sample_rate"]),
        "-f", "s16le",
        "pipe:1",
    ]

    result = subprocess.run(
        command,
        capture_output=True
    )

    if result.returncode != 0:

        raise RuntimeError(
            result.stderr.decode(
                "utf-8",
                errors="replace"
            )
        )

    if not result.stdout:
        raise ValueError("Output audio is empty")

    samples = len(result.stdout) / (
        2 * config["audio_channels"]
    )

    duration = (
        samples / config["audio_sample_rate"]
    )

    difference = abs(
        duration - expected_duration
    )

    # AAC encoding may introduce minor padding.
    tolerance = max(
        0.05,
        2 * 1024 / config["audio_sample_rate"]
    )

    if difference > tolerance:

        raise ValueError(
            f"Audio duration mismatch: "
            f"{difference:.4f}s"
        )

    return {
        "decoded_audio_duration": duration,
        "duration_difference": difference,
    }


def synchronize_scene(language, scene, config):

    number = scene["scene_number"]

    video_path = ROOT / scene["video_path"]

    audio_path = ROOT / scene["audio_path"]

    frame_count = scene["frame_count"]

    if not video_path.is_file():
        raise FileNotFoundError(video_path)

    duration = validate_source_audio(
        audio_path,
        frame_count,
        config
    )

    print(
        f"\n[SYNCHRONIZING] {language.upper()} "
        f"| Scene {number}",
        flush=True
    )

    print(f"[OK] Source audio duration: {duration:.3f}s")

    destination = (
        VIDEO_DIR / "scenes" / language
        / f"scene_{number:03d}_with_audio.mp4"
    )

    temporary = destination.with_suffix(".tmp.mp4")

    destination.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    LOG_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    log_path = (
        LOG_DIR
        / f"sync_{language}_scene_{number:03d}.log"
    )

    command = [
        get_ffmpeg(),

        "-hide_banner",
        "-y",

        "-i", str(video_path),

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

        validate_video(
            temporary,
            frame_count
        )

        audio_validation = validate_audio_stream(
            temporary,
            duration,
            config
        )

        temporary.replace(destination)

    finally:

        temporary.unlink(missing_ok=True)

    print("[OK] Video frame count preserved")

    print("[OK] Audio stream decoded successfully")

    print("[OK] Audio-video duration validated")

    print(
        "[OK] Duration difference: "
        f"{audio_validation['duration_difference'] * 1000:.2f} ms"
    )

    print(f"[SAVED] {destination.name}")

    return {
        **scene,

        "silent_video_path": scene["video_path"],

        "video_path": destination.relative_to(
            ROOT
        ).as_posix(),

        "has_audio": True,

        "audio_codec": config["audio_codec"],

        "audio_sample_rate": config["audio_sample_rate"],

        "audio_channels": config["audio_channels"],

        "decoded_audio_duration": (
            audio_validation["decoded_audio_duration"]
        ),

        "duration_difference_seconds": (
            audio_validation["duration_difference"]
        ),

        "file_size_bytes": destination.stat().st_size,
    }


def synchronize_language(language, config):

    source_path = (
        MANIFEST_DIR
        / f"scene_videos_{language}.json"
    )

    if not source_path.is_file():

        raise FileNotFoundError(
            f"Scene video manifest missing: {source_path}"
        )

    source = read_json(source_path)

    if source["language"] != language:
        raise ValueError("Language mismatch")

    for key in ("width", "height", "fps"):

        if source[key] != config[key]:

            raise ValueError(
                f"Configuration mismatch: {key}"
            )

    scenes = []

    for scene in source["scenes"]:

        synchronized = synchronize_scene(
            language,
            scene,
            config
        )

        scenes.append(synchronized)

    total_frames = sum(
        scene["frame_count"]
        for scene in scenes
    )

    if total_frames != source["total_frames"]:
        raise ValueError("Total frame count mismatch")

    result = {
        **source,

        "scenes": scenes,

        "has_audio": True,

        "total_size_bytes": sum(
            scene["file_size_bytes"]
            for scene in scenes
        ),
    }

    destination = (
        MANIFEST_DIR
        / f"synced_videos_{language}.json"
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
    print("AUDIO-VIDEO SYNCHRONIZATION SUMMARY")
    print("=" * 45)

    print(f"Language: {language.upper()}")

    print(f"Scenes: {len(scenes)}")

    print(f"Frames: {total_frames}")

    print(
        f"Duration: "
        f"{total_frames / config['fps']:.3f}s"
    )

    print("[OK] Original video quality preserved")

    print("[OK] Audio synchronization validated")

    print(f"Manifest: {destination}")

    return result


def synchronize_all(language="all"):

    config = load_config()

    languages = (
        ("en", "te")
        if language == "all"
        else (language,)
    )

    total = 0

    for item in languages:

        result = synchronize_language(
            item,
            config
        )

        total += len(result["scenes"])

    print("\n" + "=" * 50)
    print("MULTILINGUAL SYNCHRONIZATION SUMMARY")
    print("=" * 50)

    print(f"Languages: {len(languages)}")

    print(f"Videos with audio: {total}")

    print("[OK] All video frames preserved")

    print("[OK] AAC audio streams validated")

    print("[SUCCESS] Audio-video synchronization completed")


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--language",
        choices=["en", "te", "all"],
        default="all"
    )

    args = parser.parse_args()

    synchronize_all(args.language)
