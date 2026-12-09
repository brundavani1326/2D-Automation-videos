"""Deterministic environmental animations, lighting presets, and camera controls for 1920x1080 SVG backgrounds."""

from __future__ import annotations

import copy
import json
import math
from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ET

from storytoon.background_schema import ROOT, STANDARD_LIGHTING_PRESETS, SVG_NS

ET.register_namespace("", SVG_NS)


def load_background(background_id: str, base_root: Path = ROOT) -> tuple[ET.Element, dict[str, Any]]:
    """Load background SVG DOM and metadata.json cleanly."""
    bg_dir = base_root / "assets" / "themes" / "panchatantra" / "backgrounds" / background_id
    meta_path = bg_dir / "metadata.json"
    if not meta_path.is_file():
        raise FileNotFoundError(f"Background metadata missing: {meta_path}")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    src = Path(meta["source"])
    svg_path = src if src.is_absolute() else (base_root / src)
    root = ET.parse(svg_path).getroot()
    return root, meta


def _find_by_id(root: ET.Element, elem_id: str) -> ET.Element | None:
    for el in root.iter():
        if el.get("id") == elem_id:
            return el
    return None


def get_background_animation_state(
    metadata: dict[str, Any],
    time_seconds: float,
    *,
    intensity: float = 1.0,
    enabled: bool = True,
) -> dict[str, Any]:
    """Compute deterministic per-layer transform & opacity deltas at t seconds."""
    if intensity < 0.0 or intensity > 2.0:
        raise ValueError(f"Animation intensity must be in [0.0, 2.0], got {intensity}")
    t = max(0.0, float(time_seconds))
    specs = metadata.get("environmental_animations", {})
    layer_states: dict[str, dict[str, float | str]] = {}

    for key, spec in specs.items():
        target = str(spec["target_id"])
        if not enabled or intensity == 0.0:
            layer_states[target] = {"tx": 0.0, "ty": 0.0, "rotation": 0.0, "opacity": 1.0, "anim_key": key}
            continue

        period = max(0.5, float(spec.get("period_s", 8.0)))
        phase = 2.0 * math.pi * (t / period)

        tx = 0.0
        ty = 0.0
        rot = 0.0
        opacity = 1.0

        if "max_dx" in spec:
            tx = round(math.sin(phase) * float(spec["max_dx"]) * intensity, 3)
        if "max_dy" in spec:
            ty = round(math.cos(phase) * float(spec["max_dy"]) * intensity, 3)
        if "max_deg" in spec:
            rot = round(math.sin(phase) * float(spec["max_deg"]) * intensity, 3)
        if "min_opacity" in spec and "max_opacity" in spec:
            lo = float(spec["min_opacity"])
            hi = float(spec["max_opacity"])
            wave = 0.5 + 0.5 * math.sin(phase)
            opacity = round(max(0.0, min(1.0, 1.0 - (1.0 - (lo + (hi - lo) * wave)) * min(1.0, intensity))), 3)

        entry: dict[str, float | str] = {
            "anim_key": key,
            "tx": tx,
            "ty": ty,
            "rotation": rot,
            "opacity": opacity,
        }
        if "pivot" in spec and len(spec["pivot"]) == 2:
            entry["pivot_x"] = float(spec["pivot"][0])
            entry["pivot_y"] = float(spec["pivot"][1])
        layer_states[target] = entry

    return {
        "background_id": metadata["background_id"],
        "time": round(t, 4),
        "enabled": bool(enabled),
        "intensity": round(float(intensity), 3),
        "targets": layer_states,
    }


