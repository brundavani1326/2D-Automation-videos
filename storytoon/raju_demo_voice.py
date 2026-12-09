"""Isolated Raju demo workspace, scripts, voice profiles, and Edge-TTS speech generation."""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from typing import Any

import edge_tts

from storytoon.audio_engine import get_audio_duration


def _configure_edge_tts_ca_bundle() -> None:
    """Include `SSL_CERT_FILE` in edge_tts's SSL context when provided by the environment."""
    cert_file = os.environ.get("SSL_CERT_FILE", "").strip()
    if cert_file and Path(cert_file).is_file():
        import edge_tts.network as edge_net

        edge_net.SSL_CTX.load_verify_locations(cafile=cert_file)

ROOT = Path(__file__).resolve().parent.parent
DEMO_DIR = ROOT / "output" / "custom_character_demo" / "raju"

DEMO_SUBDIRS = (
    "scripts",
    "audio/en",
    "audio/te",
    "timelines",
    "previews",
    "frames/en",
    "frames/te",
    "videos",
    "manifests",
    "logs",
)

# Exact dialogue specified for the 3-scene Raju demo
RAJU_SCENES_SPEC: dict[str, dict[str, Any]] = {
    "en": {
        "title": "Raju's Cartoon Adventure (English)",
        "language": "en",
        "scenes": [
            {
                "scene_number": 1,
                "background_id": "sunny_park",
                "background_asset": "assets/backgrounds/sunny_park.svg",
                "action_sequence": [{"action": "waving", "phase": "full"}],
                "characters": [
                    {
                        "character_id": "raju",
                        "name": "Raju",
                        "position": "center",
                        "emotion": "happy",
                        "action": "waving",
                    }
                ],
                "dialogue": [
                    {
                        "dialogue_number": 1,
                        "speaker_id": "raju",
                        "speaker_name": "Raju",
                        "text": "Hello, friends! My name is Raju. Welcome to my cartoon adventure!",
                    }
                ],
            },
            {
                "scene_number": 2,
                "background_id": "forest_clearing",
                "background_asset": "assets/backgrounds/forest_clearing.svg",
                "action_sequence": [
                    {"action": "walking", "phase": "first_half"},
                    {"action": "pointing", "phase": "second_half"},
                ],
                "characters": [
                    {
                        "character_id": "raju",
                        "name": "Raju",
                        "position": "center",
                        "emotion": "curious",
                        "action": "walking",
                    }
                ],
                "dialogue": [
                    {
                        "dialogue_number": 1,
                        "speaker_id": "raju",
                        "speaker_name": "Raju",
                        "text": "Today, I am exploring this beautiful forest. Look at those amazing trees!",
                    }
                ],
            },
            {
                "scene_number": 3,
                "background_id": "sunny_park",
                "background_asset": "assets/backgrounds/sunny_park.svg",
                "action_sequence": [
                    {"action": "talking", "phase": "speech"},
                    {"action": "jumping", "phase": "closing"},
                ],
                "characters": [
                    {
                        "character_id": "raju",
                        "name": "Raju",
                        "position": "center",
                        "emotion": "excited",
                        "action": "talking",
                    }
                ],
                "dialogue": [
                    {
                        "dialogue_number": 1,
                        "speaker_id": "raju",
                        "speaker_name": "Raju",
                        "text": "That was a wonderful adventure! See you again, friends!",
                    }
                ],
            },
        ],
    },
    "te": {
        "title": "రాజు కార్టూన్ సాహసం (Telugu)",
        "language": "te",
        "scenes": [
            {
                "scene_number": 1,
                "background_id": "sunny_park",
                "background_asset": "assets/backgrounds/sunny_park.svg",
                "action_sequence": [{"action": "waving", "phase": "full"}],
                "characters": [
                    {
                        "character_id": "raju",
                        "name": "Raju",
                        "position": "center",
                        "emotion": "happy",
                        "action": "waving",
                    }
                ],
                "dialogue": [
                    {
                        "dialogue_number": 1,
                        "speaker_id": "raju",
                        "speaker_name": "Raju",
                        "text": "హలో స్నేహితులారా! నా పేరు రాజు. నా కార్టూన్ సాహసానికి స్వాగతం!",
                    }
                ],
            },
            {
                "scene_number": 2,
                "background_id": "forest_clearing",
                "background_asset": "assets/backgrounds/forest_clearing.svg",
                "action_sequence": [
                    {"action": "walking", "phase": "first_half"},
                    {"action": "pointing", "phase": "second_half"},
                ],
                "characters": [
                    {
                        "character_id": "raju",
                        "name": "Raju",
                        "position": "center",
                        "emotion": "curious",
                        "action": "walking",
                    }
                ],
                "dialogue": [
                    {
                        "dialogue_number": 1,
                        "speaker_id": "raju",
                        "speaker_name": "Raju",
                        "text": "ఈ రోజు నేను ఈ అందమైన అడవిని చూస్తున్నాను. ఆ అద్భుతమైన చెట్లను చూడండి!",
                    }
                ],
            },
            {
                "scene_number": 3,
                "background_id": "sunny_park",
                "background_asset": "assets/backgrounds/sunny_park.svg",
                "action_sequence": [
                    {"action": "talking", "phase": "speech"},
                    {"action": "jumping", "phase": "closing"},
                ],
                "characters": [
                    {
                        "character_id": "raju",
                        "name": "Raju",
                        "position": "center",
                        "emotion": "excited",
                        "action": "talking",
                    }
                ],
                "dialogue": [
                    {
                        "dialogue_number": 1,
                        "speaker_id": "raju",
                        "speaker_name": "Raju",
                        "text": "ఇది చాలా అద్భుతమైన సాహసం! మళ్ళీ కలుద్దాం స్నేహితులారా!",
                    }
                ],
            },
        ],
    },
}

