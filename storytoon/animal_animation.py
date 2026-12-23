"""Reusable quadruped & small-mammal SVG animation engine for StoryToon."""

from __future__ import annotations

import math
from typing import Any

from storytoon.animal_expressions import (
    apply_expression_to_svg_root,
    apply_mouth_viseme_to_svg_root,
)
from storytoon.animal_rig import AnimalCharacterRig
from storytoon.animal_rig_schema import STANDARD_MOUTH_SHAPES


def _clamp_angle(rig_metadata: dict[str, Any], part_id: str, angle: float) -> float:
    limits = rig_metadata.get("rotation_limits", {}).get(part_id)
    if not limits:
        return round(float(angle), 3)
    lo = float(limits["min_deg"])
    hi = float(limits["max_deg"])
    return round(max(lo, min(hi, float(angle))), 3)


def _blink_openness(t: float, period: float = 3.2) -> float:
    phase = t % period
    if phase < 0.08:
        return round(max(0.08, 1.0 - (phase / 0.08) * 0.92), 3)
    if phase < 0.16:
        return round(0.08 + ((phase - 0.08) / 0.08) * 0.92, 3)
    return 1.0


def _talking_viseme(t: float) -> str:
    seq = ("closed", "open", "wide", "rounded", "narrow", "open", "neutral", "wide")
    idx = int((t * 6.5)) % len(seq)
    viseme = seq[idx]
    return viseme if viseme in STANDARD_MOUTH_SHAPES else "open"


