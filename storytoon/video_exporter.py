"""Central multilingual video exporter for StoryToon."""

import argparse
import json
import shutil
import hashlib

from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from storytoon.video_config import load_config

from storytoon.scene_video_encoder import (
    validate_video,
)

from storytoon.video_audio_sync import (
    validate_audio_stream,
)

ROOT = Path(__file__).resolve().parent.parent

OUTPUT = ROOT / "output"

VIDEO_MANIFESTS = (
    OUTPUT / "video" / "manifests"
)

EXPORT_DIR = OUTPUT / "exports"

LANGUAGES = {
    "en": "English",
    "te": "Telugu",
}


def read_json(path):

    if not path.is_file():
        raise FileNotFoundError(path)

    return json.loads(
        path.read_text(encoding="utf-8-sig")
    )


def get_file_hash(path):

    checksum = hashlib.sha256()

    with path.open("rb") as file:

        for chunk in iter(
            lambda: file.read(1024 * 1024),
            b""
        ):

            checksum.update(chunk)

    return checksum.hexdigest()


def get_source_manifest(language, audio_mode):

    if language not in LANGUAGES:
        raise ValueError("Unsupported language")

    if audio_mode == "enhanced":

        filename = (
            f"enhanced_video_{language}.json"
        )

    elif audio_mode == "dialogue":

        filename = (
            f"complete_video_{language}.json"
        )

    else:

        raise ValueError("Unsupported audio mode")

    manifest_path = (
        VIDEO_MANIFESTS / filename
    )

    if not manifest_path.is_file():

        raise FileNotFoundError(
            f"Required video manifest missing: "
            f"{manifest_path}"
        )

    manifest = read_json(manifest_path)

    if manifest["language"] != language:

        raise ValueError("Language mismatch")

    return manifest


def export_video(
    language,
    audio_mode,
    export_id,
):

    config = load_config()

    manifest = get_source_manifest(
        language,
        audio_mode
    )

    source = ROOT / manifest["video_path"]

    if not source.is_file():

        raise FileNotFoundError(source)

    if source.suffix.lower() != ".mp4":

        raise ValueError("Expected MP4 source")

    for key in ("width", "height", "fps"):

        if manifest[key] != config[key]:

            raise ValueError(
                f"Configuration mismatch: {key}"
            )

    expected_frames = manifest["total_frames"]

    expected_duration = (
        expected_frames / manifest["fps"]
    )

    print(
        f"\n[EXPORTING] "
        f"{LANGUAGES[language]}"
    )

    print(f"[INFO] Audio mode: {audio_mode}")

    print(f"[INFO] Source: {source.name}")

    validation = validate_video(
        source,
        expected_frames
    )

    audio_validation = validate_audio_stream(
        source,
        expected_duration,
        config
    )

    print("[OK] Video decoded successfully")

    print("[OK] Audio stream validated")

    destination_dir = (
        EXPORT_DIR / language / export_id
    )

    destination_dir.mkdir(
        parents=True,
        exist_ok=False
    )

    destination = (
        destination_dir / source.name
    )

    temporary = destination.with_suffix(
        ".tmp.mp4"
    )

    try:

        shutil.copy2(source, temporary)

        source_hash = get_file_hash(source)

        destination_hash = get_file_hash(
            temporary
        )

        if source_hash != destination_hash:

            raise ValueError(
                "Export file integrity check failed"
            )

        temporary.replace(destination)

    finally:

        temporary.unlink(missing_ok=True)

    metadata = {
        "export_id": export_id,

        "title": manifest["title"],

        "language": language,

        "language_name": LANGUAGES[language],

        "audio_mode": audio_mode,

        "background_music": (
            audio_mode == "enhanced"
        ),

        "subtitles": True,

        "subtitle_type": "burned_in",

        "format": "mp4",

        "mime_type": "video/mp4",

        "width": manifest["width"],

        "height": manifest["height"],

        "fps": manifest["fps"],

        "total_scenes": manifest["total_scenes"],

        "total_frames": expected_frames,

        "duration_seconds": expected_duration,

        "decoded_audio_duration": (
            audio_validation[
                "decoded_audio_duration"
            ]
        ),

        "filename": destination.name,

        "download_path": destination.relative_to(
            ROOT
        ).as_posix(),

        "file_size_bytes": (
            destination.stat().st_size
        ),

        "file_size_mib": round(
            destination.stat().st_size
            / 1024 ** 2,
            3
        ),

        "sha256": destination_hash,

        "status": "ready",

        "created_at": datetime.now(
            timezone.utc
        ).isoformat(),
    }

    metadata_path = (
        destination_dir / "metadata.json"
    )

    metadata_path.write_text(
        json.dumps(
            metadata,
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )

    print("[OK] File integrity verified")

    print("[OK] Original video quality preserved")

    print("[OK] Download metadata generated")

    print(f"[SAVED] {destination}")

    print(
        f"[OK] Duration: "
        f"{expected_duration:.3f}s"
    )

    return metadata


def export_all(
    language="all",
    audio_mode="enhanced",
):

    languages = (
        ("en", "te")
        if language == "all"
        else (language,)
    )

    export_id = (
        datetime.now(timezone.utc).strftime(
            "%Y%m%d_%H%M%S"
        )
        + "_"
        + uuid4().hex[:8]
    )

    # Check all required inputs before exporting.
    for item in languages:

        manifest = get_source_manifest(
            item,
            audio_mode
        )

        source = ROOT / manifest["video_path"]

        if not source.is_file():
            raise FileNotFoundError(source)

    results = []

    for item in languages:

        results.append(
            export_video(
                item,
                audio_mode,
                export_id,
            )
        )

    summary = {
        "export_id": export_id,

        "status": "ready",

        "audio_mode": audio_mode,

        "total_videos": len(results),

        "total_size_bytes": sum(
            item["file_size_bytes"]
            for item in results
        ),

        "videos": results,
    }

    manifest_dir = (
        EXPORT_DIR / "manifests"
    )

    manifest_dir.mkdir(
        parents=True,
        exist_ok=True
    )

    manifest_path = (
        manifest_dir
        / f"export_{export_id}.json"
    )

    summary_json = json.dumps(
        summary,
        ensure_ascii=False,
        indent=2
    )

    manifest_path.write_text(
        summary_json,
        encoding="utf-8"
    )

    latest = (
        manifest_dir / "latest_export.json"
    )

    temporary = latest.with_suffix(".tmp")

    temporary.write_text(
        summary_json,
        encoding="utf-8"
    )

    temporary.replace(latest)

    print("\n" + "=" * 50)
    print("STORYTOON VIDEO EXPORT SUMMARY")
    print("=" * 50)

    print(f"Export ID: {export_id}")

    print(f"Audio mode: {audio_mode}")

    print(f"Total videos: {len(results)}")

    for result in results:

        print(
            f"[OK] {result['language_name']} | "
            f"{result['duration_seconds']:.3f}s | "
            f"{result['file_size_mib']} MiB"
        )

    print("[OK] Unique export directory created")

    print("[OK] Download metadata saved")

    print("[SUCCESS] Videos ready for download")

    return summary


if __name__ == "__main__":

    parser = argparse.ArgumentParser(
        description="StoryToon video exporter"
    )

    parser.add_argument(
        "--language",
        choices=["en", "te", "all"],
        default="all",
    )

    parser.add_argument(
        "--audio",
        choices=["dialogue", "enhanced"],
        default="enhanced",
    )

    args = parser.parse_args()

    export_all(
        language=args.language,
        audio_mode=args.audio
    )
