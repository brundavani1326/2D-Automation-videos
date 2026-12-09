"""StoryToon audio and animation timing engine."""

import argparse
import json
import math
from pathlib import Path

from storytoon.audio_engine import get_audio_duration

PROJECT_ROOT = Path(__file__).resolve().parent.parent

AUDIO_DIR = PROJECT_ROOT / "output" / "audio"
TIMING_DIR = AUDIO_DIR / "timing"

FPS = 30

OPENING_PAUSE = 0.5
CLOSING_PAUSE = 0.5
DIALOGUE_PAUSE = 0.5

MINIMUM_SCENE_DURATION = 3.0


def seconds_to_frames(seconds):

    return math.ceil(seconds * FPS)


def frames_to_seconds(frames):

    return round(frames / FPS, 6)


def generate_timeline(language):

    if language not in ("en", "te"):
        raise ValueError(
            f"Unsupported language: {language}"
        )

    manifest_path = (
        AUDIO_DIR / f"audio_manifest_{language}.json"
    )

    if not manifest_path.is_file():

        raise FileNotFoundError(
            f"Audio manifest missing: {manifest_path}"
        )

    manifest = json.loads(
        manifest_path.read_text(encoding="utf-8")
    )

    if manifest["language"] != language:
        raise ValueError("Manifest language mismatch")

    TIMING_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    timeline = {
        "title": manifest["title"],
        "language": language,
        "fps": FPS,
        "resolution": {
            "width": 1920,
            "height": 1080,
        },
        "scenes": [],
    }

    global_frame = 0
    total_dialogues = 0

    for scene in manifest["scenes"]:

        number = scene["scene_number"]

        print(f"\n[PROCESSING SCENE {number}]")

        local_frame = seconds_to_frames(
            OPENING_PAUSE
        )

        scene_timeline = {
            "scene_number": number,
            "global_start_frame": global_frame,
            "dialogues": [],
            "events": [],
        }

        scene_timeline["events"].append({
            "type": "scene_start",
            "frame": 0,
        })

        for index, dialogue in enumerate(
            scene["dialogues"]
        ):

            audio_path = (
                PROJECT_ROOT / dialogue["audio_path"]
            )

            if not audio_path.is_file():
                raise FileNotFoundError(audio_path)

            duration = get_audio_duration(audio_path)

            start_frame = local_frame

            duration_frames = seconds_to_frames(
                duration
            )

            end_frame = (
                start_frame + duration_frames
            )

            speaker = dialogue["speaker_id"]

            entry = {
                "dialogue_number": (
                    dialogue["dialogue_number"]
                ),
                "speaker_id": speaker,
                "speaker_name": (
                    dialogue["speaker_name"]
                ),
                "text": dialogue["text"],
                "audio_path": (
                    dialogue["audio_path"]
                ),
                "audio_duration_seconds": round(
                    duration, 6
                ),
                "duration_frames": duration_frames,
                "start_frame": start_frame,
                "end_frame": end_frame,
                "start_seconds": frames_to_seconds(
                    start_frame
                ),
                "end_seconds": frames_to_seconds(
                    end_frame
                ),
                "global_start_frame": (
                    global_frame + start_frame
                ),
                "global_end_frame": (
                    global_frame + end_frame
                ),
            }

            scene_timeline["dialogues"].append(entry)

            scene_timeline["events"].extend([

                {
                    "type": "speech_start",
                    "character_id": speaker,
                    "frame": start_frame,
                },

                {
                    "type": "subtitle_show",
                    "character_id": speaker,
                    "text": dialogue["text"],
                    "frame": start_frame,
                },

                {
                    "type": "speech_end",
                    "character_id": speaker,
                    "frame": end_frame,
                },

                {
                    "type": "subtitle_hide",
                    "character_id": speaker,
                    "frame": end_frame,
                },

            ])

            print(
                f"[OK] {speaker} | "
                f"{duration:.2f}s | "
                f"Frames {start_frame}-{end_frame}"
            )

            local_frame = end_frame

            if index < len(scene["dialogues"]) - 1:

                local_frame += seconds_to_frames(
                    DIALOGUE_PAUSE
                )

            total_dialogues += 1

        local_frame += seconds_to_frames(
            CLOSING_PAUSE
        )

        scene_frames = max(
            local_frame,
            seconds_to_frames(
                MINIMUM_SCENE_DURATION
            ),
        )

        scene_timeline["duration_frames"] = (
            scene_frames
        )

        scene_timeline["duration_seconds"] = (
            frames_to_seconds(scene_frames)
        )

        scene_timeline["global_end_frame"] = (
            global_frame + scene_frames
        )

        scene_timeline["events"].append({
            "type": "scene_end",
            "frame": scene_frames,
        })

        timeline["scenes"].append(
            scene_timeline
        )

        global_frame += scene_frames

        print(
            f"[OK] Scene duration: "
            f"{frames_to_seconds(scene_frames):.2f}s"
        )

    timeline["total_scenes"] = len(
        timeline["scenes"]
    )

    timeline["total_dialogues"] = total_dialogues

    timeline["total_frames"] = global_frame

    timeline["total_duration_seconds"] = (
        frames_to_seconds(global_frame)
    )

    destination = (
        TIMING_DIR / f"timeline_{language}.json"
    )

    destination.write_text(
        json.dumps(
            timeline,
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    print("\n" + "=" * 45)
    print("ANIMATION TIMELINE SUMMARY")
    print("=" * 45)

    print(f"Language: {language}")
    print(f"Scenes: {timeline['total_scenes']}")
    print(f"Dialogues: {total_dialogues}")
    print(f"Frame rate: {FPS} FPS")
    print(f"Total frames: {global_frame}")

    print(
        f"Total duration: "
        f"{timeline['total_duration_seconds']:.2f}s"
    )

    print(f"Output: {destination}")

    print("[SUCCESS] Animation timeline generated")

    return timeline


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
        generate_timeline(language)