PREFERRED_EN_VOICES = ("en-IN-PrabhatNeural", "en-US-AndrewNeural", "en-US-GuyNeural")
PREFERRED_TE_VOICES = ("te-IN-MohanNeural",)


def setup_demo_workspace(demo_dir: Path = DEMO_DIR) -> list[str]:
    """Create all isolated demo subdirectories without touching existing sample outputs."""
    created: list[str] = []
    for sub in DEMO_SUBDIRS:
        target = demo_dir / sub
        target.mkdir(parents=True, exist_ok=True)
        created.append(target.relative_to(ROOT).as_posix())
    return created


def write_demo_scripts(demo_dir: Path = DEMO_DIR) -> dict[str, str]:
    """Write structured English and Telugu scene scripts into `scripts/`."""
    setup_demo_workspace(demo_dir)
    paths: dict[str, str] = {}
    for lang, payload in RAJU_SCENES_SPEC.items():
        dest = demo_dir / "scripts" / f"raju_story_{lang}.json"
        dest.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        paths[lang] = dest.relative_to(ROOT).as_posix()
    return paths


async def discover_and_select_voices() -> dict[str, dict[str, Any]]:
    """Query Edge-TTS for available voices and select male English and Telugu voices."""
    _configure_edge_tts_ca_bundle()
    voices = await edge_tts.list_voices()
    by_name = {v["ShortName"]: v for v in voices}

    en_voice = next((v for v in PREFERRED_EN_VOICES if v in by_name), None)
    if en_voice is None:
        male_en = [v["ShortName"] for v in voices if v.get("Locale", "").startswith("en-") and v.get("Gender") == "Male"]
        if not male_en:
            raise RuntimeError("No English male Edge-TTS voice available")
        en_voice = male_en[0]

    te_voice = next((v for v in PREFERRED_TE_VOICES if v in by_name), None)
    if te_voice is None:
        male_te = [v["ShortName"] for v in voices if v.get("Locale", "").startswith("te-") and v.get("Gender") == "Male"]
        if not male_te:
            raise RuntimeError("No Telugu male Edge-TTS voice available")
        te_voice = male_te[0]

    return {
        "en": {
            "character_id": "raju",
            "name": "Raju",
            "voice": en_voice,
            "gender": by_name[en_voice].get("Gender", "Male"),
            "locale": by_name[en_voice].get("Locale", "en-IN"),
            "rate": "+4%",
            "pitch": "+8Hz",
            "volume": "+0%",
            "description": "Friendly, warm youthful male cartoon voice",
        },
        "te": {
            "character_id": "raju",
            "name": "Raju",
            "voice": te_voice,
            "gender": by_name[te_voice].get("Gender", "Male"),
            "locale": by_name[te_voice].get("Locale", "te-IN"),
            "rate": "+5%",
            "pitch": "+10Hz",
            "volume": "+0%",
            "description": "Clear, upbeat Telugu male cartoon voice",
        },
    }


