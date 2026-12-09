"""Generate multilingual dialogue audio for StoryToon."""

import argparse
import asyncio
import json
from pathlib import Path

from storytoon.audio_engine import (
    generate_voice,
    load_voice_profiles,
)

from storytoon.dialogue_engine import get_dialogue_frames

PROJECT_ROOT = Path(__file__).resolve().parent.parent

AUDIO_DIR = PROJECT_ROOT / "output" / "audio"

DEFAULT_STORY = (
    PROJECT_ROOT / "output" / "resolved_scenes.json"
)

PAUSE_SECONDS = 0.5


def load_story(story_path):

    return json.loads(
        Path(story_path).read_text(
            encoding="utf-8-sig"
        )
    )


async def generate_with_retry(
    character_id,
    text,
    destination,
    language,
):

    for attempt in range(1, 4):

        try:

            return await asyncio.wait_for(
                generate_voice(
                    character_id=character_id,
                    text=text,
                    output_path=destination,
                    language=language,
                ),
                timeout=90,
            )

        except Exception as error:

            print(
                f"[ERROR] {character_id} "
                f"| Attempt {attempt}/3 "
                f"| {type(error).__name__}: {error}"
            )

            if attempt == 3:
                raise

            await asyncio.sleep(5)


async def generate_story_audio(
    language="en",
    story_path=DEFAULT_STORY,
):

    story = load_story(story_path)

    profiles = load_voice_profiles(language)

    # Prevent English dialogue from being sent
    # accidentally to Telugu voices.
    if language == "te":

        for scene in story["scenes"]:

            for dialogue in scene["dialogue"]:

                if not any(
                    0x0C00 <= ord(char) <= 0x0C7F
                    for char in dialogue["line"]
                ):
                    raise ValueError(
                        "Telugu dialogue required. "
                        "Use a Telugu story JSON file."
                    )

    directory = (
        AUDIO_DIR / "dialogues" / language
    )

    directory.mkdir(
        parents=True,
        exist_ok=True,
    )

    manifest = {
        "title": story["title"],
        "language": language,
        "source_story": str(story_path),
        "pause_seconds": PAUSE_SECONDS,
        "scenes": [],
    }

    story_time = 0.0
    total_dialogues = 0

    for scene in story["scenes"]:

        number = scene["scene_number"]

        print("\n" + "=" * 45)
        print(f"GENERATING SCENE {number}")
        print("=" * 45)

        scene_directory = (
            directory / f"scene_{number:03d}"
        )

        scene_directory.mkdir(
            parents=True,
            exist_ok=True,
        )

        scene_time = 0.0

        scene_result = {
            "scene_number": number,
            "start_time": round(story_time, 3),
            "dialogues": [],
        }

        frames = get_dialogue_frames(scene)

        for index, dialogue in enumerate(frames, 1):

            character_id = dialogue["speaker_id"]

            if character_id not in profiles:

                raise ValueError(
                    f"Missing voice profile: {character_id}"
                )

            text = dialogue["line"]

            destination = (
                scene_directory
                / f"dialogue_{index:03d}_{character_id}.mp3"
            )

            result = await generate_with_retry(
                character_id,
                text,
                destination,
                language,
            )

            duration = result["duration_seconds"]

            start_time = scene_time
            end_time = start_time + duration

            scene_result["dialogues"].append({

                "dialogue_number": index,

                "speaker_id": character_id,

                "speaker_name": dialogue["speaker_name"],

                "text": text,

                "audio_path": result["audio_path"],

                "voice": result["voice"],

                "duration_seconds": round(duration, 3),

                "start_time": round(start_time, 3),

                "end_time": round(end_time, 3),

                "story_start_time": round(
                    story_time + start_time, 3
                ),

                "story_end_time": round(
                    story_time + end_time, 3
                ),

            })

            scene_time = end_time + PAUSE_SECONDS

            total_dialogues += 1

            await asyncio.sleep(1)

        # Remove unnecessary pause after final dialogue.
        if frames:
            scene_time -= PAUSE_SECONDS

        scene_result["duration_seconds"] = round(
            scene_time, 3
        )

        story_time += scene_time

        scene_result["end_time"] = round(
            story_time, 3
        )

        manifest["scenes"].append(scene_result)

        print(
            f"[OK] Scene {number} duration: "
            f"{scene_time:.2f} seconds"
        )

    manifest["total_scenes"] = len(
        manifest["scenes"]
    )

    manifest["total_dialogues"] = total_dialogues

    manifest["total_duration_seconds"] = round(
        story_time, 3
    )

    manifest_path = (
        AUDIO_DIR / f"audio_manifest_{language}.json"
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
    print("STORY AUDIO GENERATION SUMMARY")
    print("=" * 45)

    print(f"Story: {story['title']}")
    print(f"Language: {language}")
    print(f"Scenes: {manifest['total_scenes']}")
    print(f"Dialogues: {total_dialogues}")

    print(
        f"Total planned audio duration: "
        f"{story_time:.2f} seconds"
    )

    print(f"Manifest: {manifest_path}")

    print("\n[SUCCESS] Story audio generated")

    return manifest


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--language",
        choices=["en", "te"],
        default="en",
    )

    parser.add_argument(
        "--story",
        type=Path,
        default=DEFAULT_STORY,
    )

    args = parser.parse_args()

    asyncio.run(
        generate_story_audio(
            language=args.language,
            story_path=args.story,
        )
    )
