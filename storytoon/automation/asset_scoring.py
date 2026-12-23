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


_ENV_CANONICAL_ALIASES: dict[str, str] = {
    "peaceful_riverbank": "riverbank",
    "forest_riverbank": "riverbank",
    "waterfall": "forest_waterfall",
    "bamboo": "bamboo_forest",
    "pathway": "forest_pathway",
    "clearing": "forest_clearing",
    "hill": "sunset_hill",
}


def canonicalize_environment_type(env_type: str | None) -> str:
    raw = str(env_type or "").strip().lower()
    return _ENV_CANONICAL_ALIASES.get(raw, raw)


def score_background_candidate(
    candidate: dict[str, Any],
    *,
    requested_bg_id: str,
    requested_env_type: str,
    theme_id: str,
    previous_bg_id: str | None = None,
    requested_time_of_day: str | None = None,
    requires_walking: bool = False,
    requires_conversation: bool = True,
    mode: str = "review",
) -> dict[str, Any]:
    """Rank background candidates cleanly; hard constraints reject missing files, wrong env, unwalkable, or unapproved."""
    bid = candidate["background_id"]
    cand_env = canonicalize_environment_type(candidate.get("environment_type"))
    req_env = canonicalize_environment_type(requested_env_type)
    hard_failures: list[str] = []
    if not candidate.get("asset_exists", True):
        hard_failures.append("missing_asset_file")
    if candidate.get("theme_id") and candidate["theme_id"] != theme_id:
        hard_failures.append(f"theme_mismatch({candidate['theme_id']})")
    if req_env and bid != requested_bg_id and cand_env != req_env:
        hard_failures.append(f"environment_mismatch({cand_env} != {req_env})")
    if requires_walking and not candidate.get("walkable", True):
        hard_failures.append("background_not_walkable")
    if mode == "production" and candidate.get("approval_status") != "approved":
        hard_failures.append(f"unapproved_in_production_mode({candidate.get('approval_status')})")

    if hard_failures:
        return {
            "candidate_id": bid,
            "eligible": False,
            "score": -1.0,
            "score_breakdown": {},
            "rejection_reasons": hard_failures,
            "selection_reason": "Rejected by hard constraint: " + "; ".join(hard_failures),
        }

    ver = int(candidate.get("version", 1))
    is_raster = bool(candidate.get("is_raster") or candidate.get("asset_format") == "raster")
    is_approved = candidate.get("approval_status") == "approved"

    # Environment + version + required visual features + time of day + art style + placement suitability
    rel_score = 35.0 if bid == requested_bg_id else (28.0 if cand_env == req_env else 8.0)
    version_bonus = 28.0 if ver >= 3 else (25.0 if ver >= 2 else 10.0)

    missing_feats = int(candidate.get("missing_features_count", 0))
    verified_feats = int(candidate.get("verified_features_count", 0))
    if verified_feats > 0 and missing_feats == 0:
        feature_score = 12.0
    elif is_raster and missing_feats == 0:
        feature_score = 9.0
    else:
        feature_score = max(0.0, 6.0 - 2.0 * missing_feats)

    cand_tod = str(candidate.get("time_of_day") or "").strip().lower()
    req_tod = str(requested_time_of_day or "").strip().lower()
    time_of_day_bonus = 5.0 if (req_tod and cand_tod and cand_tod == req_tod) else 0.0

    style_meta = candidate.get("style_consistency") or {}
    style_bonus = 5.0 if (style_meta.get("art_style") == "2d_hand_painted_children_storybook" or is_raster) else 0.0
    raster_bonus = 15.0 if (is_raster and is_approved) else (10.0 if is_raster else 0.0)

    continuity_bonus = (
        18.0
        if (previous_bg_id is not None and bid == previous_bg_id and (bid == requested_bg_id or cand_env == req_env))
        else 0.0
    )
    conv_bonus = 12.0 if (not requires_conversation or candidate.get("conversation_ready", True)) else 0.0
    has_ground_layout = bool(candidate.get("walkable", True) and candidate.get("walkable_area") and candidate.get("ground_anchors"))
    placement_bonus = 6.0 if has_ground_layout else 0.0
    approval_bonus = 12.0 if is_approved else 4.0

    total = round(
        rel_score
        + version_bonus
        + feature_score
        + time_of_day_bonus
        + style_bonus
        + raster_bonus
        + continuity_bonus
        + conv_bonus
        + placement_bonus
        + approval_bonus,
        2,
    )

    return {
        "candidate_id": bid,
        "eligible": True,
        "score": total,
        "score_breakdown": {
            "narrative_relevance": rel_score,
            "version_quality": version_bonus,
            "visual_features": feature_score,
            "time_of_day_match": time_of_day_bonus,
            "style_consistency": style_bonus,
            "raster_quality": raster_bonus,
            "continuity": continuity_bonus,
            "conversation_suitability": conv_bonus,
            "ground_placement": placement_bonus,
            "approval_tier": approval_bonus,
        },
        "rejection_reasons": [],
        "selection_reason": (
            f"Selected {bid} (v{ver}, env={cand_env}, format={'raster' if is_raster else 'svg'}, "
            f"tod={cand_tod or 'day'}, status={candidate.get('approval_status')}) with score {total}."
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