def get_animal_animation_state(
    rig_metadata: dict[str, Any],
    animation: str,
    time_seconds: float,
    speaking: bool = False,
) -> dict[str, Any]:
    """Compute per-part joint transforms, blink openness, and mouth viseme at t seconds."""
    supported = rig_metadata.get("supported_movements", [])
    if animation not in supported:
        raise ValueError(
            f"{rig_metadata.get('character_id')} does not support animation {animation!r}; "
            f"supported: {supported}"
        )

    cid = str(rig_metadata["character_id"])
    category = str(rig_metadata.get("character_category", "quadruped"))
    wrapper_id = str(rig_metadata["body_wrapper_id"])
    parts_set = set(rig_metadata.get("body_part_groups") or [])
    has_trunk = {"trunk_base", "trunk_mid", "trunk_tip"}.issubset(parts_set)
    has_neck = "neck" in parts_set
    t = max(0.0, float(time_seconds))

    if animation == "trunk_movement" and not has_trunk:
        raise ValueError(f"{cid} is a trunkless rig and does not support 'trunk_movement'.")

    parts: dict[str, dict[str, float]] = {}

    def _set(
        part_id: str,
        *,
        rotation: float = 0.0,
        tx: float = 0.0,
        ty: float = 0.0,
        sx: float = 1.0,
        sy: float = 1.0,
    ) -> None:
        parts[part_id] = {
            "rotation": _clamp_angle(rig_metadata, part_id, rotation),
            "translate_x": round(float(tx), 3),
            "translate_y": round(min(0.0, float(ty)), 3),
            "scale_x": round(float(sx), 4),
            "scale_y": round(float(sy), 4),
        }

    eye_openness = _blink_openness(t)
    mouth_viseme: str | None = _talking_viseme(t) if (speaking or animation == "talking") else None
    shadow_scale_x = 1.0

    # Gentle ambient baseline breathing
    breath = math.sin(t * 2.2) * 0.015

    if animation == "idle":
        _set("body", sy=1.0 + breath)
        _set("head", rotation=math.sin(t * 1.4) * 2.2)
        _set("tail", rotation=math.sin(t * 2.0) * 6.0)
        if category == "quadruped":
            _set("left_ear", rotation=math.sin(t * 1.6) * 3.5)
            _set("right_ear", rotation=-math.sin(t * 1.6) * 2.5)
            if has_neck:
                _set("neck", rotation=math.sin(t * 1.2) * 1.4)
            if has_trunk:
                _set("trunk_base", rotation=math.sin(t * 1.5) * 4.5)
                _set("trunk_mid", rotation=math.sin(t * 1.5 - 0.5) * 5.0)
                _set("trunk_tip", rotation=math.sin(t * 1.5 - 1.0) * 6.0)
        else:
            _set("tail_tip", rotation=math.sin(t * 2.2 - 0.5) * 6.5)
            _set("right_foreleg", rotation=math.sin(t * 1.8) * 3.0)
            _set("left_foreleg", rotation=-math.sin(t * 1.8) * 2.5)

    elif animation == "blinking":
        eye_openness = _blink_openness(t, period=1.6)
        _set("body", sy=1.0 + breath * 0.8)
        _set("head", rotation=math.sin(t * 1.2) * 1.5)
        if category == "small_mammal":
            _set("tail", rotation=math.sin(t * 1.8) * 4.0)

    elif animation == "talking":
        mouth_viseme = _talking_viseme(t)
        _set("body", sy=1.0 + breath)
        _set("head", rotation=math.sin(t * 4.2) * 4.2)
        _set("tail", rotation=math.sin(t * 2.8) * 6.0)
        if category == "quadruped":
            _set("left_ear", rotation=math.sin(t * 3.2) * 5.5)
            _set("right_ear", rotation=-math.sin(t * 3.2) * 4.0)
            if has_neck:
                _set("neck", rotation=math.sin(t * 2.4) * 2.4)
            if has_trunk:
                _set("trunk_base", rotation=-5.0 + math.sin(t * 3.6) * 5.5)
                _set("trunk_mid", rotation=math.sin(t * 3.6 - 0.4) * 6.0)
                _set("trunk_tip", rotation=math.sin(t * 3.6 - 0.8) * 7.0)
        else:
            _set("tail_tip", rotation=math.sin(t * 3.2 - 0.5) * 8.0)
            _set("right_foreleg", rotation=-14.0 + math.sin(t * 5.2) * 10.0)
            _set("right_paw", rotation=math.sin(t * 5.2 - 0.4) * 12.0)
            _set("left_foreleg", rotation=-8.0 + math.cos(t * 4.6) * 7.0)

    elif animation in ("walking", "running"):
        is_run = animation == "running"
        freq = 9.5 if is_run else 5.2
        leg_amp = 22.0 if is_run else 14.0
        bob_amp = 10.0 if is_run else 4.5
        s = math.sin(t * freq)
        bob_y = -abs(math.cos(t * freq)) * bob_amp
        shadow_scale_x = round(max(0.84, 1.0 - abs(bob_y) * 0.012), 3)

        _set(wrapper_id, ty=bob_y)
        _set("head", rotation=s * (4.5 if is_run else 2.5))
        _set("tail", rotation=s * (14.0 if is_run else 8.0))

        if category == "quadruped":
            # Diagonal quadruped gait: FR+BL vs FL+BR
            _set("front_right_leg", rotation=s * leg_amp)
            _set("back_left_leg", rotation=s * leg_amp)
            _set("front_left_leg", rotation=-s * leg_amp)
            _set("back_right_leg", rotation=-s * leg_amp)
            _set("left_ear", rotation=abs(s) * (10.0 if is_run else 5.5))
            _set("right_ear", rotation=-abs(s) * (8.0 if is_run else 4.5))
            if has_neck:
                _set("neck", rotation=math.cos(t * freq) * (3.2 if is_run else 1.8))
            if has_trunk:
                _set("trunk_base", rotation=s * 7.0)
                _set("trunk_mid", rotation=math.sin(t * freq - 0.5) * 8.0)
                _set("trunk_tip", rotation=math.sin(t * freq - 1.0) * 10.0)
        else:
            # Energetic squirrel trot/hop
            _set("right_hindleg", rotation=s * leg_amp)
            _set("left_hindleg", rotation=-s * leg_amp)
            _set("right_foreleg", rotation=-s * (leg_amp * 0.9))
            _set("left_foreleg", rotation=s * (leg_amp * 0.85))
            _set("right_paw", rotation=s * 10.0)
            _set("left_paw", rotation=-s * 10.0)
            _set("tail_tip", rotation=math.sin(t * freq - 0.6) * 12.0)

    elif animation == "head_nodding":
        _set("body", sy=1.0 + breath)
        _set("head", rotation=-3.0 + math.sin(t * 4.4) * 9.0)
        _set("left_ear", rotation=math.sin(t * 4.4 - 0.3) * 6.0)
        _set("right_ear", rotation=-math.sin(t * 4.4 - 0.3) * 4.5)
        if has_neck:
            _set("neck", rotation=math.sin(t * 4.4) * 2.5)
        if has_trunk:
            _set("trunk_base", rotation=math.sin(t * 4.4 - 0.4) * 6.5)

    elif animation == "ear_movement":
        _set("body", sy=1.0 + breath)
        flap = math.sin(t * 5.5)
        _set("left_ear", rotation=4.0 + flap * 15.0)
        _set("right_ear", rotation=-4.0 - flap * 12.0)
        _set("head", rotation=flap * 2.5)
        _set("tail", rotation=math.sin(t * 3.0) * 6.0)

    elif animation == "trunk_movement":
        _set("body", sy=1.0 + breath)
        _set("head", rotation=-4.0 + math.sin(t * 2.4) * 3.5)
        _set("trunk_base", rotation=-14.0 + math.sin(t * 3.2) * 16.0)
        _set("trunk_mid", rotation=-10.0 + math.sin(t * 3.2 - 0.55) * 18.0)
        _set("trunk_tip", rotation=-8.0 + math.sin(t * 3.2 - 1.1) * 20.0)
        _set("left_ear", rotation=math.sin(t * 3.2) * 6.5)

    elif animation == "tail_movement":
        _set("body", sy=1.0 + breath)
        if category == "quadruped":
            _set("tail", rotation=math.sin(t * 5.0) * 18.0)
            _set("left_ear", rotation=math.sin(t * 2.5) * 3.0)
        else:
            _set("tail", rotation=math.sin(t * 4.6) * 13.0)
            _set("tail_tip", rotation=math.sin(t * 4.6 - 0.7) * 15.0)

    elif animation == "happy_reaction":
        bounce = -abs(math.sin(t * 6.0)) * (20.0 if category == "small_mammal" else 12.0)
        shadow_scale_x = round(max(0.76, 1.0 + bounce * 0.008), 3)
        _set(wrapper_id, ty=bounce)
        _set("head", rotation=math.sin(t * 6.0) * 6.5)
        _set("tail", rotation=math.sin(t * 7.5) * 14.0)
        if category == "quadruped":
            _set("left_ear", rotation=6.0 + math.sin(t * 7.0) * 11.0)
            _set("right_ear", rotation=-6.0 - math.sin(t * 7.0) * 9.0)
            if has_neck:
                _set("neck", rotation=-2.5 + math.sin(t * 6.0) * 2.8)
            if has_trunk:
                _set("trunk_base", rotation=-18.0 + math.sin(t * 6.0) * 9.0)
                _set("trunk_mid", rotation=-14.0 + math.sin(t * 6.0 - 0.4) * 10.0)
                _set("trunk_tip", rotation=-12.0 + math.sin(t * 6.0 - 0.8) * 12.0)
        else:
            _set("tail_tip", rotation=math.sin(t * 7.5 - 0.5) * 14.0)
            _set("right_foreleg", rotation=-26.0 + math.sin(t * 7.0) * 10.0)
            _set("left_foreleg", rotation=-20.0 - math.sin(t * 7.0) * 10.0)
            _set("right_paw", rotation=12.0)

    elif animation == "jumping":
        arc = max(0.0, math.sin(t * 4.2))
        ty = -(arc ** 0.85) * 64.0
        shadow_scale_x = round(max(0.65, 1.0 - (abs(ty) / 64.0) * 0.32), 3)
        _set(wrapper_id, ty=ty)
        _set("body", sy=1.03 if arc > 0.2 else 0.96)
        _set("head", rotation=-5.0 * arc)
        _set("right_hindleg", rotation=18.0 * arc - 6.0)
        _set("left_hindleg", rotation=14.0 * arc - 6.0)
        _set("right_foreleg", rotation=-32.0 * arc)
        _set("left_foreleg", rotation=-24.0 * arc)
        _set("tail", rotation=-10.0 + arc * 18.0)
        _set("tail_tip", rotation=math.sin(t * 5.0) * 14.0)

    elif animation == "thinking":
        sway = math.sin(t * 2.2)
        _set("body", sy=1.0 + breath * 0.7)
        _set("head", rotation=-10.0 + sway * 3.0)
        _set("right_foreleg", rotation=-34.0 + sway * 3.0)
        _set("right_paw", rotation=-20.0 + sway * 5.0)
        _set("left_foreleg", rotation=8.0)
        _set("tail", rotation=6.0 + sway * 5.0)
        _set("tail_tip", rotation=8.0 + math.sin(t * 2.2 - 0.6) * 7.0)

    elif animation == "paw_gestures":
        gest = math.sin(t * 4.6)
        _set("body", sy=1.0 + breath)
        _set("head", rotation=gest * 4.5)
        _set("right_foreleg", rotation=-18.0 + gest * 18.0)
        _set("right_paw", rotation=-8.0 + math.sin(t * 4.6 - 0.4) * 16.0)
        _set("left_foreleg", rotation=-10.0 - gest * 12.0)
        _set("left_paw", rotation=math.sin(t * 4.6) * 12.0)
        _set("tail", rotation=math.sin(t * 3.0) * 8.0)

    return {
        "character_id": cid,
        "animation": animation,
        "time": round(t, 4),
        "parts": parts,
        "eye_openness": eye_openness,
        "mouth_viseme": mouth_viseme,
        "shadow_scale_x": shadow_scale_x,
    }


