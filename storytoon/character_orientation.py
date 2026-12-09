"""Character orientation, mirroring, joint world-mapping, and gaze helpers (V2).

Both Panchatantra character rigs (`gajju_elephant` and `chikki_squirrel`) are
authored in `three_quarter_right` orientation (facing +X in local SVG space).
This module enforces consistent left/right facing via ground-anchored SVG
horizontal scaling (`scale(facing_sign * s, s)`) without mirroring subtitles,
UI overlays, or background landmarks, and validates that conversing speakers
face their partner or active prop target.
"""

from __future__ import annotations

from typing import Any

DEFAULT_RIG_ORIENTATIONS: dict[str, str] = {
    "gajju_elephant": "right",
    "chikki_squirrel": "right",
}


def normalize_facing(direction: str | None, fallback: str = "right") -> str:
    """Normalize arbitrary orientation tokens into `'left'` or `'right'`."""
    raw = str(direction or "").strip().lower()
    if raw in {"left", "l", "facing_left", "three_quarter_left", "-1"}:
        return "left"
    if raw in {"right", "r", "facing_right", "three_quarter_right", "+1", "1"}:
        return "right"
    return "left" if str(fallback).lower().startswith("l") else "right"


def facing_sign(direction: str | None) -> int:
    """Return `+1` for right-facing and `-1` for left-facing."""
    return -1 if normalize_facing(direction) == "left" else 1


def compute_facing_direction(
    *,
    actor_x: float,
    partner_x: float | None = None,
    target_x: float | None = None,
    move_dx: float = 0.0,
    explicit_facing: str | None = None,
    fallback: str = "right",
) -> str:
    """Compute natural `'left'` or `'right'` facing from movement, target, or partner."""
    if explicit_facing:
        return normalize_facing(explicit_facing, fallback=fallback)
    if abs(float(move_dx)) > 18.0:
        return "right" if move_dx > 0 else "left"
    focus_x = target_x if target_x is not None else partner_x
    if focus_x is not None and abs(float(focus_x) - float(actor_x)) > 15.0:
        return "right" if float(focus_x) > float(actor_x) else "left"
    return normalize_facing(fallback)


def build_stage_placement_transform(
    *,
    ground_x: float,
    ground_y: float,
    scale: float,
    anchor_x: float,
    anchor_y: float,
    facing_direction: str,
    body_dx: float = 0.0,
    body_dy: float = 0.0,
    tilt_deg: float = 0.0,
) -> str:
    """Build exact SVG transform string placing a rig at its ground point with facing mirror."""
    sign = facing_sign(facing_direction)
    wx = float(ground_x) + float(body_dx)
    wy = float(ground_y) + float(body_dy)
    sx = sign * float(scale)
    sy = float(scale)
    # Apply subtle character tilt cleanly around ground foot anchor
    rot_part = f" rotate({tilt_deg:.2f})" if abs(tilt_deg) > 0.01 else ""
    return (
        f"translate({wx:.2f} {wy:.2f}){rot_part} "
        f"scale({sx:.4f} {sy:.4f}) "
        f"translate({-float(anchor_x):.2f} {-float(anchor_y):.2f})"
    )


def transform_joint_to_world(
    joint_x: float,
    joint_y: float,
    *,
    ground_x: float,
    ground_y: float,
    scale: float,
    anchor_x: float,
    anchor_y: float,
    facing_direction: str,
    body_dx: float = 0.0,
    body_dy: float = 0.0,
) -> tuple[float, float]:
    """Convert a local rig joint coordinate (e.g. Chikki's paw or Gajju's trunk tip) to 1920x1080 world space."""
    sign = facing_sign(facing_direction)
    wx = float(ground_x) + float(body_dx) + sign * (float(joint_x) - float(anchor_x)) * float(scale)
    wy = float(ground_y) + float(body_dy) + (float(joint_y) - float(anchor_y)) * float(scale)
    return round(wx, 2), round(wy, 2)


def compute_eye_gaze_offset(
    *,
    actor_x: float,
    actor_y: float,
    facing_direction: str,
    target_x: float | None = None,
    target_y: float | None = None,
) -> tuple[float, float]:
    """Compute local-SVG iris gaze offset `(dx, dy)` in px clamped inside the sclera."""
    if target_x is None and target_y is None:
        return (1.2, 0.0)
    sign = facing_sign(facing_direction)
    world_dx = (float(target_x) - float(actor_x)) if target_x is not None else (sign * 200.0)
    # Convert world delta into local SVG facing axis (+X = forward)
    local_forward = sign * world_dx
    gaze_x = max(-2.0, min(3.4, local_forward / 220.0))
    world_dy = (float(target_y) - (float(actor_y) - 180.0)) if target_y is not None else 0.0
    gaze_y = max(-2.6, min(3.2, world_dy / 160.0))
    return round(gaze_x, 2), round(gaze_y, 2)


def validate_speaker_facing(
    *,
    speaker_id: str,
    speaker_x: float,
    facing_direction: str,
    partner_x: float | None = None,
    target_x: float | None = None,
    allow_away: bool = False,
) -> dict[str, Any]:
    """Validate that a speaking character faces their partner or active visual focus."""
    facing = normalize_facing(facing_direction)
    focus_x = target_x if target_x is not None else partner_x
    if focus_x is None or abs(float(focus_x) - float(speaker_x)) <= 20.0:
        return {"ok": True, "speaker_id": speaker_id, "facing": facing, "reason": "no_directional_conflict"}

    expected = "right" if float(focus_x) > float(speaker_x) else "left"
    matches = facing == expected
    if matches or allow_away:
        return {
            "ok": True,
            "speaker_id": speaker_id,
            "facing": facing,
            "expected": expected,
            "reason": "matched" if matches else "explicitly_allowed_away",
        }
    return {
        "ok": False,
        "speaker_id": speaker_id,
        "facing": facing,
        "expected": expected,
        "reason": f"{speaker_id} at x={speaker_x:.0f} is facing {facing}, away from target at x={focus_x:.0f}",
    }
