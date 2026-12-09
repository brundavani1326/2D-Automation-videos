"""Transparent, deterministic asset-ranking engine enforcing hard constraints before scoring."""

from __future__ import annotations

from typing import Any


def score_character_candidate(
    candidate: dict[str, Any],
    *,
    requested_id_or_alias: str,
    theme_id: str,
    required_emotions: list[str],
    required_actions: list[str],
    mode: str = "review",
) -> dict[str, Any]:
    """Evaluate hard constraints first, then score eligible character candidates deterministically."""
    hard_failures: list[str] = []
    if not candidate.get("asset_exists", True):
        hard_failures.append("missing_asset_file")
    if candidate.get("theme_id") and candidate["theme_id"] != theme_id:
        hard_failures.append(f"theme_mismatch({candidate['theme_id']} != {theme_id})")
    if mode == "production" and candidate.get("approval_status") != "approved":
        hard_failures.append(f"unapproved_in_production_mode({candidate.get('approval_status')})")

    supp_emos = set(candidate.get("supported_emotions", []))
    missing_emos = [e for e in required_emotions if e not in supp_emos and e != "neutral"]
    if missing_emos:
        hard_failures.append(f"missing_emotions({','.join(missing_emos)})")

    if hard_failures:
        return {
            "candidate_id": candidate["character_id"],
            "eligible": False,
            "score": -1.0,
            "score_breakdown": {},
            "rejection_reasons": hard_failures,
            "selection_reason": "Rejected by hard constraint: " + "; ".join(hard_failures),
        }

    # Soft ranking weights among eligible candidates
    exact_id_bonus = 40.0 if candidate["character_id"] == requested_id_or_alias else 25.0
    approval_bonus = 20.0 if candidate.get("approval_status") == "approved" else 10.0
    completeness = 20.0 if candidate.get("rig_valid", True) else 0.0
    action_match = 20.0 * (
        len([a for a in required_actions if a in set(candidate.get("implemented_actions", []))])
        / max(1, len(required_actions))
    )
    total = round(exact_id_bonus + approval_bonus + completeness + action_match, 2)
    return {
        "candidate_id": candidate["character_id"],
        "eligible": True,
        "score": total,
        "score_breakdown": {
            "identity_match": exact_id_bonus,
            "approval_tier": approval_bonus,
            "rig_completeness": completeness,
            "action_coverage": round(action_match, 2),
        },
        "rejection_reasons": [],
        "selection_reason": f"Exact Panchatantra character match ({candidate['display_name']}) with score {total}.",
    }


def score_background_candidate(
    candidate: dict[str, Any],
    *,
    requested_bg_id: str,
    requested_env_type: str,
    theme_id: str,
    previous_bg_id: str | None = None,
    requires_walking: bool = False,
    requires_conversation: bool = True,
    mode: str = "review",
) -> dict[str, Any]:
    """Rank background candidates cleanly; hard constraints reject missing SVG, unwalkable, or unapproved (production)."""
    hard_failures: list[str] = []
    if not candidate.get("asset_exists", True):
        hard_failures.append("missing_svg_file")
    if candidate.get("theme_id") and candidate["theme_id"] != theme_id:
        hard_failures.append(f"theme_mismatch({candidate['theme_id']})")
    if requires_walking and not candidate.get("walkable", True):
        hard_failures.append("background_not_walkable")
    if mode == "production" and candidate.get("approval_status") != "approved":
        hard_failures.append(f"unapproved_in_production_mode({candidate.get('approval_status')})")

    if hard_failures:
        return {
            "candidate_id": candidate["background_id"],
            "eligible": False,
            "score": -1.0,
            "score_breakdown": {},
            "rejection_reasons": hard_failures,
            "selection_reason": "Rejected by hard constraint: " + "; ".join(hard_failures),
        }

    bid = candidate["background_id"]
    ver = int(candidate.get("version", 1))
    # Prefer V2 backgrounds in review previews while respecting location match & scene continuity
    rel_score = 35.0 if bid == requested_bg_id else (28.0 if candidate.get("environment_type") == requested_env_type else 8.0)
    version_bonus = 25.0 if ver >= 2 else 10.0
    continuity_bonus = 18.0 if (previous_bg_id is not None and bid == previous_bg_id and bid == requested_bg_id) else 0.0
    conv_bonus = 12.0 if (not requires_conversation or candidate.get("conversation_ready", True)) else 0.0
    approval_bonus = 10.0 if candidate.get("approval_status") == "approved" else 5.0
    total = round(rel_score + version_bonus + continuity_bonus + conv_bonus + approval_bonus, 2)

    return {
        "candidate_id": bid,
        "eligible": True,
        "score": total,
        "score_breakdown": {
            "narrative_relevance": rel_score,
            "version_quality": version_bonus,
            "continuity": continuity_bonus,
            "conversation_suitability": conv_bonus,
            "approval_tier": approval_bonus,
        },
        "rejection_reasons": [],
        "selection_reason": (
            f"Selected {bid} (v{ver}, env={candidate.get('environment_type')}) with score {total}."
        ),
    }


def score_voice_candidate(
    candidate: dict[str, Any],
    *,
    role: str,
    character_id: str | None,
    language: str,
    mode: str = "review",
) -> dict[str, Any]:
    """Rank Google Gemini voice candidates strictly enforcing provider & language invariants."""
    hard_failures: list[str] = []
    if candidate.get("voice_provider") != "google_gemini_tts":
        hard_failures.append(f"forbidden_provider({candidate.get('voice_provider')})")
    if not bool(candidate.get("is_active", 0)):
        hard_failures.append("inactive_voice_profile")
    if candidate.get("language") != language:
        hard_failures.append(f"language_mismatch({candidate.get('language')} != {language})")
    if mode == "production" and candidate.get("voice_approval_status") != "approved":
        hard_failures.append(f"unapproved_voice_in_production({candidate.get('voice_approval_status')})")

    if hard_failures:
        return {
            "candidate_id": candidate["voice_profile_id"],
            "eligible": False,
            "score": -1.0,
            "score_breakdown": {},
            "rejection_reasons": hard_failures,
            "selection_reason": "Rejected voice: " + "; ".join(hard_failures),
        }

    assoc_match = 60.0 if (
        (role == "narrator" and candidate.get("role") == "narrator")
        or (character_id and candidate.get("character_id") == character_id)
    ) else 0.0
    if assoc_match == 0.0:
        return {
            "candidate_id": candidate["voice_profile_id"],
            "eligible": False,
            "score": -1.0,
            "score_breakdown": {},
            "rejection_reasons": ["character_association_mismatch"],
            "selection_reason": "Rejected voice: character/role mismatch.",
        }

    total = round(assoc_match + (20.0 if candidate.get("verified_model") else 10.0) + (20.0 if candidate.get("voice_approval_status") == "approved" else 10.0), 2)
    return {
        "candidate_id": candidate["voice_profile_id"],
        "eligible": True,
        "score": total,
        "score_breakdown": {"character_match": assoc_match, "gemini_model_ready": 20.0},
        "rejection_reasons": [],
        "selection_reason": f"Selected exclusive Google Gemini voice '{candidate['voice_id']}' for {character_id or 'narrator'} ({language}).",
    }
