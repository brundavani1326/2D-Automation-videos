"""Dynamic ground-aligned character placement & perspective scaling for Panchatantra backgrounds."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
CHARS_DIR = ROOT / "assets" / "themes" / "panchatantra" / "characters"


def load_character_rig_meta(character_id: str, base_root: Path = ROOT) -> dict[str, Any]:
    path = base_root / "assets" / "themes" / "panchatantra" / "characters" / character_id / "rig.json"
    if not path.is_file():
        raise FileNotFoundError(f"Missing rig.json for {character_id}: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def compute_character_placement(
    background_meta: dict[str, Any],
    character_id: str,
    *,
    slot: str | None = "center",
    x: float | None = None,
    y: float | None = None,
    scale_multiplier: float = 1.0,
    depth_order: str = "mid",
    clamp_to_walkable: bool = True,
    base_root: Path = ROOT,
) -> dict[str, Any]:
    """Compute ground-aligned 1920x1080 SVG placement preserving Gajju-vs-Chikki relative scale."""
    rig_meta = load_character_rig_meta(character_id, base_root=base_root)
    if depth_order not in ("back", "mid", "front"):
        raise ValueError(f"Invalid depth_order {depth_order!r}")

    zones = background_meta["placement_zones"]
    anchors = background_meta["ground_anchors"]
    wa = background_meta["walkable_area"]
    char_scaling = background_meta["character_scaling"]

    if slot is not None:
        if slot not in zones:
            raise ValueError(f"Unknown placement slot {slot!r}; expected {list(zones)}")
        zone = zones[slot]
        anchor = anchors[slot]
        pos_x = float(x if x is not None else anchor["x"])
        pos_y = float(y if y is not None else anchor["y"])
        zone_persp = float(zone.get("perspective_scale", 1.0))
    else:
        pos_x = float(x if x is not None else anchors["center"]["x"])
        pos_y = float(y if y is not None else anchors["default_y"])
        zone_persp = 1.0

    if clamp_to_walkable:
        pos_x = max(float(wa["x_min"]), min(float(wa["x_max"]), pos_x))
        pos_y = max(float(wa["y_min"]), min(float(wa["y_max"]), pos_y))

    # Clamp scale cleanly inside background character_scaling limits
    sc_cfg = char_scaling.get(character_id, {})
    base_stage_h = float(sc_cfg.get("base_stage_height_px", rig_meta.get("target_stage_height_px", 500)))
    min_sc = float(sc_cfg.get("min_scale", 0.65))
    max_sc = float(sc_cfg.get("max_scale", 1.25))
    effective_scale = max(min_sc, min(max_sc, float(scale_multiplier) * zone_persp))

    target_stage_h = base_stage_h * effective_scale
    vb_w = float(rig_meta["canvas_size"]["width"])
    vb_h = float(rig_meta["canvas_size"]["height"])
    ga_x = float(rig_meta["ground_alignment"]["anchor_x"])
    ga_y = float(rig_meta["ground_alignment"]["ground_y"])

    # Approximate character visual height inside its viewBox using ground_y and head top (~18% margin)
    svg_scale = target_stage_h / max(1.0, vb_h)
    draw_w = round(vb_w * svg_scale, 2)
    draw_h = round(vb_h * svg_scale, 2)

    # Align foot sole (anchor_x, ground_y) directly to background ground anchor (pos_x, pos_y)
    top_left_x = round(pos_x - ga_x * svg_scale, 2)
    top_left_y = round(pos_y - ga_y * svg_scale, 2)

    # Ensure head never clips above top of 1080p frame
    clips_top = top_left_y < 12.0
    clips_bottom = (top_left_y + draw_h) > 1078.0

    return {
        "character_id": character_id,
        "background_id": background_meta["background_id"],
        "slot": slot or "custom",
        "ground_x": round(pos_x, 2),
        "ground_y": round(pos_y, 2),
        "svg_scale": round(svg_scale, 4),
        "effective_scale_multiplier": round(effective_scale, 3),
        "target_stage_height_px": round(target_stage_h, 2),
        "draw_x": top_left_x,
        "draw_y": top_left_y,
        "draw_width": draw_w,
        "draw_height": draw_h,
        "depth_order": depth_order,
        "clips_top": clips_top,
        "clips_bottom": clips_bottom,
    }


def validate_multi_character_placement(
    placements: list[dict[str, Any]],
    background_meta: dict[str, Any],
) -> list[str]:
    """Check walkable bounds, ground alignment, and horizontal separation across placed characters."""
    issues: list[str] = []
    wa = background_meta["walkable_area"]
    for p in placements:
        if p["ground_x"] < wa["x_min"] - 1e-3 or p["ground_x"] > wa["x_max"] + 1e-3:
            issues.append(f"{p['character_id']} ground_x {p['ground_x']} outside walkable x range")
        if p["ground_y"] < wa["y_min"] - 1e-3 or p["ground_y"] > wa["y_max"] + 1e-3:
            issues.append(f"{p['character_id']} ground_y {p['ground_y']} outside walkable y range")
        if p["clips_top"]:
            issues.append(f"{p['character_id']} clips above top of 1080p stage (y={p['draw_y']})")

    if len(placements) >= 2:
        gajju = next((p for p in placements if p["character_id"] == "gajju_elephant"), None)
        chikki = next((p for p in placements if p["character_id"] == "chikki_squirrel"), None)
        if gajju and chikki:
            if gajju["target_stage_height_px"] <= chikki["target_stage_height_px"] * 1.8:
                issues.append("Relative scale violation: Gajju should remain substantially taller than Chikki")
            if abs(gajju["ground_x"] - chikki["ground_x"]) < 140:
                issues.append("Gajju and Chikki overlap horizontally (< 140 px separation)")
    return issues
