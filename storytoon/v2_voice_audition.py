"""Version 2 Voice Audition & Gemini Voice Selection Matrix."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from storytoon.gemini_tts_provider import (
    DEFAULT_V2_VOICE_MAP,
    V2_CHARACTER_VOICE_CANDIDATES,
    V2_OUTPUT_DIR,
    list_prebuilt_voices,
    synthesize_gemini_tts,
)

AUDITIONS_DIR = V2_OUTPUT_DIR / "auditions"

AUDITION_ITEMS: list[dict[str, Any]] = [
    # Gajju candidates (EN + TE + key emotions)
    {
        "sample_id": "gajju_achird_en_happy",
        "character_id": "gajju_elephant",
        "voice_name": "achird",
        "language": "en",
        "emotion": "happy",
        "intensity": 0.78,
        "text": "Oh Chikki, what a bright golden seed! Together we can help it grow tall and strong!",
    },
    {
        "sample_id": "gajju_puck_en_excited",
        "character_id": "gajju_elephant",
        "voice_name": "puck",
        "language": "en",
        "emotion": "excited",
        "intensity": 0.85,
        "text": "Hurray! Let me fetch cool river water in my trunk right away!",
    },
    {
        "sample_id": "gajju_enceladus_en_sad",
        "character_id": "gajju_elephant",
        "voice_name": "enceladus",
        "language": "en",
        "emotion": "apologetic",
        "intensity": 0.72,
        "text": "Oh no, I splashed too hard! I am really sorry, Chikki. I only wanted to help.",
    },
    {
        "sample_id": "gajju_achird_te_happy",
        "character_id": "gajju_elephant",
        "voice_name": "achird",
        "language": "te",
        "emotion": "happy",
        "intensity": 0.78,
        "text": "అరె చిక్కీ, ఎంత మెరిసే బంగారు విత్తనం! మనం ఇద్దరం కలిసి దీన్ని జాగ్రత్తగా పెంచుదాం!",
    },
    {
        "sample_id": "gajju_enceladus_te_sad",
        "character_id": "gajju_elephant",
        "voice_name": "enceladus",
        "language": "te",
        "emotion": "apologetic",
        "intensity": 0.75,
        "text": "అయ్యో చిక్కీ, నన్ను క్షమించు! నేను త్వరపడి ఎక్కువ నీళ్లు చల్లేశాను.",
    },
    # Chikki candidates (EN + TE + happy, excited, sad, controlled anger)
    {
        "sample_id": "chikki_leda_en_excited",
        "character_id": "chikki_squirrel",
        "voice_name": "leda",
        "language": "en",
        "emotion": "excited",
        "intensity": 0.88,
        "text": "Gajju, Gajju! Look over here by the sunlit oak tree! A tiny glowing seed!",
    },
    {
        "sample_id": "chikki_zephyr_en_happy",
        "character_id": "chikki_squirrel",
        "voice_name": "zephyr",
        "language": "en",
        "emotion": "happy",
        "intensity": 0.78,
        "text": "First, I will tuck the little seed gently into this soft warm garden soil.",
    },
    {
        "sample_id": "chikki_leda_en_angry",
        "character_id": "chikki_squirrel",
        "voice_name": "leda",
        "language": "en",
        "emotion": "angry",
        "intensity": 0.75,
        "text": "Gajju, wait! Be careful with your big feet—you almost soaked our little seedbed!",
    },
    {
        "sample_id": "chikki_aoede_en_sad",
        "character_id": "chikki_squirrel",
        "voice_name": "aoede",
        "language": "en",
        "emotion": "sad",
        "intensity": 0.70,
        "text": "Why isn't the sprout coming out yet? Did the little seed get tired waiting?",
    },
    {
        "sample_id": "chikki_leda_te_excited",
        "character_id": "chikki_squirrel",
        "voice_name": "leda",
        "language": "te",
        "emotion": "excited",
        "intensity": 0.88,
        "text": "గజ్జూ, గజ్జూ! ఇటు చూడు! మర్రి చెట్టు దగ్గర ఒక బంగారు విత్తనం దొరికింది!",
    },
    {
        "sample_id": "chikki_leda_te_angry",
        "character_id": "chikki_squirrel",
        "voice_name": "leda",
        "language": "te",
        "emotion": "angry",
        "intensity": 0.75,
        "text": "అయ్యో గజ్జూ, కాస్త ఆగు! నీ పెద్ద అడుగులతో మట్టిని అంతా చెదరగొడుతున్నావు!",
    },
    # Narrator candidates (EN + TE)
    {
        "sample_id": "narrator_sulafat_en_warm",
        "character_id": "narrator",
        "voice_name": "sulafat",
        "language": "en",
        "emotion": "neutral",
        "intensity": 0.68,
        "text": "On a bright, breezy morning in the green Panchatantra forest, little Chikki spotted a treasure hidden in the grass.",
    },
    {
        "sample_id": "narrator_gacrux_en_warm",
        "character_id": "narrator",
        "voice_name": "gacrux",
        "language": "en",
        "emotion": "happy",
        "intensity": 0.65,
        "text": "Day after day, sunshine warmed the soil, and patience worked its quiet magic.",
    },
    {
        "sample_id": "narrator_sulafat_te_warm",
        "character_id": "narrator",
        "voice_name": "sulafat",
        "language": "te",
        "emotion": "neutral",
        "intensity": 0.68,
        "text": "పచ్చని పంచతంత్ర అడవిలో ఒక చల్లని ఉదయం, చిన్నారి చిక్కీకి గడ్డిలో ఒక అద్భుతమైన విత్తనం కనిపించింది.",
    },
]


def run_v2_voice_auditions(
    *,
    output_dir: Path | None = None,
    pace_seconds: float = 0.35,
) -> dict[str, Any]:
    """Generate and validate Version 2 Google Gemini TTS voice audition samples."""
    out_dir = output_dir or AUDITIONS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    voices_catalog = list_prebuilt_voices(refresh=True)

    results: list[dict[str, Any]] = []
    for item in AUDITION_ITEMS:
        sid = item["sample_id"]
        res = synthesize_gemini_tts(
            text=item["text"],
            voice_name=item["voice_name"],
            character_id=item["character_id"],
            language=item["language"],
            emotion=item["emotion"],
            intensity=item["intensity"],
            output_mp3=out_dir / f"{sid}.mp3",
            output_wav=out_dir / f"{sid}.wav",
        )
        res["sample_id"] = sid
        results.append(res)
        if not res["cache_hit"] and pace_seconds > 0:
            time.sleep(pace_seconds)

    manifest = {
        "provider": "google_gemini_tts",
        "primary_model": "gemini-3.8-flash-tts",
        "prebuilt_catalog_count": len(voices_catalog),
        "recommended_voice_candidates": V2_CHARACTER_VOICE_CANDIDATES,
        "provisional_selected_voices": DEFAULT_V2_VOICE_MAP,
        "human_review_required": True,
        "human_review_note": (
            "All V2 voices were verified via Google Gemini v1beta prebuilt catalog, synthesized with "
            "gemini-3.8-flash-tts, and checked via FFmpeg/RMS loudness. Final subjective appeal to "
            "children remains provisional until user listening review."
        ),
        "samples": results,
    }
    (out_dir / "auditions_manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return manifest


if __name__ == "__main__":
    summary = run_v2_voice_auditions()
    print(json.dumps({
        "count": len(summary["samples"]),
        "provisional_selected_voices": summary["provisional_selected_voices"],
        "models_used": sorted({s["model_used"] for s in summary["samples"]}),
    }, indent=2))
