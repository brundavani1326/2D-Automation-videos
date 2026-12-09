"""Deterministic animated environmental assets for Panchatantra Phase 2C.

Supports 6 reusable animated environmental asset families:
  1. butterfly
  2. falling_leaves
  3. water_droplets
  4. dust_particles
  5. magical_sparkles
  6. flower_petals

Each asset supports configurable position (x, y), scale, speed, duration,
intensity, and visibility, driven deterministically by elapsed time.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
ENV_ASSETS_DIR = ROOT_DIR / "assets" / "themes" / "panchatantra" / "env_assets"
THEME_ID = "panchatantra_enchanted_forest_v1"

ENV_ASSET_SPECS: dict[str, dict[str, Any]] = {
    "butterfly": {
        "asset_id": "butterfly",
        "display_name": "Forest Butterfly",
        "default_x": 960.0,
        "default_y": 540.0,
        "default_scale": 1.0,
        "default_speed": 1.0,
        "default_duration": 8.0,
        "default_intensity": 0.8,
        "width": 160,
        "height": 140,
        "recommended_depth": "foreground",
        "description": "Gentle fluttering monarch-saffron butterfly moving along an S-curve breeze.",
    },
    "falling_leaves": {
        "asset_id": "falling_leaves",
        "display_name": "Falling Forest Leaves",
        "default_x": 960.0,
        "default_y": 320.0,
        "default_scale": 1.0,
        "default_speed": 1.0,
        "default_duration": 10.0,
        "default_intensity": 0.75,
        "width": 360,
        "height": 280,
        "recommended_depth": "midground",
        "description": "Soft autumn-emerald leaves drifting downward with sinusoidal sway.",
    },
    "water_droplets": {
        "asset_id": "water_droplets",
        "display_name": "Water Droplets",
        "default_x": 980.0,
        "default_y": 720.0,
        "default_scale": 1.0,
        "default_speed": 1.2,
        "default_duration": 4.0,
        "default_intensity": 0.9,
        "width": 220,
        "height": 220,
        "recommended_depth": "foreground",
        "description": "Sparkling water drops falling from spout or splashing upward cleanly.",
    },
    "dust_particles": {
        "asset_id": "dust_particles",
        "display_name": "Forest Dust & Pollen Motes",
        "default_x": 960.0,
        "default_y": 600.0,
        "default_scale": 1.0,
        "default_speed": 0.7,
        "default_duration": 12.0,
        "default_intensity": 0.65,
        "width": 380,
        "height": 240,
        "recommended_depth": "foreground",
        "description": "Warm sunlit forest dust and pollen motes gently bobbing in sunlight.",
    },
    "magical_sparkles": {
        "asset_id": "magical_sparkles",
        "display_name": "Magical Sparkles",
        "default_x": 960.0,
        "default_y": 700.0,
        "default_scale": 1.0,
        "default_speed": 1.1,
        "default_duration": 6.0,
        "default_intensity": 0.9,
        "width": 240,
        "height": 240,
        "recommended_depth": "foreground",
        "description": "Golden storybook starlight sparkles rising around golden seeds and restored flowers.",
    },
    "flower_petals": {
        "asset_id": "flower_petals",
        "display_name": "Floating Flower Petals",
        "default_x": 960.0,
        "default_y": 640.0,
        "default_scale": 1.0,
        "default_speed": 0.9,
        "default_duration": 8.0,
        "default_intensity": 0.8,
        "width": 320,
        "height": 220,
        "recommended_depth": "foreground",
        "description": "Soft pink, marigold, and rose petals drifting across garden scenes.",
    },
}


def get_env_asset_state(
    asset_id: str,
    t: float,
    *,
    x: float | None = None,
    y: float | None = None,
    scale: float = 1.0,
    speed: float = 1.0,
    duration: float | None = None,
    intensity: float | None = None,
    visible: bool = True,
) -> dict[str, Any]:
    """Compute deterministic transform & sub-particle states for `asset_id` at time `t`."""
    if asset_id not in ENV_ASSET_SPECS:
        raise ValueError(f"Unknown environmental asset: {asset_id}")
    spec = ENV_ASSET_SPECS[asset_id]
    base_x = spec["default_x"] if x is None else float(x)
    base_y = spec["default_y"] if y is None else float(y)
    eff_dur = float(duration if duration is not None else spec["default_duration"])
    eff_int = max(0.0, min(1.0, float(intensity if intensity is not None else spec["default_intensity"])))
    eff_speed = max(0.05, float(speed))
    phase = (t * eff_speed) % max(0.25, eff_dur)
    norm = phase / max(0.25, eff_dur)

    items: list[dict[str, float | str]] = []
    if asset_id == "butterfly":
        flap = 0.35 + 0.65 * abs(math.sin(t * eff_speed * 6.5))
        drift_x = math.sin(norm * math.tau) * 85.0 * eff_int
        drift_y = math.sin(norm * math.tau * 2.0) * 28.0 * eff_int
        rot = math.cos(norm * math.tau) * 14.0
        items.append({
            "dx": round(drift_x, 2),
            "dy": round(drift_y, 2),
            "wing_scale_x": round(flap, 3),
            "rotate_deg": round(rot, 2),
            "opacity": 1.0 if visible else 0.0,
        })
        return {
            "asset_id": asset_id,
            "x": round(base_x + drift_x, 2),
            "y": round(base_y + drift_y, 2),
            "scale": scale,
            "visible": visible,
            "wing_scale_x": round(flap, 3),
            "rotate_deg": round(rot, 2),
            "items": items,
        }

    # Deterministic multi-particle deterministic state list
    count = max(3, min(8, round(4 + 4 * eff_int)))
    for idx in range(count):
        seed = (idx + 1) * 1.37
        local_norm = (norm + idx / count) % 1.0
        if asset_id == "falling_leaves":
            dx = (idx - count / 2.0) * 44.0 + math.sin(local_norm * math.tau + seed) * 28.0
            dy = -90.0 + local_norm * 195.0
            rot = math.sin(local_norm * math.tau + seed) * 35.0
            op = math.sin(local_norm * math.pi)
        elif asset_id == "water_droplets":
            dx = (idx - (count - 1) / 2.0) * 22.0 + math.sin(local_norm * 4.0 + seed) * 8.0
            dy = -65.0 + (local_norm ** 1.45) * 145.0
            rot = 0.0
            op = 1.0 - max(0.0, (local_norm - 0.82) / 0.18)
        elif asset_id == "dust_particles":
            dx = math.cos(seed * 2.1 + local_norm * math.tau) * (45.0 + idx * 14.0)
            dy = math.sin(seed * 1.7 + local_norm * math.tau) * (24.0 + idx * 7.0)
            rot = 0.0
            op = 0.25 + 0.65 * abs(math.sin(local_norm * math.pi + seed))
        elif asset_id == "magical_sparkles":
            ang = idx * (math.tau / count) + norm * math.tau * 0.5
            rad = (28.0 + 52.0 * local_norm) * (0.7 + 0.4 * eff_int)
            dx = math.cos(ang) * rad
            dy = math.sin(ang) * rad * 0.65 - local_norm * 42.0
            rot = local_norm * 90.0
            op = math.sin(local_norm * math.pi)
        else:  # flower_petals
            dx = -110.0 + local_norm * 220.0
            dy = -45.0 + math.sin(local_norm * math.tau + seed) * 36.0 + idx * 8.0
            rot = (local_norm * 180.0 + idx * 45.0) % 360.0
            op = math.sin(local_norm * math.pi)

        items.append({
            "index": idx,
            "dx": round(dx, 2),
            "dy": round(dy, 2),
            "rotate_deg": round(rot, 2),
            "scale": round(0.72 + (idx % 3) * 0.18, 2),
            "opacity": round(max(0.0, min(1.0, op * eff_int if visible else 0.0)), 3),
        })

    return {
        "asset_id": asset_id,
        "x": round(base_x, 2),
        "y": round(base_y, 2),
        "scale": scale,
        "visible": visible,
        "intensity": eff_int,
        "items": items,
    }


def render_env_asset_svg(asset_id: str, t: float = 0.4, intensity: float = 0.85) -> str:
    """Render standalone preview SVG for one environmental asset at sample time `t`."""
    spec = ENV_ASSET_SPECS[asset_id]
    w, h = spec["width"], spec["height"]
    cx, cy = w / 2.0, h / 2.0
    state = get_env_asset_state(asset_id, t, x=cx, y=cy, intensity=intensity, visible=True)

    parts: list[str] = []
    if asset_id == "butterfly":
        wsx = state["wing_scale_x"]
        rot = state["rotate_deg"]
        parts.append(
            f'<g transform="translate({cx:.1f} {cy:.1f}) rotate({rot:.1f})">'
            f'<g transform="scale({wsx:.3f} 1)">'
            '<path d="M -4 -2 C -32 -38, -56 -24, -42 2 C -52 16, -28 32, -4 10 Z" '
            'fill="#FB923C" stroke="#3B2E22" stroke-width="2.2" />'
            '<circle cx="-26" cy="-12" r="6" fill="#FEF08A" opacity="0.9" />'
            '<path d="M 4 -2 C 32 -38, 56 -24, 42 2 C 52 16, 28 32, 4 10 Z" '
            'fill="#F59E0B" stroke="#3B2E22" stroke-width="2.2" />'
            '<circle cx="26" cy="-12" r="6" fill="#FEF08A" opacity="0.9" />'
            '</g>'
            '<ellipse cx="0" cy="4" rx="4.5" ry="18" fill="#3B2E22" />'
            '<path d="M -2 -12 Q -10 -24 -16 -22 M 2 -12 Q 10 -24 16 -22" '
            'fill="none" stroke="#3B2E22" stroke-width="1.8" stroke-linecap="round" />'
            "</g>"
        )
    else:
        petal_colors = ["#F472B6", "#FB7185", "#FBBF24", "#FB923C"]
        leaf_colors = ["#4A8F4D", "#65A30D", "#D97706", "#84CC16"]
        for item in state["items"]:
            ix = cx + float(item["dx"]) * 0.72
            iy = cy + float(item["dy"]) * 0.72
            rot = float(item["rotate_deg"])
            sc = float(item["scale"])
            op = max(0.35, float(item["opacity"]))
            idx = int(item["index"])
            if asset_id == "falling_leaves":
                col = leaf_colors[idx % len(leaf_colors)]
                shape = f'<path d="M -14 0 Q 0 -14 16 0 Q 0 12 -14 0 Z" fill="{col}" stroke="#3B2E22" stroke-width="1.6" />'
            elif asset_id == "water_droplets":
                shape = '<path d="M 0 -12 C 8 -2, 8 8, 0 12 C -8 8, -8 -2, 0 -12 Z" fill="#38BDF8" stroke="#0284C7" stroke-width="1.6" />'
            elif asset_id == "dust_particles":
                shape = '<circle cx="0" cy="0" r="6.5" fill="#FEF08A" stroke="#F59E0B" stroke-width="1" />'
            elif asset_id == "magical_sparkles":
                shape = '<path d="M 0 -14 L 3.5 -3.5 L 14 0 L 3.5 3.5 L 0 14 L -3.5 3.5 L -14 0 L -3.5 -3.5 Z" fill="#FEF08A" stroke="#D97706" stroke-width="1.3" />'
            else:  # flower_petals
                col = petal_colors[idx % len(petal_colors)]
                shape = f'<ellipse cx="0" cy="0" rx="11" ry="6.5" fill="{col}" stroke="#3B2E22" stroke-width="1.4" />'
            parts.append(
                f'<g transform="translate({ix:.1f} {iy:.1f}) rotate({rot:.1f}) scale({sc:.2f})" opacity="{op:.2f}">{shape}</g>'
            )

    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">\n'
        + "".join(parts)
        + "\n</svg>\n"
    )


def generate_all_env_assets(base_dir: Path | None = None) -> list[dict[str, Any]]:
    """Save static SVG references & metadata.json for all 6 environmental assets."""
    target = base_dir or ENV_ASSETS_DIR
    target.mkdir(parents=True, exist_ok=True)
    generated: list[dict[str, Any]] = []
    for asset_id, spec in ENV_ASSET_SPECS.items():
        svg_path = target / f"{asset_id}.svg"
        svg_path.write_text(render_env_asset_svg(asset_id), encoding="utf-8")
        meta = {
            **spec,
            "theme_id": THEME_ID,
            "asset_path": str(svg_path.relative_to(ROOT_DIR)).replace("\\", "/"),
            "configurable_params": ["x", "y", "scale", "speed", "duration", "intensity", "visible"],
            "approval_status": "pending_review",
        }
        (target / f"{asset_id}.metadata.json").write_text(
            json.dumps(meta, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        generated.append(meta)
    return generated


if __name__ == "__main__":
    items = generate_all_env_assets()
    print(f"Generated {len(items)} Panchatantra environmental assets in {ENV_ASSETS_DIR}")
