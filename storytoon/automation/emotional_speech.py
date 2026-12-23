"""Child-friendly expressive Google Gemini TTS style & emotion instructions (EN & TE)."""

from __future__ import annotations

from storytoon.gemini_tts_provider import (
    CHARACTER_STYLE_PREFIX,
    EMOTION_STYLE_DESCRIPTORS,
    sanitize_spoken_text,
)

# Extend Koko and Meenu character styles alongside Gajju, Chikki, and Narrator cleanly
AUTOMATION_STYLE_PREFIX: dict[str, dict[str, str]] = {
    "en": {
        **CHARACTER_STYLE_PREFIX["en"],
        "koko_monkey": "Lively, playful, expressive little monkey speaking crisp natural Indian English for children",
        "meenu_deer": "Gentle, sweet, cheerful young spotted deer speaking clear warm Indian English for children with natural conversational rhythm",
    },
    "te": {
        **CHARACTER_STYLE_PREFIX["te"],
        "koko_monkey": "Lively, playful, warm little monkey speaking natural expressive Telugu for children",
        "meenu_deer": "Gentle, sweet, cheerful young spotted deer speaking clear natural expressive Telugu for children, warm conversational rhythm with gentle pauses, neither robotic nor overly high-pitched",
    },
}


def build_emotional_style_direction(
    *,
    character_id: str,
    language: str,
    emotion: str = "neutral",
    intensity: float = 0.72,
    extra_direction: str | None = None,
) -> str:
    """Build expressive, non-intrusive child-appropriate SpeechMetadata direction for Gemini TTS."""
    lang = "te" if str(language).lower().startswith("te") else "en"
    emo = str(emotion or "neutral").strip().lower()
    if emo not in EMOTION_STYLE_DESCRIPTORS:
        raise ValueError(f"Unsupported speech emotion {emotion!r}")

    prefix = AUTOMATION_STYLE_PREFIX[lang].get(
        character_id,
        AUTOMATION_STYLE_PREFIX[lang]["narrator"],
    )
    emo_desc = EMOTION_STYLE_DESCRIPTORS[emo]
    level = max(0.0, min(1.0, float(intensity)))
    strength = "gently" if level < 0.45 else ("clearly" if level < 0.78 else "vividly")
    parts = [f"{prefix}, delivering {strength} in a {emo_desc}."]
    if extra_direction and extra_direction.strip():
        parts.append(extra_direction.strip())
    return " ".join(parts)


def prepare_spoken_utterance(raw_text: str) -> str:
    """Strip non-spoken stage brackets safely without altering dialogue meaning."""
    return sanitize_spoken_text(raw_text)
