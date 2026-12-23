"""Deterministic animation state machine & smooth crossfade transitions."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from storytoon.automation.locomotion_profiles import LocomotionProfile, get_locomotion_profile
from storytoon.automation.movement_engine import _smoothstep, evaluate_walk_segment
from storytoon.character_orientation import normalize_facing

VALID_ANIMATION_STATES: tuple[str, ...] = (
    "idle",
    "walking",
    "turning",
    "talking",
    "listening",
    "reacting",
)


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(val)))


def _lerp(a: float, b: float, u: float) -> float:
    return float(a) + (float(b) - float(a)) * _clamp(u, 0.0, 1.0)


@dataclass
class StateSegment:
    """Single contiguous behavioral segment along a character's timeline track."""

    state: str
    start_s: float
    end_s: float
    x0: float
    x1: float
    y: float
    facing: str = "right"
    turn_from_facing: str | None = None
    target_facing: str | None = None
    emotion: str = "neutral"
    intensity: float = 0.72
    gesture: str = "default"
    look_target_x: float | None = None
    look_target_y: float | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.state not in VALID_ANIMATION_STATES:
            raise ValueError(
                f"Unsupported animation state {self.state!r}; expected one of {VALID_ANIMATION_STATES}"
            )
        if float(self.end_s) < float(self.start_s):
            raise ValueError(f"Segment end_s ({self.end_s}) < start_s ({self.start_s})")
        self.facing = normalize_facing(self.facing)
        if self.turn_from_facing:
            self.turn_from_facing = normalize_facing(self.turn_from_facing)
        if self.target_facing:
            self.target_facing = normalize_facing(self.target_facing)


def _neutral_joints(profile: LocomotionProfile) -> dict[str, float]:
    return {k: 0.0 for k in profile.rotation_limits}


