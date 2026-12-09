"""Audio-driven lip synchronization for StoryToon."""

import argparse
import json
import math
from array import array
from pathlib import Path

from storytoon.audio_mixer import decode_audio

ROOT = Path(__file__).resolve().parent.parent

AUDIO_DIR = ROOT / "output" / "audio"

TIMING_DIR = AUDIO_DIR / "timing"

LIP_SYNC_DIR = (
    ROOT / "output" / "animation" / "timelines"
)

SAMPLE_RATE = 48000

SILENCE_THRESHOLD = 0.012


def calculate_rms(samples):

    if not samples:
        return 0.0

    energy = sum(
        (sample / 32768.0) ** 2
        for sample in samples
    )

    return math.sqrt(
        energy / len(samples)
    )


def select_mouth_shape(openness):

    if openness < 0.08:
        return "closed"

    if openness < 0.25:
        return "narrow"

    if openness < 0.50:
        return "wide"

    if openness < 0.75:
        return "rounded"

    return "open"


def analyze_audio(path, fps=30, frame_count=None):

    if fps <= 0:
        raise ValueError("Invalid frame rate")

    pcm = decode_audio(path)

    samples = array("h")
    samples.frombytes(pcm)

    if not samples:
        raise ValueError(f"Empty audio: {path}")

    if frame_count is None:

        frame_count = math.ceil(
            len(samples) / SAMPLE_RATE * fps
        )

    amplitudes = []

    for index in range(frame_count):

        start = round(
            index * SAMPLE_RATE / fps
        )

        end = round(
            (index + 1) * SAMPLE_RATE / fps
        )

        segment = samples[start:end]

        amplitudes.append(
            calculate_rms(segment)
        )

    reference = max(
        SILENCE_THRESHOLD * 4,
        max(amplitudes, default=0)
    )

    states = []

    previous = 0.0

    for index, rms in enumerate(amplitudes):

        if rms < SILENCE_THRESHOLD:

            openness = 0.0

        else:

            target = min(
                1.0,
                (rms / reference) ** 0.6
            )

            # Smooth abrupt changes between frames.
            openness = (
                previous * 0.30
                + target * 0.70
            )

        states.append({
            "frame": index,
            "time_seconds": round(index / fps, 6),
            "amplitude": round(rms, 6),
            "openness": round(openness, 4),
            "mouth_shape": select_mouth_shape(
                openness
            ),
        })

        previous = openness

    return states


def generate_lip_sync(language):

    if language not in ("en", "te"):
        raise ValueError("Unsupported language")

    source = (
        TIMING_DIR / f"timeline_{language}.json"
    )

    timeline = json.loads(
        source.read_text(encoding="utf-8")
    )

    fps = timeline["fps"]

    result = {
        "title": timeline["title"],
        "language": language,
        "fps": fps,
        "method": "rms_amplitude",
        "scenes": [],
    }

    total_dialogues = 0
    total_mouth_frames = 0

    for scene in timeline["scenes"]:

        number = scene["scene_number"]

        print(f"\n[PROCESSING SCENE {number}]")

        scene_result = {
            "scene_number": number,
            "duration_frames": scene["duration_frames"],
            "dialogues": [],
        }

        for dialogue in scene["dialogues"]:

            audio_path = ROOT / dialogue["audio_path"]

            states = analyze_audio(
                audio_path,
                fps=fps,
                frame_count=dialogue["duration_frames"]
            )

            for state in states:

                state["scene_frame"] = (
                    dialogue["start_frame"]
                    + state["frame"]
                )

            scene_result["dialogues"].append({
                "dialogue_number": dialogue["dialogue_number"],
                "speaker_id": dialogue["speaker_id"],
                "speaker_name": dialogue["speaker_name"],
                "text": dialogue["text"],
                "audio_path": dialogue["audio_path"],
                "start_frame": dialogue["start_frame"],
                "end_frame": dialogue["end_frame"],
                "mouth_frames": states,
            })

            total_dialogues += 1
            total_mouth_frames += len(states)

            print(
                f"[OK] {dialogue['speaker_id']} "
                f"| {len(states)} lip-sync frames"
            )

        result["scenes"].append(
            scene_result
        )

    result["total_dialogues"] = total_dialogues
    result["total_mouth_frames"] = total_mouth_frames

    LIP_SYNC_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    destination = (
        LIP_SYNC_DIR
        / f"lip_sync_{language}.json"
    )

    destination.write_text(
        json.dumps(
            result,
            indent=2,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    print("\n" + "=" * 45)
    print("LIP-SYNC GENERATION SUMMARY")
    print("=" * 45)

    print(f"Language: {language}")
    print(f"Dialogues: {total_dialogues}")
    print(f"Mouth animation frames: {total_mouth_frames}")
    print(f"Output: {destination}")
    print("[SUCCESS] Lip-sync timeline generated")

    return result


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
        generate_lip_sync(language)
