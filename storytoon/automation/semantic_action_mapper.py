"""Generic semantic-action to executable-animation mapper (never fakes unsupported physical actions)."""

from __future__ import annotations

from typing import Any

from storytoon.automation.animation_state_machine import VALID_ANIMATION_STATES

# Genuinely executable base actions supported by the animation state machine & character rigs
DIRECTLY_EXECUTABLE_ACTIONS: frozenset[str] = frozenset({
    "idle",
    "standing",
    "walking",
    "talking",
    "listening",
    "turning",
    "reacting",
    "head_nodding",
    "happy_reaction",
    "smiling",
    "trunk_movement",
    "paw_gestures",
    "blinking",
    "ear_movement",
    "tail_movement",
})

# Generic semantic conversational, gaze, and locomotion intents -> implemented executable animations.
# NOTE: Every mapping targets ONLY genuinely implemented rig/state-machine capabilities.
SEMANTIC_ACTION_SPECS: dict[str, dict[str, Any]] = {
    "explaining_calmly": {
        "executable_action": "talking",
        "state": "talking",
        "gesture": "calm",
        "supports_all_cast": True,
        "description": "Calm, steady conversational talking cadence with soft head/ear/trunk motion.",
    },
    "explaining": {
        "executable_action": "talking",
        "state": "talking",
        "gesture": "calm",
        "supports_all_cast": True,
        "description": "Clear conversational explanation using talking cadence.",
    },
    "speaking_calmly": {
        "executable_action": "talking",
        "state": "talking",
        "gesture": "calm",
        "supports_all_cast": True,
        "description": "Calm talking beat.",
    },
    "speaking_warmly": {
        "executable_action": "talking",
        "state": "talking",
        "gesture": "warm",
        "supports_all_cast": True,
        "description": "Warm affectionate talking cadence with welcoming nod.",
    },
    "reassuring": {
        "executable_action": "talking",
        "state": "talking",
        "gesture": "warm",
        "supports_all_cast": True,
        "description": "Supportive conversational delivery.",
    },
    "making_promise": {
        "executable_action": "talking",
        "state": "talking",
        "gesture": "warm",
        "supports_all_cast": True,
        "description": "Earnest talking posture with gentle nod.",
    },
    "greeting_friends": {
        "executable_action": "talking",
        "state": "talking",
        "gesture": "happy_nod",
        "expression_hint": "happy",
        "supports_all_cast": True,
        "description": "Friendly greeting using happy_nod + smiling talking state.",
    },
    "greeting": {
        "executable_action": "talking",
        "state": "talking",
        "gesture": "happy_nod",
        "expression_hint": "happy",
        "supports_all_cast": True,
        "description": "Friendly greeting.",
    },
    "asking_about_branches": {
        "executable_action": "talking",
        "state": "talking",
        "gesture": "curious",
        "expression_hint": "curious",
        "supports_all_cast": True,
        "description": "Curious questioning talk with inquisitive head tilt.",
    },
    "asking_thoughtfully": {
        "executable_action": "talking",
        "state": "talking",
        "gesture": "curious",
        "expression_hint": "curious",
        "supports_all_cast": True,
        "description": "Thoughtful questioning talk with curious head tilt.",
    },
    "asking_question": {
        "executable_action": "talking",
        "state": "talking",
        "gesture": "curious",
        "expression_hint": "curious",
        "supports_all_cast": True,
        "description": "Questioning talking beat.",
    },
    "speaking_to_river": {
        "executable_action": "talking",
        "state": "talking",
        "gesture": "curious",
        "look_target_landmark": "water",
        "supports_all_cast": True,
        "description": "Talking while directing eye-gaze toward nearby river water.",
    },
    "thanking_river": {
        "executable_action": "talking",
        "state": "talking",
        "gesture": "warm",
        "look_target_landmark": "water",
        "expression_hint": "happy",
        "supports_all_cast": True,
        "description": "Grateful talking with warm nod and river gaze.",
    },
    "looking_at_gajju": {
        "executable_action": "turning",
        "state": "turning",
        "gesture": "curious",
        "target_partner_id": "gajju_elephant",
        "supports_all_cast": True,
        "description": "Turns/orients facing and eye-gaze toward Gajju before speaking.",
    },
    "looking_at_chikki": {
        "executable_action": "turning",
        "state": "turning",
        "gesture": "curious",
        "target_partner_id": "chikki_squirrel",
        "supports_all_cast": True,
        "description": "Turns/orients facing and eye-gaze toward Chikki before speaking.",
    },
    "looking_at_koko": {
        "executable_action": "turning",
        "state": "turning",
        "gesture": "curious",
        "target_partner_id": "koko_monkey",
        "supports_all_cast": True,
        "description": "Turns/orients facing and eye-gaze toward Koko before speaking.",
    },
    "looking_at_water": {
        "executable_action": "reacting",
        "state": "reacting",
        "gesture": "curious",
        "look_target_landmark": "water",
        "supports_all_cast": True,
        "description": "Turns/gazes toward water with curious reaction + talking lip-sync.",
    },
    "watching_waterfall": {
        "executable_action": "reacting",
        "state": "reacting",
        "gesture": "happy_nod",
        "look_target_landmark": "waterfall",
        "supports_all_cast": True,
        "description": "Looks toward waterfall cascade with excited reaction + speech.",
    },
    "admiring_view": {
        "executable_action": "reacting",
        "state": "reacting",
        "gesture": "happy_nod",
        "look_target_landmark": "horizon_view",
        "supports_all_cast": True,
        "description": "Looks out toward horizon/valley viewpoint with appreciative nod.",
    },
    "feeling_ashamed": {
        "executable_action": "reacting",
        "state": "reacting",
        "gesture": "sad_slump",
        "expression_hint": "sad",
        "supports_all_cast": True,
        "description": "Remorseful lowered-head reaction paired with sad facial expression.",
    },
    "laughing_softly": {
        "executable_action": "happy_reaction",
        "state": "reacting",
        "gesture": "happy_nod",
        "expression_hint": "happy",
        "supports_all_cast": True,
        "description": "Cheerful bounce/nod using implemented happy_reaction.",
    },
    "following_gajju": {
        "executable_action": "walking",
        "state": "walking",
        "gesture": "default",
        "group_walk": True,
        "target_partner_id": "gajju_elephant",
        "supports_all_cast": True,
        "description": "Synchronized walking along background ground behind Gajju.",
    },
    "leading_forward": {
        "executable_action": "walking",
        "state": "walking",
        "gesture": "default",
        "group_walk": True,
        "supports_all_cast": True,
        "description": "Synchronized group walking transition toward the next landmark.",
    },
    "leading_to_bamboo_shade": {
        "executable_action": "walking",
        "state": "walking",
        "gesture": "default",
        "group_walk": True,
        "supports_all_cast": True,
        "description": "Synchronized walking beat leading friends forward.",
    },
    "walking_together": {
        "executable_action": "walking",
        "state": "walking",
        "gesture": "default",
        "group_walk": True,
        "supports_all_cast": True,
        "description": "Friends walk together calmly along walkable terrain.",
    },
}

