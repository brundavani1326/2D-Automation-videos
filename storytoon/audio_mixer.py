"""Combine character dialogue into synchronized scene audio."""

import argparse
import json
import subprocess
import wave
from pathlib import Path

import imageio_ffmpeg

PROJECT_ROOT = Path(__file__).resolve().parent.parent

AUDIO_DIR = PROJECT_ROOT / "output" / "audio"
TIMING_DIR = AUDIO_DIR / "timing"
SCENE_DIR = AUDIO_DIR / "scenes"

SAMPLE_RATE = 48000
CHANNELS = 1
SAMPLE_WIDTH = 2

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()


def frames_to_samples(frames, fps):

    return round(frames * SAMPLE_RATE / fps)


def decode_audio(path):

    result = subprocess.run(
        [
            FFMPEG,
            "-hide_banner",
            "-loglevel", "error",
            "-i", str(path),
            "-vn",
            "-ac", str(CHANNELS),
            "-ar", str(SAMPLE_RATE),
            "-f", "s16le",
            "pipe:1",
        ],
        capture_output=True,
        check=True,
    )

    return result.stdout


def write_wav(path, audio):

    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    with wave.open(str(path), "wb") as file:

        file.setnchannels(CHANNELS)
        file.setsampwidth(SAMPLE_WIDTH)
        file.setframerate(SAMPLE_RATE)
        file.writeframes(audio)


def validate_wav(path, expected_samples):

    with wave.open(str(path), "rb") as file:

        assert file.getnchannels() == CHANNELS
        assert file.getframerate() == SAMPLE_RATE
        assert file.getsampwidth() == SAMPLE_WIDTH
        assert file.getnframes() == expected_samples

        return (
            file.getnframes()
            / file.getframerate()
        )


def mix_scene(scene, fps):

    total_samples = frames_to_samples(
        scene["duration_frames"],
        fps,
    )

    # Initialize the complete scene with silence.
    audio = bytearray(
        total_samples * SAMPLE_WIDTH
    )

    previous_end = 0

    for dialogue in scene["dialogues"]:

        source = (
            PROJECT_ROOT / dialogue["audio_path"]
        )

        if not source.is_file():
            raise FileNotFoundError(source)

        start = frames_to_samples(
            dialogue["start_frame"],
            fps,
        )

        end = frames_to_samples(
            dialogue["end_frame"],
            fps,
        )

        if start < previous_end:
            raise ValueError("Overlapping dialogues")

        if not 0 <= start < end <= total_samples:
            raise ValueError("Invalid dialogue timing")

        speech = decode_audio(source)

        available_bytes = (
            (end - start) * SAMPLE_WIDTH
        )

        if len(speech) > available_bytes:

            excess = len(speech) - available_bytes

            # Do not silently truncate significant speech.
            if excess > SAMPLE_RATE * SAMPLE_WIDTH * 0.04:

                raise ValueError(
                    f"Audio exceeds allocated timing: {source}"
                )

            print(
                f"[WARNING] Small timing adjustment: {source.name}"
            )

            speech = speech[:available_bytes]

        offset = start * SAMPLE_WIDTH

        audio[offset:offset + len(speech)] = speech

        previous_end = end

        print(
            f"  [VOICE] {dialogue['speaker_name']} "
            f"| Start: {start / SAMPLE_RATE:.3f}s"
        )

    return audio, total_samples


def generate_scene_audio(language):

    if language not in ("en", "te"):
        raise ValueError("Unsupported language")

    timeline_path = (
        TIMING_DIR / f"timeline_{language}.json"
    )

    timeline = json.loads(
        timeline_path.read_text(encoding="utf-8")
    )

    if timeline["language"] != language:
        raise ValueError("Timeline language mismatch")

    fps = timeline["fps"]

    directory = SCENE_DIR / language

    directory.mkdir(
        parents=True,
        exist_ok=True,
    )

    manifest = {
        "title": timeline["title"],
        "language": language,
        "sample_rate": SAMPLE_RATE,
        "channels": CHANNELS,
        "fps": fps,
        "scenes": [],
    }

    complete_audio = bytearray()

    for scene in timeline["scenes"]:

        number = scene["scene_number"]

        print(f"\n[MIXING SCENE {number}]")

        audio, samples = mix_scene(scene, fps)

        destination = (
            directory / f"scene_{number:03d}.wav"
        )

        write_wav(destination, audio)

        duration = validate_wav(
            destination,
            samples,
        )

        complete_audio.extend(audio)

        manifest["scenes"].append({
            "scene_number": number,
            "audio_path": destination.relative_to(
                PROJECT_ROOT
            ).as_posix(),
            "duration_seconds": duration,
            "duration_frames": scene["duration_frames"],
            "sample_count": samples,
        })

        print(
            f"[OK] {destination.name} "
            f"| {duration:.3f} seconds"
        )

    complete_path = directory / "complete_story.wav"

    write_wav(
        complete_path,
        complete_audio,
    )

    expected_samples = frames_to_samples(
        timeline["total_frames"],
        fps,
    )

    duration = validate_wav(
        complete_path,
        expected_samples,
    )

    manifest["complete_audio"] = (
        complete_path.relative_to(
            PROJECT_ROOT
        ).as_posix()
    )

    manifest["total_duration_seconds"] = duration

    manifest["total_scenes"] = len(
        manifest["scenes"]
    )

    manifest_path = (
        directory / "scene_audio_manifest.json"
    )

    manifest_path.write_text(
        json.dumps(
            manifest,
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    print("\n" + "=" * 45)
    print("SCENE AUDIO MIXING SUMMARY")
    print("=" * 45)

    print(f"Language: {language}")
    print(f"Scene audio tracks: {manifest['total_scenes']}")
    print(f"Sample rate: {SAMPLE_RATE} Hz")
    print(f"Total duration: {duration:.3f}s")
    print(f"Complete audio: {complete_path}")
    print("[SUCCESS] Scene audio tracks generated")

    return manifest


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--language",
        choices=["en", "te", "all"],
        default="all",
    )

    args = parser.parse_args()

    languages = (
        ("en", "te")
        if args.language == "all"
        else (args.language,)
    )

    for language in languages:
        generate_scene_audio(language)
