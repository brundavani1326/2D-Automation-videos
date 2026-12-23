"""Generic background layering, ground profile, obstacle checks, and character placement integration."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from storytoon.asset_database import ROOT
from storytoon.background_animation import get_background_animation_state, load_background
from storytoon.character_placement import compute_character_placement, validate_multi_character_placement


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(val)))


def evaluate_ground_y(metadata: dict[str, Any], x: float) -> float:
    """Evaluate terrain ground Y at horizontal stage coordinate X cleanly within walkable bounds."""
    wa = metadata["walkable_area"]
    gp = metadata.get("ground_profile", {})
    gtype = gp.get("type", "flat_plane")
    if gtype == "parabolic_crest":
        cx = float(gp.get("center_x", 960.0))
        cy = float(gp.get("center_y", metadata["ground_anchors"]["default_y"]))
        drop = float(gp.get("edge_drop_px", 12.0))
        half = max(100.0, float(gp.get("half_span_px", 800.0)))
        norm = min(1.0, abs(float(x) - cx) / half)
        y = cy + drop * (norm * norm)
    else:
        y = float(gp.get("default_y", metadata["ground_anchors"]["default_y"]))
    return round(_clamp(y, float(wa["y_min"]), float(wa["y_max"])), 2)


def find_obstacle_collisions(
    metadata: dict[str, Any],
    *,
    x: float,
    y: float,
    actor_half_width: float = 36.0,
) -> list[dict[str, Any]]:
    """Return any obstacle rectangles overlapped by a character standing at (x, y)."""
    hits: list[dict[str, Any]] = []
    px = float(x)
    py = float(y)
    for obs in metadata.get("obstacle_areas", []):
        ox_min = float(obs["x_min"]) - actor_half_width
        ox_max = float(obs["x_max"]) + actor_half_width
        oy_min = float(obs["y_min"])
        oy_max = float(obs["y_max"])
        if ox_min <= px <= ox_max and oy_min <= py <= oy_max:
            hits.append(obs)
    return hits


def enforce_walkable_position(
    metadata: dict[str, Any],
    *,
    x: float,
    y: float | None = None,
    actor_half_width: float = 36.0,
) -> tuple[float, float]:
    """Clamp (x, y) safely inside walkable_area, snapped to ground_profile, and clear of obstacles."""
    wa = metadata["walkable_area"]
    x_clamped = _clamp(float(x), float(wa["x_min"]), float(wa["x_max"]))
    y_ground = evaluate_ground_y(metadata, x_clamped) if y is None else _clamp(
        float(y), float(wa["y_min"]), float(wa["y_max"])
    )
    hits = find_obstacle_collisions(metadata, x=x_clamped, y=y_ground, actor_half_width=actor_half_width)
    if hits:
        for obs in hits:
            left_opt = float(obs["x_min"]) - actor_half_width - 4.0
            right_opt = float(obs["x_max"]) + actor_half_width + 4.0
            candidates = [
                cand for cand in (left_opt, right_opt)
                if float(wa["x_min"]) <= cand <= float(wa["x_max"])
            ]
            if candidates:
                x_clamped = min(candidates, key=lambda c: abs(c - x_clamped))
        y_ground = evaluate_ground_y(metadata, x_clamped)
    return round(x_clamped, 2), round(y_ground, 2)


def validate_walk_path(
    metadata: dict[str, Any],
    *,
    x0: float,
    x1: float,
    y: float | None = None,
    samples: int = 15,
) -> dict[str, Any]:
    """Verify an entire linear walk span [x0..x1] remains inside walkable bounds and outside obstacles."""
    wa = metadata["walkable_area"]
    issues: list[str] = []
    min_x, max_x = float(wa["x_min"]), float(wa["x_max"])
    if float(x0) < min_x or float(x0) > max_x or float(x1) < min_x or float(x1) > max_x:
        issues.append(f"Walk span [{x0}, {x1}] exceeds walkable_area [{min_x}, {max_x}]")

    for i in range(max(2, samples)):
        u = i / float(max(1, samples - 1))
        x = float(x0) + (float(x1) - float(x0)) * u
        gy = evaluate_ground_y(metadata, x) if y is None else float(y)
        hits = find_obstacle_collisions(metadata, x=x, y=gy, actor_half_width=24.0)
        for h in hits:
            issues.append(f"Walk path hits obstacle {h['id']} ({h.get('reason')}) near x={x:.1f}")
            break
    return {"valid": len(issues) == 0, "issues": issues}


def compute_background_cast_slots(
    metadata: dict[str, Any],
    character_ids: list[str] | tuple[str, ...] = ("gajju_elephant", "chikki_squirrel", "koko_monkey"),
) -> dict[str, dict[str, Any]]:
    """Compute crisp, non-overlapping conversation slots aligned to ground_profile & landmark visibility."""
    wa = metadata["walkable_area"]
    xmin = float(wa["x_min"])
    xmax = float(wa["x_max"])
    span = xmax - xmin
    ordered_chars = list(character_ids)
    n = len(ordered_chars)

    # Respect background landmark framing (e.g. keep tall elephant clear of right-side waterfall)
    pref_tall_side: str | None = None
    for lm in (metadata.get("landmarks") or {}).values():
        if isinstance(lm, dict) and lm.get("keep_tall_characters_clear") and lm.get("preferred_tall_character_side") in ("left", "right"):
            pref_tall_side = str(lm["preferred_tall_character_side"])
            break
    if n >= 2 and "gajju_elephant" in ordered_chars and pref_tall_side in ("left", "right"):
        others = [c for c in ordered_chars if c != "gajju_elephant"]
        if pref_tall_side == "left":
            ordered_chars = ["gajju_elephant", *others]
        else:
            ordered_chars = [*others, "gajju_elephant"]

    # Compute horizontal cast positions proportional to each character's actual stage width
    # so wide animals (like Gajju) never crowd adjacent characters.
    pre_widths = [float(compute_character_placement(metadata, cid, slot=None)["draw_width"]) for cid in ordered_chars]
    if n == 1:
        x_positions = [xmin + span * 0.50]
    elif n == 2:
        x_positions = [xmin + span * 0.28, xmin + span * 0.72]
    else:
        edge_pad = min(50.0, span * 0.04)
        usable_min = xmin + edge_pad
        usable_max = xmax - edge_pad
        if usable_max <= usable_min:
            usable_min, usable_max = xmin, xmax
        gap_weights = [
            max(
                160.0,
                0.5 * (pre_widths[i] + pre_widths[i + 1])
                + (95.0 if "gajju_elephant" in (ordered_chars[i], ordered_chars[i + 1]) else 0.0),
            )
            for i in range(n - 1)
        ]
        total_w = sum(gap_weights)
        x_positions = [usable_min]
        acc = 0.0
        for gw in gap_weights:
            acc += gw
            x_positions.append(usable_min + (usable_max - usable_min) * (acc / total_w))

    slots_out: dict[str, dict[str, Any]] = {}
    placements: list[dict[str, Any]] = []
    for idx, cid in enumerate(ordered_chars):
        raw_x = x_positions[idx]
        gx, gy = enforce_walkable_position(metadata, x=raw_x)
        facing = "right" if idx < (n - 1) else "left"
        pl = compute_character_placement(metadata, cid, slot=None, x=gx, y=gy)
        placements.append(pl)
        slots_out[cid] = {
            "character_id": cid,
            "x": gx,
            "y": gy,
            "facing": facing,
            "scale": pl["svg_scale"],
            "draw_box": {
                "x": pl["draw_x"],
                "y": pl["draw_y"],
                "width": pl["draw_width"],
                "height": pl["draw_height"],
            },
            "clips_top": pl["clips_top"],
            "clips_bottom": pl["clips_bottom"],
        }

    issues = validate_multi_character_placement(placements, metadata)
    if issues:
        raise ValueError(f"Cast slot placement violation on {metadata['background_id']}: {issues}")
    return slots_out


def evaluate_environmental_layer_transforms(
    metadata: dict[str, Any],
    time_seconds: float,
    *,
    enabled: bool = True,
    intensity: float = 0.85,
) -> dict[str, Any]:
    """Compute subtle deterministic environmental animations while guaranteeing static walkable ground."""
    state = get_background_animation_state(
        metadata,
        time_seconds,
        intensity=intensity,
        enabled=enabled,
    )
    # Strict invariant: walkable #ground layer NEVER drifts independently of characters
    state["targets"].pop("ground", None)
    state["ground_static_enforced"] = True
    return state


def load_all_v2_background_metadata(*, base_root: Path = ROOT) -> dict[str, dict[str, Any]]:
    """Load metadata.json for all 6 v2 backgrounds."""
    ids = (
        "forest_clearing_v2",
        "forest_pathway_v2",
        "bamboo_forest_v2",
        "peaceful_riverbank_v2",
        "forest_waterfall_v2",
        "sunset_hill_v2",
    )
    out: dict[str, dict[str, Any]] = {}
    for bid in ids:
        _, meta = load_background(bid, base_root=base_root)
        out[bid] = meta
    return out
