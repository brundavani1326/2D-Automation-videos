"""StoryToon character voice generation engine."""

import asyncio
import json
from pathlib import Path

import edge_tts
from mutagen.mp3 import MP3

PROJECT_ROOT = Path(__file__).resolve().parent.parent

VOICE_CONFIG = (
    PROJECT_ROOT / "assets" / "voices"
    / "voice_profiles.json"
)

AUDIO_DIR = PROJECT_ROOT / "output" / "audio"

SAMPLE_DIR = AUDIO_DIR / "samples"

SAMPLE_TEXTS = {
    "leo": (
        "Hello, my name is Leo! "
        "Come on, friends! "
        "Let's discover something amazing today."
    ),
    "maya": (
        "Hello, I am Maya. "
        "This mysterious compass looks interesting. "
        "Let's investigate it together."
    ),
    "pip": (
        "Hi everyone! I am Pip! "
        "Wow! This is so exciting! "
        "Let's go on an adventure!"
    ),
    "professor_oakley": (
        "Greetings, my young friends. "
        "I am Professor Oakley. "
        "Welcome to my science laboratory."
    ),
}


def load_voice_profiles(language="en"):

    if language not in ("en", "te"):
        raise ValueError(
            f"Unsupported language: {language}"
        )

    config = (
        VOICE_CONFIG
        if language == "en"
        else VOICE_CONFIG.parent / "voice_profiles_te.json"
    )

    return json.loads(
        config.read_text(encoding="utf-8")
    )


def get_voice_profile(character_id, language="en"):

    profiles = load_voice_profiles(language)

    if character_id not in profiles:
        raise ValueError(
            f"Unknown character voice: {character_id}"
        )

    return profiles[character_id]


def get_audio_duration(path):

    audio = MP3(str(path))

    duration = audio.info.length

    if duration <= 0:
        raise ValueError(f"Invalid audio: {path}")

    return duration


async def generate_voice(
    character_id,
    text,
    output_path,
    language="en",
):

    if not isinstance(text, str) or not text.strip():
        raise ValueError("Dialogue text is empty")

    profile = get_voice_profile(character_id, language)

    output_path = Path(output_path)

    output_path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    temporary = output_path.with_suffix(".tmp.mp3")

    try:

        communicate = edge_tts.Communicate(
            text=text,
            voice=profile["voice"],
            rate=profile["rate"],
            pitch=profile["pitch"],
            volume=profile["volume"],
        )

        await communicate.save(str(temporary))

        duration = get_audio_duration(temporary)

        temporary.replace(output_path)

    finally:

        temporary.unlink(missing_ok=True)

    print(
        f"[OK] {character_id} | "
        f"{duration:.2f} seconds | "
        f"{output_path.name}"
    )

    return {
        "character_id": character_id,
        "language": language,
        "voice": profile["voice"],
        "text": text,
        "duration_seconds": duration,
        "audio_path": output_path.relative_to(
            PROJECT_ROOT
        ).as_posix(),
    }


async def generate_all_samples():

    SAMPLE_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    profiles = load_voice_profiles()

    available = {
        voice["ShortName"]
        for voice in await edge_tts.list_voices()
    }

    for profile in profiles.values():

        if profile["voice"] not in available:
            raise ValueError(
                f"Voice unavailable: {profile['voice']}"
            )

    results = []

    for character_id, text in SAMPLE_TEXTS.items():

        result = await generate_voice(
            character_id,
            text,
            SAMPLE_DIR / f"{character_id}.mp3",
        )

        results.append(result)

    manifest = SAMPLE_DIR / "samples_manifest.json"

    manifest.write_text(
        json.dumps(results, indent=2),
        encoding="utf-8",
    )

    print(
        f"\n[SUCCESS] {len(results)} voice samples generated"
    )

    return results


if __name__ == "__main__":

    asyncio.run(generate_all_samples())
