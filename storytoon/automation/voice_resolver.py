"""Exclusive Google Gemini TTS voice resolver for EN/TE automated storytelling (zero Edge-TTS fallback)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from storytoon.asset_database import DEFAULT_DB_PATH, get_connection
from storytoon.automation.asset_scoring import score_voice_candidate
from storytoon.automation.db_sync import VERIFIED_GEMINI_MODELS
from storytoon.gemini_tts_provider import ALLOWED_GEMINI_TTS_MODELS, PRIMARY_GEMINI_TTS_MODEL


def resolve_gemini_voices_for_blueprint(
    blueprint: dict[str, Any],
    *,
    resolved_character_ids: list[str],
    mode: str = "review",
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Resolve exclusive active Google Gemini voice profiles (Sulafat, Achird, Leda, Puck) for EN/TE."""
    lang = str(blueprint.get("language") or "en")
    with get_connection(db_path) as conn:
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(voice_profiles);").fetchall()}
        rows = conn.execute("SELECT * FROM voice_profiles ORDER BY voice_profile_id;").fetchall()

    candidates: list[dict[str, Any]] = []
    for r in rows:
        rd = dict(r)
        prov = rd.get("voice_provider") if "voice_provider" in cols else "edge_tts"
        is_active = int(rd.get("is_active", 0)) if "is_active" in cols else 1
        models_raw = (
            rd.get("supported_models_json")
            if "supported_models_json" in cols
            else (rd.get("model_compatibility_json") if "model_compatibility_json" in cols else "[]")
        )
        models = json.loads(models_raw or "[]")
        compat_models = [m for m in models if m in ALLOWED_GEMINI_TTS_MODELS]
        preferred_model = compat_models[0] if compat_models else PRIMARY_GEMINI_TTS_MODEL
        candidates.append({
            **rd,
            "voice_provider": prov,
            "is_active": is_active,
            "supported_emotions": json.loads(rd.get("supported_emotions_json") or "[]"),
            "supported_models": models,
            "compatible_tts_models": compat_models,
            "preferred_tts_model": preferred_model,
            "verified_model": any(m in VERIFIED_GEMINI_MODELS for m in models) or bool(prov == "google_gemini_tts"),
        })

    roles_needed: list[tuple[str, str | None]] = [("narrator", None)]
    for cid in resolved_character_ids:
        if cid != "narrator":
            roles_needed.append(("character", cid))

    selected_voices: dict[str, dict[str, Any]] = {}
    missing_voices: list[dict[str, Any]] = []

    for role, cid in roles_needed:
        key = cid if cid else "narrator"
        ranked: list[tuple[dict[str, Any], dict[str, Any]]] = []
        for cand in candidates:
            ev = score_voice_candidate(cand, role=role, character_id=cid, language=lang, mode=mode)
            if ev["eligible"]:
                ranked.append((ev, cand))

        if not ranked:
            missing_voices.append({
                "role_key": key,
                "language": lang,
                "classification": "mandatory_blocker",
                "reason": (
                    f"No eligible active Google Gemini voice profile found for '{key}' ({lang}) in {mode} mode; "
                    "Edge-TTS fallback is strictly prohibited."
                ),
            })
            continue

        ranked.sort(key=lambda pair: (-pair[0]["score"], pair[1]["voice_profile_id"]))
        best_eval, best_cand = ranked[0]
        selected_voices[key] = {
            "voice_profile_id": best_cand["voice_profile_id"],
            "voice_id": best_cand["voice_id"],
            "provider": "google_gemini_tts",
            "role": role,
            "character_id": cid,
            "language": lang,
            "voice_personality": best_cand["voice_personality"],
            "supported_emotions": best_cand["supported_emotions"],
            "supported_models": best_cand["supported_models"],
            "compatible_tts_models": best_cand["compatible_tts_models"],
            "preferred_tts_model": best_cand["preferred_tts_model"],
            "approval_status": best_cand["voice_approval_status"],
            "selection_score": best_eval["score"],
            "selection_reason": best_eval["selection_reason"],
        }

    return {
        "selected_voices": selected_voices,
        "missing_voices": missing_voices,
        "exclusive_provider": "google_gemini_tts",
        "edge_tts_used": False,
    }
