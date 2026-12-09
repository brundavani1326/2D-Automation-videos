"""Version 2 Animal Acting Engine: multi-phase anticipation/action/reaction motions.

Replaces repetitive continuous idle wobbles with grounded, story-driven
performances calibrated to Gajju (4-leg elephant with trunk & ears) and Chikki
(nimble hopping squirrel with expressive paws & tail).
"""

from __future__ import annotations

import math
from typing import Any

SUPPORTED_V2_ACTIONS: dict[str, tuple[str, ...]] = {
    "gajju_elephant": (
        "listening_attentive",
        "walk_four_leg",
        "stop_and_look_partner",
        "talking_warm",
        "trunk_reach_and_water",
        "trunk_collect_water",
        "bend_head_apologetic",
        "excited_celebrate",
        "curious_lean_inspect",
    ),
    "chikki_squirrel": (
        "listening_attentive",
        "hop_and_walk",
        "point_discovery",
        "talking_lively",
        "bend_and_pick_seed",
        "plant_and_pat_soil",
        "scold_controlled_angry",
        "sad_worried_watch",
        "joyful_celebrate_hop",
    ),
}


def _ease_in_out(u: float) -> float:
    u = max(0.0, min(1.0, float(u)))
    return u * u * (3.0 - 2.0 * u)


def _envelope(u: float, *, peak_start: float = 0.2, peak_end: float = 0.8) -> float:
    """Smooth 0 -> 1 -> 0 acting envelope across anticipation/action/recovery."""
    u = max(0.0, min(1.0, float(u)))
    if u < peak_start:
        return _ease_in_out(u / max(1e-5, peak_start))
    if u > peak_end:
        return _ease_in_out((1.0 - u) / max(1e-5, 1.0 - peak_end))
    return 1.0