# Physical limb/prop/particle actions that CANNOT be honestly represented in current rigs/renderer.
# Kept strictly blocked by capability validation; NEVER faked silently!
UNREPRESENTABLE_VISUAL_REQUIREMENTS: dict[str, dict[str, str]] = {
    "pointing_toward_river": {
        "capability_gap": "missing_directional_arm_pointing_ik",
        "reason": "Character rigs lack directional arm/finger pointing IK aimed at scene landmarks.",
        "suggested_supported_action": "trunk_movement",
    },
    "pointing_at_floating_leaves": {
        "capability_gap": "missing_directional_arm_pointing_ik",
        "reason": "Character rigs lack directional pointing kinematics and animated water-leaf targets.",
        "suggested_supported_action": "trunk_movement",
    },
    "pointing_at_lotus_and_stones": {
        "capability_gap": "missing_directional_arm_pointing_ik",
        "reason": "Chikki rig lacks extended finger pointing aim; supports paw_gestures instead.",
        "suggested_supported_action": "paw_gestures",
    },
    "pointing_at_rocks": {
        "capability_gap": "missing_directional_arm_pointing_ik",
        "reason": "Character rigs lack directional pointing aim; supports paw_gestures / watching_waterfall instead.",
        "suggested_supported_action": "paw_gestures",
    },
    "pointing_toward_sunset_hill": {
        "capability_gap": "missing_directional_arm_pointing_ik",
        "reason": "Gajju rig uses trunk_movement or turning; finger pointing is unavailable.",
        "suggested_supported_action": "trunk_movement",
    },
    "raising_hand": {
        "capability_gap": "missing_overhead_arm_raise_rig",
        "reason": "Koko forearm pivot bounds do not support clean overhead hand-raising without clipping.",
        "suggested_supported_action": "happy_reaction",
    },
    "showing_tail": {
        "capability_gap": "missing_tail_presentation_and_leaf_prop",
        "reason": "Renderer lacks an explicit tail-display pose and detachable leaves stuck on Chikki's tail.",
        "suggested_supported_action": "tail_movement",
    },
    "stepping_on_stone": {
        "capability_gap": "missing_obstacle_foot_contact_kinematics",
        "reason": "Locomotion engine walks smoothly across flat/curved terrain without stone foot-collision physics.",
        "suggested_supported_action": "walking",
    },
    "stepping_over_twig": {
        "capability_gap": "missing_obstacle_step_over_kinematics",
        "reason": "Locomotion engine walks smoothly without interactive ground twig clearance geometry.",
        "suggested_supported_action": "walking",
    },
    "brushing_off_dust": {
        "capability_gap": "missing_paw_wipe_and_dust_particle_fx",
        "reason": "Renderer lacks paw-to-body brushing kinematics and airborne dust particles.",
        "suggested_supported_action": "happy_reaction",
    },
}

