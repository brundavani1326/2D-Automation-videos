"""Generic stride-locked movement & character-specific walking engine."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from storytoon.automation.locomotion_profiles import LocomotionProfile, get_locomotion_profile
from storytoon.character_orientation import normalize_facing


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(val)))


def _smoothstep(u: float) -> float:
    u = _clamp(u, 0.0, 1.0)
    return u * u * (3.0 - 2.0 * u)


@dataclass(frozen=True)
class WalkSample:
    """Single evaluated sample along a stride-locked horizontal walk."""

    x: float
    y: float
    facing: str
    velocity_px_per_sec: float
    traveled_px: float
    stride_phase_rad: float
    stride_cycle_count: int
    body_dx: float
    body_dy: float
    tilt_deg: float
    joint_rotations: dict[str, float]
    estimated_foot_slide_px: float
    is_moving: bool


def integrate_smooth_travel(
    *,
    x0: float,
    x1: float,
    duration_s: float,
    t_local_s: float,
    accel_fraction: float = 0.16,
    decel_fraction: float = 0.18,
) -> tuple[float, float, float]:
    """Return (x, vx, progress_u) using trapezoidal cosine-smoothed acceleration & deceleration."""
    dur = max(1e-5, float(duration_s))
    t = _clamp(t_local_s, 0.0, dur)
    dist = float(x1) - float(x0)
    if abs(dist) < 1e-6:
        return float(x0), 0.0, _clamp(t / dur, 0.0, 1.0)

    a_frac = _clamp(accel_fraction, 0.05, 0.45)
    d_frac = _clamp(decel_fraction, 0.05, 0.45)
    # Analytical integral of raised-cosine ramp + flat cruise + raised-cosine stop
    # v_norm(u) = 0.5*(1 - cos(pi * u / a_frac)) on [0, a_frac] -> integral = 0.5 * a_frac
    # v_norm(u) = 1.0 on [a_frac, 1 - d_frac] -> integral = 1 - a_frac - d_frac
    # v_norm(u) = 0.5*(1 + cos(pi * (u - (1 - d_frac)) / d_frac)) on [1 - d_frac, 1] -> integral = 0.5 * d_frac
    total_norm_area = 1.0 - 0.5 * (a_frac + d_frac)
    v_peak = dist / (dur * total_norm_area)

    u = t / dur
    if u <= a_frac:
        theta = math.pi * u / a_frac
        area = 0.5 * a_frac * (u / a_frac - math.sin(theta) / math.pi)
        v_inst = v_peak * 0.5 * (1.0 - math.cos(theta))
    elif u <= 1.0 - d_frac:
        area = 0.5 * a_frac + (u - a_frac)
        v_inst = v_peak
    else:
        w = (u - (1.0 - d_frac)) / d_frac
        theta = math.pi * w
        area = 0.5 * a_frac + (1.0 - a_frac - d_frac) + 0.5 * d_frac * (w + math.sin(theta) / math.pi)
        v_inst = v_peak * 0.5 * (1.0 + math.cos(theta))

    frac = _clamp(area / total_norm_area, 0.0, 1.0)
    x = float(x0) + dist * frac
    return x, v_inst, frac


def compute_stride_locked_phase(
    *,
    traveled_px: float,
    total_distance_px: float,
    nominal_world_stride_px: float,
) -> tuple[float, float, int]:
    """Map traveled distance deterministically to an exact integer-cycle stride phase (start=0, end=2*pi*N).

    Adjusts stride length modestly toward the nearest integer number of complete strides so that
    characters always begin and finish upright with planted neutral feet while keeping swing ratio exact.
    """
    dist = abs(float(total_distance_px))
    if dist < 2.0:
        return 0.0, nominal_world_stride_px, 0
    raw_cycles = dist / max(20.0, float(nominal_world_stride_px))
    n_cycles = max(1, int(round(raw_cycles)))
    effective_stride = dist / n_cycles
    frac = _clamp(abs(float(traveled_px)) / dist, 0.0, 1.0)
    phase = frac * n_cycles * 2.0 * math.pi
    return phase, effective_stride, n_cycles


def _safe_swing_scale(nominal_world_stride: float, effective_stride: float) -> float:
    if nominal_world_stride <= 1e-6:
        return 1.0
    return _clamp(effective_stride / nominal_world_stride, 0.65, 1.35)


def eval_gajju_walk(
    *,
    profile: LocomotionProfile,
    phase: float,
    speed_ratio: float,
    swing_scale: float,
    facing: str,
    time_s: float,
) -> tuple[dict[str, float], float, float, float]:
    """Evaluate sturdy 4-legged quadruped diagonal walk for Gajju the Elephant."""
    env = _smoothstep(_clamp(speed_ratio / 0.28, 0.0, 1.0))
    amp = profile.leg_swing_deg * swing_scale * env
    # Diagonal gait pairs: (FL + BR) in phase, (FR + BL) opposite phase
    s1 = math.sin(phase)
    s2 = math.sin(phase + math.pi)
    c1 = math.cos(phase)

    # Note: In local SVG (+X right), positive rotation clockwise sweeps foot backward (-X)!
    # Forward-moving stance phase uses +sin(phase), producing foot motion synced to +dx travel.
    fl = profile.clamp_joint("front_left_leg", s1 * amp)
    br = profile.clamp_joint("back_right_leg", s1 * amp * 0.92)
    fr = profile.clamp_joint("front_right_leg", s2 * amp)
    bl = profile.clamp_joint("back_left_leg", s2 * amp * 0.92)

    step_lift = -abs(s1) * profile.step_height_px * env
    # Gentle weight-shift forward lean while striding, settling cleanly to 0 at halt
    tilt = profile.body_lean_deg * env * (0.65 + 0.35 * c1)

    head_nod = profile.clamp_joint("head", c1 * 2.6 * env)
    trunk_b = profile.clamp_joint("trunk_base", -4.0 * env + math.sin(phase - 0.55) * 6.5 * env)
    trunk_m = profile.clamp_joint("trunk_mid", 5.0 * env + math.cos(phase - 0.45) * 6.0 * env)
    trunk_t = profile.clamp_joint("trunk_tip", math.sin(phase - 0.9) * 8.0 * env)
    l_ear = profile.clamp_joint("left_ear", -4.0 * env + math.sin(phase) * 5.5 * env)
    r_ear = profile.clamp_joint("right_ear", 3.5 * env - math.sin(phase) * 4.5 * env)
    tail = profile.clamp_joint("tail", math.sin(phase * 1.0 + 0.4) * profile.tail_sway_deg * env + math.sin(time_s * 1.6) * 2.0)

    joints = {
        "head": round(head_nod, 2),
        "left_ear": round(l_ear, 2),
        "right_ear": round(r_ear, 2),
        "trunk_base": round(trunk_b, 2),
        "trunk_mid": round(trunk_m, 2),
        "trunk_tip": round(trunk_t, 2),
        "tail": round(tail, 2),
        "front_left_leg": round(fl, 2),
        "front_right_leg": round(fr, 2),
        "back_left_leg": round(bl, 2),
        "back_right_leg": round(br, 2),
    }
    return joints, 0.0, round(step_lift, 2), round(tilt, 2)


def eval_chikki_walk(
    *,
    profile: LocomotionProfile,
    phase: float,
    speed_ratio: float,
    swing_scale: float,
    facing: str,
    time_s: float,
) -> tuple[dict[str, float], float, float, float]:
    """Evaluate nimble grounded short steps (no high floating jumps) for Chikki the Squirrel."""
    env = _smoothstep(_clamp(speed_ratio / 0.25, 0.0, 1.0))
    leg_amp = profile.leg_swing_deg * swing_scale * env
    arm_amp = profile.arm_swing_deg * swing_scale * env

    s_left = math.sin(phase)
    s_right = math.sin(phase + math.pi)
    l_hind = profile.clamp_joint("left_hindleg", s_left * leg_amp)
    r_hind = profile.clamp_joint("right_hindleg", s_right * leg_amp)

    # Opposing arms keep squirrel chest naturally poised without continuous big hopping
    l_fore = profile.clamp_joint("left_foreleg", -6.0 * env + s_right * arm_amp)
    r_fore = profile.clamp_joint("right_foreleg", -4.0 * env + s_left * arm_amp)
    l_paw = profile.clamp_joint("left_paw", -5.0 * env + math.cos(phase) * 6.0 * env)
    r_paw = profile.clamp_joint("right_paw", -5.0 * env - math.cos(phase) * 6.0 * env)

    # Strictly grounded small step lift ([-4.0, 0.0] px, never high hop!)
    step_lift = -abs(s_left) * profile.step_height_px * env
    tilt = profile.body_lean_deg * env + math.cos(phase) * 1.4 * env

    head = profile.clamp_joint("head", -2.5 * env + math.cos(phase) * 2.5 * env)
    tail = profile.clamp_joint("tail", -6.0 * env + math.sin(phase - 0.5) * profile.tail_sway_deg * env)
    tail_tip = profile.clamp_joint("tail_tip", -7.0 * env + math.sin(phase - 1.1) * (profile.tail_sway_deg + 3.0) * env)
    l_ear = profile.clamp_joint("left_ear", math.sin(phase) * 2.8 * env)
    r_ear = profile.clamp_joint("right_ear", -math.sin(phase) * 2.4 * env)

    joints = {
        "head": round(head, 2),
        "tail": round(tail, 2),
        "tail_tip": round(tail_tip, 2),
        "left_foreleg": round(l_fore, 2),
        "right_foreleg": round(r_fore, 2),
        "left_paw": round(l_paw, 2),
        "right_paw": round(r_paw, 2),
        "left_hindleg": round(l_hind, 2),
        "right_hindleg": round(r_hind, 2),
        "left_ear": round(l_ear, 2),
        "right_ear": round(r_ear, 2),
    }
    return joints, 0.0, round(step_lift, 2), round(tilt, 2)


def eval_koko_walk(
    *,
    profile: LocomotionProfile,
    phase: float,
    speed_ratio: float,
    swing_scale: float,
    facing: str,
    time_s: float,
) -> tuple[dict[str, float], float, float, float]:
    """Evaluate dedicated alternating bipedal walk + coordinated arm/tail balance for Koko the Monkey."""
    env = _smoothstep(_clamp(speed_ratio / 0.26, 0.0, 1.0))
    leg_amp = profile.leg_swing_deg * swing_scale * env
    arm_amp = profile.arm_swing_deg * swing_scale * env

    s_left = math.sin(phase)
    s_right = math.sin(phase + math.pi)
    l_hind = profile.clamp_joint("left_hindleg", s_left * leg_amp)
    r_hind = profile.clamp_joint("right_hindleg", s_right * leg_amp)

    # Cross-coordinated arm swing: right arm swings forward with left leg
    l_fore = profile.clamp_joint("left_foreleg", -6.0 * env + s_right * arm_amp)
    r_fore = profile.clamp_joint("right_foreleg", -6.0 * env + s_left * arm_amp)
    l_paw = profile.clamp_joint("left_paw", math.cos(phase + math.pi) * 8.0 * env)
    r_paw = profile.clamp_joint("right_paw", math.cos(phase) * 8.0 * env)

    # Crisp bouncy step lift strictly >= ground plane (body_dy <= 0.0)
    step_lift = -abs(s_left) * profile.step_height_px * env
    tilt = profile.body_lean_deg * env + math.cos(phase) * 1.6 * env

    head = profile.clamp_joint("head", -2.0 * env + math.sin(phase * 2.0) * 1.8 * env)
    tail = profile.clamp_joint("tail", -8.0 * env + math.sin(phase - 0.45) * profile.tail_sway_deg * env)
    tail_tip = profile.clamp_joint("tail_tip", math.sin(phase - 1.05) * (profile.tail_sway_deg + 4.0) * env)
    l_ear = profile.clamp_joint("left_ear", math.sin(phase) * 2.5 * env)
    r_ear = profile.clamp_joint("right_ear", -math.sin(phase) * 2.5 * env)

    joints = {
        "head": round(head, 2),
        "tail": round(tail, 2),
        "tail_tip": round(tail_tip, 2),
        "left_foreleg": round(l_fore, 2),
        "right_foreleg": round(r_fore, 2),
        "left_paw": round(l_paw, 2),
        "right_paw": round(r_paw, 2),
        "left_hindleg": round(l_hind, 2),
        "right_hindleg": round(r_hind, 2),
        "left_ear": round(l_ear, 2),
        "right_ear": round(r_ear, 2),
    }
    return joints, 0.0, round(step_lift, 2), round(tilt, 2)


def eval_deer_walk(
    *,
    profile: LocomotionProfile,
    phase: float,
    speed_ratio: float,
    swing_scale: float,
    facing: str,
    time_s: float,
) -> tuple[dict[str, float], float, float, float]:
    """Evaluate graceful trunkless 4-legged diagonal deer walk with ground-locked hooves."""
    env = _smoothstep(_clamp(speed_ratio / 0.25, 0.0, 1.0))
    amp = profile.leg_swing_deg * swing_scale * env
    # Diagonal deer trot-walk: (front_left + back_right) alternating cleanly with (front_right + back_left)
    s1 = math.sin(phase)
    s2 = math.sin(phase + math.pi)
    c1 = math.cos(phase)

    fl = profile.clamp_joint("front_left_leg", s1 * amp)
    br = profile.clamp_joint("back_right_leg", s1 * amp * 0.94)
    fr = profile.clamp_joint("front_right_leg", s2 * amp)
    bl = profile.clamp_joint("back_left_leg", s2 * amp * 0.94)

    # Double-frequency gentle hoof-transfer lift (never drops below y=0 ground plane)
    step_lift = -abs(s1) * profile.step_height_px * env
    tilt = profile.body_lean_deg * env * (0.65 + 0.35 * c1)

    neck = profile.clamp_joint("neck", -1.5 * env + c1 * 2.2 * env)
    head = profile.clamp_joint("head", c1 * 2.4 * env + math.sin(time_s * 2.0) * 1.0)
    l_ear = profile.clamp_joint("left_ear", -2.5 * env + math.sin(phase) * 4.5 * env)
    r_ear = profile.clamp_joint("right_ear", 2.5 * env - math.sin(phase) * 3.8 * env)
    tail = profile.clamp_joint("tail", math.sin(phase * 1.0 + 0.3) * profile.tail_sway_deg * env + math.sin(time_s * 2.2) * 2.5)

    joints = {
        "neck": round(neck, 2),
        "head": round(head, 2),
        "left_ear": round(l_ear, 2),
        "right_ear": round(r_ear, 2),
        "tail": round(tail, 2),
        "front_left_leg": round(fl, 2),
        "front_right_leg": round(fr, 2),
        "back_left_leg": round(bl, 2),
        "back_right_leg": round(br, 2),
    }
    return joints, 0.0, round(step_lift, 2), round(tilt, 2)


_WALK_EVALUATORS = {
    "gajju_elephant": eval_gajju_walk,
    "chikki_squirrel": eval_chikki_walk,
    "koko_monkey": eval_koko_walk,
    "meenu_deer": eval_deer_walk,
}


def evaluate_walk_segment(
    *,
    character_id: str,
    x0: float,
    x1: float,
    y: float,
    duration_s: float,
    t_local_s: float,
    scale: float | None = None,
    explicit_facing: str | None = None,
    time_s: float | None = None,
) -> WalkSample:
    """Evaluate a complete stride-locked walking segment sample with start/stop damping and zero foot slip."""
    profile = get_locomotion_profile(character_id)
    eff_scale = float(profile.default_scale if scale is None else scale)
    dist = float(x1) - float(x0)

    if explicit_facing:
        facing = normalize_facing(explicit_facing)
    elif dist < -1.0:
        facing = "left"
    else:
        facing = "right"

    x, v_inst, _ = integrate_smooth_travel(
        x0=x0,
        x1=x1,
        duration_s=duration_s,
        t_local_s=t_local_s,
        accel_fraction=profile.accel_fraction,
        decel_fraction=profile.decel_fraction,
    )
    traveled = abs(x - float(x0))
    nom_stride = profile.world_stride_px(eff_scale)
    phase, eff_stride, n_cycles = compute_stride_locked_phase(
        traveled_px=traveled,
        total_distance_px=abs(dist),
        nominal_world_stride_px=nom_stride,
    )
    swing_scale = _safe_swing_scale(nom_stride, eff_stride)
    speed_ratio = abs(v_inst) / max(1.0, profile.speed_px_per_sec)

    fn = _WALK_EVALUATORS[character_id]
    eval_t = float(t_local_s if time_s is None else time_s)
    joints, bdx, bdy, tilt = fn(
        profile=profile,
        phase=phase,
        speed_ratio=speed_ratio,
        swing_scale=swing_scale,
        facing=facing,
        time_s=eval_t,
    )

    # Expected foot travel delta over effective stride matches geometric swing within tiny chord tolerance
    actual_foot_span = 4.0 * profile.leg_length_local_px * math.sin(math.radians(profile.leg_swing_deg * swing_scale)) * eff_scale
    slide_est = round(abs(eff_stride - actual_foot_span), 3)

    return WalkSample(
        x=round(x, 2),
        y=round(float(y), 2),
        facing=facing,
        velocity_px_per_sec=round(v_inst, 2),
        traveled_px=round(traveled, 2),
        stride_phase_rad=round(phase, 4),
        stride_cycle_count=n_cycles,
        body_dx=bdx,
        body_dy=bdy,
        tilt_deg=tilt,
        joint_rotations=joints,
        estimated_foot_slide_px=slide_est,
        is_moving=abs(v_inst) > 4.0,
    )


def build_walk_trajectory(
    *,
    character_id: str,
    x0: float,
    x1: float,
    y: float,
    duration_s: float,
    fps: int = 30,
    scale: float | None = None,
    explicit_facing: str | None = None,
) -> list[dict[str, Any]]:
    """Precompute an entire frame-accurate walking trajectory for validation or playback."""
    total_frames = max(1, int(round(float(duration_s) * int(fps))))
    frames: list[dict[str, Any]] = []
    for idx in range(total_frames):
        t = idx / float(fps)
        sample = evaluate_walk_segment(
            character_id=character_id,
            x0=x0,
            x1=x1,
            y=y,
            duration_s=duration_s,
            t_local_s=t,
            scale=scale,
            explicit_facing=explicit_facing,
            time_s=t,
        )
        frames.append({
            "frame": idx,
            "time_seconds": round(t, 4),
            "x": sample.x,
            "y": sample.y,
            "facing": sample.facing,
            "velocity_px_per_sec": sample.velocity_px_per_sec,
            "traveled_px": sample.traveled_px,
            "stride_phase_rad": sample.stride_phase_rad,
            "body_dx": sample.body_dx,
            "body_dy": sample.body_dy,
            "tilt_deg": sample.tilt_deg,
            "joint_rotations": sample.joint_rotations,
            "estimated_foot_slide_px": sample.estimated_foot_slide_px,
            "is_moving": sample.is_moving,
        })
    return frames


def build_background_aware_walk_trajectory(
    *,
    metadata: dict[str, Any],
    character_id: str,
    x0: float,
    x1: float,
    duration_s: float,
    fps: int = 30,
    scale: float | None = None,
    explicit_facing: str | None = None,
    reject_obstacles: bool = True,
) -> list[dict[str, Any]]:
    """Precompute a stride-locked trajectory snapped to a background's ground_profile & obstacle bounds."""
    from storytoon.automation.background_engine import enforce_walkable_position, evaluate_ground_y, validate_walk_path

    sx0, _ = enforce_walkable_position(metadata, x=x0)
    sx1, _ = enforce_walkable_position(metadata, x=x1)
    if reject_obstacles:
        chk = validate_walk_path(metadata, x0=sx0, x1=sx1)
        if not chk["valid"]:
            raise ValueError(f"Walk path blocked on {metadata['background_id']}: {chk['issues']}")

    base_frames = build_walk_trajectory(
        character_id=character_id,
        x0=sx0,
        x1=sx1,
        y=float(metadata["ground_anchors"]["default_y"]),
        duration_s=duration_s,
        fps=fps,
        scale=scale,
        explicit_facing=explicit_facing,
    )
    for fr in base_frames:
        fr["y"] = evaluate_ground_y(metadata, fr["x"])
    return base_frames
