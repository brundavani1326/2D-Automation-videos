"""Generate original procedural audio assets for StoryToon."""

import math
import random
import wave

from array import array
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

AUDIO_DIR = ROOT / "assets" / "audio"

SAMPLE_RATE = 48000

TAU = 2 * math.pi


def write_audio(path, duration, generator):

    path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    samples = array("h")

    for index in range(
        round(duration * SAMPLE_RATE)
    ):

        t = index / SAMPLE_RATE

        value = generator(t)

        value = max(-1, min(1, value))

        samples.append(round(value * 32767))

    with wave.open(str(path), "wb") as audio:

        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(SAMPLE_RATE)

        audio.writeframes(samples.tobytes())

    print(f"[OK] {path.name}")

    return path


def music(t):

    melody = [
        261.63, 329.63, 392.00, 329.63,
        293.66, 349.23, 440.00, 349.23,
        329.63, 392.00, 493.88, 392.00,
        293.66, 349.23, 392.00, 261.63,
    ]

    beat = 0.5

    index = int(t / beat) % len(melody)

    local = t % beat

    frequency = melody[index]

    envelope = (
        min(1, local / 0.03)
        * math.exp(-local * 5)
        * min(1, (beat - local) / 0.04)
    )

    melody_sound = (
        math.sin(TAU * frequency * local)
        + 0.25 * math.sin(
            TAU * frequency * 2 * local
        )
    )

    bass = math.sin(
        TAU * frequency / 2 * local
    )

    return (
        melody_sound * 0.35
        + bass * 0.12
    ) * envelope


def park_ambience(t):

    cycle = t % 2

    chirp = 0

    if cycle < 0.18:

        chirp = (
            math.sin(
                TAU * (1800 * cycle + 1800 * cycle ** 2)
            )
            * math.sin(math.pi * cycle / 0.18)
            * 0.18
        )

    wind = (
        math.sin(TAU * 47 * t)
        * math.sin(TAU * 0.25 * t)
        * 0.025
    )

    return chirp + wind


def forest_ambience(t):

    chirp = (
        math.sin(TAU * 2600 * t)
        * max(0, math.sin(TAU * 0.5 * t)) ** 20
        * 0.06
    )

    return (
        chirp
        + math.sin(TAU * 61 * t) * 0.018
        + math.sin(TAU * 83 * t) * 0.012
    )


def laboratory_ambience(t):

    return (
        math.sin(TAU * 90 * t) * 0.04
        + math.sin(TAU * 180 * t) * 0.015
        + math.sin(TAU * 240 * t)
        * math.sin(TAU * 0.5 * t) * 0.02
    )


def compass_chime(t):

    envelope = (
        min(1, t / 0.015)
        * math.exp(-t * 3)
    )

    return envelope * (
        math.sin(TAU * 523.25 * t) * 0.28
        + math.sin(TAU * 783.99 * t) * 0.15
        + math.sin(TAU * 1046.50 * t) * 0.10
    )


def magical_gear(t):

    envelope = max(
        0,
        math.sin(math.pi * t / 2)
    )

    return envelope * (
        math.sin(TAU * (220 * t + 35 * t ** 2)) * 0.3
        + math.sin(TAU * 440 * t) * 0.1
    )


def tracker_motor(t):

    envelope = (
        min(1, t / 0.15)
        * min(1, max(0, 2 - t) / 0.25)
    )

    return envelope * (
        math.sin(TAU * 110 * t) * 0.15
        + math.sin(TAU * 220 * t) * 0.05
    )


def generate_library():

    assets = [
        (
            "music/adventure_theme.wav",
            8,
            music
        ),
        (
            "ambience/sunny_park.wav",
            8,
            park_ambience
        ),
        (
            "ambience/forest_clearing.wav",
            8,
            forest_ambience
        ),
        (
            "ambience/science_lab.wav",
            8,
            laboratory_ambience
        ),
        (
            "sfx/compass_chime.wav",
            2,
            compass_chime
        ),
        (
            "sfx/magical_gear.wav",
            2,
            magical_gear
        ),
        (
            "sfx/tracker_motor.wav",
            2,
            tracker_motor
        ),
    ]

    for filename, duration, generator in assets:

        write_audio(
            AUDIO_DIR / filename,
            duration,
            generator
        )

    print("\n" + "=" * 45)
    print("SOUND LIBRARY SUMMARY")
    print("=" * 45)
    print("Music tracks: 1")
    print("Ambience tracks: 3")
    print("Sound effects: 3")
    print("Total audio assets: 7")
    print("[SUCCESS] Sound library generated")


if __name__ == "__main__":

    generate_library()
