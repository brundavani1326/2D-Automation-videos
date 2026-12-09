"""Mix dialogue, original music, ambience and sound effects."""

import argparse
import json
import wave

from array import array
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

OUTPUT = ROOT / "output"

ASSETS = ROOT / "assets" / "audio"

SAMPLE_RATE = 48000

AMBIENCE = {
    "sunny_park": "sunny_park.wav",
    "forest_clearing": "forest_clearing.wav",
    "science_lab": "science_lab.wav",
}

SOUND_EFFECTS = {
    "compass": "compass_chime.wav",
    "glowing_gear": "magical_gear.wav",
    "weather_tracker": "tracker_motor.wav",
}

SETTINGS = {
    "dialogue_volume": 1.0,
    "music_volume": 0.12,
    "ambience_volume": 0.08,
    "effect_volume": 0.18,
    "speech_ducking": 0.45,
}


def read_json(path):

    return json.loads(
        path.read_text(encoding="utf-8-sig")
    )


@lru_cache(maxsize=32)
def read_audio(path):

    with wave.open(str(path), "rb") as audio:

        if audio.getframerate() != SAMPLE_RATE:
            raise ValueError(
                f"Incorrect sample rate: {path}"
            )

        if audio.getnchannels() != 1:
            raise ValueError(
                f"Expected mono audio: {path}"
            )

        if audio.getsampwidth() != 2:
            raise ValueError(
                f"Expected 16-bit audio: {path}"
            )

        samples = array("h")

        samples.frombytes(
            audio.readframes(audio.getnframes())
        )

    if not samples:
        raise ValueError(f"Empty audio: {path}")

    return samples


def write_audio(path, samples):

    path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    with wave.open(str(path), "wb") as audio:

        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(SAMPLE_RATE)

        audio.writeframes(samples.tobytes())


def mix_scene(scene, fps, music_offset=0):

    voice = read_audio(
        ROOT / scene["audio_path"]
    )

    expected_samples = round(
        scene["duration_frames"]
        * SAMPLE_RATE / fps
    )

    if len(voice) != expected_samples:
        raise ValueError(
            "Source audio duration mismatch"
        )

    music = read_audio(
        ASSETS / "music" / "adventure_theme.wav"
    )

    ambience = None

    ambience_name = AMBIENCE.get(
        scene["background_id"]
    )

    if ambience_name:

        ambience = read_audio(
            ASSETS / "ambience" / ambience_name
        )

    effects = []

    seen = set()

    for prop in scene["props"]:

        pid = prop.get("prop_id") or prop.get("id")

        if pid in SOUND_EFFECTS and pid not in seen:

            effect = read_audio(
                ASSETS / "sfx" / SOUND_EFFECTS[pid]
            )

            effects.append({
                "samples": effect,
                "start": round(0.15 * SAMPLE_RATE),
            })

            seen.add(pid)

    mixed = array("h")

    duck = 1.0

    clipped = 0

    for index in range(expected_samples):

        frame_index = min(
            int(index * fps / SAMPLE_RATE),
            len(scene["frames"]) - 1
        )

        frame = scene["frames"][frame_index]

        speaking = any(
            actor["speaking"]
            for actor in frame["characters"]
        )

        target_duck = (
            SETTINGS["speech_ducking"]
            if speaking else 1.0
        )

        # Smoothly reduce or restore background audio.
        duck += (target_duck - duck) * 0.0005

        background = (
            music[
                (music_offset + index) % len(music)
            ]
            * SETTINGS["music_volume"]
            * duck
        )

        if ambience is not None:

            background += (
                ambience[index % len(ambience)]
                * SETTINGS["ambience_volume"]
                * duck
            )

        for effect in effects:

            local = index - effect["start"]

            if 0 <= local < len(effect["samples"]):

                background += (
                    effect["samples"][local]
                    * SETTINGS["effect_volume"]
                    * duck
                )

        # Fade scene ambience and effects at boundaries.
        # Preserve dialogue amplitude.
        edge = min(
            1.0,
            index / (SAMPLE_RATE * 0.08),
            (expected_samples - 1 - index)
            / (SAMPLE_RATE * 0.08)
        )

        value = (
            voice[index] * SETTINGS["dialogue_volume"]
            + background * edge
        )

        if value > 32767 or value < -32768:

            clipped += 1

        mixed.append(
            round(max(-32768, min(32767, value)))
        )

    if clipped:

        print(
            f"[WARNING] Clipped audio samples: {clipped}"
        )

    return mixed


def generate_enhanced_audio(language):

    timeline = read_json(
        OUTPUT / "animation" / "timelines"
        / f"animation_{language}.json"
    )

    if timeline["language"] != language:
        raise ValueError("Language mismatch")

    directory = (
        OUTPUT / "audio" / "enhanced" / language
    )

    directory.mkdir(
        parents=True,
        exist_ok=True
    )

    complete = array("h")

    scenes = []

    for scene in timeline["scenes"]:

        number = scene["scene_number"]

        samples = mix_scene(
            scene,
            timeline["fps"],
            music_offset=len(complete)
        )

        destination = (
            directory / f"scene_{number:03d}.wav"
        )

        write_audio(destination, samples)

        complete.extend(samples)

        scenes.append({
            "scene_number": number,
            "audio_path": destination.relative_to(
                ROOT
            ).as_posix(),
            "sample_count": len(samples),
            "duration_seconds": (
                len(samples) / SAMPLE_RATE
            ),
        })

        print(
            f"[OK] {language.upper()} | "
            f"Scene {number} | "
            f"{len(samples) / SAMPLE_RATE:.3f}s"
        )

    expected = round(
        timeline["total_frames"]
        * SAMPLE_RATE / timeline["fps"]
    )

    if len(complete) != expected:

        raise ValueError(
            "Complete audio duration mismatch"
        )

    destination = (
        directory / "complete_story_enhanced.wav"
    )

    write_audio(destination, complete)

    manifest = {
        "title": timeline["title"],
        "language": language,
        "sample_rate": SAMPLE_RATE,
        "channels": 1,
        "settings": SETTINGS,
        "scenes": scenes,
        "total_samples": len(complete),
        "total_duration_seconds": (
            len(complete) / SAMPLE_RATE
        ),
        "complete_audio": destination.relative_to(
            ROOT
        ).as_posix(),
    }

    manifest_path = (
        directory / "enhanced_audio_manifest.json"
    )

    manifest_path.write_text(
        json.dumps(
            manifest,
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )

    print(
        f"[OK] Enhanced {language.upper()} audio: "
        f"{len(complete) / SAMPLE_RATE:.3f}s"
    )

    print("[OK] Original audio duration preserved")

    return manifest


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

        generate_enhanced_audio(language)

    print("[SUCCESS] Enhanced audio mixing completed")
