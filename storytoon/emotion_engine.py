"""Emotion-aware voice prosody & animation synchronization engine for StoryToon Panchatantra."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_EMOTION_PROFILES_PATH = (
    ROOT / "assets" / "themes" / "panchatantra" / "metadata" / "emotion_profiles.json"
)

SUPPORTED_EMOTIONS: tuple[str, ...] = (
    "neutral",
    "happy",
    "excited",
    "sad",
    "angry",
    "surprised",
    "scared",
    "curious",
)


def load_emotion_profiles(path: Path = DEFAULT_EMOTION_PROFILES_PATH) -> dict[str, Any]:
    """Load and validate Panchatantra emotion profiles JSON."""
    if not path.is_file():
        raise FileNotFoundError(f"Emotion profiles file not found: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    missing = [e for e in SUPPORTED_EMOTIONS if e not in data.get("emotions", {})]
    if missing:
        raise ValueError(f"emotion_profiles.json missing emotions: {missing}")
    return data


def _format_signed_pct(value: int | float) -> str:
    v = int(round(value))
    return f"+{v}%" if v >= 0 else f"{v}%"


def _format_signed_hz(value: int | float) -> str:
    v = int(round(value))
    return f"+{v}Hz" if v >= 0 else f"{v}Hz"


def _clamp(val: float, bounds: list[int] | tuple[int, int]) -> int:
    lo, hi = int(bounds[0]), int(bounds[1])
    return max(lo, min(hi, int(round(val))))


def validate_emotion_and_intensity(emotion: str, intensity: float) -> tuple[str, float]:
    """Validate emotion name and normalize intensity into [0.0, 1.0]."""
    norm_emo = str(emotion).strip().lower()
    if norm_emo not in SUPPORTED_EMOTIONS:
        raise ValueError(
            f"Unsupported emotion {emotion!r}; expected one of {SUPPORTED_EMOTIONS}"
        )
    try:
        val = float(intensity)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid emotion intensity {intensity!r}") from exc
    if val < 0.0 or val > 1.0:
        raise ValueError(f"Emotion intensity must be between 0.0 and 1.0, got {val}")
    return norm_emo, val


def shape_emotional_text(
    text: str,
    *,
    language: str,
    emotion: str,
    intensity: float = 0.8,
) -> str:
    """Apply subtle natural punctuation pacing for children's TTS without breaking pronunciation."""
    cleaned = re.sub(r"\s+", " ", str(text).strip())
    if not cleaned:
        raise ValueError("Dialogue text cannot be empty")
    emo, intens = validate_emotion_and_intensity(emotion, intensity)
    if intens < 0.25 or emo == "neutral":
        return cleaned

    if emo == "sad":
        shaped = re.sub(r",\s+", "... ", cleaned)
        if not shaped.endswith((".", "!", "?", "...")):
            shaped += "..."
        return shaped
    if emo == "curious":
        shaped = re.sub(r",\s+", " — ", cleaned, count=1)
        return shaped
    if emo == "scared":
        shaped = re.sub(r",\s+", "... ", cleaned, count=1)
        return shaped
    if emo == "excited" and intens >= 0.65 and cleaned.endswith("."):
        return cleaned[:-1] + "!"
    if emo == "angry":
        shaped = re.sub(r"!+", ".", cleaned)
        return shaped
    return cleaned