async def _synthesize_with_retry(
    text: str,
    profile: dict[str, Any],
    output_path: Path,
    retries: int = 3,
) -> float:
    """Synthesize MP3 speech with retries; raises on failure without faking silence."""
    _configure_edge_tts_ca_bundle()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = output_path.with_suffix(".tmp.mp3")
    last_error: Exception | None = None

    for attempt in range(1, retries + 1):
        try:
            comm = edge_tts.Communicate(
                text=text,
                voice=profile["voice"],
                rate=profile["rate"],
                pitch=profile["pitch"],
                volume=profile["volume"],
            )
            await comm.save(str(tmp_path))
            duration = get_audio_duration(tmp_path)
            if duration <= 0.2 or tmp_path.stat().st_size < 1024:
                raise RuntimeError(f"Generated speech file is invalid/too small: {tmp_path}")
            tmp_path.replace(output_path)
            return duration
        except Exception as exc:
            last_error = exc
            tmp_path.unlink(missing_ok=True)
            if attempt < retries:
                await asyncio.sleep(1.5 * attempt)

    raise RuntimeError(
        f"Edge-TTS speech synthesis failed after {retries} attempts for '{output_path.name}': {last_error}"
    ) from last_error


async def generate_raju_demo_audio(demo_dir: Path = DEMO_DIR) -> dict[str, Any]:
    """Verify voices, save isolated voice profiles, and generate all 6 speech MP3 files."""
    setup_demo_workspace(demo_dir)
    write_demo_scripts(demo_dir)

    profiles = await discover_and_select_voices()
    for lang, prof in profiles.items():
        prof_path = demo_dir / "scripts" / (
            "raju_voice_profiles.json" if lang == "en" else "raju_voice_profiles_te.json"
        )
        prof_path.write_text(json.dumps({"raju": prof}, indent=2, ensure_ascii=False), encoding="utf-8")

    manifests: dict[str, Any] = {}
    for lang in ("en", "te"):
        script = json.loads(
            (demo_dir / "scripts" / f"raju_story_{lang}.json").read_text(encoding="utf-8")
        )
        prof = profiles[lang]
        audio_manifest: dict[str, Any] = {
            "title": script["title"],
            "language": lang,
            "voice_profile": prof,
            "scenes": [],
        }

        for scene in script["scenes"]:
            s_num = scene["scene_number"]
            scene_dialogues = []
            for dlg in scene["dialogue"]:
                d_num = dlg["dialogue_number"]
                mp3_path = demo_dir / "audio" / lang / f"scene_{s_num:03d}_dialogue_{d_num:03d}.mp3"
                duration = await _synthesize_with_retry(dlg["text"], prof, mp3_path)
                scene_dialogues.append(
                    {
                        **dlg,
                        "voice": prof["voice"],
                        "duration_seconds": round(duration, 6),
                        "file_size_bytes": mp3_path.stat().st_size,
                        "audio_path": mp3_path.relative_to(ROOT).as_posix(),
                    }
                )
                print(f"[OK] {lang.upper()} Scene {s_num} | {duration:.2f}s | {mp3_path.name} ({prof['voice']})")

            audio_manifest["scenes"].append(
                {
                    "scene_number": s_num,
                    "background_id": scene["background_id"],
                    "background_asset": scene["background_asset"],
                    "action_sequence": scene["action_sequence"],
                    "characters": scene["characters"],
                    "dialogues": scene_dialogues,
                }
            )

        manifest_path = demo_dir / "audio" / lang / f"audio_manifest_{lang}.json"
        manifest_path.write_text(json.dumps(audio_manifest, indent=2, ensure_ascii=False), encoding="utf-8")
        manifests[lang] = audio_manifest

    return {"profiles": profiles, "manifests": manifests}


if __name__ == "__main__":
    asyncio.run(generate_raju_demo_audio())
