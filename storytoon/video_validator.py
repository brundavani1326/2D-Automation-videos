"""Final multilingual video validation for StoryToon."""

import json
import re
import subprocess
import hashlib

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

OUTPUT = ROOT / "output"

VIDEO_DIR = OUTPUT / "video"

MANIFEST_DIR = VIDEO_DIR / "manifests"

EXPORT_DIR = OUTPUT / "exports"


def read_json(path):

    if not path.is_file():
        raise FileNotFoundError(path)

    return json.loads(
        path.read_text(encoding="utf-8-sig")
    )


def sha256_file(path):

    checksum = hashlib.sha256()

    with path.open("rb") as file:

        for chunk in iter(
            lambda: file.read(1024 * 1024),
            b""
        ):

            checksum.update(chunk)

    return checksum.hexdigest()


def inspect_video(path, config):

    result = subprocess.run(
        [
            get_ffmpeg(),
            "-hide_banner",
            "-i", str(path),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace"
    )

    # FFmpeg reports input information on stderr.
    information = result.stderr

    video_lines = [
        line.strip()
        for line in information.splitlines()
        if "Stream #" in line and "Video:" in line
    ]

    audio_lines = [
        line.strip()
        for line in information.splitlines()
        if "Stream #" in line and "Audio:" in line
    ]

    if len(video_lines) != 1:

        raise ValueError(
            "Expected exactly one video stream"
        )

    if len(audio_lines) != 1:

        raise ValueError(
            "Expected exactly one audio stream"
        )

    video = video_lines[0]

    audio = audio_lines[0]

    if "Video: h264" not in video:
        raise ValueError("Incorrect video codec")

    if "Audio: aac" not in audio:
        raise ValueError("Incorrect audio codec")

    resolution = re.search(
        r"\b(\d{3,5})x(\d{3,5})\b",
        video
    )

    if not resolution:
        raise ValueError("Resolution not detected")

    width = int(resolution.group(1))

    height = int(resolution.group(2))

    if (width, height) != (
        config["width"],
        config["height"]
    ):

        raise ValueError(
            f"Incorrect resolution: {width}x{height}"
        )

    fps_match = re.search(
        r"(\d+(?:\.\d+)?)\s+fps",
        video
    )

    if not fps_match:
        raise ValueError("Frame rate not detected")

    fps = float(fps_match.group(1))

    if abs(fps - config["fps"]) > 0.01:

        raise ValueError(
            f"Incorrect frame rate: {fps}"
        )

    if config["pixel_format"] not in video:

        raise ValueError(
            "Incorrect pixel format"
        )

    sample_rate_match = re.search(
        r"(\d+)\s+Hz",
        audio
    )

    if not sample_rate_match:

        raise ValueError(
            "Audio sample rate not detected"
        )

    sample_rate = int(
        sample_rate_match.group(1)
    )

    if sample_rate != config["audio_sample_rate"]:

        raise ValueError(
            "Incorrect audio sample rate"
        )

    return {
        "width": width,
        "height": height,
        "fps": fps,
        "video_codec": "h264",
        "audio_codec": "aac",
        "audio_sample_rate": sample_rate,
        "pixel_format": config["pixel_format"],
    }


def validate_complete_video(
    language,
    enhanced=False
):

    config = load_config()

    manifest_name = (
        f"enhanced_video_{language}.json"
        if enhanced
        else f"complete_video_{language}.json"
    )

    manifest = read_json(
        MANIFEST_DIR / manifest_name
    )

    if manifest["language"] != language:

        raise ValueError("Language mismatch")

    source = ROOT / manifest["video_path"]

    if not source.is_file():

        raise FileNotFoundError(source)

    if source.stat().st_size <= 0:

        raise ValueError("Empty video file")

    timeline = read_json(
        OUTPUT / "animation" / "timelines"
        / f"animation_{language}.json"
    )

    expected_frames = timeline["total_frames"]

    expected_duration = (
        expected_frames / config["fps"]
    )

    if manifest["total_frames"] != expected_frames:

        raise ValueError(
            "Manifest frame count mismatch"
        )

    if manifest["title"] != timeline["title"]:

        raise ValueError("Story title mismatch")

    if manifest["total_scenes"] != len(
        timeline["scenes"]
    ):

        raise ValueError("Scene count mismatch")

    mode = "enhanced" if enhanced else "dialogue"

    print(
        f"\n[VALIDATING] "
        f"{language.upper()} | {mode}"
    )

    streams = inspect_video(
        source,
        config
    )

    video = validate_video(
        source,
        expected_frames
    )

    audio = validate_audio_stream(
        source,
        expected_duration,
        config
    )

    print(
        f"[OK] Resolution: "
        f"{streams['width']}x{streams['height']}"
    )

    print(f"[OK] FPS: {streams['fps']}")

    print("[OK] H.264 and AAC streams")

    print(
        f"[OK] Decoded frames: "
        f"{video['decoded_frames']}"
    )

    print(
        f"[OK] Duration: "
        f"{expected_duration:.3f}s"
    )

    print(
        f"[OK] Audio duration difference: "
        f"{audio['duration_difference'] * 1000:.2f} ms"
    )

    return {
        "language": language,
        "audio_mode": mode,
        "video_path": manifest["video_path"],
        "title": manifest["title"],
        **streams,
        "total_frames": expected_frames,
        "duration_seconds": expected_duration,
        "audio_duration_difference": (
            audio["duration_difference"]
        ),
        "file_size_bytes": source.stat().st_size,
        "sha256": sha256_file(source),
        "status": "passed",
    }


def validate_latest_export():

    path = (
        EXPORT_DIR / "manifests"
        / "latest_export.json"
    )

    data = read_json(path)

    if data["status"] != "ready":

        raise ValueError("Export is not ready")

    if data["total_videos"] != len(data["videos"]):

        raise ValueError("Export count mismatch")

    results = []

    for video in data["videos"]:

        source = ROOT / video["download_path"]

        if not source.is_file():

            raise FileNotFoundError(source)

        actual_hash = sha256_file(source)

        if actual_hash != video["sha256"]:

            raise ValueError(
                f"Export checksum mismatch: {source}"
            )

        if source.stat().st_size != video["file_size_bytes"]:

            raise ValueError(
                "Export file size mismatch"
            )

        if video["mime_type"] != "video/mp4":

            raise ValueError("Invalid MIME type")

        results.append({
            "language": video["language"],
            "download_path": video["download_path"],
            "sha256_verified": True,
            "status": "passed",
        })

        print(
            f"[OK] Export integrity: "
            f"{video['language_name']}"
        )

    return results


def validate_all():

    results = []

    for language in ("en", "te"):

        results.append(
            validate_complete_video(
                language,
                enhanced=False
            )
        )

        results.append(
            validate_complete_video(
                language,
                enhanced=True
            )
        )

    exports = validate_latest_export()

    report = {
        "status": "passed",
        "total_videos_validated": len(results),
        "total_exports_validated": len(exports),
        "videos": results,
        "exports": exports,
    }

    destination = (
        MANIFEST_DIR
        / "final_validation_report.json"
    )

    temporary = destination.with_suffix(".tmp")

    temporary.write_text(
        json.dumps(
            report,
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )

    temporary.replace(destination)

    print("\n" + "=" * 50)
    print("FINAL VIDEO VALIDATION SUMMARY")
    print("=" * 50)

    print(f"Complete videos: {len(results)}")

    print(f"Exported videos: {len(exports)}")

    print("[OK] Video resolution verified")

    print("[OK] Frame rate verified")

    print("[OK] Video and audio codecs verified")

    print("[OK] All video frames decoded")

    print("[OK] Audio durations validated")

    print("[OK] Export checksums verified")

    print(f"[REPORT] {destination}")

    print("[SUCCESS] Final video validation passed")

    return report


if __name__ == "__main__":

    validate_all()