def _evaluate_non_walk_state(
    *,
    profile: LocomotionProfile,
    seg: StateSegment,
    t_local_s: float,
    time_s: float,
    char_seed: float,
) -> dict[str, Any]:
    """Evaluate idle, turning, talking, listening, or reacting pose cleanly without snaps."""
    dur = max(1e-5, float(seg.end_s) - float(seg.start_s))
    u = _clamp(t_local_s / dur, 0.0, 1.0)
    joints = _neutral_joints(profile)
    body_dx = 0.0
    body_dy = 0.0
    tilt_deg = 0.0
    scale_x_mult = 1.0
    facing = seg.facing
    cid = profile.character_id
    scale = 0.65 + 0.35 * _clamp(seg.intensity, 0.0, 1.0)
    breath = math.sin(time_s * 1.6 + char_seed)

    if seg.state == "idle":
        if cid == "gajju_elephant":
            joints["head"] = round(breath * 1.4, 2)
            joints["left_ear"] = round(-3.0 + breath * 2.2, 2)
            joints["right_ear"] = round(2.5 - breath * 1.8, 2)
            joints["trunk_base"] = round(breath * 2.4, 2)
            joints["trunk_mid"] = round(3.0 + math.sin(time_s * 1.6 + char_seed - 0.5) * 2.5, 2)
            joints["trunk_tip"] = round(4.0 + math.sin(time_s * 1.6 + char_seed - 0.9) * 3.0, 2)
            joints["tail"] = round(math.sin(time_s * 2.1 + char_seed) * 4.5, 2)
        elif cid == "chikki_squirrel":
            joints["head"] = round(breath * 2.0, 2)
            joints["tail"] = round(-5.0 + breath * 3.5, 2)
            joints["tail_tip"] = round(-6.0 + math.sin(time_s * 2.4 + char_seed) * 5.0, 2)
            joints["left_ear"] = round(breath * 2.2, 2)
            joints["right_ear"] = round(-breath * 1.8, 2)
        elif cid == "meenu_deer":
            joints["neck"] = round(breath * 1.2, 2)
            joints["head"] = round(breath * 1.8, 2)
            joints["left_ear"] = round(-2.0 + math.sin(time_s * 2.2 + char_seed) * 3.2, 2)
            joints["right_ear"] = round(2.0 - math.sin(time_s * 2.2 + char_seed) * 2.6, 2)
            joints["tail"] = round(math.sin(time_s * 2.6 + char_seed) * 5.0, 2)
        else:  # koko_monkey
            joints["head"] = round(breath * 1.8, 2)
            joints["tail"] = round(-4.0 + math.sin(time_s * 2.0 + char_seed) * 5.0, 2)
            joints["tail_tip"] = round(math.sin(time_s * 2.5 + char_seed) * 7.0, 2)
            joints["left_foreleg"] = -5.0
            joints["right_foreleg"] = -4.0

    elif seg.state == "turning":
        # Smooth lateral foreshortening across midpoint so facing reversal feels fluid
        from_f = seg.turn_from_facing or ("left" if seg.facing == "right" else "right")
        to_f = seg.target_facing or seg.facing
        if from_f != to_f:
            if u < 0.5:
                facing = from_f
                scale_x_mult = max(0.32, 1.0 - 0.68 * _smoothstep(u / 0.5))
            else:
                facing = to_f
                scale_x_mult = max(0.32, 0.32 + 0.68 * _smoothstep((u - 0.5) / 0.5))
        head_lead = math.sin(u * math.pi) * 10.0
        joints["head"] = round(head_lead, 2)
        body_dy = round(-math.sin(u * math.pi) * 2.5, 2)
        if cid == "gajju_elephant":
            joints["trunk_base"] = round(math.sin(u * math.pi) * -6.0, 2)
            joints["front_left_leg"] = round(math.sin(u * math.pi) * 6.0, 2)
            joints["back_right_leg"] = round(math.sin(u * math.pi) * -5.0, 2)
        elif cid == "meenu_deer":
            joints["neck"] = round(math.sin(u * math.pi) * 3.5, 2)
            joints["left_ear"] = round(math.sin(u * math.pi) * 5.5, 2)
            joints["right_ear"] = round(math.sin(u * math.pi) * -4.5, 2)
            joints["tail"] = round(math.sin(u * math.pi) * 7.5, 2)
            joints["front_left_leg"] = round(math.sin(u * math.pi) * 7.0, 2)
            joints["back_right_leg"] = round(math.sin(u * math.pi) * -6.0, 2)
        else:
            joints["tail"] = round(math.sin(u * math.pi) * 9.0, 2)
            joints["left_hindleg"] = round(math.sin(u * math.pi) * 6.0, 2)

    elif seg.state == "talking":
        exe_act = str(seg.extra.get("executable_action") or "").lower()
        gst = str(seg.gesture or "default").lower()
        freq_mult = 0.65 if gst == "calm" else (1.15 if gst == "happy_nod" else 1.0)
        cadence = math.sin(time_s * 4.8 * freq_mult + char_seed) * scale
        emphasis = math.sin(time_s * 2.6 * freq_mult + char_seed * 0.5) * scale
        if cid == "gajju_elephant":
            trunk_boost = 1.45 if exe_act == "trunk_movement" else (0.75 if gst == "calm" else 1.0)
            nod_bias = 2.0 if gst == "warm" else (-3.0 if gst == "sad_slump" else 0.0)
            joints["head"] = round(nod_bias + 3.0 * emphasis, 2)
            joints["left_ear"] = round(-4.5 + cadence * 4.5, 2)
            joints["right_ear"] = round(3.5 - cadence * 3.8, 2)
            joints["trunk_base"] = round(-8.0 * scale * trunk_boost + cadence * 8.5 * trunk_boost, 2)
            joints["trunk_mid"] = round(6.0 + emphasis * 7.0 * trunk_boost, 2)
            joints["trunk_tip"] = round(8.0 - cadence * 8.5 * trunk_boost, 2)
            joints["tail"] = round(math.sin(time_s * 2.2) * 4.0, 2)
            body_dy = round(-abs(emphasis) * (2.4 if gst == "happy_nod" else 1.6), 2)
        elif cid == "chikki_squirrel":
            paw_boost = 1.35 if exe_act == "paw_gestures" else (0.72 if gst == "calm" else 1.0)
            tail_boost = 1.5 if exe_act == "tail_movement" else 1.0
            joints["head"] = round((-2.0 if gst == "warm" else 0.0) + cadence * 5.2, 2)
            joints["left_foreleg"] = round(-16.0 * scale * paw_boost + cadence * 9.5 * paw_boost, 2)
            joints["left_paw"] = round(-12.0 * scale * paw_boost + cadence * 10.0 * paw_boost, 2)
            joints["right_foreleg"] = round(-8.0 * scale * paw_boost - emphasis * 5.5 * paw_boost, 2)
            joints["right_paw"] = round(-6.0 - emphasis * 5.0 * paw_boost, 2)
            joints["tail"] = round(-7.0 + cadence * 6.5 * tail_boost, 2)
            joints["tail_tip"] = round(-9.0 + math.cos(time_s * 4.5) * 8.5 * tail_boost, 2)
            joints["left_ear"] = round(cadence * 3.2, 2)
            body_dy = round(-abs(cadence) * 1.4, 2)
        elif cid == "meenu_deer":
            nod_bias = -2.0 if gst == "warm" else (3.5 if gst == "sad_slump" else 0.0)
            joints["neck"] = round(nod_bias * 0.4 + 2.2 * emphasis, 2)
            joints["head"] = round(nod_bias + 3.6 * cadence, 2)
            joints["left_ear"] = round(-2.5 + cadence * 4.5, 2)
            joints["right_ear"] = round(2.5 - cadence * 3.8, 2)
            joints["tail"] = round(math.sin(time_s * 3.0 + char_seed) * 5.5, 2)
            body_dy = round(-abs(emphasis) * (2.0 if gst == "happy_nod" else 1.3), 2)
        else:  # koko_monkey
            paw_boost = 1.35 if exe_act == "paw_gestures" else (0.72 if gst == "calm" else 1.0)
            joints["head"] = round((4.5 if gst == "sad_slump" else 0.0) + cadence * 5.5, 2)
            joints["left_foreleg"] = round(-20.0 * scale * paw_boost + cadence * 11.0 * paw_boost, 2)
            joints["left_paw"] = round(-10.0 + cadence * 9.0 * paw_boost, 2)
            joints["right_foreleg"] = round(-12.0 * scale * paw_boost - emphasis * 7.5 * paw_boost, 2)
            joints["right_paw"] = round(-6.0 - emphasis * 6.0 * paw_boost, 2)
            joints["tail"] = round(-8.0 + cadence * 6.5, 2)
            joints["tail_tip"] = round(math.cos(time_s * 4.0) * 9.5, 2)
            body_dy = round(-abs(cadence) * (2.2 if gst == "happy_nod" else 1.5), 2)

    elif seg.state == "listening":
        # Natural staggered nod & micro weight settle — avoids frozen statues
        nod_env = math.sin(time_s * 2.2 + char_seed * 1.7)
        nod_pulse = max(0.0, math.sin(u * math.pi * 2.0 + char_seed)) * 3.5
        joints["head"] = round(2.0 + nod_env * 2.4 + nod_pulse, 2)
        if cid == "gajju_elephant":
            joints["left_ear"] = round(-3.5 + nod_env * 3.0, 2)
            joints["right_ear"] = round(2.5 - nod_env * 2.4, 2)
            joints["trunk_base"] = round(nod_env * 2.8, 2)
            joints["trunk_mid"] = round(4.0 + nod_env * 2.2, 2)
            joints["tail"] = round(math.sin(time_s * 1.9 + char_seed) * 3.5, 2)
        elif cid == "chikki_squirrel":
            joints["left_foreleg"] = round(-8.0 + nod_env * 2.0, 2)
            joints["right_foreleg"] = round(-6.0 - nod_env * 1.8, 2)
            joints["tail"] = round(-6.0 + nod_env * 4.5, 2)
            joints["tail_tip"] = round(-8.0 + math.cos(time_s * 2.4 + char_seed) * 5.0, 2)
            joints["left_ear"] = round(3.0 + nod_env * 2.5, 2)
        elif cid == "meenu_deer":
            joints["neck"] = round(1.0 + nod_env * 1.4, 2)
            joints["left_ear"] = round(-2.0 + nod_env * 3.5, 2)
            joints["right_ear"] = round(2.0 - nod_env * 2.8, 2)
            joints["tail"] = round(math.sin(time_s * 2.3 + char_seed) * 4.5, 2)
        else:  # koko_monkey
            joints["left_foreleg"] = round(-7.0 + nod_env * 2.5, 2)
            joints["right_foreleg"] = round(-5.0 - nod_env * 2.0, 2)
            joints["tail"] = round(-6.0 + nod_env * 5.0, 2)
            joints["tail_tip"] = round(math.sin(time_s * 2.3 + char_seed) * 6.0, 2)

    elif seg.state == "reacting":
        exe_act = str(seg.extra.get("executable_action") or "").lower()
        react_env = math.sin(u * math.pi)
        wiggle = math.sin(time_s * 6.0 + char_seed) * react_env
        if seg.gesture == "sad_slump" or seg.emotion == "sad":
            joints["head"] = round(9.0 * react_env, 2)
            tilt_deg = round(-2.2 * react_env, 2)
            if cid == "gajju_elephant":
                joints["trunk_base"] = round(10.0 * react_env, 2)
                joints["trunk_mid"] = round(8.0 * react_env, 2)
                joints["left_ear"] = round(6.0 * react_env, 2)
            elif cid == "meenu_deer":
                joints["neck"] = round(4.5 * react_env, 2)
                joints["left_ear"] = round(5.5 * react_env, 2)
                joints["right_ear"] = round(-5.5 * react_env, 2)
                joints["tail"] = round(4.0 * react_env, 2)
            else:
                joints["left_foreleg"] = round(8.0 * react_env, 2)
                joints["tail"] = round(10.0 * react_env, 2)
        elif exe_act == "tail_movement":
            joints["head"] = round(-4.0 * react_env + wiggle * 2.5, 2)
            joints["tail"] = round(-12.0 * react_env + math.sin(time_s * 5.2 + char_seed) * 14.0, 2)
            if cid != "meenu_deer":
                joints["tail_tip"] = round(math.cos(time_s * 5.8 + char_seed) * 18.0, 2)
                joints["left_foreleg"] = round(-10.0 * react_env, 2)
            else:
                joints["left_ear"] = round(wiggle * 5.0, 2)
                joints["right_ear"] = round(-wiggle * 4.5, 2)
        elif seg.gesture == "happy_nod" or seg.emotion in ("happy", "excited"):
            joints["head"] = round(-5.0 * react_env + wiggle * 3.5, 2)
            body_dy = round(-abs(math.sin(u * math.pi * 2.0)) * 5.5, 2)
            if cid == "gajju_elephant":
                joints["trunk_base"] = round(-14.0 * react_env, 2)
                joints["trunk_mid"] = round(-10.0 * react_env, 2)
                joints["left_ear"] = round(-10.0 * react_env + wiggle * 4.0, 2)
            elif cid == "meenu_deer":
                joints["neck"] = round(-3.5 * react_env, 2)
                joints["left_ear"] = round(-8.0 * react_env + wiggle * 4.5, 2)
                joints["right_ear"] = round(8.0 * react_env - wiggle * 4.0, 2)
                joints["tail"] = round(-10.0 * react_env + wiggle * 6.5, 2)
            else:
                joints["left_foreleg"] = round(-20.0 * react_env, 2)
                joints["right_foreleg"] = round(-16.0 * react_env, 2)
                joints["tail"] = round(-10.0 * react_env + wiggle * 5.0, 2)
        else:  # curious / surprised / gentle lean
            joints["head"] = round(6.5 * react_env + wiggle * 2.0, 2)
            tilt_deg = round(2.5 * react_env, 2)
            if cid == "gajju_elephant":
                joints["trunk_base"] = round(-6.0 * react_env, 2)
                joints["left_ear"] = round(-8.0 * react_env, 2)
            elif cid == "meenu_deer":
                joints["neck"] = round(3.0 * react_env, 2)
                joints["left_ear"] = round(-7.0 * react_env, 2)
                joints["right_ear"] = round(7.0 * react_env, 2)
                joints["tail"] = round(-6.0 * react_env, 2)
            else:
                joints["left_foreleg"] = round(-12.0 * react_env, 2)
                joints["tail"] = round(-8.0 * react_env, 2)

    clamped = {k: round(profile.clamp_joint(k, v), 2) for k, v in joints.items()}
    return {
        "x": round(_lerp(seg.x0, seg.x1, u), 2),
        "y": round(float(seg.y), 2),
        "facing": facing,
        "scale_x_mult": round(scale_x_mult, 4),
        "body_dx": round(body_dx, 2),
        "body_dy": round(min(0.0, body_dy), 2),
        "tilt_deg": round(tilt_deg, 2),
        "joint_rotations": clamped,
        "velocity_px_per_sec": 0.0,
        "estimated_foot_slide_px": 0.0,
        "stride_phase_rad": 0.0,
    }


