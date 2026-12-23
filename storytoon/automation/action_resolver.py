"""Generic action capability & facial expression resolver (never substitutes unsupported actions silently)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from storytoon.asset_database import ROOT
from storytoon.automation.animation_state_machine import VALID_ANIMATION_STATES
from storytoon.automation.asset_registry import ACTION_CAPABILITY_REGISTRY_PATH
from storytoon.automation.semantic_action_mapper import resolve_semantic_action

_ACTION_TO_STATE: dict[str, str] = {
    "idle": "idle",
    "standing": "idle",
    "walking": "walking",
    "talking": "talking",
    "listening": "listening",
    "turning": "turning",
    "reacting": "reacting",
    "head_nodding": "listening",
    "happy_reaction": "reacting",
    "smiling": "talking",
    "trunk_movement": "talking",
    "paw_gestures": "talking",
    "blinking": "listening",
    "ear_movement": "listening",
    "tail_movement": "idle",
}

_LISTENER_EMOTION_FALLBACK: dict[str, str] = {
    "happy": "happy",
    "excited": "happy",
    "sad": "sad",
    "angry": "surprised",
    "scared": "curious",
    "surprised": "surprised",
    "curious": "curious",
    "neutral": "neutral",
}


def resolve_actions_and_expressions_for_scene(
    *,
    scene: dict[str, Any],
    resolved_characters: dict[str, dict[str, Any]],
    mode: str = "review",
    base_root: Path = ROOT,
) -> dict[str, Any]:
    """Resolve dialogue/turn actions & expression SVGs cleanly without silently downgrading unsupported acts."""
    act_list = (
        json.loads(ACTION_CAPABILITY_REGISTRY_PATH.read_text(encoding="utf-8")).get("actions", [])
        if ACTION_CAPABILITY_REGISTRY_PATH.is_file()
        else []
    )
    cap_index = {(a["character_id"], a["action"]): a for a in act_list}

    resolved_turns: list[dict[str, Any]] = []
    blockers: list[dict[str, Any]] = []
    missing_expressions: list[dict[str, Any]] = []
    selected_handlers: dict[str, str] = {}

    for turn in scene.get("turns", []):
        spk = turn["speaker_id"]
        act = str(turn.get("action") or ("idle" if spk == "narrator" else "talking")).strip().lower()
        emo = str(turn.get("emotion") or "neutral").strip().lower()

        if spk == "narrator":
            resolved_turns.append({
                "turn_id": turn["turn_id"],
                "speaker_id": "narrator",
                "listeners": [p["character_id"] for p in scene.get("participants", [])],
                "text": turn["text"],
                "emotion": emo,
                "action": "idle",
                "semantic_action": act,
                "executable_action": "idle",
                "mapping_type": "narrator",
                "gesture": "default",
                "look_target_landmark": None,
                "target_partner_id": None,
                "group_walk": False,
                "state": "listening",
                "animation_handler": "narrator_voice_only",
                "action_supported": True,
                "narrator_mouth_suppressed": True,
                "listener_states": {
                    p["character_id"]: {"state": "listening", "emotion": _LISTENER_EMOTION_FALLBACK.get(emo, "neutral"), "mouth": "closed"}
                    for p in scene.get("participants", [])
                },
                "facing_map": turn.get("facing_map", {}),
            })
            continue

        char_info = resolved_characters.get(spk)
        if not char_info:
            blockers.append({
                "scene_id": scene["scene_id"],
                "turn_id": turn["turn_id"],
                "character_id": spk,
                "action": act,
                "classification": "mandatory_blocker",
                "reason": f"Character '{spk}' unresolved; cannot verify animation handler for '{act}'.",
            })
            resolved_turns.append({
                "turn_id": turn["turn_id"],
                "speaker_id": spk,
                "listeners": turn.get("listeners", []),
                "text": turn["text"],
                "emotion": emo,
                "action": act,
                "state": act,
                "animation_handler": None,
                "action_supported": False,
                "narrator_mouth_suppressed": False,
                "facing_map": turn.get("facing_map", {}),
            })
            continue

        # Resolve semantic intent -> verified executable animation (NEVER silently fake unrepresentable physical acts!)
        char_impl = {
            a for (rcid, a), info in cap_index.items()
            if rcid == spk and info.get("implementation_status") == "implemented"
        }
        sem = resolve_semantic_action(spk, act, implemented_actions=char_impl)
        exe_act = sem["executable_action"] or act
        mapped_state = sem["state"] or _ACTION_TO_STATE.get(act)
        reg_entry = (
            cap_index.get((spk, exe_act))
            or (cap_index.get((spk, f"state_{mapped_state}")) if mapped_state else None)
            or cap_index.get((spk, act))
        )
        is_supported = bool(
            sem["supported"]
            and (
                (reg_entry and reg_entry.get("implementation_status") == "implemented")
                or (mapped_state in VALID_ANIMATION_STATES)
            )
        )

        if not is_supported:
            blockers.append({
                "scene_id": scene["scene_id"],
                "turn_id": turn["turn_id"],
                "character_id": spk,
                "action": act,
                "classification": "mandatory_blocker",
                "capability_gap": sem.get("capability_gap"),
                "suggested_supported_action": sem.get("suggested_supported_action"),
                "reason": sem.get("unrepresentable_reason") or f"Unsupported animation '{act}' for {spk}; silent fallback is forbidden.",
            })
            handler = None
        else:
            if reg_entry and reg_entry.get("animation_handler"):
                handler = str(reg_entry["animation_handler"])
            elif mapped_state == "walking" or exe_act == "walking":
                handler = "storytoon/automation/movement_engine.py"
            else:
                handler = "storytoon/automation/animation_state_machine.py"
            selected_handlers[f"{spk}:{act}"] = handler

        # Verify facial expression SVG file for requested emotion
        expr_rel = char_info.get("expression_files", {}).get(emo) or f"assets/themes/panchatantra/characters/{spk}/expressions/{emo}.svg"
        expr_abs = base_root / expr_rel
        expr_exists = expr_abs.is_file()
        if not expr_exists:
            missing_expressions.append({
                "character_id": spk,
                "emotion": emo,
                "expected_path": expr_rel,
                "classification": "optional_missing_capability" if emo != "neutral" else "mandatory_blocker",
                "reason": f"Missing expression SVG '{expr_rel}' for {spk}.",
            })

        # Verify basic facial/limb rig groups exist
        rig_parts = set(char_info.get("rig_parts", []))
        required_core = {"head", "eyes", "mouth"}
        missing_rig = sorted(required_core - rig_parts)
        if missing_rig:
            blockers.append({
                "scene_id": scene["scene_id"],
                "turn_id": turn["turn_id"],
                "character_id": spk,
                "action": act,
                "classification": "mandatory_blocker",
                "reason": f"{spk} missing required rig parts: {missing_rig}",
            })

        listener_states = {
            lcid: {
                "state": "listening",
                "emotion": _LISTENER_EMOTION_FALLBACK.get(emo, "neutral"),
                "mouth": "closed",
            }
            for lcid in turn.get("listeners", [])
            if lcid in resolved_characters
        }

        resolved_turns.append({
            "turn_id": turn["turn_id"],
            "speaker_id": spk,
            "listeners": turn.get("listeners", []),
            "text": turn["text"],
            "emotion": emo,
            "expression_svg": expr_rel if expr_exists else None,
            "action": exe_act if is_supported else act,
            "semantic_action": sem["semantic_action"],
            "executable_action": sem["executable_action"],
            "mapping_type": sem["mapping_type"],
            "gesture": sem["gesture"],
            "look_target_landmark": sem.get("look_target_landmark"),
            "target_partner_id": sem.get("target_partner_id"),
            "group_walk": sem.get("group_walk", False),
            "state": mapped_state or act,
            "animation_handler": handler,
            "action_supported": is_supported and not missing_rig,
            "narrator_mouth_suppressed": False,
            "listener_states": listener_states,
            "facing_map": turn.get("facing_map", {}),
        })

    return {
        "dialogue_events": resolved_turns,
        "selected_handlers": selected_handlers,
        "action_blockers": blockers,
        "missing_expressions": missing_expressions,
    }