def apply_background_animation_state(
    svg_root: ET.Element,
    state: dict[str, Any],
) -> ET.Element:
    """Apply deterministic animation state onto an SVG background DOM cleanly."""
    for target_id, vals in state.get("targets", {}).items():
        el = _find_by_id(svg_root, target_id)
        if el is None:
            continue
        tx = float(vals.get("tx", 0.0))
        ty = float(vals.get("ty", 0.0))
        rot = float(vals.get("rotation", 0.0))
        op = float(vals.get("opacity", 1.0))

        transforms: list[str] = []
        if abs(tx) > 1e-4 or abs(ty) > 1e-4:
            transforms.append(f"translate({tx} {ty})")
        if abs(rot) > 1e-4:
            px = float(vals.get("pivot_x", 960.0))
            py = float(vals.get("pivot_y", 540.0))
            transforms.append(f"rotate({rot} {px} {py})")
        if transforms:
            el.set("transform", " ".join(transforms))
        else:
            el.attrib.pop("transform", None)

        if abs(op - 1.0) > 1e-4:
            el.set("opacity", str(op))
    return svg_root


def apply_lighting_preset(
    svg_root: ET.Element,
    metadata: dict[str, Any],
    preset: str = "morning",
    *,
    intensity: float = 1.0,
) -> ET.Element:
    """Apply morning, day, or sunset lighting overlay without modifying asset files."""
    if preset not in STANDARD_LIGHTING_PRESETS:
        raise ValueError(f"Unknown lighting preset {preset!r}; expected {STANDARD_LIGHTING_PRESETS}")
    if intensity < 0.0 or intensity > 1.5:
        raise ValueError(f"Lighting intensity must be in [0.0, 1.5], got {intensity}")
    cfg = metadata["lighting_presets"][preset]

    sky_ov = _find_by_id(svg_root, "sky_tint_overlay")
    if sky_ov is not None:
        sky_ov.set("fill", str(cfg["sky_tint"]))
        sky_ov.set("opacity", f"{min(0.65, float(cfg['sky_tint_opacity']) * intensity):.3f}")

    amb_ov = _find_by_id(svg_root, "lighting_ambient_overlay")
    if amb_ov is not None:
        amb_ov.set("fill", str(cfg["ambient_tint"]))
        amb_ov.set("opacity", f"{min(0.50, float(cfg['ambient_opacity']) * intensity):.3f}")
    return svg_root


def apply_foreground_visibility(svg_root: ET.Element, visible: bool = True) -> ET.Element:
    """Toggle background foreground layer visibility cleanly."""
    fg = _find_by_id(svg_root, "foreground")
    if fg is not None:
        if visible:
            fg.attrib.pop("display", None)
        else:
            fg.set("display", "none")
    return svg_root


def swap_flower_state(
    svg_root: ET.Element,
    metadata: dict[str, Any],
    flower_state: str,
    *,
    base_root: Path = ROOT,
) -> ET.Element:
    """Swap editable #flowers layer cleanly (supports healthy, damaged, restored on flower garden)."""
    editable = metadata.get("editable_assets", {})
    states = editable.get("states", {})
    if flower_state not in states:
        raise ValueError(f"Background {metadata['background_id']} has no flower state {flower_state!r}")
    variant_path = base_root / states[flower_state]
    variant_root = ET.parse(variant_path).getroot()
    new_flowers = _find_by_id(variant_root, "flowers")
    old_flowers = _find_by_id(svg_root, "flowers")
    if new_flowers is not None and old_flowers is not None:
        old_flowers[:] = [copy.deepcopy(ch) for ch in new_flowers]
    return svg_root


def clamp_camera_transform(
    metadata: dict[str, Any],
    *,
    zoom: float = 1.0,
    pan_x: float = 0.0,
    pan_y: float = 0.0,
) -> dict[str, float]:
    """Clamp camera zoom and pan safely within background camera_limits."""
    lim = metadata["camera_limits"]
    z = max(float(lim["min_zoom"]), min(float(lim["max_zoom"]), float(zoom)))
    px = max(-float(lim["max_pan_x"]), min(float(lim["max_pan_x"]), float(pan_x)))
    py = max(-float(lim["max_pan_y"]), min(float(lim["max_pan_y"]), float(pan_y)))
    return {"zoom": round(z, 3), "pan_x": round(px, 2), "pan_y": round(py, 2)}
