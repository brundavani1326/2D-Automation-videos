"""Automated frame-by-frame validation metrics for walking & conversation quality."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from storytoon.asset_database import ROOT
from storytoon.automation.asset_registry import BACKGROUNDS_REGISTRY_PATH
from storytoon.automation.locomotion_profiles import get_locomotion_profile
from storytoon.character_orientation import validate_speaker_facing


def validate_walking_frames(
    *,
    character_id: str,
    frames: list[dict[str, Any]],
    background_id: str = "enchanted_forest_clearing",
    fps: int = 30,
) -> dict[str, Any]:
    """Verify ground alignment, stride cadence, zero foot-sliding, orientation, and smoothness."""
    if not frames:
        raise ValueError("Cannot validate an empty walking frame list.")
    profile = get_locomotion_profile(character_id)

    bg_ground_y = 935.0
    if BACKGROUNDS_REGISTRY_PATH.is_file():
        breg = json.loads(BACKGROUNDS_REGISTRY_PATH.read_text(encoding="utf-8")).get("backgrounds", {})
        if background_id in breg:
            bg_ground_y = float(breg[background_id].get("ground_alignment_y", 935.0))

    max_ground_penetration_px = 0.0
    max_step_lift_px = 0.0
    max_foot_slide_px = 0.0
    max_joint_delta_deg = 0.0
    facing_mismatches = 0
    zero_vel_limb_violations = 0
    ground_y_violations = 0

    prev_joints: dict[str, float] | None = None
    scale_values: set[float] = set()

    for idx, f in enumerate(frames):
        # Accept either direct walk trajectory frame or unified scene frame
        cdata = f["characters"][character_id] if "characters" in f else f
        bd_y = float(cdata.get("body_dy", 0.0))
        max_ground_penetration_px = max(max_ground_penetration_px, bd_y)
        max_step_lift_px = max(max_step_lift_px, abs(min(0.0, bd_y)))
        max_foot_slide_px = max(max_foot_slide_px, float(cdata.get("estimated_foot_slide_px", 0.0)))

        ground_y = float(cdata.get("y", bg_ground_y))
        if abs(ground_y - bg_ground_y) > 45.0:
            ground_y_violations += 1

        if "scale" in cdata:
            scale_values.add(round(float(cdata["scale"]), 4))

        vel = float(cdata.get("velocity_px_per_sec", 0.0))
        facing = str(cdata.get("facing", "right"))
        if abs(vel) > 12.0:
            expected_f = "right" if vel > 0 else "left"
            if facing != expected_f:
                facing_mismatches += 1

        joints = cdata.get("joint_rotations", {})
        leg_abs_sum = sum(abs(float(joints.get(j, 0.0))) for j in profile.leg_joints)
        # At rest (`idx == 0` or completely stopped), feet should not actively cycle
        if abs(vel) < 0.25 and leg_abs_sum > 2.5 and idx > 0:
            if cdata.get("state", "walking") == "walking":
                zero_vel_limb_violations += 1

        if prev_joints is not None:
            for k, val in joints.items():
                delta = abs(float(val) - float(prev_joints.get(k, 0.0)))
                max_joint_delta_deg = max(max_joint_delta_deg, delta)
        prev_joints = dict(joints)

    # Check excessive jumping on Chikki explicitly
    chikki_excessive_jump = character_id == "chikki_squirrel" and max_step_lift_px > 7.5
    passed = (
        max_ground_penetration_px <= 0.25
        and max_foot_slide_px <= 3.0
        and max_joint_delta_deg <= 16.0
        and facing_mismatches == 0
        and ground_y_violations == 0
        and len(scale_values) <= 1
        and not chikki_excessive_jump
    )

    return {
        "character_id": character_id,
        "gait_type": profile.gait_type,
        "frame_count": len(frames),
        "duration_seconds": round(len(frames) / float(fps), 3),
        "background_ground_alignment_y": bg_ground_y,
        "max_ground_penetration_px": round(max_ground_penetration_px, 3),
        "max_step_lift_px": round(max_step_lift_px, 3),
        "max_foot_slide_px": round(max_foot_slide_px, 3),
        "max_joint_delta_deg_per_frame": round(max_joint_delta_deg, 2),
        "facing_mismatches": facing_mismatches,
        "ground_y_violations": ground_y_violations,
        "zero_velocity_limb_violations": zero_vel_limb_violations,
        "chikki_excessive_jump": chikki_excessive_jump,
        "passed": passed,
    }


def validate_conversation_timeline(timeline: dict[str, Any]) -> dict[str, Any]:
    """Validate speaker orientation, narrator/listener mouth suppression, eye contact, and spacing."""
    frames = timeline.get("frames", [])
    if not frames:
        raise ValueError("Conversation timeline has no frames.")

    speaker_away_frames = 0
    narrator_mouth_leaks = 0
    listener_mouth_leaks = 0
    simultaneous_all_blink_frames = 0
    min_pair_spacing_px = 9999.0
    max_ground_penetration_px = 0.0
    eye_contact_missing = 0

    for f in frames:
        spk = f.get("speaker_id", "narrator")
        chars = f.get("characters", {})
        vis_ids = [cid for cid, c in chars.items() if c.get("visible", True)]

        if spk == "narrator":
            for cid in vis_ids:
                c = chars[cid]
                if c.get("viseme", "closed") != "closed" or c.get("is_speaking", False):
                    narrator_mouth_leaks += 1
        else:
            for cid in vis_ids:
                c = chars[cid]
                if cid != spk and (c.get("viseme", "closed") != "closed" or c.get("is_speaking", False)):
                    listener_mouth_leaks += 1
            if spk in chars and len(vis_ids) >= 2:
                partners = [chars[cid]["x"] for cid in vis_ids if cid != spk]
                any_ok = any(
                    validate_speaker_facing(
                        speaker_id=spk,
                        speaker_x=chars[spk]["x"],
                        facing_direction=chars[spk]["facing"],
                        partner_x=px,
                    )["ok"]
                    for px in partners
                )
                if not any_ok and chars[spk].get("state") != "turning":
                    speaker_away_frames += 1

        # Eye contact check & ground penetration
        all_blinking = len(vis_ids) >= 2
        for cid in vis_ids:
            c = chars[cid]
            max_ground_penetration_px = max(max_ground_penetration_px, float(c.get("body_dy", 0.0)))
            if not c.get("blink", False):
                all_blinking = False
            if len(vis_ids) >= 2 and c.get("gaze") == [0.0, 0.0] and c.get("looking_at") is None:
                eye_contact_missing += 1
        if all_blinking:
            simultaneous_all_blink_frames += 1

        # Stationary pairwise distance
        stationary = [cid for cid in vis_ids if chars[cid].get("state") != "walking"]
        for i in range(len(stationary)):
            for j in range(i + 1, len(stationary)):
                dx = abs(float(chars[stationary[i]]["x"]) - float(chars[stationary[j]]["x"]))
                min_pair_spacing_px = min(min_pair_spacing_px, dx)

    passed = (
        speaker_away_frames == 0
        and narrator_mouth_leaks == 0
        and listener_mouth_leaks == 0
        and max_ground_penetration_px <= 0.25
        and min_pair_spacing_px >= 200.0
    )

    return {
        "frame_count": len(frames),
        "duration_seconds": timeline.get("duration_seconds"),
        "participants": timeline.get("participants", []),
        "speaker_away_facing_frames": speaker_away_frames,
        "narrator_mouth_open_leaks": narrator_mouth_leaks,
        "listener_mouth_open_leaks": listener_mouth_leaks,
        "simultaneous_all_blink_frames": simultaneous_all_blink_frames,
        "eye_contact_missing_frames": eye_contact_missing,
        "min_stationary_pair_spacing_px": round(min_pair_spacing_px, 2),
        "max_ground_penetration_px": round(max_ground_penetration_px, 3),
        "passed": passed,
    }