def evaluate_gajju_acting(
    *,
    action: str,
    progress: float,
    time_s: float,
    emotion: str = "neutral",
    intensity: float = 0.7,
    is_speaking: bool = False,
) -> dict[str, Any]:
    """Compute grounded V2 pose & joint rotations for Gajju the Elephant."""
    u = max(0.0, min(1.0, float(progress)))
    act = action if action in SUPPORTED_V2_ACTIONS["gajju_elephant"] else "listening_attentive"
    scale = 0.65 + 0.45 * max(0.0, min(1.0, float(intensity)))
    # Subtle natural breathing (~0.24 Hz), never jittery
    breath = math.sin(time_s * 1.55) * 1.4
    joints: dict[str, float] = {
        "head": 0.0,
        "left_ear": breath * 0.8,
        "right_ear": -breath * 0.6,
        "trunk_base": breath * 0.9,
        "trunk_mid": breath * 1.1,
        "trunk_tip": breath * 1.4,
        "tail": math.sin(time_s * 1.8) * 3.0,
        "front_left_leg": 0.0,
        "front_right_leg": 0.0,
        "back_left_leg": 0.0,
        "back_right_leg": 0.0,
    }
    body_dx = 0.0
    body_dy = 0.0
    tilt_deg = 0.0

    if act == "walk_four_leg":
        phase = time_s * 6.2
        stride = math.sin(phase)
        stride_opp = math.sin(phase + math.pi)
        settle = 1.0 - _ease_in_out(max(0.0, (u - 0.82) / 0.18))
        joints["front_left_leg"] = stride * 18.0 * settle
        joints["back_right_leg"] = stride * 16.0 * settle
        joints["front_right_leg"] = stride_opp * 18.0 * settle
        joints["back_left_leg"] = stride_opp * 16.0 * settle
        body_dy = -abs(math.sin(phase)) * 6.5 * settle
        joints["head"] = math.cos(phase) * 3.0 * settle
        joints["trunk_base"] = -6.0 + math.sin(phase * 0.5) * 8.0 * settle
        joints["trunk_mid"] = 8.0 + math.cos(phase) * 7.0 * settle
        joints["left_ear"] = -5.0 + math.sin(phase) * 7.0 * settle
        joints["tail"] = math.sin(phase * 1.2) * 10.0 * settle
    elif act == "stop_and_look_partner":
        env = _envelope(u, peak_start=0.25, peak_end=0.85)
        joints["head"] = -4.0 * env
        joints["left_ear"] = -8.0 * env
        joints["trunk_base"] = -8.0 * env
        joints["trunk_mid"] = 10.0 * env
    elif act == "talking_warm":
        talk_wave = math.sin(time_s * 3.6) if is_speaking else math.sin(time_s * 1.7) * 0.4
        joints["head"] = (-2.0 + talk_wave * 4.5) * scale
        joints["left_ear"] = (-5.0 + talk_wave * 5.0) * scale
        joints["trunk_base"] = -6.0 + talk_wave * 5.0
        joints["trunk_mid"] = 7.0 - talk_wave * 4.0
        joints["trunk_tip"] = 6.0 + math.cos(time_s * 4.1) * 5.0
        if emotion == "happy":
            joints["trunk_tip"] += 6.0
    elif act == "trunk_reach_and_water":
        # 0..0.20 anticipation (pull back slightly), 0.20..0.78 reach forward & pour, 0.78..1.0 recover
        if u < 0.20:
            ant = _ease_in_out(u / 0.20)
            joints["head"] = -5.0 * ant
            joints["trunk_base"] = -14.0 * ant
            joints["trunk_mid"] = -16.0 * ant
            tilt_deg = -1.6 * ant
        elif u < 0.78:
            act_u = (u - 0.20) / 0.58
            swing = _ease_in_out(min(1.0, act_u * 1.4))
            spray = math.sin(act_u * math.pi * 3.0) * 5.0
            joints["head"] = 7.5 * swing
            joints["trunk_base"] = 18.0 * swing + spray * 0.3
            joints["trunk_mid"] = 16.0 * swing + spray * 0.5
            joints["trunk_tip"] = 18.0 * swing + spray
            joints["left_ear"] = -9.0 * swing
            tilt_deg = 2.4 * swing
        else:
            rec = 1.0 - _ease_in_out((u - 0.78) / 0.22)
            joints["head"] = 7.5 * rec
            joints["trunk_base"] = 18.0 * rec
            joints["trunk_mid"] = 16.0 * rec
            tilt_deg = 2.4 * rec
    elif act == "trunk_collect_water":
        env = _envelope(u, peak_start=0.25, peak_end=0.78)
        joints["head"] = 8.0 * env
        joints["trunk_base"] = 20.0 * env
        joints["trunk_mid"] = -14.0 * env
        joints["trunk_tip"] = -20.0 * env
        tilt_deg = 3.0 * env
    elif act == "bend_head_apologetic":
        # Genuine grounded remorse: slow droop downward with steady stillness
        env = _envelope(u, peak_start=0.22, peak_end=0.86)
        joints["head"] = 11.5 * env
        joints["left_ear"] = 11.0 * env
        joints["right_ear"] = 9.0 * env
        joints["trunk_base"] = 12.0 * env
        joints["trunk_mid"] = 14.0 * env
        joints["trunk_tip"] = 14.0 * env
        joints["tail"] = 8.0 * env
        body_dy = 4.0 * env
        tilt_deg = 2.0 * env
    elif act == "curious_lean_inspect":
        env = _envelope(u, peak_start=0.22, peak_end=0.82)
        joints["head"] = 6.5 * env
        joints["left_ear"] = -12.0 * env
        joints["trunk_base"] = 8.0 * env
        joints["trunk_mid"] = -8.0 * env
        tilt_deg = 2.2 * env
    elif act == "excited_celebrate":
        bounce = abs(math.sin(time_s * 5.8))
        env = _envelope(u, peak_start=0.15, peak_end=0.85)
        body_dy = -14.0 * bounce * env * scale
        joints["head"] = (-8.0 + bounce * 4.0) * env
        joints["left_ear"] = (-16.0 + bounce * 10.0) * env
        joints["trunk_base"] = (-24.0 - bounce * 6.0) * env
        joints["trunk_mid"] = (-18.0 + math.sin(time_s * 7.0) * 8.0) * env
        joints["trunk_tip"] = -20.0 * env
        joints["tail"] = math.sin(time_s * 9.0) * 14.0 * env
    else:  # listening_attentive
        # Calm breathing + occasional attentive nod beat only
        beat = math.exp(-((u - 0.62) / 0.14) ** 2)
        joints["head"] = 4.2 * beat
        if emotion == "sad":
            joints["head"] += 6.0
            joints["left_ear"] += 7.0
            joints["trunk_base"] += 8.0
        elif emotion == "happy":
            joints["left_ear"] -= 4.0

    return {
        "action": act,
        "joint_rotations": {k: round(v, 2) for k, v in joints.items()},
        "body_dx": round(body_dx, 2),
        "body_dy": round(body_dy, 2),
        "tilt_deg": round(tilt_deg, 2),
    }


