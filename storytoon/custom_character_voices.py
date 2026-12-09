"""Custom character English and Telugu Edge-TTS voice profile registry (isolated from production)."""

from __future__ import annotations

import asyncio
import json
import os
import re
import ssl
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from storytoon.character_workspace import (
    DEFAULT_CUSTOM_ROOT,
    validate_character_id,
)

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CUSTOM_VOICE_STORE = DEFAULT_CUSTOM_ROOT / "voice_profiles_custom.json"
RAJU_DEMO_EN_VOICE_PATH = (
    ROOT / "output" / "custom_character_demo" / "raju" / "scripts" / "raju_voice_profiles.json"
)
RAJU_DEMO_TE_VOICE_PATH = (
    ROOT / "output" / "custom_character_demo" / "raju" / "scripts" / "raju_voice_profiles_te.json"
)

SUPPORTED_VOICE_LANGUAGES = ("en", "te")
VOICE_NAME_RE = re.compile(r"^[a-z]{2,3}-[A-Z]{2}-[A-Za-z0-9]+Neural$")
RATE_OR_VOLUME_RE = re.compile(r"^([+-])(\d{1,3})%$")
PITCH_RE = re.compile(r"^([+-])(\d{1,3})Hz$")


class VoiceProfileValidationError(ValueError):
    """Raised when a custom character voice profile fails validation."""


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _write_json_atomic(path: Path, data: dict[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, indent=2, ensure_ascii=False)
    fd, tmp_name = tempfile.mkstemp(prefix=".voices_", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
    return path


def _parse_signed_int(pattern: re.Pattern[str], value: str, field_name: str, low: int, high: int) -> int:
    if not isinstance(value, str):
        raise VoiceProfileValidationError(f"{field_name} must be a string, got {type(value).__name__}")
    match = pattern.fullmatch(value.strip())
    if not match:
        raise VoiceProfileValidationError(f"Malformed {field_name}: {value!r}")
    sign = -1 if match.group(1) == "-" else 1
    num = sign * int(match.group(2))
    if not (low <= num <= high):
        raise VoiceProfileValidationError(
            f"{field_name} value {value!r} out of allowed bounds [{low}, {high}]"
        )
    return num


def validate_voice_profile(
    language: str,
    profile: dict[str, Any],
    character_id: str | None = None,
) -> dict[str, Any]:
    """Validate and normalize an Edge-TTS voice profile for English ('en') or Telugu ('te')."""
    if language not in SUPPORTED_VOICE_LANGUAGES:
        raise VoiceProfileValidationError(
            f"Unsupported language {language!r}; expected one of {SUPPORTED_VOICE_LANGUAGES}"
        )
    if not isinstance(profile, dict):
        raise VoiceProfileValidationError("Voice profile must be a dictionary")

    voice = str(profile.get("voice", "")).strip()
    if not voice or not VOICE_NAME_RE.fullmatch(voice):
        raise VoiceProfileValidationError(
            f"Malformed Edge-TTS voice name {voice!r} (expected format like 'en-IN-PrabhatNeural')"
        )

    expected_prefix = "en-" if language == "en" else "te-"
    if not voice.startswith(expected_prefix):
        raise VoiceProfileValidationError(
            f"Voice {voice!r} does not match language {language!r} (expected prefix {expected_prefix!r})"
        )

    rate = str(profile.get("rate", "+0%")).strip()
    _parse_signed_int(RATE_OR_VOLUME_RE, rate, "rate", -50, 100)

    pitch = str(profile.get("pitch", "+0Hz")).strip()
    _parse_signed_int(PITCH_RE, pitch, "pitch", -100, 100)

    volume = str(profile.get("volume", "+0%")).strip()
    _parse_signed_int(RATE_OR_VOLUME_RE, volume, "volume", -50, 50)

    display_name = str(profile.get("display_name") or profile.get("name") or "").strip()
    if not display_name:
        if character_id:
            display_name = character_id.replace("_", " ").title()
        else:
            raise VoiceProfileValidationError("display_name (or name) must be non-empty")

    locale = str(profile.get("locale") or "-".join(voice.split("-")[:2])).strip()
    normalized = {
        "voice": voice,
        "display_name": display_name,
        "name": display_name,
        "locale": locale,
        "gender": str(profile.get("gender", "Neutral")).strip() or "Neutral",
        "rate": rate,
        "pitch": pitch,
        "volume": volume,
        "description": str(profile.get("description", "")).strip(),
    }
    if character_id:
        normalized["character_id"] = character_id
    return normalized


def _empty_store() -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        "isolated_from_production": True,
        "updated_at": _now_iso(),
        "characters": {},
    }


def load_custom_voice_store(store_path: Path = DEFAULT_CUSTOM_VOICE_STORE) -> dict[str, Any]:
    """Load the isolated custom voice profiles JSON store."""
    if not store_path.is_file():
        return _empty_store()
    data = json.loads(store_path.read_text(encoding="utf-8"))
    if "characters" not in data or not isinstance(data["characters"], dict):
        raise ValueError(f"Invalid custom voice store format: {store_path}")
    return data


def save_custom_voice_store(
    data: dict[str, Any],
    store_path: Path = DEFAULT_CUSTOM_VOICE_STORE,
) -> Path:
    """Persist the custom voice profile store atomically."""
    data["updated_at"] = _now_iso()
    return _write_json_atomic(store_path, data)


def register_custom_character_voices(
    character_id: str,
    *,
    en_profile: dict[str, Any] | None = None,
    te_profile: dict[str, Any] | None = None,
    store_path: Path = DEFAULT_CUSTOM_VOICE_STORE,
) -> dict[str, Any]:
    """Validate and store English and/or Telugu voice profiles for a custom character."""
    clean_id = validate_character_id(character_id, allow_production_check=True)
    if en_profile is None and te_profile is None:
        raise VoiceProfileValidationError("At least one of en_profile or te_profile must be provided")

    store = load_custom_voice_store(store_path)
    existing = dict(store["characters"].get(clean_id, {"character_id": clean_id, "languages": {}}))
    languages = dict(existing.get("languages", {}))

    if en_profile is not None:
        languages["en"] = validate_voice_profile("en", en_profile, character_id=clean_id)
    if te_profile is not None:
        languages["te"] = validate_voice_profile("te", te_profile, character_id=clean_id)

    entry = {
        "character_id": clean_id,
        "updated_at": _now_iso(),
        "languages": languages,
    }
    store["characters"][clean_id] = entry
    save_custom_voice_store(store, store_path)
    return entry


def get_custom_character_voice(
    character_id: str,
    language: str = "en",
    store_path: Path = DEFAULT_CUSTOM_VOICE_STORE,
) -> dict[str, Any]:
    """Retrieve a validated voice profile for a custom character and language."""
    clean_id = validate_character_id(character_id, allow_production_check=True)
    if language not in SUPPORTED_VOICE_LANGUAGES:
        raise VoiceProfileValidationError(f"Unsupported language: {language!r}")
    store = load_custom_voice_store(store_path)
    char_entry = store["characters"].get(clean_id)
    if not char_entry:
        raise KeyError(f"No custom voice profiles registered for {clean_id!r}")
    profile = char_entry.get("languages", {}).get(language)
    if not profile:
        raise KeyError(f"No {language!r} voice profile registered for {clean_id!r}")
    return dict(profile)


def list_custom_character_voices(store_path: Path = DEFAULT_CUSTOM_VOICE_STORE) -> dict[str, Any]:
    """Return all registered custom character voice entries."""
    store = load_custom_voice_store(store_path)
    return dict(store["characters"])


def remove_custom_character_voices(
    character_id: str,
    store_path: Path = DEFAULT_CUSTOM_VOICE_STORE,
) -> bool:
    """Remove custom voice profiles for `character_id` if present."""
    clean_id = validate_character_id(character_id, allow_production_check=True)
    store = load_custom_voice_store(store_path)
    if clean_id not in store["characters"]:
        return False
    del store["characters"][clean_id]
    save_custom_voice_store(store, store_path)
    return True


def _load_ssl_cafile_env() -> str | None:
    cafile = os.environ.get("SSL_CERT_FILE", "").strip()
    if cafile and Path(cafile).is_file():
        ssl.create_default_context(cafile=cafile)
        return cafile
    return None


async def _fetch_edge_tts_voices() -> list[dict[str, Any]]:
    import edge_tts

    _load_ssl_cafile_env()
    return await edge_tts.list_voices()


def check_voices_available(
    voices: list[str] | tuple[str, ...],
) -> dict[str, Any]:
    """Verify whether Edge-TTS recognizes each voice name (network-tolerant)."""
    try:
        catalog = asyncio.run(_fetch_edge_tts_voices())
    except Exception as exc:  # pragma: no cover - depends on external network availability
        return {
            "checked": False,
            "error": str(exc),
            "available": {},
        }

    short_names = {entry.get("ShortName"): entry for entry in catalog if isinstance(entry, dict)}
    availability = {voice: (voice in short_names) for voice in voices}
    return {
        "checked": True,
        "total_edge_voices": len(short_names),
        "available": availability,
        "all_found": all(availability.values()),
    }


def register_existing_raju_voices(
    store_path: Path = DEFAULT_CUSTOM_VOICE_STORE,
) -> dict[str, Any]:
    """Register Raju's verified English and Telugu voice profiles in the custom store."""
    if RAJU_DEMO_EN_VOICE_PATH.is_file():
        en_data = json.loads(RAJU_DEMO_EN_VOICE_PATH.read_text(encoding="utf-8")).get("raju", {})
    else:
        en_data = {
            "character_id": "raju",
            "name": "Raju",
            "voice": "en-IN-PrabhatNeural",
            "gender": "Male",
            "locale": "en-IN",
            "rate": "+4%",
            "pitch": "+8Hz",
            "volume": "+0%",
            "description": "Friendly, warm youthful male cartoon voice",
        }

    if RAJU_DEMO_TE_VOICE_PATH.is_file():
        te_data = json.loads(RAJU_DEMO_TE_VOICE_PATH.read_text(encoding="utf-8")).get("raju", {})
    else:
        te_data = {
            "character_id": "raju",
            "name": "Raju",
            "voice": "te-IN-MohanNeural",
            "gender": "Male",
            "locale": "te-IN",
            "rate": "+5%",
            "pitch": "+10Hz",
            "volume": "+0%",
            "description": "Clear, upbeat Telugu male cartoon voice",
        }

    return register_custom_character_voices(
        "raju",
        en_profile=en_data,
        te_profile=te_data,
        store_path=store_path,
    )
