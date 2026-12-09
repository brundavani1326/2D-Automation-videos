"""Prop attachment kinematics, interaction helpers, and visual sheet renderer.

Synchronizes props cleanly with Gajju's trunk tip and Chikki's paws without
breaking existing character SVG rigs, and renders preview PNGs for visual audit.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from storytoon.panchatantra_env_assets import (
    ENV_ASSETS_DIR,
    ENV_ASSET_SPECS,
    generate_all_env_assets,
    render_env_asset_svg,
)
from storytoon.panchatantra_prop_assets import (
    PROP_CATALOG,
    PROP_DEFINITIONS,
    PROPS_BASE_DIR,
    generate_all_props,
    get_prop_definition,
    load_prop_svg,
)

ROOT_DIR = Path(__file__).resolve().parent.parent
ANIMALS_DIR = ROOT_DIR / "assets" / "themes" / "panchatantra" / "characters"
PREVIEWS_DIR = ROOT_DIR / "assets" / "themes" / "panchatantra" / "previews"


# Local rig joint points matching Phase 2A Gajju & Chikki SVG coordinate systems
CHARACTER_JOINT_ANCHORS: dict[str, dict[str, Any]] = {
    "gajju_elephant": {
        "viewbox_width": 760,
        "viewbox_height": 720,
        "ground_y": 668,
        "anchor_x": 355,
        "joints": {
            "trunk_tip": {"x": 636.0, "y": 386.0, "pivot_x": 596.0, "pivot_y": 386.0},
            "ground_front": {"x": 565.0, "y": 668.0},
        },
    },
    "chikki_squirrel": {
        "viewbox_width": 520,
        "viewbox_height": 560,
        "ground_y": 516,
        "anchor_x": 265,
        "joints": {
            "right_paw": {"x": 328.0, "y": 342.0, "pivot_x": 308.0, "pivot_y": 340.0},
            "left_paw": {"x": 364.0, "y": 326.0, "pivot_x": 346.0, "pivot_y": 326.0},
            "ground_front": {"x": 392.0, "y": 516.0},
        },
    },
}


def compute_attached_prop_placement(
    character_id: str,
    joint_name: str,
    prop_id: str,
    *,
    char_scene_x: float = 0.0,
    char_ground_y: float = 950.0,
    char_scale: float = 1.0,
    facing: int = 1,
    joint_offset_dx: float = 0.0,
    joint_offset_dy: float = 0.0,
    joint_rotate_deg: float = 0.0,
    prop_scale: float | None = None,
) -> dict[str, Any]:
    """Compute exact scene-space coordinates & scale for attaching a prop to a joint."""
    if character_id not in CHARACTER_JOINT_ANCHORS:
        raise ValueError(f"Unsupported character '{character_id}' for prop attachment")
    char_spec = CHARACTER_JOINT_ANCHORS[character_id]
    if joint_name not in char_spec["joints"]:
        raise ValueError(f"Unknown joint '{joint_name}' for '{character_id}'")

    prop_meta = get_prop_definition(prop_id)
    hold_anchor = prop_meta["hold_anchor"]
    joint = char_spec["joints"][joint_name]

    # Map rig local (x, y) into scene pixels relative to character ground anchor
    rel_x = (joint["x"] + joint_offset_dx - char_spec["anchor_x"]) * facing * char_scale
    rel_y = (joint["y"] + joint_offset_dy - char_spec["ground_y"]) * char_scale

    attach_key = "gajju_trunk" if character_id == "gajju_elephant" else "chikki_paw"
    rec_scale = prop_meta.get("attachment_points", {}).get(attach_key, {}).get("recommended_scale", 0.7)
    eff_scale = (prop_scale if prop_scale is not None else rec_scale) * char_scale

    return {
        "character_id": character_id,
        "joint": joint_name,
        "prop_id": prop_id,
        "scene_x": round(char_scene_x + rel_x, 2),
        "scene_y": round(char_ground_y + rel_y, 2),
        "hold_anchor_x": hold_anchor["x"],
        "hold_anchor_y": hold_anchor["y"],
        "scale": round(eff_scale, 3),
        "rotate_deg": round(joint_rotate_deg * facing, 2),
        "flip_x": facing < 0,
    }


def evaluate_prop_interaction(
    interaction_type: str,
    prop_id: str,
    progress: float,
    *,
    start_x: float = 0.0,
    start_y: float = 0.0,
    end_x: float = 0.0,
    end_y: float = 0.0,
) -> dict[str, Any]:
    """Evaluate prop visual state & motion delta across normalized progress [0..1]."""
    p = max(0.0, min(1.0, float(progress)))
    meta = get_prop_definition(prop_id)
    states = meta.get("states", ["normal"])
    state = meta.get("default_state", "normal")
    dx = (end_x - start_x) * p
    dy = (end_y - start_y) * p
    rot = 0.0
    scale_mul = 1.0
    opacity = 1.0

    if interaction_type == "pick_up":
        dy -= math.sin(p * math.pi * 0.5) * 42.0
        rot = -8.0 * p
    elif interaction_type == "carry":
        dy += math.sin(p * math.tau * 2.0) * 6.0
        rot = math.sin(p * math.tau) * 5.0
    elif interaction_type == "drop":
        dy += (p ** 2) * 46.0
        rot = 12.0 * (1.0 - p)
    elif interaction_type == "push":
        dx += 58.0 * p
        rot = 6.0 * math.sin(p * math.pi)
    elif interaction_type == "water":
        if "pouring_water" in states:
            state = "pouring_water" if 0.2 <= p <= 0.85 else ("tilted" if p > 0.1 else "standing")
        rot = 12.0 * math.sin(p * math.pi)
    elif interaction_type == "plant":
        if "planted" in states and p >= 0.45:
            state = "planted"
        elif "seedling" in states and p >= 0.6:
            state = "seedling"
    elif interaction_type == "glow":
        if "glowing" in states:
            state = "glowing"
        scale_mul = 1.0 + 0.06 * math.sin(p * math.tau)
    elif interaction_type == "damage":
        if "damaged" in states:
            state = "damaged"
        rot = 10.0 * math.sin(p * math.pi)
    elif interaction_type == "restore":
        if "restored" in states:
            state = "restored" if p >= 0.35 else ("damaged" if "damaged" in states else meta["default_state"])
        elif "fully_grown" in states:
            state = "fully_grown" if p >= 0.6 else "growing"
        scale_mul = 0.94 + 0.08 * p
    elif interaction_type == "reveal":
        opacity = min(1.0, 0.2 + 0.8 * p)
        scale_mul = 0.78 + 0.22 * math.sin(min(1.0, p) * math.pi * 0.5)

    return {
        "prop_id": prop_id,
        "interaction": interaction_type,
        "progress": round(p, 3),
        "state": state,
        "dx": round(dx, 2),
        "dy": round(dy, 2),
        "rotate_deg": round(rot, 2),
        "scale_mul": round(scale_mul, 3),
        "opacity": round(opacity, 3),
    }


def _strip_svg_outer(svg_text: str) -> str:
    start = svg_text.find("<svg")
    if start == -1:
        return svg_text
    open_end = svg_text.find(">", start)
    close_idx = svg_text.rfind("</svg>")
    if open_end == -1 or close_idx == -1:
        return svg_text
    return svg_text[open_end + 1 : close_idx]


def _render_prop_card_html(prop_id: str, state: str | None = None) -> str:
    meta = get_prop_definition(prop_id)
    chosen = state or meta["default_state"]
    svg_xml = load_prop_svg(prop_id, chosen)
    return (
        f'<div class="card"><div class="stage">{svg_xml}</div>'
        f'<div class="title">{meta["display_name"]}</div>'
        f'<div class="sub">{prop_id} ({chosen}) &bull; {meta["width"]}x{meta["height"]}</div>'
        "</div>"
    )


def _render_character_prop_demo_svg(character_id: str, prop_id: str, state: str, joint_name: str, scale: float) -> str:
    char_svg_path = ANIMALS_DIR / character_id / "base.svg"
    if not char_svg_path.exists():
        char_svg_path = ANIMALS_DIR / character_id / "character.svg"
    char_svg = char_svg_path.read_text(encoding="utf-8") if char_svg_path.exists() else ""
    char_inner = _strip_svg_outer(char_svg)
    char_spec = CHARACTER_JOINT_ANCHORS[character_id]
    vw, vh = char_spec["viewbox_width"], char_spec["viewbox_height"]

    prop_meta = get_prop_definition(prop_id)
    prop_svg = load_prop_svg(prop_id, state)
    prop_inner = _strip_svg_outer(prop_svg)
    joint = char_spec["joints"][joint_name]
    hold = prop_meta["hold_anchor"]

    # Namespace <defs> IDs in prop to avoid clashes with character SVG defs
    prop_inner = prop_inner.replace('id="', f'id="p_{prop_id}_').replace('url(#', f'url(#p_{prop_id}_')

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="380" height="320" viewBox="0 0 {vw} {vh}">'
        '<rect x="0" y="0" width="100%" height="100%" fill="#F8FAFC" rx="18" />'
        f'<ellipse cx="{char_spec["anchor_x"]}" cy="{char_spec["ground_y"]}" rx="140" ry="18" fill="#CBD5E1" opacity="0.55" />'
        f"{char_inner}"
        f'<g id="attached_prop" transform="translate({joint["x"]} {joint["y"]}) scale({scale}) translate({-hold["x"]} {-hold["y"]})">'
        f"{prop_inner}"
        "</g>"
        "</svg>"
    )


def render_prop_visual_previews() -> dict[str, str]:
    """Use Playwright Chromium to render individual prop PNGs and comparison sheets."""
    from playwright.sync_api import sync_playwright

    generate_all_props()
    generate_all_env_assets()
    PREVIEWS_DIR.mkdir(parents=True, exist_ok=True)

    rendered_paths: dict[str, str] = {}

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1600, "height": 1100}, device_scale_factor=1)

        # 1. Individual prop preview PNGs
        for spec in PROP_DEFINITIONS:
            pid = spec["prop_id"]
            svg_xml = load_prop_svg(pid, spec["default_state"])
            w, h = max(320, spec["width"] + 80), max(280, spec["height"] + 90)
            html = (
                "<!doctype html><html><body style='margin:0;background:#FFFDF7;display:flex;"
                "flex-direction:column;align-items:center;justify-content:center;font-family:Segoe UI,sans-serif;"
                f"width:{w}px;height:{h}px;'>"
                f"<div>{svg_xml}</div>"
                f"<div style='font-size:15px;font-weight:700;color:#3B2E22'>{spec['display_name']}</div>"
                f"<div style='font-size:12px;color:#64748B'>{pid} ({spec['default_state']})</div>"
                "</body></html>"
            )
            page.set_viewport_size({"width": w, "height": h})
            page.set_content(html)
            out_png = PROPS_BASE_DIR / pid / "preview.png"
            page.screenshot(path=str(out_png))
            rendered_paths[f"prop_{pid}"] = str(out_png)

        # 2. Combined 10-prop comparison sheet
        cards = "".join(_render_prop_card_html(spec["prop_id"]) for spec in PROP_DEFINITIONS)
        sheet_html = (
            "<!doctype html><html><head><style>"
            "body{margin:0;padding:24px;background:#FFFBF0;font-family:'Segoe UI',sans-serif;color:#292524;}"
            "h1{margin:0 0 16px;font-size:24px;} .grid{display:grid;grid-template-columns:repeat(5,1fr);gap:14px;}"
            ".card{background:#fff;border:2px solid #E7D8C1;border-radius:14px;padding:12px;text-align:center;"
            "box-shadow:0 3px 10px rgba(0,0,0,0.06);display:flex;flex-direction:column;align-items:center;}"
            ".stage{height:180px;display:flex;align-items:center;justify-content:center;width:100%;}"
            ".stage svg{max-width:100%;max-height:175px;}"
            ".title{font-weight:700;font-size:15px;margin-top:6px;}.sub{font-size:12px;color:#78716C;}"
            "</style></head><body>"
            "<h1>Panchatantra Phase 2C — 10 Story Props Comparison Sheet</h1>"
            f"<div class='grid'>{cards}</div></body></html>"
        )
        page.set_viewport_size({"width": 1520, "height": 680})
        page.set_content(sheet_html)
        sheet_png = PREVIEWS_DIR / "prop_comparison_sheet.png"
        page.screenshot(path=str(sheet_png), full_page=True)
        rendered_paths["prop_comparison_sheet"] = str(sheet_png)

        # 3. States & Character Attachment Sheet
        state_cards = "".join([
            _render_prop_card_html("colorful_flower_plant", "healthy"),
            _render_prop_card_html("colorful_flower_plant", "damaged"),
            _render_prop_card_html("colorful_flower_plant", "restored"),
            _render_prop_card_html("golden_seed", "normal"),
            _render_prop_card_html("golden_seed", "glowing"),
            _render_prop_card_html("golden_seed", "planted"),
            _render_prop_card_html("watering_pot", "standing"),
            _render_prop_card_html("watering_pot", "pouring_water"),
            _render_prop_card_html("growing_plant", "seedling"),
            _render_prop_card_html("growing_plant", "fully_grown"),
        ])
        gajju_pot = _render_character_prop_demo_svg("gajju_elephant", "watering_pot", "pouring_water", "trunk_tip", 0.85)
        gajju_branch = _render_character_prop_demo_svg("gajju_elephant", "fallen_branch", "normal", "trunk_tip", 0.85)
        chikki_seed = _render_character_prop_demo_svg("chikki_squirrel", "golden_seed", "glowing", "right_paw", 0.62)
        chikki_mango = _render_character_prop_demo_svg("chikki_squirrel", "mango_fruit", "normal", "right_paw", 0.56)

        interact_html = (
            "<!doctype html><html><head><style>"
            "body{margin:0;padding:24px;background:#F8FAFC;font-family:'Segoe UI',sans-serif;color:#1E293B;}"
            "h1,h2{margin:0 0 12px;} .grid5{display:grid;grid-template-columns:repeat(5,1fr);gap:12px;margin-bottom:20px;}"
            ".grid4{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;}"
            ".card{background:#fff;border:2px solid #CBD5E1;border-radius:12px;padding:10px;text-align:center;}"
            ".stage{height:150px;display:flex;align-items:center;justify-content:center;}"
            ".stage svg{max-width:100%;max-height:146px;} .title{font-weight:700;font-size:13px;}"
            ".sub{font-size:11px;color:#64748B;}"
            ".demo{background:#fff;border:2px solid #93C5FD;border-radius:14px;padding:10px;text-align:center;}"
            "</style></head><body>"
            "<h1>Prop States &amp; Character Attachment Interactions</h1>"
            f"<div class='grid5'>{state_cards}</div>"
            "<h2>Gajju Trunk &amp; Chikki Paw Prop Attachments</h2>"
            "<div class='grid4'>"
            f"<div class='demo'>{gajju_pot}<div class='title'>Gajju Trunk &rarr; Watering Pot</div></div>"
            f"<div class='demo'>{gajju_branch}<div class='title'>Gajju Trunk &rarr; Fallen Branch</div></div>"
            f"<div class='demo'>{chikki_seed}<div class='title'>Chikki Paw &rarr; Golden Seed</div></div>"
            f"<div class='demo'>{chikki_mango}<div class='title'>Chikki Paw &rarr; Mango Fruit</div></div>"
            "</div></body></html>"
        )
        page.set_viewport_size({"width": 1520, "height": 960})
        page.set_content(interact_html)
        states_png = PREVIEWS_DIR / "prop_states_and_interactions.png"
        page.screenshot(path=str(states_png), full_page=True)
        rendered_paths["prop_states_and_interactions"] = str(states_png)

        # 4. Environmental Assets Sheet
        env_cards = ""
        for eid, espec in ENV_ASSET_SPECS.items():
            svg_xml = render_env_asset_svg(eid)
            env_cards += (
                f"<div class='card'><div class='stage'>{svg_xml}</div>"
                f"<div class='title'>{espec['display_name']}</div>"
                f"<div class='sub'>{eid} &bull; {espec['recommended_depth']}</div></div>"
            )
        env_html = (
            "<!doctype html><html><head><style>"
            "body{margin:0;padding:24px;background:#F0FDF4;font-family:'Segoe UI',sans-serif;color:#1E293B;}"
            ".grid3{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;}"
            ".card{background:#fff;border:2px solid #BBF7D0;border-radius:14px;padding:12px;text-align:center;}"
            ".stage{height:190px;display:flex;align-items:center;justify-content:center;}"
            ".stage svg{max-width:100%;max-height:185px;} .title{font-weight:700;font-size:15px;}.sub{font-size:12px;color:#475569;}"
            "</style></head><body>"
            "<h1>Panchatantra Phase 2C — 6 Animated Environmental Assets</h1>"
            f"<div class='grid3'>{env_cards}</div></body></html>"
        )
        page.set_viewport_size({"width": 1240, "height": 680})
        page.set_content(env_html)
        env_png = PREVIEWS_DIR / "env_assets_sheet.png"
        page.screenshot(path=str(env_png), full_page=True)
        rendered_paths["env_assets_sheet"] = str(env_png)

        browser.close()

    return rendered_paths


if __name__ == "__main__":
    outs = render_prop_visual_previews()
    print(json.dumps(outs, indent=2))