def resolve_emotional_voice_params(
    character_id: str,
    language: str,
    emotion: str = "neutral",
    intensity: float = 1.0,
    *,
    profiles: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute final Edge-TTS voice parameters scaled cleanly from provisional Variation 1."""
    if language not in ("en", "te"):
        raise ValueError(f"Unsupported language {language!r}; expected 'en' or 'te'")
    emo, intens = validate_emotion_and_intensity(emotion, intensity)
    cfg = profiles or load_emotion_profiles()

    base_map = cfg["provisional_base_voices"]
    if character_id not in base_map:
        raise ValueError(
            f"Unknown character_id {character_id!r}; expected one of {list(base_map)}"
        )
    base = base_map[character_id][language]
    emo_spec = cfg["emotions"][emo]
    char_ov = cfg.get("character_overrides", {}).get(character_id, {})
    lang_ov = cfg.get("language_overrides", {}).get(language, {})

    v_adj = dict(emo_spec["voice_adjustments"])
    for k, val in char_ov.get("emotion_overrides", {}).get(emo, {}).items():
        if k in v_adj:
            v_adj[k] = val
    for k, val in lang_ov.get("emotion_overrides", {}).get(emo, {}).items():
        if k in v_adj:
            v_adj[k] = val

    speed_scale = float(char_ov.get("speed_delta_scale", 1.0)) * float(lang_ov.get("speed_delta_scale", 1.0))
    pitch_scale = float(char_ov.get("pitch_delta_scale", 1.0)) * float(lang_ov.get("pitch_delta_scale", 1.0))
    pause_scale = float(lang_ov.get("pause_scale", 1.0))

    delta_rate = float(v_adj["speed_pct"]) * intens * speed_scale
    delta_pitch = float(v_adj["pitch_hz"]) * intens * pitch_scale
    delta_vol = float(v_adj["volume_pct"]) * intens
    delta_pause_s = (float(v_adj["pause_ms"]) / 1000.0) * intens * pause_scale

    final_rate = _clamp(
        float(base["base_rate_pct"]) + delta_rate,
        char_ov.get("rate_clamp_pct", [-25, 25]),
    )
    final_pitch = _clamp(
        float(base["base_pitch_hz"]) + delta_pitch,
        char_ov.get("pitch_clamp_hz", [-20, 20]),
    )
    final_vol = _clamp(
        float(base["base_volume_pct"]) + delta_vol,
        char_ov.get("volume_clamp_pct", [-10, 10]),
    )
    final_pause = round(max(0.15, float(base["base_pause_seconds"]) + delta_pause_s), 3)

    return {
        "character_id": character_id,
        "language": language,
        "emotion": emo,
        "intensity": round(intens, 3),
        "provisional_default_variation": int(cfg.get("provisional_voice_policy", {}).get("default_variation", 1)),
        "voice_profile_id": base["voice_profile_id"],
        "voice_approval_status": base.get("voice_approval_status", "pending_review"),
        "voice_id": base["voice_id"],
        "base_rate": _format_signed_pct(base["base_rate_pct"]),
        "base_pitch": _format_signed_hz(base["base_pitch_hz"]),
        "rate_adjustment_pct": round(delta_rate, 2),
        "pitch_adjustment_hz": round(delta_pitch, 2),
        "volume_adjustment_pct": round(delta_vol, 2),
        "rate": _format_signed_pct(final_rate),
        "pitch": _format_signed_hz(final_pitch),
        "volume": _format_signed_pct(final_vol),
        "pause_seconds": final_pause,
        "punctuation_style": v_adj.get("punctuation_style", "balanced"),
    }


def resolve_character_animation_plan(
    character_id: str,
    emotion: str = "neutral",
    intensity: float = 1.0,
    *,
    is_speaking: bool = True,
    profiles: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Bind emotion + speaking/listening role to synchronized facial expression & body motion."""
    emo, intens = validate_emotion_and_intensity(emotion, intensity)
    cfg = profiles or load_emotion_profiles()
    emo_spec = cfg["emotions"][emo]
    anim_cfg = dict(emo_spec["animation"])
    char_ov = cfg.get("character_overrides", {}).get(character_id, {})
    for k, val in char_ov.get("emotion_overrides", {}).get(emo, {}).items():
        if k in anim_cfg:
            anim_cfg[k] = val

    rig_cat = char_ov.get("rig_category", "quadruped")
    if rig_cat == "narrator":
        return {
            "character_id": character_id,
            "emotion": emo,
            "intensity": round(intens, 3),
            "is_speaking": is_speaking,
            "facial_expression": None,
            "body_animation": None,
            "lip_sync_enabled": False,
            "motion_amplitude_scale": 1.0,
        }

    if is_speaking:
        body_motion = (
            anim_cfg["speaking_motion_quadruped"]
            if rig_cat == "quadruped"
            else anim_cfg["speaking_motion_small_mammal"]
        )
    else:
        body_motion = anim_cfg["listening_motion"]

    expr = anim_cfg["facial_expression"] if intens >= 0.15 else "neutral"
    amp_scale = round(
        1.0 + (float(anim_cfg.get("motion_amplitude_scale", 1.0)) - 1.0) * intens,
        3,
    )
    return {
        "character_id": character_id,
        "emotion": emo,
        "intensity": round(intens, 3),
        "is_speaking": is_speaking,
        "facial_expression": expr,
        "body_animation": body_motion,
        "lip_sync_enabled": bool(is_speaking),
        "motion_amplitude_scale": amp_scale,
        "blink_rate_scale": float(anim_cfg.get("blink_rate_scale", 1.0)),
    }