def _evaluate_segment(
    *,
    profile: LocomotionProfile,
    seg: StateSegment,
    time_s: float,
    scale: float,
    char_seed: float,
) -> dict[str, Any]:
    t_local = _clamp(time_s - seg.start_s, 0.0, max(1e-5, seg.end_s - seg.start_s))
    if seg.state == "walking":
        dur = max(1e-5, seg.end_s - seg.start_s)
        ws = evaluate_walk_segment(
            character_id=profile.character_id,
            x0=seg.x0,
            x1=seg.x1,
            y=seg.y,
            duration_s=dur,
            t_local_s=t_local,
            scale=scale,
            explicit_facing=seg.facing if seg.facing else None,
            time_s=time_s,
        )
        return {
            "x": ws.x,
            "y": ws.y,
            "facing": ws.facing,
            "scale_x_mult": 1.0,
            "body_dx": ws.body_dx,
            "body_dy": ws.body_dy,
            "tilt_deg": ws.tilt_deg,
            "joint_rotations": ws.joint_rotations,
            "velocity_px_per_sec": ws.velocity_px_per_sec,
            "estimated_foot_slide_px": ws.estimated_foot_slide_px,
            "stride_phase_rad": ws.stride_phase_rad,
        }
    return _evaluate_non_walk_state(
        profile=profile,
        seg=seg,
        t_local_s=t_local,
        time_s=time_s,
        char_seed=char_seed,
    )


