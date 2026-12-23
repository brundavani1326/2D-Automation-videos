"""Deterministic environmental animations, lighting presets, and camera controls for 1920x1080 SVG backgrounds."""

from __future__ import annotations

import base64
import copy
import json
import math
import sqlite3
from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ET

from PIL import Image

from storytoon.asset_database import DEFAULT_DB_PATH
from storytoon.background_schema import ROOT, STANDARD_LIGHTING_PRESETS, SVG_NS

ET.register_namespace("", SVG_NS)

RASTER_IMAGE_EXTENSIONS: frozenset[str] = frozenset({".png", ".jpg", ".jpeg", ".webp"})
_RASTER_MIME: dict[str, str] = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}


def build_default_raster_metadata(
    *,
    background_id: str,
    display_name: str,
    theme_id: str,
    location_type: str,
    source_rel_path: str,
    img_width: int,
    img_height: int,
    ground_alignment_y: int = 940,
    scene_description: str = "",
    time_of_day: str = "morning",
    lighting: str = "soft_daylight",
    source_attribution: str = "magnific_ai_imported",
    approval_status: str = "pending_review",
    version: int = 1,
    foreground_layer_path: str | None = None,
    walkable_area: dict[str, Any] | None = None,
    obstacle_areas: list[dict[str, Any]] | None = None,
    location_type_alias: str | None = None,
    environmental_features: list[str] | None = None,
    landmarks: dict[str, Any] | None = None,
    style_consistency: dict[str, Any] | None = None,
    optional_4k_asset_path: str | None = None,
    generation_provider: str | None = None,
    narrative_tags: list[str] | None = None,
    verified_visual_inspection: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Synthesize complete placement, scaling, camera, and lighting metadata for an imported raster background."""
    gy = float(max(780, min(1020, int(ground_alignment_y))))
    if walkable_area is not None:
        wa = {
            "x_min": int(walkable_area["x_min"]),
            "x_max": int(walkable_area["x_max"]),
            "y_min": int(walkable_area["y_min"]),
            "y_max": int(walkable_area["y_max"]),
        }
    else:
        wa = {
            "x_min": 280,
            "x_max": 1640,
            "y_min": int(max(760, gy - 25)),
            "y_max": int(min(1020, gy + 30)),
        }
    y_min = int(wa["y_min"])
    y_max = int(wa["y_max"])
    x_left = round(float(wa["x_min"]) + (float(wa["x_max"]) - float(wa["x_min"])) * 0.18, 1)
    x_mid = round((float(wa["x_min"]) + float(wa["x_max"])) * 0.5, 1)
    x_right = round(float(wa["x_min"]) + (float(wa["x_max"]) - float(wa["x_min"])) * 0.82, 1)
    if walkable_area is None:
        x_left, x_mid, x_right = 540.0, 960.0, 1380.0

    tags = list(
        dict.fromkeys(
            narrative_tags
            if narrative_tags is not None
            else [t for t in (location_type, location_type_alias, "conversation", "walkable") if t]
        )
    )
    return {
        "schema_version": "2.0",
        "background_id": background_id,
        "display_name": display_name,
        "theme_id": theme_id,
        "location_type": location_type,
        "location_type_alias": location_type_alias,
        "environment_type": location_type,
        "asset_format": "raster",
        "source": source_rel_path,
        "optional_4k_asset_path": optional_4k_asset_path,
        "generation_provider": generation_provider,
        "source_attribution": source_attribution,
        "scene_description": scene_description,
        "time_of_day": time_of_day,
        "lighting": lighting,
        "narrative_tags": tags,
        "environmental_features": list(environmental_features or []),
        "landmarks": dict(landmarks or {}),
        "style_consistency": dict(style_consistency or {}),
        "verified_visual_inspection": dict(verified_visual_inspection or {}),
        "walkable": True,
        "conversation_suitability": {
            "two_characters": True,
            "three_characters": True,
            "recommended_zones": ["left", "center", "right"],
        },
        "resolution": {
            "width": 1920,
            "height": 1080,
            "view_box": "0 0 1920 1080",
            "source_width": int(img_width),
            "source_height": int(img_height),
        },
        "foreground_layer_path": foreground_layer_path,
        "ground_anchors": {
            "default_y": gy,
            "left": {"x": x_left, "y": gy},
            "center": {"x": x_mid, "y": gy},
            "right": {"x": x_right, "y": gy},
        },
        "ground_profile": {
            "type": "flat_plane",
            "default_y": gy,
            "y_min": y_min,
            "y_max": y_max,
        },
        "placement_zones": {
            "left": {"x": x_left, "y": gy, "perspective_scale": 0.98, "safe_height_px": 705, "depth_order": "mid"},
            "center": {"x": x_mid, "y": gy, "perspective_scale": 1.0, "safe_height_px": 715, "depth_order": "mid"},
            "right": {"x": x_right, "y": gy, "perspective_scale": 0.98, "safe_height_px": 705, "depth_order": "mid"},
        },
        "walkable_area": wa,
        "obstacle_areas": list(obstacle_areas or []),
        "character_scaling": {
            "gajju_elephant": {"base_stage_height_px": 700, "min_scale": 0.68, "max_scale": 1.18},
            "meenu_deer": {"base_stage_height_px": 500, "min_scale": 0.68, "max_scale": 1.18},
            "chikki_squirrel": {"base_stage_height_px": 270, "min_scale": 0.68, "max_scale": 1.18},
            "koko_monkey": {"base_stage_height_px": 410, "min_scale": 0.68, "max_scale": 1.18},
            "ratio_gajju_to_chikki": 2.593,
            "ratio_gajju_to_meenu": 1.40,
        },
        "environmental_animations": {
            "sunbeam_pulse": {"target_id": "lighting", "min_opacity": 0.85, "max_opacity": 1.0, "period_s": 8.0},
        },
        "camera_limits": {"min_zoom": 1.0, "max_zoom": 1.25, "max_pan_x": 100, "max_pan_y": 60},
        "camera_safe_bounds": {"x_min": 140, "x_max": 1780, "y_top_min": 75, "y_bottom_max": 1035},
        "lighting_presets": {
            "morning": {"label": "Soft Morning Sunlight", "sky_tint": "#FFF1C9", "sky_tint_opacity": 0.10, "beam_color": "#FFF6CE", "beam_opacity": 0.22, "ambient_tint": "#FFEBC2", "ambient_opacity": 0.06},
            "day": {"label": "Bright Enchanted Day", "sky_tint": "#E3F6FF", "sky_tint_opacity": 0.05, "beam_color": "#FFFBEB", "beam_opacity": 0.16, "ambient_tint": "#FFFFFF", "ambient_opacity": 0.02},
            "sunset": {"label": "Golden Forest Sunset", "sky_tint": "#FF9E64", "sky_tint_opacity": 0.24, "beam_color": "#FFD180", "beam_opacity": 0.24, "ambient_tint": "#EA7B4A", "ambient_opacity": 0.10},
        },
        "review_status": approval_status,
        "version": int(version),
    }


def build_raster_background_svg_dom(
    raster_path: Path,
    metadata: dict[str, Any],
    *,
    base_root: Path = ROOT,
) -> ET.Element:
    """Wrap a validated PNG/JPG/WebP image in a 1920x1080 SVG rig without stretching or distortion."""
    ext = raster_path.suffix.lower()
    if ext not in RASTER_IMAGE_EXTENSIONS:
        raise ValueError(f"Unsupported raster background extension {ext!r}")
    if not raster_path.is_file():
        raise FileNotFoundError(f"Raster background missing: {raster_path}")

    mime = _RASTER_MIME[ext]
    b64 = base64.b64encode(raster_path.read_bytes()).decode("ascii")

    svg = ET.Element(f"{{{SVG_NS}}}svg", {"viewBox": "0 0 1920 1080", "width": "1920", "height": "1080"})
    cam_rig = ET.SubElement(svg, f"{{{SVG_NS}}}g", {"id": "camera_rig"})

    sky_g = ET.SubElement(cam_rig, f"{{{SVG_NS}}}g", {"id": "sky"})
    ET.SubElement(
        sky_g,
        f"{{{SVG_NS}}}rect",
        {"id": "sky_tint_overlay", "x": "0", "y": "0", "width": "1920", "height": "1080", "fill": "#FFF1C9", "opacity": "0"},
    )

    bg_g = ET.SubElement(cam_rig, f"{{{SVG_NS}}}g", {"id": "background_raster"})
    ET.SubElement(
        bg_g,
        f"{{{SVG_NS}}}image",
        {
            "id": "raster_backdrop_image",
            "x": "0",
            "y": "0",
            "width": "1920",
            "height": "1080",
            "preserveAspectRatio": "xMidYMid slice",
            "href": f"data:{mime};base64,{b64}",
        },
    )

    fg_rel = metadata.get("foreground_layer_path")
    if fg_rel:
        fg_abs = Path(fg_rel) if Path(fg_rel).is_absolute() else (base_root / fg_rel)
        if fg_abs.is_file() and fg_abs.suffix.lower() == ".svg":
            fg_doc = ET.parse(fg_abs).getroot()
            fg_g = ET.SubElement(cam_rig, f"{{{SVG_NS}}}g", {"id": "foreground"})
            for ch in list(fg_doc):
                fg_g.append(copy.deepcopy(ch))

    light_g = ET.SubElement(cam_rig, f"{{{SVG_NS}}}g", {"id": "lighting"})
    ET.SubElement(
        light_g,
        f"{{{SVG_NS}}}rect",
        {"id": "lighting_ambient_overlay", "x": "0", "y": "0", "width": "1920", "height": "1080", "fill": "#FFEBC2", "opacity": "0"},
    )
    return svg


def load_background(
    background_id: str,
    base_root: Path = ROOT,
    *,
    db_path: Path | str | None = None,
) -> tuple[ET.Element, dict[str, Any]]:
    """Load SVG or registered raster (PNG/JPG/WebP) background DOM and metadata cleanly."""
    bg_dir = base_root / "assets" / "themes" / "panchatantra" / "backgrounds" / background_id
    meta_path = bg_dir / "metadata.json"
    mag_meta_path = base_root / "assets" / "themes" / "panchatantra" / "magnific_imports" / "backgrounds" / f"{background_id}.metadata.json"

    meta: dict[str, Any] | None = None
    if meta_path.is_file():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    elif mag_meta_path.is_file():
        meta = json.loads(mag_meta_path.read_text(encoding="utf-8"))
    else:
        db_p = Path(db_path) if db_path is not None else (base_root / "database" / "storytoon.db" if (base_root / "database" / "storytoon.db").is_file() else DEFAULT_DB_PATH)
        if db_p.is_file():
            with sqlite3.connect(db_p) as conn:
                conn.row_factory = sqlite3.Row
                row = conn.execute("SELECT * FROM backgrounds WHERE background_id = ?;", (background_id,)).fetchone()
            if row:
                rel = row["asset_path"]
                abs_src = Path(rel) if Path(rel).is_absolute() else (base_root / rel)
                ext = abs_src.suffix.lower()
                img_w, img_h = int(row["width"]), int(row["height"])
                if ext in RASTER_IMAGE_EXTENSIONS and abs_src.is_file():
                    with Image.open(abs_src) as im:
                        img_w, img_h = im.size
                pz = json.loads(row["placement_zones_json"] or "{}") if row["placement_zones_json"] else {}
                meta = build_default_raster_metadata(
                    background_id=row["background_id"],
                    display_name=row["display_name"],
                    theme_id=row["theme_id"],
                    location_type=row["location_type"],
                    source_rel_path=rel,
                    img_width=img_w,
                    img_height=img_h,
                    ground_alignment_y=int(row["ground_alignment_y"]),
                    scene_description=row["scene_description"],
                    time_of_day=row["time_of_day"],
                    lighting=row["lighting"],
                    source_attribution=row["source_attribution"],
                    approval_status=row["approval_status"],
                    version=int(row["version"]),
                    foreground_layer_path=row["foreground_layer_path"],
                    walkable_area=pz.get("walkable_area"),
                    obstacle_areas=pz.get("obstacle_areas"),
                    location_type_alias=pz.get("location_type_alias"),
                    environmental_features=pz.get("environmental_features"),
                    landmarks=pz.get("landmarks"),
                    style_consistency=pz.get("style_consistency"),
                    optional_4k_asset_path=pz.get("optional_4k_asset_path"),
                    generation_provider=pz.get("generation_provider"),
                    narrative_tags=pz.get("narrative_tags"),
                    verified_visual_inspection=pz.get("verified_visual_inspection"),
                )
                if ext == ".svg":
                    meta["asset_format"] = "svg"

    if meta is None:
        raise FileNotFoundError(f"Background metadata missing: {meta_path}")

    src = Path(meta["source"])
    src_path = src if src.is_absolute() else (base_root / src)
    if src_path.suffix.lower() in RASTER_IMAGE_EXTENSIONS:
        root = build_raster_background_svg_dom(src_path, meta, base_root=base_root)
    else:
        root = ET.parse(src_path).getroot()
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