def apply_animal_state(
    rig: AnimalCharacterRig,
    state: dict[str, Any],
    emotion: str | None = None,
) -> AnimalCharacterRig:
    """Apply an animation state frame (and optional emotion) cleanly to AnimalCharacterRig."""
    rig.reset()
    if emotion:
        apply_expression_to_svg_root(rig.root, rig.metadata, emotion)

    for part_id, tr in state.get("parts", {}).items():
        if not rig.has_part(part_id):
            continue
        rig.transform_part(
            part_id,
            rotation=float(tr.get("rotation", 0.0)),
            translate_x=float(tr.get("translate_x", 0.0)),
            translate_y=float(tr.get("translate_y", 0.0)),
            scale_x=float(tr.get("scale_x", 1.0)),
            scale_y=float(tr.get("scale_y", 1.0)),
        )

    shadow_sx = float(state.get("shadow_scale_x", 1.0))
    if abs(shadow_sx - 1.0) > 1e-4 and rig.has_part("ground_shadow"):
        ga = rig.metadata["ground_alignment"]
        rig.transform_part(
            "ground_shadow",
            pivot_x=float(ga["anchor_x"]),
            pivot_y=float(ga["ground_y"]),
            scale_x=shadow_sx,
            scale_y=shadow_sx,
        )

    eye_openness = float(state.get("eye_openness", 1.0))
    if abs(eye_openness - 1.0) > 1e-4:
        # Preserve emotion transform if already applied by wrapping eye scale gently
        rig.set_eye_openness(eye_openness)

    mouth_viseme = state.get("mouth_viseme")
    if mouth_viseme:
        apply_mouth_viseme_to_svg_root(rig.root, rig.metadata, str(mouth_viseme))

    return rig


def verify_rig_bounds(rig_metadata: dict[str, Any], state: dict[str, Any]) -> list[str]:
    """Return any joint rotation or ground-clearance bound violations for a state."""
    errors: list[str] = []
    limits = rig_metadata.get("rotation_limits", {})
    for part_id, tr in state.get("parts", {}).items():
        rot = float(tr.get("rotation", 0.0))
        if part_id in limits:
            lo = float(limits[part_id]["min_deg"])
            hi = float(limits[part_id]["max_deg"])
            if rot < lo - 1e-6 or rot > hi + 1e-6:
                errors.append(f"{part_id} rotation {rot} outside [{lo}, {hi}]")
        ty = float(tr.get("translate_y", 0.0))
        if ty > 1e-6:
            errors.append(f"{part_id} translate_y {ty} drops below ground plane")
    return errors