def blend_poses(pose_a: dict[str, Any], pose_b: dict[str, Any], alpha: float) -> dict[str, Any]:
    """Smooth Hermitian crossfade between two evaluated character poses."""
    u = _smoothstep(alpha)
    joints_a = pose_a.get("joint_rotations", {})
    joints_b = pose_b.get("joint_rotations", {})
    all_keys = sorted(set(joints_a.keys()) | set(joints_b.keys()))
    blended_joints = {
        k: round(_lerp(joints_a.get(k, 0.0), joints_b.get(k, 0.0), u), 2)
        for k in all_keys
    }
    return {
        "x": round(_lerp(pose_a["x"], pose_b["x"], u), 2),
        "y": round(_lerp(pose_a["y"], pose_b["y"], u), 2),
        "facing": pose_b["facing"] if u >= 0.5 else pose_a["facing"],
        "scale_x_mult": round(_lerp(pose_a.get("scale_x_mult", 1.0), pose_b.get("scale_x_mult", 1.0), u), 4),
        "body_dx": round(_lerp(pose_a["body_dx"], pose_b["body_dx"], u), 2),
        "body_dy": round(min(0.0, _lerp(pose_a["body_dy"], pose_b["body_dy"], u)), 2),
        "tilt_deg": round(_lerp(pose_a["tilt_deg"], pose_b["tilt_deg"], u), 2),
        "joint_rotations": blended_joints,
        "velocity_px_per_sec": round(_lerp(pose_a.get("velocity_px_per_sec", 0.0), pose_b.get("velocity_px_per_sec", 0.0), u), 2),
        "estimated_foot_slide_px": max(pose_a.get("estimated_foot_slide_px", 0.0), pose_b.get("estimated_foot_slide_px", 0.0)),
        "stride_phase_rad": pose_b.get("stride_phase_rad", 0.0) if u >= 0.5 else pose_a.get("stride_phase_rad", 0.0),
    }


