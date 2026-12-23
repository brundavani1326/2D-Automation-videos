"""Data-driven locomotion profiles for StoryToon animal character rigs."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class LocomotionProfile:
    """Character-specific stride, cadence, ground clearance, and acceleration parameters."""

    character_id: str
    gait_type: str
    speed_px_per_sec: float
    leg_length_local_px: float
    stride_length_px: float
    leg_swing_deg: float
    arm_swing_deg: float
    step_height_px: float
    cadence_hz: float
    accel_fraction: float
    decel_fraction: float
    turn_duration_s: float
    default_scale: float
    target_stage_height_px: float
    body_lean_deg: float
    tail_sway_deg: float
    leg_joints: tuple[str, ...]
    arm_joints: tuple[str, ...]
    rotation_limits: dict[str, tuple[float, float]]

    def world_stride_px(self, scale: float | None = None) -> float:
        """Return horizontal world-space travel distance per full 2-pi stride cycle."""
        s = float(self.default_scale if scale is None else scale)
        return self.stride_length_px * s

    def clamp_joint(self, joint_name: str, angle_deg: float) -> float:
        """Clamp joint angle safely inside rig rotation_limits."""
        lo, hi = self.rotation_limits.get(joint_name, (-30.0, 30.0))
        return max(lo, min(hi, float(angle_deg)))

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["leg_joints"] = list(self.leg_joints)
        payload["arm_joints"] = list(self.arm_joints)
        payload["world_stride_at_default_scale_px"] = round(self.world_stride_px(), 2)
        return payload


def _stride_from_leg_swing(leg_len_local: float, swing_deg: float) -> float:
    """Exact arc-chord stride matching 2 half-steps at +/- swing_deg without foot slip."""
    return round(4.0 * leg_len_local * math.sin(math.radians(swing_deg)), 2)


LOCOMOTION_PROFILES: dict[str, LocomotionProfile] = {
    "gajju_elephant": LocomotionProfile(
        character_id="gajju_elephant",
        gait_type="quadruped_walk",
        speed_px_per_sec=168.0,
        leg_length_local_px=218.0,
        stride_length_px=_stride_from_leg_swing(218.0, 19.0),
        leg_swing_deg=19.0,
        arm_swing_deg=0.0,
        step_height_px=5.5,
        cadence_hz=0.82,
        accel_fraction=0.16,
        decel_fraction=0.18,
        turn_duration_s=0.28,
        default_scale=0.72,
        target_stage_height_px=518.0,
        body_lean_deg=1.4,
        tail_sway_deg=8.0,
        leg_joints=("front_left_leg", "front_right_leg", "back_left_leg", "back_right_leg"),
        arm_joints=(),
        rotation_limits={
            "head": (-14.0, 14.0),
            "left_ear": (-22.0, 18.0),
            "right_ear": (-16.0, 18.0),
            "trunk_base": (-38.0, 24.0),
            "trunk_mid": (-32.0, 28.0),
            "trunk_tip": (-35.0, 35.0),
            "tail": (-28.0, 26.0),
            "front_left_leg": (-26.0, 26.0),
            "front_right_leg": (-26.0, 26.0),
            "back_left_leg": (-24.0, 24.0),
            "back_right_leg": (-24.0, 24.0),
        },
    ),
    "chikki_squirrel": LocomotionProfile(
        character_id="chikki_squirrel",
        gait_type="small_mammal_grounded_step",
        speed_px_per_sec=190.0,
        leg_length_local_px=114.0,
        stride_length_px=_stride_from_leg_swing(114.0, 17.5),
        leg_swing_deg=17.5,
        arm_swing_deg=12.0,
        step_height_px=4.0,
        cadence_hz=2.85,
        accel_fraction=0.15,
        decel_fraction=0.17,
        turn_duration_s=0.22,
        default_scale=0.48,
        target_stage_height_px=268.0,
        body_lean_deg=2.2,
        tail_sway_deg=12.0,
        leg_joints=("left_hindleg", "right_hindleg"),
        arm_joints=("left_foreleg", "right_foreleg", "left_paw", "right_paw"),
        rotation_limits={
            "head": (-20.0, 20.0),
            "tail": (-18.0, 18.0),
            "tail_tip": (-22.0, 22.0),
            "left_foreleg": (-45.0, 35.0),
            "right_foreleg": (-60.0, 35.0),
            "left_paw": (-35.0, 35.0),
            "right_paw": (-40.0, 40.0),
            "left_hindleg": (-28.0, 28.0),
            "right_hindleg": (-28.0, 28.0),
            "left_ear": (-12.0, 12.0),
            "right_ear": (-12.0, 12.0),
        },
    ),
    "koko_monkey": LocomotionProfile(
        character_id="koko_monkey",
        gait_type="agile_biped_walk",
        speed_px_per_sec=205.0,
        leg_length_local_px=128.0,
        stride_length_px=_stride_from_leg_swing(128.0, 22.0),
        leg_swing_deg=22.0,
        arm_swing_deg=24.0,
        step_height_px=4.8,
        cadence_hz=1.55,
        accel_fraction=0.15,
        decel_fraction=0.18,
        turn_duration_s=0.24,
        default_scale=0.66,
        target_stage_height_px=383.0,
        body_lean_deg=2.6,
        tail_sway_deg=14.0,
        leg_joints=("left_hindleg", "right_hindleg"),
        arm_joints=("left_foreleg", "right_foreleg", "left_paw", "right_paw"),
        rotation_limits={
            "head": (-24.0, 24.0),
            "tail": (-28.0, 28.0),
            "tail_tip": (-32.0, 32.0),
            "left_foreleg": (-70.0, 45.0),
            "right_foreleg": (-70.0, 45.0),
            "left_paw": (-40.0, 40.0),
            "right_paw": (-40.0, 40.0),
            "left_hindleg": (-35.0, 35.0),
            "right_hindleg": (-35.0, 35.0),
            "left_ear": (-14.0, 14.0),
            "right_ear": (-14.0, 14.0),
        },
    ),
    "meenu_deer": LocomotionProfile(
        character_id="meenu_deer",
        gait_type="quadruped_walk",
        speed_px_per_sec=196.0,
        leg_length_local_px=340.0,
        stride_length_px=_stride_from_leg_swing(340.0, 21.0),
        leg_swing_deg=21.0,
        arm_swing_deg=0.0,
        step_height_px=4.8,
        cadence_hz=1.42,
        accel_fraction=0.15,
        decel_fraction=0.17,
        turn_duration_s=0.24,
        default_scale=0.568,
        target_stage_height_px=500.0,
        body_lean_deg=1.6,
        tail_sway_deg=11.0,
        leg_joints=("front_left_leg", "front_right_leg", "back_left_leg", "back_right_leg"),
        arm_joints=(),
        rotation_limits={
            "neck": (-12.0, 12.0),
            "head": (-18.0, 18.0),
            "left_ear": (-18.0, 18.0),
            "right_ear": (-18.0, 18.0),
            "tail": (-28.0, 28.0),
            "front_left_leg": (-28.0, 28.0),
            "front_right_leg": (-28.0, 28.0),
            "back_left_leg": (-26.0, 26.0),
            "back_right_leg": (-26.0, 26.0),
        },
    ),
}


def get_locomotion_profile(character_id: str) -> LocomotionProfile:
    """Return data-driven locomotion profile for a registered character."""
    if character_id not in LOCOMOTION_PROFILES:
        raise ValueError(f"Unsupported character for locomotion: {character_id!r}")
    return LOCOMOTION_PROFILES[character_id]


def list_locomotion_profiles() -> dict[str, dict[str, Any]]:
    """Serialize all character locomotion profiles for inspection and studio consumption."""
    return {cid: prof.to_dict() for cid, prof in sorted(LOCOMOTION_PROFILES.items())}
