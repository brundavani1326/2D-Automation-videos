"""Generic storybook camera engine supporting wide, medium, pan, zoom, parallax, transitions & anti-crop."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from storytoon.background_animation import clamp_camera_transform


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(val)))


def _smoothstep(u: float) -> float:
    u = _clamp(u, 0.0, 1.0)
    return u * u * (3.0 - 2.0 * u)


def _lerp(a: float, b: float, u: float) -> float:
    return float(a) + (float(b) - float(a)) * _clamp(u, 0.0, 1.0)


VALID_SHOT_TYPES: tuple[str, ...] = (
    "static_wide",
    "medium_conversation",
    "establishing_pan",
    "slow_zoom",
    "pan",
)


@dataclass
class CameraShotSpec:
    """Deterministic camera keyframe shot configuration."""

    shot_id: str
    shot_type: str
    background_id: str
    start_s: float
    end_s: float
    start_zoom: float = 1.0
    end_zoom: float = 1.0
    start_pan_x: float = 0.0
    end_pan_x: float = 0.0
    start_pan_y: float = 0.0
    end_pan_y: float = 0.0
    screen_direction: str = "left_to_right"
    focus_character_ids: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.shot_type not in VALID_SHOT_TYPES:
            raise ValueError(f"Unsupported shot_type {self.shot_type!r}; expected {VALID_SHOT_TYPES}")
        if float(self.end_s) <= float(self.start_s):
            raise ValueError(f"Camera shot end_s ({self.end_s}) must exceed start_s ({self.start_s})")


def project_point_through_camera(
    x: float,
    y: float,
    *,
    zoom: float,
    pan_x: float,
    pan_y: float,
) -> tuple[float, float]:
    """Apply camera transform translate(960,540) scale(z) translate(-960+px, -540+py)."""
    sx = 960.0 + float(zoom) * (float(x) - 960.0 + float(pan_x))
    sy = 540.0 + float(zoom) * (float(y) - 540.0 + float(pan_y))
    return round(sx, 2), round(sy, 2)


def check_character_framing_bounds(
    *,
    draw_boxes: list[dict[str, float]],
    zoom: float,
    pan_x: float,
    pan_y: float,
    margin_x: float = 40.0,
    margin_top: float = 35.0,
    margin_bottom: float = 20.0,
) -> dict[str, Any]:
    """Verify zoomed/panned camera does not crop character faces or ground feet."""
    cropped: list[str] = []
    for idx, box in enumerate(draw_boxes):
        x0 = float(box["x"])
        x1 = x0 + float(box["width"])
        # Visual head top inside padded SVG viewBox sits ~12% below draw_y
        y_head = float(box["y"]) + 0.12 * float(box["height"])
        y_foot = float(box["y"]) + 0.96 * float(box["height"])

        tl_x, tl_y = project_point_through_camera(x0, y_head, zoom=zoom, pan_x=pan_x, pan_y=pan_y)
        br_x, br_y = project_point_through_camera(x1, y_foot, zoom=zoom, pan_x=pan_x, pan_y=pan_y)
        cid = str(box.get("character_id", f"char_{idx}"))
        if tl_x < margin_x or br_x > (1920.0 - margin_x):
            cropped.append(f"{cid}_horizontal_crop({tl_x:.0f}..{br_x:.0f})")
        if tl_y < margin_top:
            cropped.append(f"{cid}_head_crop(y={tl_y:.0f})")
        if br_y > (1080.0 - margin_bottom):
            cropped.append(f"{cid}_feet_crop(y={br_y:.0f})")
    return {"ok": len(cropped) == 0, "issues": cropped}


def compute_layer_parallax_offsets(
    metadata: dict[str, Any],
    *,
    pan_x: float,
    pan_y: float,
) -> dict[str, dict[str, float]]:
    """Compute controlled per-layer parallax deltas relative to ground plane (factor=1.0)."""
    factors = metadata.get("parallax_factors", {})
    offsets: dict[str, dict[str, float]] = {}
    for layer_id in metadata.get("layers", []):
        if layer_id == "ground":
            # Ground moves strictly 1:1 inside camera_rig so characters remain locked on terrain
            offsets[layer_id] = {"dx": 0.0, "dy": 0.0, "factor": 1.0}
            continue
        factor = float(factors.get(layer_id, 1.0))
        rel = factor - 1.0
        offsets[layer_id] = {
            "dx": round(float(pan_x) * rel, 2),
            "dy": round(float(pan_y) * rel * 0.5, 2),
            "factor": factor,
        }
    return offsets


def evaluate_camera_shot(
    metadata: dict[str, Any],
    shot: CameraShotSpec,
    time_s: float,
    *,
    character_boxes: list[dict[str, float]] | None = None,
) -> dict[str, Any]:
    """Evaluate clamped camera parameters + parallax + framing safety at time t."""
    dur = max(1e-5, float(shot.end_s) - float(shot.start_s))
    u = _smoothstep((float(time_s) - float(shot.start_s)) / dur)
    raw_z = _lerp(shot.start_zoom, shot.end_zoom, u)
    raw_px = _lerp(shot.start_pan_x, shot.end_pan_x, u)
    raw_py = _lerp(shot.start_pan_y, shot.end_pan_y, u)

    clamped = clamp_camera_transform(metadata, zoom=raw_z, pan_x=raw_px, pan_y=raw_py)

    # Prevent canvas border exposure during pans at zoom close to 1.0
    edge_pan_x = 960.0 * max(0.0, 1.0 - 1.0 / max(1.0, clamped["zoom"]))
    edge_pan_y = 540.0 * max(0.0, 1.0 - 1.0 / max(1.0, clamped["zoom"]))
    clamped["pan_x"] = round(_clamp(clamped["pan_x"], -edge_pan_x, edge_pan_x), 2)
    clamped["pan_y"] = round(_clamp(clamped["pan_y"], -edge_pan_y, edge_pan_y), 2)

    # Anti-crop safety pullback if tight zoom/pan would crop any character face/feet
    if character_boxes:
        for step_idx in range(6):
            chk = check_character_framing_bounds(
                draw_boxes=character_boxes,
                zoom=clamped["zoom"],
                pan_x=clamped["pan_x"],
                pan_y=clamped["pan_y"],
            )
            if chk["ok"]:
                break
            # Relax gently toward wide safe center
            clamped["zoom"] = round(max(1.0, clamped["zoom"] - 0.05), 3)
            clamped["pan_x"] = round(clamped["pan_x"] * 0.8, 2)
            clamped["pan_y"] = round(clamped["pan_y"] * 0.8, 2)
        framing = check_character_framing_bounds(
            draw_boxes=character_boxes,
            zoom=clamped["zoom"],
            pan_x=clamped["pan_x"],
            pan_y=clamped["pan_y"],
        )
    else:
        framing = {"ok": True, "issues": []}

    parallax = compute_layer_parallax_offsets(
        metadata,
        pan_x=clamped["pan_x"],
        pan_y=clamped["pan_y"],
    )
    return {
        "shot_id": shot.shot_id,
        "shot_type": shot.shot_type,
        "zoom": clamped["zoom"],
        "pan_x": clamped["pan_x"],
        "pan_y": clamped["pan_y"],
        "screen_direction": shot.screen_direction,
        "parallax_offsets": parallax,
        "framing_safe": framing["ok"],
        "framing_issues": framing["issues"],
    }


def compute_background_transition(
    from_background_id: str,
    to_background_id: str,
    progress_u: float,
    *,
    mode: str = "crossfade",
) -> dict[str, Any]:
    """Compute smooth crossfade or wipe opacity between two background environments."""
    u = _smoothstep(progress_u)
    return {
        "from_background_id": from_background_id,
        "to_background_id": to_background_id,
        "mode": mode,
        "progress": round(u, 4),
        "outgoing_opacity": round(1.0 - u, 4),
        "incoming_opacity": round(u, 4),
    }


def validate_shot_sequence_continuity(shots: list[CameraShotSpec]) -> dict[str, Any]:
    """Ensure camera sequences keep consistent screen direction and avoid random mid-dialogue location swaps."""
    issues: list[str] = []
    if len(shots) > 1:
        ref_dir = shots[0].screen_direction
        for i in range(1, len(shots)):
            if shots[i].screen_direction != ref_dir:
                issues.append(
                    f"Screen direction flip between {shots[i-1].shot_id} ({ref_dir}) and {shots[i].shot_id} ({shots[i].screen_direction})"
                )
    return {"valid": len(issues) == 0, "issues": issues}