def evaluate_character_track(
    *,
    character_id: str,
    segments: list[StateSegment],
    time_s: float,
    scale: float | None = None,
    transition_duration_s: float = 0.24,
) -> dict[str, Any]:
    """Deterministically evaluate a multi-state character track with smooth boundary crossfading."""
    if not segments:
        raise ValueError("StateSegment list must not be empty.")
    profile = get_locomotion_profile(character_id)
    eff_scale = float(profile.default_scale if scale is None else scale)
    seed_map = {"gajju_elephant": 0.7, "chikki_squirrel": 2.3, "koko_monkey": 4.1, "meenu_deer": 3.1}
    char_seed = seed_map.get(character_id, 1.3)

    t = float(time_s)
    idx = 0
    for i, s in enumerate(segments):
        if s.start_s <= t <= s.end_s:
            idx = i
            break
        if t > s.end_s:
            idx = i

    cur = segments[idx]
    pose = _evaluate_segment(profile=profile, seg=cur, time_s=t, scale=eff_scale, char_seed=char_seed)
    state_label = cur.state

    # Crossfade cleanly from previous segment across transition_duration_s at segment entry
    if idx > 0 and transition_duration_s > 0.0:
        dt_in = t - cur.start_s
        if 0.0 <= dt_in < transition_duration_s and (cur.end_s - cur.start_s) >= transition_duration_s:
            prev = segments[idx - 1]
            # Clamp previous segment at its end so we blend smoothly out of its settled posture
            prev_pose = _evaluate_segment(
                profile=profile,
                seg=prev,
                time_s=prev.end_s,
                scale=eff_scale,
                char_seed=char_seed,
            )
            alpha = dt_in / transition_duration_s
            pose = blend_poses(prev_pose, pose, alpha)

    return {
        "character_id": character_id,
        "state": state_label,
        "emotion": cur.emotion,
        "scale": eff_scale,
        **pose,
    }