_DIRECT_STATE_MAP: dict[str, str] = {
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
    "tail_movement": "reacting",
}


def resolve_semantic_action(
    character_id: str,
    raw_action: str,
    *,
    implemented_actions: set[str] | None = None,
) -> dict[str, Any]:
    """Separate semantic intent from executable animation without faking unrepresented physical acts."""
    act = str(raw_action or ("idle" if character_id == "narrator" else "talking")).strip().lower()
    if character_id == "narrator":
        return {
            "supported": True,
            "mapping_type": "narrator",
            "semantic_action": act,
            "executable_action": "idle",
            "state": "listening",
            "gesture": "default",
            "look_target_landmark": None,
            "target_partner_id": None,
            "expression_hint": None,
            "group_walk": False,
            "unrepresentable_reason": None,
        }

    # Check explicitly unrepresentable physical interactions first so they are NEVER silently disguised
    if act in UNREPRESENTABLE_VISUAL_REQUIREMENTS:
        gap = UNREPRESENTABLE_VISUAL_REQUIREMENTS[act]
        return {
            "supported": False,
            "mapping_type": "unrepresentable_requirement",
            "semantic_action": act,
            "executable_action": None,
            "state": None,
            "gesture": "default",
            "look_target_landmark": None,
            "target_partner_id": None,
            "expression_hint": None,
            "group_walk": False,
            "capability_gap": gap["capability_gap"],
            "unrepresentable_reason": gap["reason"],
            "suggested_supported_action": gap["suggested_supported_action"],
        }

    # Direct executable capability or character-registered SQLite/JSON action
    if act in _DIRECT_STATE_MAP or (implemented_actions and act in implemented_actions):
        state = _DIRECT_STATE_MAP.get(act)
        if state is None and act in VALID_ANIMATION_STATES:
            state = act
        if state is None:
            # Character-specific SQLite action (e.g. running, smiling, thinking) -> state machine carrier
            state = "walking" if act == "running" else ("reacting" if act in ("happy_reaction", "jumping") else "talking")
        gesture = "happy_nod" if act in ("happy_reaction", "smiling", "head_nodding") else (
            "curious" if act in ("thinking", "paw_gestures", "trunk_movement", "tail_movement") else "default"
        )
        return {
            "supported": True,
            "mapping_type": "direct_executable",
            "semantic_action": act,
            "executable_action": act,
            "state": state,
            "gesture": gesture,
            "look_target_landmark": None,
            "target_partner_id": None,
            "expression_hint": None,
            "group_walk": False,
            "unrepresentable_reason": None,
        }

    # Verified semantic intent mapping to genuinely supported executable animation
    if act in SEMANTIC_ACTION_SPECS:
        spec = SEMANTIC_ACTION_SPECS[act]
        exe = str(spec["executable_action"])
        # Ensure character actually supports `exe` or base state machine
        exe_state = str(spec["state"])
        can_run = (
            exe_state in VALID_ANIMATION_STATES
            or (implemented_actions is not None and exe in implemented_actions)
        )
        if can_run:
            return {
                "supported": True,
                "mapping_type": "semantic_mapped",
                "semantic_action": act,
                "executable_action": exe,
                "state": exe_state,
                "gesture": str(spec.get("gesture", "default")),
                "look_target_landmark": spec.get("look_target_landmark"),
                "target_partner_id": spec.get("target_partner_id"),
                "expression_hint": spec.get("expression_hint"),
                "group_walk": bool(spec.get("group_walk", False)),
                "mapping_description": spec.get("description"),
                "unrepresentable_reason": None,
            }

    return {
        "supported": False,
        "mapping_type": "unsupported_action",
        "semantic_action": act,
        "executable_action": None,
        "state": None,
        "gesture": "default",
        "look_target_landmark": None,
        "target_partner_id": None,
        "expression_hint": None,
        "group_walk": False,
        "capability_gap": "unknown_or_unimplemented_animation",
        "unrepresentable_reason": f"Action '{act}' is neither directly implemented nor safely mappable for '{character_id}'.",
        "suggested_supported_action": "talking",
    }