def evaluate_chikki_acting(
    *,
    action: str,
    progress: float,
    time_s: float,
    emotion: str = "neutral",
    intensity: float = 0.7,
    is_speaking: bool = False,
) -> dict[str, Any]:
    """Compute grounded V2 pose & joint rotations for Chikki the Squirrel."""
    u = max(0.0, min(1.0, float(progress)))
    act = action if action in SUPPORTED_V2_ACTIONS["chikki_squirrel"] else "listening_attentive"
    scale = 0.65 + 0.45 * max(0.0, min(1.0, float(intensity)))
    breath = math.sin(time_s * 2.1) * 1.6
    joints: dict[str, float] = {
        "head": 0.0,
        "tail": breath * 2.0,
        "tail_tip": breath * 2.6,
        "left_foreleg": 0.0,
        "right_foreleg": 0.0,
        "left_paw": 0.0,
        "right_paw": 0.0,
        "left_hindleg": 0.0,
        "right_hindleg": 0.0,
        "left_ear": 0.0,
        "right_ear": 0.0,
    }
    body_dx = 0.0
    body_dy = 0.0
    tilt_deg = 0.0

    if act == "hop_and_walk":
        phase = time_s * 8.5
        hop = abs(math.sin(phase))
        settle = 1.0 - _ease_in_out(max(0.0, (u - 0.84) / 0.16))
        body_dy = -hop * 22.0 * settle
        joints["left_hindleg"] = math.sin(phase) * 18.0 * settle
        joints["right_hindleg"] = -math.sin(phase) * 18.0 * settle
        joints["left_foreleg"] = -14.0 * hop * settle
        joints["right_foreleg"] = -10.0 * hop * settle
        joints["tail"] = (-10.0 + hop * 14.0) * settle
        joints["tail_tip"] = (-12.0 + math.sin(phase) * 12.0) * settle
        tilt_deg = (math.cos(phase) * 3.5) * settle
    elif act == "point_discovery":
        # Brisk anticipation then lean forward pointing eagerly with left paw
        env = _envelope(u, peak_start=0.16, peak_end=0.88)
        wave = math.sin(time_s * 6.5) * 4.0 * env
        tilt_deg = 5.0 * env
        joints["head"] = (-6.0 + wave * 0.5) * env
        joints["left_foreleg"] = (-32.0 + wave) * env
        joints["left_paw"] = (-20.0 + wave) * env
        joints["right_foreleg"] = -10.0 * env
        joints["tail"] = -11.0 * env
        joints["tail_tip"] = (-14.0 + wave) * env
    elif act == "talking_lively":
        gesture = math.sin(time_s * 5.5) if is_speaking else math.sin(time_s * 2.2) * 0.3
        joints["head"] = (gesture * 6.5) * scale
        joints["left_foreleg"] = (-18.0 + gesture * 10.0) * scale
        joints["left_paw"] = (-10.0 + gesture * 12.0) * scale
        joints["right_foreleg"] = (-8.0 - gesture * 6.0) * scale
        joints["tail"] = (-6.0 + gesture * 6.0) * scale
        joints["tail_tip"] = (-8.0 + math.cos(time_s * 5.0) * 8.0) * scale
    elif act == "bend_and_pick_seed":
        # 0..0.18 small hop prep, 0.18..0.62 bend forward & grasp, 0.62..1.0 lift seed proudly
        if u < 0.18:
            crouch = _ease_in_out(u / 0.18)
            body_dy = 6.0 * crouch
            joints["head"] = -5.0 * crouch
            tilt_deg = -2.5 * crouch
        elif u < 0.62:
            reach = _envelope((u - 0.18) / 0.44, peak_start=0.3, peak_end=0.75)
            body_dy = 14.0 * reach
            tilt_deg = 10.0 * reach
            joints["head"] = 12.0 * reach
            joints["left_foreleg"] = 24.0 * reach
            joints["right_foreleg"] = 20.0 * reach
            joints["left_paw"] = 16.0 * reach
            joints["right_paw"] = 16.0 * reach
            joints["tail"] = -12.0 * reach
        else:
            lift = _ease_in_out((u - 0.62) / 0.38)
            joints["head"] = -6.0 * lift
            joints["left_foreleg"] = -20.0 * lift
            joints["left_paw"] = -16.0 * lift
            joints["tail"] = -6.0 * lift
    elif act == "plant_and_pat_soil":
        # Bend down over soil pile and gently pat-pat twice
        env = _envelope(u, peak_start=0.18, peak_end=0.84)
        pat = math.sin(max(0.0, (u - 0.25) / 0.55) * math.pi * 4.0) if 0.25 <= u <= 0.80 else 0.0
        body_dy = 12.0 * env
        tilt_deg = 9.0 * env
        joints["head"] = 11.0 * env
        joints["left_foreleg"] = (16.0 + pat * 10.0) * env
        joints["right_foreleg"] = (16.0 - pat * 8.0) * env
        joints["left_paw"] = (14.0 + pat * 12.0) * env
        joints["right_paw"] = (14.0 - pat * 10.0) * env
        joints["tail"] = -8.0 * env
    elif act == "scold_controlled_angry":
        # Child-friendly exasperated warning: quick defensive step + firm paw gesture + crisp head shake
        env = _envelope(u, peak_start=0.15, peak_end=0.85)
        shake = math.sin(time_s * 9.0) * 6.0 * env
        body_dy = -abs(math.sin(u * math.pi * 2.0)) * 5.0 * env
        tilt_deg = -4.0 * env
        joints["head"] = (-4.0 + shake) * scale
        joints["left_foreleg"] = -28.0 * env
        joints["left_paw"] = -24.0 * env
        joints["right_foreleg"] = 14.0 * env
        joints["tail"] = 10.0 * env
        joints["left_ear"] = -7.0 * env
        joints["right_ear"] = -7.0 * env
    elif act == "sad_worried_watch":
        env = _envelope(u, peak_start=0.20, peak_end=0.88)
        body_dy = 5.0 * env
        tilt_deg = 3.0 * env
        joints["head"] = 11.0 * env
        joints["left_ear"] = 10.0 * env
        joints["right_ear"] = 10.0 * env
        joints["left_foreleg"] = 12.0 * env
        joints["right_foreleg"] = 12.0 * env
        joints["tail"] = 14.0 * env
        joints["tail_tip"] = 16.0 * env
    elif act == "joyful_celebrate_hop":
        hop = abs(math.sin(time_s * 7.2))
        env = _envelope(u, peak_start=0.10, peak_end=0.90)
        body_dy = -34.0 * hop * env * scale
        joints["head"] = -10.0 * env
        joints["left_foreleg"] = (-38.0 + hop * 12.0) * env
        joints["right_foreleg"] = (-34.0 + hop * 12.0) * env
        joints["left_paw"] = -24.0 * env
        joints["right_paw"] = -24.0 * env
        joints["left_hindleg"] = 18.0 * hop * env
        joints["right_hindleg"] = 18.0 * hop * env
        joints["tail"] = (-12.0 + hop * 10.0) * env
        joints["tail_tip"] = (-16.0 + math.sin(time_s * 10.0) * 14.0) * env
    else:  # listening_attentive
        beat = math.exp(-((u - 0.60) / 0.13) ** 2)
        joints["head"] = 6.0 * beat
        if emotion == "sad":
            joints["head"] += 8.0
            joints["left_ear"] += 7.0
            joints["right_ear"] += 7.0
            joints["tail"] += 9.0
        elif emotion == "happy":
            joints["tail"] -= 5.0

    return {
        "action": act,
        "joint_rotations": {k: round(v, 2) for k, v in joints.items()},
        "body_dx": round(body_dx, 2),
        "body_dy": round(body_dy, 2),
        "tilt_deg": round(tilt_deg, 2),
    }


def evaluate_character_acting(
    character_id: str,
    *,
    action: str,
    progress: float,
    time_s: float,
    emotion: str = "neutral",
    intensity: float = 0.7,
    is_speaking: bool = False,
) -> dict[str, Any]:
    """Dispatch acting evaluation for Gajju or Chikki."""
    if character_id == "gajju_elephant":
        return evaluate_gajju_acting(
            action=action,
            progress=progress,
            time_s=time_s,
            emotion=emotion,
            intensity=intensity,
            is_speaking=is_speaking,
        )
    if character_id == "chikki_squirrel":
        return evaluate_chikki_acting(
            action=action,
            progress=progress,
            time_s=time_s,
            emotion=emotion,
            intensity=intensity,
            is_speaking=is_speaking,
        )
    return {"action": action, "joint_rotations": {}, "body_dx": 0.0, "body_dy": 0.0, "tilt_deg": 0.0}
