"""Export StoryToon videos with enhanced audio."""

import argparse
import json
import subprocess
import wave

from pathlib import Path

from storytoon.video_config import (
    load_config,
    get_ffmpeg,
)

from storytoon.scene_video_encoder import validate_video

from storytoon.video_audio_sync import validate_audio_stream

ROOT = Path(__file__).resolve().parent.parent

OUTPUT = ROOT / "output"

VIDEO = OUTPUT / "video"


def read_json(path):

    return json.loads(
        path.read_text(encoding="utf-8-sig")
    )


def export_enhanced(language):

    config = load_config()

    video = read_json(
        VIDEO / "manifests"
        / f"complete_video_{language}.json"
    )

    audio = read_json(
        OUTPUT / "audio" / "enhanced"
        / language / "enhanced_audio_manifest.json"
    )

    if (
        video["language"] != language
        or audio["language"] != language
        or audio["title"] != video["title"]
    ):
        raise ValueError("Story or language mismatch")

    source_video = ROOT / video["video_path"]

    source_audio = ROOT / audio["complete_audio"]

    with wave.open(str(source_audio), "rb") as wav:

        if (
            wav.getnframes() * config["fps"]
            != video["total_frames"] * wav.getframerate()
        ):

            raise ValueError(
                "Audio-video duration mismatch"
            )

    destination = (
        VIDEO / "enhanced"
        / f"{source_video.stem}_enhanced.mp4"
    )

    destination.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    temporary = destination.with_suffix(".tmp.mp4")

    command = [
        get_ffmpeg(),
        "-hide_banner",
        "-v", "error",
        "-y",
        "-i", str(source_video),
        "-i", str(source_audio),
        "-map", "0:v:0",
        "-map", "1:a:0",
        "-c:v", "copy",
        "-c:a", "aac",
        "-b:a", config["audio_bitrate"],
        "-ar", str(config["audio_sample_rate"]),
        "-ac", str(config["audio_channels"]),
        "-movflags", "+faststart",
        str(temporary),
    ]

    try:

        subprocess.run(command, check=True)

        validate_video(
            temporary,
            video["total_frames"]
        )

        validate_audio_stream(
            temporary,
            video["duration_seconds"],
            config
        )

        temporary.replace(destination)

    finally:

        temporary.unlink(missing_ok=True)

    manifest = {
        **video,
        "video_path": destination.relative_to(
            ROOT
        ).as_posix(),
        "audio_path": audio["complete_audio"],
        "enhanced_audio": True,
        "audio_layers": [
            "dialogue",
            "music",
            "ambience",
            "sound_effects"
        ],
        "file_size_bytes": destination.stat().st_size,
    }

    manifest_path = (
        VIDEO / "manifests"
        / f"enhanced_video_{language}.json"
    )

    manifest_path.write_text(
        json.dumps(
            manifest,
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )

    print(f"[OK] {language.upper()} enhanced video")
    print("[OK] Video frame count preserved")
    print("[OK] Audio duration validated")
    print(f"[SAVED] {destination}")


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--language",
        choices=["en", "te", "all"],
        default="all"
    )

    args = parser.parse_args()

    languages = (
        ("en", "te")
        if args.language == "all"
        else (args.language,)
    )

    for language in languages:

        export_enhanced(language)

    print("[SUCCESS] Enhanced cartoon videos generated")
