"""Scene and story pre-synthesis duration estimation engine for Panchatantra Phase 3.

Clearly separates estimated planning durations from post-synthesis TTS speech
durations, incorporates language, character speaking rate, emotion pacing,
pauses, action beats, transitions, intro/ending buffers, and strictly rejects
any plan exceeding 300.0 seconds.
"""

from __future__ import annotations

from typing import Any

from storytoon.emotion_engine import SUPPORTED_EMOTIONS

MAX_DURATION_SECONDS = 300.0
TARGET_DURATION_MIN = 180.0
TARGET_DURATION_MAX = 270.0

# Pre-synthesis words-per-second (children's clear storytelling pace ~2.1–2.4 wps in EN; Telugu
# morphologically dense words have more syllables/word so fewer whitespace tokens per second).
LANGUAGE_BASE_WPS: dict[str, float] = {
    "en": 2.25,
    "te": 1.68,
}

# Relative speaking-rate multiplier per character personality
CHARACTER_RATE_FACTOR: dict[str, float] = {
    "gajju_elephant": 0.90,   # deeper, gentle slower tempo
    "chikki_squirrel": 1.08,  # lively, energetic pace
    "koko_monkey": 1.04,      # playful lively tempo
    "meenu_deer": 0.98,       # sweet, clear gentle conversational pace
    "narrator": 0.94,         # calm storytelling cadence
}

# Relative pacing multiplier by emotion
EMOTION_PACE_FACTOR: dict[str, float] = {
    "neutral": 1.00,
    "happy": 1.04,
    "excited": 1.12,
    "sad": 0.84,
    "angry": 1.02,
    "surprised": 1.05,
    "scared": 0.95,
    "curious": 0.96,
    "shy": 0.93,
}


class DurationLimitExceededError(ValueError):
    """Raised when estimated or actual story duration exceeds the strict 300.0s cap."""


def estimate_line_duration_seconds(
    text: str,
    *,
    speaker_id: str,
    language: str,
    emotion: str,
    pause_after_s: float = 0.6,
) -> dict[str, Any]:
    """Estimate pre-synthesis speech + pause duration cleanly without speedup hacks."""
    if language not in LANGUAGE_BASE_WPS:
        raise ValueError(f"Unsupported language {language!r}; expected 'en' or 'te'")
    emo = emotion.strip().lower()
    if emo not in SUPPORTED_EMOTIONS:
        raise ValueError(f"Unsupported emotion {emotion!r}")

    words = [w for w in str(text).strip().split() if w]
    word_count = len(words)
    eff_wps = (
        LANGUAGE_BASE_WPS[language]
        * CHARACTER_RATE_FACTOR.get(speaker_id, 1.0)
        * EMOTION_PACE_FACTOR[emo]
    )
    speech_seconds = max(1.6, word_count / max(0.8, eff_wps))
    pause_s = max(0.2, float(pause_after_s))
    return {
        "word_count": word_count,
        "effective_wps": round(eff_wps, 3),
        "estimated_speech_seconds": round(speech_seconds, 2),
        "pause_after_seconds": round(pause_s, 2),
        "estimated_line_total_seconds": round(speech_seconds + pause_s, 2),
    }


def estimate_scene_duration_seconds(
    scene: dict[str, Any],
    *,
    language: str,
    is_intro_scene: bool = False,
    is_ending_scene: bool = False,
) -> dict[str, Any]:
    """Compute full scene duration estimate (opening + actions + speech + pauses + closing)."""
    dialogue_lines = scene.get("dialogue_sequence") or scene.get("dialogue") or []
    speech_total = 0.0
    pause_total = 0.0
    narrator_transitions = 0.0
    word_count = 0

    for ln in dialogue_lines:
        est = estimate_line_duration_seconds(
            ln.get("text", ""),
            speaker_id=ln.get("speaker_id", "narrator"),
            language=language,
            emotion=ln.get("emotion", "neutral"),
            pause_after_s=float(ln.get("pause_after_s", 0.6)),
        )
        word_count += est["word_count"]
        speech_total += est["estimated_speech_seconds"]
        pause_total += est["pause_after_seconds"]
        if ln.get("speaker_id") == "narrator":
            narrator_transitions += 0.65

    actions_count = max(1, len(scene.get("props", [])) // 2 + len(scene.get("object_interactions", [])))
    action_beats_s = round(min(4.2, 1.8 + actions_count * 0.6), 2)
    opening_buffer_s = 2.6 if is_intro_scene else 1.4
    closing_buffer_s = 3.2 if is_ending_scene else 1.4

    scene_total = round(
        opening_buffer_s + action_beats_s + speech_total + pause_total + narrator_transitions + closing_buffer_s,
        2,
    )
    return {
        "scene_id": scene.get("scene_id", f"scene_{scene.get('scene_number', 0):02d}"),
        "scene_number": scene.get("scene_number"),
        "language": language,
        "word_count": word_count,
        "estimated_speech_seconds": round(speech_total, 2),
        "pauses_seconds": round(pause_total, 2),
        "narrator_transition_seconds": round(narrator_transitions, 2),
        "character_action_seconds": action_beats_s,
        "opening_and_closing_seconds": round(opening_buffer_s + closing_buffer_s, 2),
        "estimated_duration_seconds": scene_total,
        "is_estimate_only": True,
    }


def estimate_story_durations(
    scenes: list[dict[str, Any]],
    *,
    language: str,
    maximum_duration_seconds: float = MAX_DURATION_SECONDS,
) -> dict[str, Any]:
    """Estimate complete story duration across all scenes and enforce <= 300.0s cap."""
    if maximum_duration_seconds > MAX_DURATION_SECONDS:
        raise DurationLimitExceededError(
            f"Requested limit {maximum_duration_seconds}s exceeds strict 300.0s ceiling."
        )

    n = len(scenes)
    scene_estimates: list[dict[str, Any]] = []
    total_sec = 0.0
    total_words = 0

    for idx, sc in enumerate(scenes):
        est = estimate_scene_duration_seconds(
            sc,
            language=language,
            is_intro_scene=(idx == 0),
            is_ending_scene=(idx == n - 1),
        )
        scene_estimates.append(est)
        total_sec += est["estimated_duration_seconds"]
        total_words += est["word_count"]

    total_sec = round(total_sec, 2)
    if total_sec > maximum_duration_seconds:
        raise DurationLimitExceededError(
            f"Estimated story duration {total_sec:.2f}s exceeds strict maximum {maximum_duration_seconds:.2f}s."
        )

    return {
        "language": language,
        "scene_count": n,
        "total_word_count": total_words,
        "total_estimated_seconds": total_sec,
        "target_range_seconds": {"min": TARGET_DURATION_MIN, "max": TARGET_DURATION_MAX},
        "maximum_duration_seconds": maximum_duration_seconds,
        "within_target_range": TARGET_DURATION_MIN <= total_sec <= TARGET_DURATION_MAX,
        "within_hard_limit": total_sec <= maximum_duration_seconds,
        "duration_basis": "pre_synthesis_estimated_not_actual_tts",
        "post_synthesis_check_required": True,
        "note": (
            "These are pre-synthesis duration estimates computed from word counts, speaking rates, "
            "emotions, pauses, and transitions. Next animation phase MUST verify actual synthesized "
            "Edge-TTS audio durations before final video rendering."
        ),
        "per_scene": scene_estimates,
    }
