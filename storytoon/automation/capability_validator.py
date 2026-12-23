"""Registry-connected capability validator detecting missing characters, backgrounds, props, & animations."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT
from storytoon.automation.animation_state_machine import VALID_ANIMATION_STATES
from storytoon.automation.asset_registry import (
    ACTION_CAPABILITY_REGISTRY_PATH,
    BACKGROUNDS_REGISTRY_PATH,
    lookup_generic_assets,
)
from storytoon.automation.semantic_action_mapper import resolve_semantic_action


def validate_story_capabilities(
    analyzed_story: dict[str, Any],
    *,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Resolve script requirements against SQLite + registry JSONs and report all missing/unsupported items."""
    lang = analyzed_story.get("language", "en")
    assets = lookup_generic_assets(db_path=db_path, language=lang, active_gemini_only=True)

    db_chars = {c["character_id"]: c for c in assets["characters"]}
    db_bgs = {b["background_id"]: b for b in assets["backgrounds"]}
    db_props = {p["prop_id"]: p for p in assets["props"]}
    db_voices = assets["voices"]

    bg_reg = (
        json.loads(BACKGROUNDS_REGISTRY_PATH.read_text(encoding="utf-8")).get("backgrounds", {})
        if BACKGROUNDS_REGISTRY_PATH.is_file()
        else {}
    )
    act_reg_list = (
        json.loads(ACTION_CAPABILITY_REGISTRY_PATH.read_text(encoding="utf-8")).get("actions", [])
        if ACTION_CAPABILITY_REGISTRY_PATH.is_file()
        else []
    )
    act_map = {
        (a["character_id"], a["action"]): a
        for a in act_reg_list
        if a.get("implementation_status") == "implemented"
    }

    req_chars = [cid for cid in analyzed_story.get("cast_character_ids", []) if cid != "narrator"]
    resolved_chars = [cid for cid in req_chars if cid in db_chars]
    missing_chars = [cid for cid in req_chars if cid not in db_chars]

    req_bgs = list(analyzed_story.get("background_ids", []))
    resolved_bgs = [bid for bid in req_bgs if (bid in db_bgs or bid in bg_reg)]
    missing_bgs = [bid for bid in req_bgs if bid not in db_bgs and bid not in bg_reg]

    req_props = list(analyzed_story.get("prop_ids", []))
    resolved_props = [pid for pid in req_props if pid in db_props]
    missing_props = [pid for pid in req_props if pid not in db_props]

    supported_actions: list[dict[str, Any]] = []
    semantic_action_mappings: list[dict[str, Any]] = []
    unsupported_actions: list[dict[str, Any]] = []
    unrepresentable_visual_requirements: list[dict[str, Any]] = []
    seen_pairs: set[tuple[str, str]] = set()
    for sc in analyzed_story.get("scenes", []):
        for t in sc.get("turns", []):
            cid = t["speaker_id"]
            act = str(t.get("action") or "talking").strip().lower()
            if cid == "narrator":
                continue
            pair = (cid, act)
            if pair in seen_pairs:
                continue
            seen_pairs.add(pair)
            char_impl = {a for (rcid, a) in act_map.keys() if rcid == cid}
            sem = resolve_semantic_action(cid, act, implemented_actions=char_impl)
            is_reg = (cid, act) in act_map or (cid, f"state_{act}") in act_map or (
                sem["supported"] and sem["executable_action"] and (
                    (cid, sem["executable_action"]) in act_map
                    or (cid, f"state_{sem['state']}") in act_map
                    or sem["state"] in VALID_ANIMATION_STATES
                )
            )
            if cid in db_chars and sem["supported"] and is_reg:
                supported_actions.append({
                    "character_id": cid,
                    "action": act,
                    "semantic_action": sem["semantic_action"],
                    "executable_action": sem["executable_action"],
                    "mapping_type": sem["mapping_type"],
                })
                if sem["mapping_type"] == "semantic_mapped":
                    semantic_action_mappings.append({
                        "character_id": cid,
                        "semantic_action": sem["semantic_action"],
                        "executable_action": sem["executable_action"],
                        "state": sem["state"],
                        "gesture": sem["gesture"],
                        "look_target_landmark": sem.get("look_target_landmark"),
                        "target_partner_id": sem.get("target_partner_id"),
                    })
            else:
                reason = "missing_character" if cid not in db_chars else (
                    sem.get("unrepresentable_reason") or "unsupported_animation_capability"
                )
                entry = {
                    "character_id": cid,
                    "action": act,
                    "reason": reason,
                }
                if sem.get("capability_gap"):
                    entry["capability_gap"] = sem["capability_gap"]
                if sem.get("suggested_supported_action"):
                    entry["suggested_supported_action"] = sem["suggested_supported_action"]
                unsupported_actions.append(entry)
                if sem.get("mapping_type") == "unrepresentable_requirement":
                    unrepresentable_visual_requirements.append(entry)

    # Verify active Google Gemini voice profiles (narrator + resolved characters)
    voice_lookup: dict[str, dict[str, Any]] = {}
    missing_voices: list[str] = []
    narr_v = next((v for v in db_voices if v.get("role") == "narrator" and v.get("language") == lang), None)
    if narr_v:
        voice_lookup["narrator"] = {
            "voice_profile_id": narr_v["voice_profile_id"],
            "voice_id": narr_v["voice_id"],
            "provider": narr_v["voice_provider"],
            "approval_status": narr_v["voice_approval_status"],
        }
    else:
        missing_voices.append(f"narrator:{lang}")

    for cid in req_chars:
        v = next((v for v in db_voices if v.get("character_id") == cid and v.get("language") == lang), None)
        if v:
            voice_lookup[cid] = {
                "voice_profile_id": v["voice_profile_id"],
                "voice_id": v["voice_id"],
                "provider": v["voice_provider"],
                "approval_status": v["voice_approval_status"],
            }
        else:
            missing_voices.append(f"{cid}:{lang}")

    pending_review = [
        *[f"character:{cid}" for cid in resolved_chars if db_chars[cid].get("approval_status") != "approved"],
        *[f"background:{bid}" for bid in resolved_bgs if (db_bgs.get(bid, {}).get("approval_status") != "approved")],
        *[f"prop:{pid}" for pid in resolved_props if db_props[pid].get("approval_status") != "approved"],
    ]

    all_available = (
        len(missing_chars) == 0
        and len(missing_bgs) == 0
        and len(missing_props) == 0
        and len(unsupported_actions) == 0
        and len(missing_voices) == 0
    )

    return {
        "language": lang,
        "resolved_characters": resolved_chars,
        "missing_characters": missing_chars,
        "resolved_backgrounds": resolved_bgs,
        "missing_backgrounds": missing_bgs,
        "resolved_props": resolved_props,
        "missing_props": missing_props,
        "supported_actions": supported_actions,
        "semantic_action_mappings": semantic_action_mappings,
        "unsupported_actions": unsupported_actions,
        "unrepresentable_visual_requirements": unrepresentable_visual_requirements,
        "resolved_voices": voice_lookup,
        "missing_voices": missing_voices,
        "pending_review_assets": pending_review,
        "all_capabilities_available": all_available,
        # Management gate: never ready for full production unless assets are approved AND available
        "ready_for_automated_production": all_available and len(pending_review) == 0,
    }
