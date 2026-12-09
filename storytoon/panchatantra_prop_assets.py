"""Reusable 2D SVG prop generator and metadata repository for Panchatantra Phase 2C.

Generates 10 original storybook SVG props (with multi-state variants where
applicable) cleanly separated from character SVG rigs, featuring ground anchors,
hold anchors for Gajju's trunk tip and Chikki's paws, and foreground/background
placement metadata.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
PROPS_BASE_DIR = ROOT_DIR / "assets" / "themes" / "panchatantra" / "props"
THEME_ID = "panchatantra_enchanted_forest_v1"

INK_DARK = "#3B2E22"
INK_SOFT = "#4A3828"


def _svg_wrap(width: int, height: int, body: str, defs: str = "") -> str:
    defs_block = f"<defs>{defs}</defs>" if defs else ""
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}">\n'
        f"{defs_block}\n"
        f'<g id="prop_root">\n{body}\n</g>\n'
        "</svg>\n"
    )


def _bloom_group(
    cx: float,
    cy: float,
    stem_dx: float,
    stem_len: float,
    petal_color: str,
    petal_r: float = 11.5,
    center_r: float = 7.0,
    droop_deg: float = 0.0,
    wilted: bool = False,
    leaf_side: int = -1,
) -> str:
    """Render a single storybook flower matching Chikki's Flower Garden palette."""
    # Stem goes from (cx, cy) upward to flower head
    mid_x = cx + stem_dx * 0.45 - 6.0 * leaf_side
    mid_y = cy - stem_len * 0.5
    head_x = cx + stem_dx
    head_y = cy - stem_len

    leaf_y = cy - stem_len * 0.34
    leaf_x = cx + stem_dx * 0.25
    if leaf_side < 0:
        leaf_path = (
            f"M {leaf_x:.1f} {leaf_y:.1f} "
            f"Q {leaf_x - 22:.1f} {leaf_y - 16:.1f} {leaf_x - 26:.1f} {leaf_y - 1:.1f} "
            f"Q {leaf_x - 11:.1f} {leaf_y + 6:.1f} {leaf_x:.1f} {leaf_y:.1f}"
        )
    else:
        leaf_path = (
            f"M {leaf_x:.1f} {leaf_y:.1f} "
            f"Q {leaf_x + 22:.1f} {leaf_y - 16:.1f} {leaf_x + 26:.1f} {leaf_y - 1:.1f} "
            f"Q {leaf_x + 11:.1f} {leaf_y + 6:.1f} {leaf_x:.1f} {leaf_y:.1f}"
        )

    petals = []
    num_petals = 5 if wilted else 6
    rx = petal_r * (0.85 if wilted else 1.0)
    ry = petal_r * (0.55 if wilted else 0.72)
    dist = petal_r * 1.15
    for idx in range(num_petals):
        if wilted and idx in (1, 2):
            continue
        ang_deg = idx * (360.0 / 6.0) + droop_deg
        ang = math.radians(ang_deg)
        px = dist * math.cos(ang)
        py = dist * math.sin(ang)
        petals.append(
            f'<ellipse cx="{px:.1f}" cy="{py:.1f}" rx="{rx:.1f}" ry="{ry:.1f}" '
            f'transform="rotate({ang_deg:.1f} {px:.1f} {py:.1f})" '
            f'fill="{petal_color}" stroke="{INK_DARK}" stroke-width="1.8" />'
        )
    head_rot = f" rotate({droop_deg:.1f})" if droop_deg else ""
    return (
        f'<g class="flower-stem">'
        f'<path d="M {cx:.1f} {cy:.1f} Q {mid_x:.1f} {mid_y:.1f} {head_x:.1f} {head_y:.1f}" '
        f'fill="none" stroke="#2D6A3E" stroke-width="4.2" stroke-linecap="round" />'
        f'<path d="{leaf_path}" fill="#4A8F4D" stroke="{INK_DARK}" stroke-width="1.6" />'
        f'<g transform="translate({head_x:.1f} {head_y:.1f}){head_rot}">'
        + "".join(petals)
        + f'<circle cx="0" cy="0" r="{center_r:.1f}" fill="#F4B942" stroke="{INK_DARK}" stroke-width="1.8" />'
        f'<circle cx="-2" cy="-2" r="{center_r * 0.35:.1f}" fill="#FEF3C7" opacity="0.8" />'
        f"</g></g>"
    )


def _render_colorful_flower_plant(state: str) -> str:
    defs = (
        '<radialGradient id="flower_glow" cx="50%" cy="45%" r="52%">'
        '<stop offset="0%" stop-color="#FDE68A" stop-opacity="0.72" />'
        '<stop offset="65%" stop-color="#FBBF24" stop-opacity="0.22" />'
        '<stop offset="100%" stop-color="#FBBF24" stop-opacity="0" />'
        "</radialGradient>"
    )
    if state == "damaged":
        soil = (
            '<ellipse cx="120" cy="212" rx="68" ry="15" fill="#7C5836" stroke="#3B2E22" stroke-width="2" />'
            '<ellipse cx="120" cy="208" rx="54" ry="9" fill="#926A43" opacity="0.7" />'
            '<ellipse cx="78" cy="216" rx="8" ry="4" fill="#F472B6" stroke="#3B2E22" stroke-width="1.3" transform="rotate(-18 78 216)" />'
            '<ellipse cx="154" cy="218" rx="8.5" ry="4.2" fill="#FB7185" stroke="#3B2E22" stroke-width="1.3" transform="rotate(22 154 218)" />'
            '<ellipse cx="116" cy="221" rx="7.5" ry="3.8" fill="#FBBF24" stroke="#3B2E22" stroke-width="1.3" transform="rotate(8 116 221)" />'
        )
        tufts = (
            '<path d="M 88 206 Q 74 188 68 196 M 120 205 Q 134 186 144 195" '
            'fill="none" stroke="#6B7C3B" stroke-width="2.6" stroke-linecap="round" />'
        )
        # Bent & wilted flowers
        stems = (
            _bloom_group(92, 206, -34, 62, "#D889A8", petal_r=9.5, center_r=6.0, droop_deg=55.0, wilted=True, leaf_side=-1)
            + _bloom_group(120, 205, 22, 86, "#D8A657", petal_r=10.5, center_r=6.4, droop_deg=68.0, wilted=True, leaf_side=1)
            + _bloom_group(148, 207, 36, 56, "#D67A89", petal_r=9.2, center_r=5.8, droop_deg=72.0, wilted=True, leaf_side=1)
        )
        return _svg_wrap(240, 240, soil + tufts + stems, defs=defs)

    glow = ""
    sparkles = ""
    if state == "restored":
        glow = '<ellipse cx="120" cy="118" rx="92" ry="86" fill="url(#flower_glow)" />'
        sparkles = (
            '<g fill="#FEF08A" stroke="#D97706" stroke-width="1">'
            '<path d="M 50 74 L 53 82 L 61 85 L 53 88 L 50 96 L 47 88 L 39 85 L 47 82 Z" />'
            '<path d="M 188 68 L 191 75 L 198 78 L 191 81 L 188 88 L 185 81 L 178 78 L 185 75 Z" />'
            '<circle cx="120" cy="40" r="4" /><circle cx="78" cy="52" r="3.2" /><circle cx="164" cy="50" r="3.5" />'
            "</g>"
        )

    soil = (
        '<ellipse cx="120" cy="212" rx="70" ry="15" fill="#3F8E46" stroke="#2B2118" stroke-width="2" />'
        '<ellipse cx="120" cy="208" rx="56" ry="10" fill="#52AD57" opacity="0.85" />'
    )
    grass = (
        '<path d="M 74 208 Q 62 182 54 172 Q 70 184 80 207 Z" fill="#3F8E46" stroke="#2B2118" stroke-width="1.3" />'
        '<path d="M 164 208 Q 178 182 186 172 Q 170 184 158 207 Z" fill="#3F8E46" stroke="#2B2118" stroke-width="1.3" />'
    )
    flowers = (
        _bloom_group(92, 206, -18, 92, "#F472B6", petal_r=11.5, center_r=7.0, leaf_side=-1)
        + _bloom_group(150, 206, 20, 88, "#FB7185", petal_r=11.0, center_r=6.8, leaf_side=1)
        + _bloom_group(120, 205, 0, 118, "#FBBF24", petal_r=13.0, center_r=8.0, leaf_side=-1)
    )
    return _svg_wrap(240, 240, glow + soil + grass + flowers + sparkles, defs=defs)


def _render_golden_seed(state: str) -> str:
    defs = (
        '<linearGradient id="seed_gold" x1="25%" y1="15%" x2="80%" y2="85%">'
        '<stop offset="0%" stop-color="#FEF08A" />'
        '<stop offset="48%" stop-color="#FBBF24" />'
        '<stop offset="100%" stop-color="#B45309" />'
        "</linearGradient>"
        '<radialGradient id="seed_aura" cx="50%" cy="50%" r="50%">'
        '<stop offset="0%" stop-color="#FEF9C3" stop-opacity="0.92" />'
        '<stop offset="55%" stop-color="#FBBF24" stop-opacity="0.38" />'
        '<stop offset="100%" stop-color="#FBBF24" stop-opacity="0" />'
        "</radialGradient>"
    )
    seed_shape = (
        '<g id="golden_seed_body">'
        '<path d="M 90 38 C 118 62, 130 96, 114 124 C 103 140, 77 140, 66 124 '
        'C 50 96, 62 62, 90 38 Z" fill="url(#seed_gold)" stroke="#3B2E22" stroke-width="2.6" />'
        '<path d="M 90 47 C 102 64, 108 92, 98 118" fill="none" stroke="#92400E" stroke-width="1.8" opacity="0.55" />'
        '<path d="M 76 74 C 70 86, 70 100, 76 112" fill="none" stroke="#FEF9C3" stroke-width="3.2" stroke-linecap="round" opacity="0.88" />'
        '<path d="M 90 38 Q 95 24 106 24 Q 98 34 90 38 Z" fill="#65A30D" stroke="#3B2E22" stroke-width="1.6" />'
        "</g>"
    )
    if state == "glowing":
        aura = '<circle cx="90" cy="92" r="74" fill="url(#seed_aura)" />'
        rays = (
            '<g fill="#FEF08A" stroke="#D97706" stroke-width="1">'
            '<path d="M 36 62 L 39 70 L 47 73 L 39 76 L 36 84 L 33 76 L 25 73 L 33 70 Z" />'
            '<path d="M 142 54 L 145 61 L 152 64 L 145 67 L 142 74 L 139 67 L 132 64 L 139 61 Z" />'
            '<circle cx="136" cy="122" r="4.5" /><circle cx="44" cy="116" r="3.8" />'
            "</g>"
        )
        shadow = '<ellipse cx="90" cy="150" rx="34" ry="8" fill="#5D4037" opacity="0.18" />'
        return _svg_wrap(180, 180, aura + shadow + seed_shape + rays, defs=defs)

    if state == "planted":
        aura = '<circle cx="90" cy="108" r="56" fill="url(#seed_aura)" opacity="0.65" />'
        mound_back = '<ellipse cx="90" cy="136" rx="58" ry="18" fill="#6D4C41" stroke="#3B2E22" stroke-width="2.2" />'
        seed_buried = (
            '<defs><clipPath id="soil_clip"><rect x="0" y="0" width="180" height="134" /></clipPath></defs>'
            '<g clip-path="url(#soil_clip)" transform="translate(0 18)">'
            + seed_shape
            + "</g>"
        )
        mound_front = (
            '<path d="M 32 138 Q 90 122 148 138 Q 140 158 90 158 Q 40 158 32 138 Z" '
            'fill="#8D6E63" stroke="#3B2E22" stroke-width="2.2" />'
            '<circle cx="64" cy="144" r="3.5" fill="#5D4037" />'
            '<circle cx="114" cy="146" r="4" fill="#5D4037" />'
        )
        return _svg_wrap(180, 180, aura + mound_back + seed_buried + mound_front, defs=defs)

    shadow = '<ellipse cx="90" cy="150" rx="32" ry="8" fill="#5D4037" opacity="0.22" />'
    return _svg_wrap(180, 180, shadow + seed_shape, defs=defs)


def _render_wooden_basket(state: str) -> str:
    defs = (
        '<linearGradient id="basket_wood" x1="0%" y1="0%" x2="0%" y2="100%">'
        '<stop offset="0%" stop-color="#D99B52" />'
        '<stop offset="55%" stop-color="#B87633" />'
        '<stop offset="100%" stop-color="#8A521E" />'
        "</linearGradient>"
        '<linearGradient id="basket_rim" x1="0%" y1="0%" x2="100%" y2="0%">'
        '<stop offset="0%" stop-color="#A66729" />'
        '<stop offset="50%" stop-color="#E2A863" />'
        '<stop offset="100%" stop-color="#9A5D22" />'
        "</linearGradient>"
    )
    handle = (
        '<path d="M 64 114 C 66 36, 194 36, 196 114" fill="none" stroke="#8A521E" stroke-width="14" stroke-linecap="round" />'
        '<path d="M 64 114 C 66 36, 194 36, 196 114" fill="none" stroke="#3B2E22" stroke-width="17" stroke-linecap="round" opacity="0.25" />'
        '<path d="M 64 114 C 66 36, 194 36, 196 114" fill="none" stroke="#D99B52" stroke-width="8" stroke-linecap="round" />'
        '<path d="M 64 114 C 66 36, 194 36, 196 114" fill="none" stroke="#3B2E22" stroke-width="2.2" />'
    )
    interior = '<ellipse cx="130" cy="112" rx="76" ry="18" fill="#5E3512" stroke="#3B2E22" stroke-width="2.4" />'
    contents = ""
    if state in ("filled", "tilted"):
        contents = (
            '<g id="basket_contents">'
            '<ellipse cx="102" cy="105" rx="21" ry="16" transform="rotate(-18 102 105)" fill="#FBBF24" stroke="#3B2E22" stroke-width="2" />'
            '<ellipse cx="96" cy="100" rx="9" ry="6" fill="#EF4444" opacity="0.45" />'
            '<ellipse cx="134" cy="100" rx="22" ry="17" transform="rotate(8 134 100)" fill="#F59E0B" stroke="#3B2E22" stroke-width="2" />'
            '<ellipse cx="158" cy="107" rx="19" ry="14" transform="rotate(24 158 107)" fill="#FCD34D" stroke="#3B2E22" stroke-width="2" />'
            '<path d="M 86 96 Q 74 82 88 78 Q 98 84 86 96 Z" fill="#4A8F4D" stroke="#3B2E22" stroke-width="1.5" />'
            '<circle cx="116" cy="91" r="9" fill="#F472B6" stroke="#3B2E22" stroke-width="1.6" />'
            '<circle cx="116" cy="91" r="3.5" fill="#FBBF24" />'
            "</g>"
        )

    body = (
        '<path d="M 52 114 L 70 184 Q 130 202 190 184 L 208 114 Q 130 132 52 114 Z" '
        'fill="url(#basket_wood)" stroke="#3B2E22" stroke-width="2.6" />'
        '<path d="M 60 138 Q 130 156 200 138" fill="none" stroke="#5E3512" stroke-width="2.4" />'
        '<path d="M 66 162 Q 130 179 194 162" fill="none" stroke="#5E3512" stroke-width="2.4" />'
        '<path d="M 92 121 L 98 190 M 130 124 L 130 193 M 168 121 L 162 190" '
        'fill="none" stroke="#5E3512" stroke-width="2.2" opacity="0.7" />'
        '<path d="M 48 114 Q 130 134 212 114 Q 214 123 206 126 Q 130 144 54 126 Q 46 123 48 114 Z" '
        'fill="url(#basket_rim)" stroke="#3B2E22" stroke-width="2.4" />'
    )
    group_inner = handle + interior + contents + body
    if state == "tilted":
        shadow = '<ellipse cx="136" cy="200" rx="76" ry="12" fill="#3B2E22" opacity="0.16" />'
        tilted_g = f'<g transform="rotate(26 130 152)">{group_inner}</g>'
        spill = (
            '<g transform="translate(206 184) rotate(22)">'
            '<ellipse cx="0" cy="0" rx="18" ry="13" fill="#FBBF24" stroke="#3B2E22" stroke-width="2" />'
            '<ellipse cx="-4" cy="-3" rx="7" ry="4" fill="#FEF3C7" opacity="0.6" />'
            "</g>"
        )
        return _svg_wrap(260, 220, shadow + tilted_g + spill, defs=defs)

    shadow = '<ellipse cx="130" cy="198" rx="72" ry="12" fill="#3B2E22" opacity="0.18" />'
    return _svg_wrap(260, 220, shadow + group_inner, defs=defs)


def _render_mango_fruit() -> str:
    defs = (
        '<radialGradient id="mango_grad" cx="35%" cy="30%" r="72%">'
        '<stop offset="0%" stop-color="#FEF08A" />'
        '<stop offset="45%" stop-color="#FBBF24" />'
        '<stop offset="82%" stop-color="#EA580C" />'
        '<stop offset="100%" stop-color="#C2410C" />'
        "</radialGradient>"
    )
    body = (
        '<ellipse cx="80" cy="136" rx="40" ry="9" fill="#3B2E22" opacity="0.18" />'
        '<path d="M 86 38 C 118 36, 134 68, 122 98 C 112 122, 86 134, 62 126 '
        'C 42 119, 36 96, 48 76 C 58 60, 62 40, 86 38 Z" '
        'fill="url(#mango_grad)" stroke="#3B2E22" stroke-width="2.6" />'
        '<path d="M 60 66 C 55 78, 56 90, 62 100" fill="none" stroke="#FEF9C3" stroke-width="4.2" stroke-linecap="round" opacity="0.72" />'
        '<path d="M 86 38 Q 84 24 92 20" fill="none" stroke="#5E3512" stroke-width="4.2" stroke-linecap="round" />'
        '<path d="M 86 30 Q 112 18 124 32 Q 104 42 86 30 Z" fill="#4A8F4D" stroke="#3B2E22" stroke-width="1.8" />'
        '<path d="M 88 30 Q 106 28 119 31" fill="none" stroke="#2D6A3E" stroke-width="1.3" />'
    )
    return _svg_wrap(160, 160, body, defs=defs)


def _render_fallen_branch() -> str:
    defs = (
        '<linearGradient id="bark_grad" x1="0%" y1="0%" x2="0%" y2="100%">'
        '<stop offset="0%" stop-color="#A16A3F" />'
        '<stop offset="55%" stop-color="#7C4E2B" />'
        '<stop offset="100%" stop-color="#58341B" />'
        "</linearGradient>"
    )
    body = (
        '<ellipse cx="160" cy="128" rx="116" ry="12" fill="#3B2E22" opacity="0.18" />'
        '<path d="M 28 102 Q 95 84 166 90 Q 228 94 288 76 Q 294 82 288 92 '
        'Q 234 112 168 108 Q 96 104 34 118 Q 22 112 28 102 Z" '
        'fill="url(#bark_grad)" stroke="#3B2E22" stroke-width="2.6" />'
        '<path d="M 184 91 Q 204 62 232 50 Q 237 56 232 63 Q 209 73 196 93 Z" '
        'fill="url(#bark_grad)" stroke="#3B2E22" stroke-width="2.2" />'
        '<path d="M 102 90 Q 86 68 68 62 Q 66 69 72 74 Q 87 80 96 93 Z" '
        'fill="url(#bark_grad)" stroke="#3B2E22" stroke-width="2.2" />'
        '<path d="M 56 104 Q 102 95 144 98 M 162 101 Q 214 102 260 88" '
        'fill="none" stroke="#4A2B15" stroke-width="2" stroke-linecap="round" opacity="0.7" />'
        '<ellipse cx="148" cy="98" rx="8" ry="4.5" fill="#58341B" stroke="#3B2E22" stroke-width="1.4" />'
        '<path d="M 232 50 Q 254 34 268 46 Q 252 60 232 50 Z" fill="#4A8F4D" stroke="#3B2E22" stroke-width="1.8" />'
        '<path d="M 224 54 Q 232 32 248 28 Q 246 48 224 54 Z" fill="#5EAD61" stroke="#3B2E22" stroke-width="1.8" />'
        '<path d="M 68 62 Q 44 48 38 62 Q 56 72 68 62 Z" fill="#4A8F4D" stroke="#3B2E22" stroke-width="1.8" />'
    )
    return _svg_wrap(320, 160, body, defs=defs)


def _render_forest_stone() -> str:
    defs = (
        '<linearGradient id="stone_grad" x1="20%" y1="10%" x2="85%" y2="90%">'
        '<stop offset="0%" stop-color="#D6D3D1" />'
        '<stop offset="45%" stop-color="#A8A29E" />'
        '<stop offset="100%" stop-color="#78716C" />'
        "</linearGradient>"
    )
    body = (
        '<ellipse cx="120" cy="146" rx="82" ry="13" fill="#3B2E22" opacity="0.2" />'
        '<path d="M 46 134 C 38 104, 58 64, 96 52 C 138 40, 184 58, 196 102 '
        'C 202 124, 188 140, 152 142 L 78 142 C 56 142, 50 138, 46 134 Z" '
        'fill="url(#stone_grad)" stroke="#3B2E22" stroke-width="2.6" />'
        '<path d="M 76 68 Q 106 52 142 58" fill="none" stroke="#F5F5F4" stroke-width="5" stroke-linecap="round" opacity="0.65" />'
        '<path d="M 152 108 Q 170 116 178 128" fill="none" stroke="#57534E" stroke-width="2.4" stroke-linecap="round" opacity="0.6" />'
        '<path d="M 68 78 C 82 54, 118 44, 144 52 C 138 64, 118 68, 102 68 C 88 68, 78 78, 68 78 Z" '
        'fill="#5E9E52" stroke="#3B2E22" stroke-width="1.8" />'
        '<ellipse cx="192" cy="136" rx="14" ry="8" fill="#A8A29E" stroke="#3B2E22" stroke-width="2" />'
        '<ellipse cx="52" cy="138" rx="10" ry="6" fill="#9CA3AF" stroke="#3B2E22" stroke-width="1.8" />'
    )
    return _svg_wrap(240, 170, body, defs=defs)


def _render_large_green_leaf() -> str:
    defs = (
        '<linearGradient id="leaf_grad" x1="15%" y1="20%" x2="88%" y2="82%">'
        '<stop offset="0%" stop-color="#86EFAC" />'
        '<stop offset="42%" stop-color="#4ADE80" />'
        '<stop offset="100%" stop-color="#15803D" />'
        "</linearGradient>"
    )
    body = (
        '<ellipse cx="118" cy="146" rx="70" ry="10" fill="#3B2E22" opacity="0.16" />'
        '<path d="M 28 134 Q 44 124 62 114" fill="none" stroke="#2D6A3E" stroke-width="6.5" stroke-linecap="round" />'
        '<path d="M 54 118 C 66 56, 134 36, 192 66 C 174 116, 126 148, 54 118 Z" '
        'fill="url(#leaf_grad)" stroke="#3B2E22" stroke-width="2.6" />'
        '<path d="M 56 116 Q 124 88 186 68" fill="none" stroke="#166534" stroke-width="3" stroke-linecap="round" />'
        '<path d="M 92 102 Q 100 76 118 64 M 126 88 Q 134 68 152 62 M 98 100 Q 118 112 138 112 M 132 86 Q 150 94 166 90" '
        'fill="none" stroke="#166534" stroke-width="2" stroke-linecap="round" opacity="0.72" />'
        '<ellipse cx="122" cy="74" rx="5.5" ry="3.8" fill="#E0F2FE" stroke="#0284C7" stroke-width="1.2" opacity="0.9" />'
    )
    return _svg_wrap(220, 180, body, defs=defs)


def _render_watering_pot(state: str) -> str:
    defs = (
        '<linearGradient id="pot_copper" x1="15%" y1="10%" x2="88%" y2="85%">'
        '<stop offset="0%" stop-color="#FDBA74" />'
        '<stop offset="48%" stop-color="#EA580C" />'
        '<stop offset="100%" stop-color="#9A3412" />'
        "</linearGradient>"
        '<linearGradient id="brass_band" x1="0%" y1="0%" x2="100%" y2="0%">'
        '<stop offset="0%" stop-color="#D97706" />'
        '<stop offset="50%" stop-color="#FDE047" />'
        '<stop offset="100%" stop-color="#B45309" />'
        "</linearGradient>"
    )
    pot_core = (
        # Handle on left
        '<path d="M 86 92 C 42 86, 40 162, 84 162" fill="none" stroke="#3B2E22" stroke-width="14" stroke-linecap="round" />'
        '<path d="M 86 92 C 42 86, 40 162, 84 162" fill="none" stroke="#EA580C" stroke-width="9" stroke-linecap="round" />'
        # Spout on right
        '<path d="M 148 134 L 194 82 L 204 92 L 154 150 Z" fill="url(#pot_copper)" stroke="#3B2E22" stroke-width="2.4" />'
        '<ellipse cx="200" cy="86" rx="8" ry="12" transform="rotate(-38 200 86)" fill="#FBBF24" stroke="#3B2E22" stroke-width="2.2" />'
        # Pot belly + neck
        '<path d="M 92 78 C 80 100, 68 134, 78 168 C 86 188, 150 188, 158 168 C 168 134, 156 100, 144 78 Z" '
        'fill="url(#pot_copper)" stroke="#3B2E22" stroke-width="2.6" />'
        '<ellipse cx="118" cy="78" rx="28" ry="9" fill="#9A3412" stroke="#3B2E22" stroke-width="2.4" />'
        '<ellipse cx="118" cy="78" rx="20" ry="5.5" fill="#431407" />'
        '<path d="M 86 112 Q 118 122 150 112 L 152 122 Q 118 132 84 122 Z" fill="url(#brass_band)" stroke="#3B2E22" stroke-width="1.8" />'
        '<path d="M 90 132 C 86 146, 88 160, 96 170" fill="none" stroke="#FFEDD5" stroke-width="4" stroke-linecap="round" opacity="0.65" />'
    )
    if state == "tilted":
        shadow = '<ellipse cx="116" cy="198" rx="54" ry="10" fill="#3B2E22" opacity="0.16" />'
        return _svg_wrap(240, 220, shadow + f'<g transform="rotate(28 118 132)">{pot_core}</g>', defs=defs)

    if state == "pouring_water":
        shadow = '<ellipse cx="112" cy="198" rx="54" ry="10" fill="#3B2E22" opacity="0.16" />'
        tilted = f'<g transform="rotate(34 114 128)">{pot_core}</g>'
        water = (
            '<g id="pouring_water_stream" fill="#38BDF8" stroke="#0284C7" stroke-width="1.4">'
            '<path d="M 190 120 Q 214 142 216 186" fill="none" stroke="#7DD3FC" stroke-width="5" stroke-linecap="round" opacity="0.7" />'
            '<path d="M 186 126 Q 204 152 204 194" fill="none" stroke="#38BDF8" stroke-width="4" stroke-linecap="round" opacity="0.8" />'
            '<path d="M 195 144 C 199 152, 198 158, 194 158 C 190 158, 189 152, 195 144 Z" />'
            '<path d="M 212 162 C 216 170, 215 176, 211 176 C 207 176, 206 170, 212 162 Z" />'
            '<path d="M 200 178 C 204 186, 203 192, 199 192 C 195 192, 194 186, 200 178 Z" />'
            '<ellipse cx="206" cy="202" rx="18" ry="5" fill="#BAE6FD" stroke="#0284C7" stroke-width="1.3" opacity="0.85" />'
            "</g>"
        )
        return _svg_wrap(240, 220, shadow + tilted + water, defs=defs)

    shadow = '<ellipse cx="118" cy="196" rx="50" ry="10" fill="#3B2E22" opacity="0.18" />'
    return _svg_wrap(240, 220, shadow + pot_core, defs=defs)


def _render_growing_plant(state: str) -> str:
    soil = (
        '<ellipse cx="110" cy="212" rx="64" ry="15" fill="#7C5836" stroke="#3B2E22" stroke-width="2.2" />'
        '<ellipse cx="110" cy="208" rx="48" ry="9" fill="#926A43" opacity="0.7" />'
    )
    if state == "seedling":
        sprout = (
            '<path d="M 110 206 Q 108 176 110 156" fill="none" stroke="#2D6A3E" stroke-width="5" stroke-linecap="round" />'
            '<path d="M 110 162 Q 86 142 74 154 Q 90 172 110 162 Z" fill="#86EFAC" stroke="#3B2E22" stroke-width="2" />'
            '<path d="M 110 158 Q 134 138 146 150 Q 130 168 110 158 Z" fill="#4ADE80" stroke="#3B2E22" stroke-width="2" />'
        )
        return _svg_wrap(220, 240, soil + sprout)

    if state == "fully_grown":
        plant = (
            '<path d="M 110 206 Q 104 148 110 92" fill="none" stroke="#2D6A3E" stroke-width="6.5" stroke-linecap="round" />'
            '<path d="M 109 170 Q 74 144 60 120" fill="none" stroke="#2D6A3E" stroke-width="4.5" stroke-linecap="round" />'
            '<path d="M 110 156 Q 146 132 162 110" fill="none" stroke="#2D6A3E" stroke-width="4.5" stroke-linecap="round" />'
            '<path d="M 108 176 Q 68 176 62 158 Q 84 156 108 176 Z" fill="#4A8F4D" stroke="#3B2E22" stroke-width="1.8" />'
            '<path d="M 112 168 Q 152 168 158 150 Q 136 148 112 168 Z" fill="#5EAD61" stroke="#3B2E22" stroke-width="1.8" />'
            + _bloom_group(110, 96, 0, 26, "#FBBF24", petal_r=12.0, center_r=7.2, leaf_side=-1)
            + _bloom_group(60, 122, -6, 18, "#F472B6", petal_r=9.8, center_r=6.0, leaf_side=-1)
            + _bloom_group(162, 112, 6, 18, "#FB7185", petal_r=9.8, center_r=6.0, leaf_side=1)
        )
        return _svg_wrap(220, 240, soil + plant)

    # Default: "growing"
    plant = (
        '<path d="M 110 206 Q 106 154 112 112" fill="none" stroke="#2D6A3E" stroke-width="5.5" stroke-linecap="round" />'
        '<path d="M 109 174 Q 76 152 68 164 Q 88 182 109 174 Z" fill="#4A8F4D" stroke="#3B2E22" stroke-width="1.9" />'
        '<path d="M 110 154 Q 146 132 154 144 Q 134 164 110 154 Z" fill="#5EAD61" stroke="#3B2E22" stroke-width="1.9" />'
        '<path d="M 111 128 Q 86 104 76 116 Q 94 134 111 128 Z" fill="#86EFAC" stroke="#3B2E22" stroke-width="1.9" />'
        '<path d="M 112 114 Q 124 92 134 98 Q 126 118 112 114 Z" fill="#4ADE80" stroke="#3B2E22" stroke-width="1.9" />'
        '<circle cx="112" cy="108" r="7" fill="#F472B6" stroke="#3B2E22" stroke-width="1.6" />'
    )
    return _svg_wrap(220, 240, soil + plant)


def _render_soil_pile() -> str:
    defs = (
        '<linearGradient id="soil_grad" x1="0%" y1="0%" x2="0%" y2="100%">'
        '<stop offset="0%" stop-color="#A67C52" />'
        '<stop offset="55%" stop-color="#7C5836" />'
        '<stop offset="100%" stop-color="#583C22" />'
        "</linearGradient>"
    )
    body = (
        '<ellipse cx="120" cy="128" rx="94" ry="14" fill="#3B2E22" opacity="0.18" />'
        '<path d="M 32 124 C 46 84, 82 54, 120 56 C 158 54, 194 84, 208 124 '
        'Q 120 138 32 124 Z" fill="url(#soil_grad)" stroke="#3B2E22" stroke-width="2.5" />'
        '<ellipse cx="120" cy="64" rx="26" ry="7" fill="#4E341D" opacity="0.65" />'
        '<circle cx="74" cy="112" r="6" fill="#583C22" stroke="#3B2E22" stroke-width="1.4" />'
        '<circle cx="158" cy="108" r="7" fill="#583C22" stroke="#3B2E22" stroke-width="1.4" />'
        '<circle cx="108" cy="96" r="4.5" fill="#926A43" />'
        '<circle cx="136" cy="114" r="5" fill="#926A43" />'
        '<path d="M 48 124 Q 42 108 36 112 Q 44 120 48 124 Z M 192 124 Q 200 108 206 112 Q 198 120 192 124 Z" '
        'fill="#4A8F4D" stroke="#3B2E22" stroke-width="1.3" />'
    )
    return _svg_wrap(240, 150, body, defs=defs)


PROP_DEFINITIONS: list[dict[str, Any]] = [
    {
        "prop_id": "colorful_flower_plant",
        "display_name": "Colorful Flower Plant",
        "category": "botanical",
        "width": 240,
        "height": 240,
        "ground_anchor": {"x": 120, "y": 212},
        "hold_anchor": {"x": 120, "y": 156},
        "default_state": "healthy",
        "states": ["healthy", "damaged", "restored"],
        "supported_interactions": ["place", "damage", "water", "restore", "glow", "reveal"],
        "is_animated": True,
        "recommended_depth": "foreground",
        "tags": ["garden", "flowers", "restoration", "chikki", "panchatantra"],
    },
    {
        "prop_id": "golden_seed",
        "display_name": "Golden Seed",
        "category": "magical_item",
        "width": 180,
        "height": 180,
        "ground_anchor": {"x": 90, "y": 150},
        "hold_anchor": {"x": 90, "y": 90},
        "default_state": "normal",
        "states": ["normal", "glowing", "planted"],
        "supported_interactions": ["pick_up", "carry", "drop", "place", "plant", "glow", "reveal"],
        "is_animated": True,
        "recommended_depth": "foreground",
        "tags": ["magic", "seed", "discovery", "planting", "panchatantra"],
    },
    {
        "prop_id": "wooden_basket",
        "display_name": "Wooden Basket",
        "category": "container",
        "width": 260,
        "height": 220,
        "ground_anchor": {"x": 130, "y": 198},
        "hold_anchor": {"x": 130, "y": 54},
        "default_state": "filled",
        "states": ["empty", "filled", "tilted"],
        "supported_interactions": ["pick_up", "carry", "drop", "place", "push"],
        "is_animated": True,
        "recommended_depth": "foreground",
        "tags": ["basket", "wood", "carry", "harvest", "panchatantra"],
    },
    {
        "prop_id": "mango_fruit",
        "display_name": "Mango Fruit",
        "category": "food",
        "width": 160,
        "height": 160,
        "ground_anchor": {"x": 80, "y": 136},
        "hold_anchor": {"x": 80, "y": 76},
        "default_state": "normal",
        "states": ["normal"],
        "supported_interactions": ["pick_up", "carry", "drop", "place", "reveal"],
        "is_animated": False,
        "recommended_depth": "foreground",
        "tags": ["fruit", "mango", "food", "sharing", "panchatantra"],
    },
    {
        "prop_id": "fallen_branch",
        "display_name": "Fallen Branch",
        "category": "forest_object",
        "width": 320,
        "height": 160,
        "ground_anchor": {"x": 160, "y": 128},
        "hold_anchor": {"x": 160, "y": 94},
        "default_state": "normal",
        "states": ["normal"],
        "supported_interactions": ["pick_up", "carry", "drop", "place", "push"],
        "is_animated": False,
        "recommended_depth": "midground",
        "tags": ["branch", "forest", "obstacle", "wood", "panchatantra"],
    },
    {
        "prop_id": "forest_stone",
        "display_name": "Forest Stone",
        "category": "terrain",
        "width": 240,
        "height": 170,
        "ground_anchor": {"x": 120, "y": 146},
        "hold_anchor": {"x": 120, "y": 98},
        "default_state": "normal",
        "states": ["normal"],
        "supported_interactions": ["place", "push", "pick_up"],
        "is_animated": False,
        "recommended_depth": "background",
        "tags": ["stone", "rock", "forest", "terrain", "panchatantra"],
    },
    {
        "prop_id": "large_green_leaf",
        "display_name": "Large Green Leaf",
        "category": "botanical",
        "width": 220,
        "height": 180,
        "ground_anchor": {"x": 118, "y": 146},
        "hold_anchor": {"x": 44, "y": 122},
        "default_state": "normal",
        "states": ["normal"],
        "supported_interactions": ["pick_up", "carry", "drop", "place", "reveal"],
        "is_animated": False,
        "recommended_depth": "foreground",
        "tags": ["leaf", "forest", "nature", "shade", "panchatantra"],
    },
    {
        "prop_id": "watering_pot",
        "display_name": "Watering Pot",
        "category": "tool",
        "width": 240,
        "height": 220,
        "ground_anchor": {"x": 118, "y": 196},
        "hold_anchor": {"x": 62, "y": 112},
        "default_state": "standing",
        "states": ["standing", "tilted", "pouring_water"],
        "supported_interactions": ["pick_up", "carry", "drop", "place", "water"],
        "is_animated": True,
        "recommended_depth": "foreground",
        "tags": ["water", "pot", "gourd", "garden", "helping", "panchatantra"],
    },
    {
        "prop_id": "growing_plant",
        "display_name": "Growing Plant",
        "category": "botanical",
        "width": 220,
        "height": 240,
        "ground_anchor": {"x": 110, "y": 212},
        "hold_anchor": {"x": 110, "y": 160},
        "default_state": "growing",
        "states": ["seedling", "growing", "fully_grown"],
        "supported_interactions": ["place", "water", "plant", "restore", "reveal"],
        "is_animated": True,
        "recommended_depth": "foreground",
        "tags": ["plant", "growth", "seedling", "garden", "panchatantra"],
    },
    {
        "prop_id": "soil_pile",
        "display_name": "Soil Pile",
        "category": "terrain",
        "width": 240,
        "height": 150,
        "ground_anchor": {"x": 120, "y": 128},
        "hold_anchor": {"x": 120, "y": 92},
        "default_state": "normal",
        "states": ["normal"],
        "supported_interactions": ["place", "plant"],
        "is_animated": False,
        "recommended_depth": "background",
        "tags": ["soil", "garden", "planting", "terrain", "panchatantra"],
    },
]

PROP_CATALOG: dict[str, dict[str, Any]] = {p["prop_id"]: p for p in PROP_DEFINITIONS}


def render_prop_svg(prop_id: str, state: str | None = None) -> str:
    """Return XML SVG content for a Panchatantra prop and optional state."""
    if prop_id not in PROP_CATALOG:
        raise ValueError(f"Unknown Panchatantra prop: {prop_id}")
    meta = PROP_CATALOG[prop_id]
    chosen_state = state or meta["default_state"]
    if chosen_state not in meta["states"]:
        raise ValueError(f"Invalid state '{chosen_state}' for prop '{prop_id}'; expected {meta['states']}")

    if prop_id == "colorful_flower_plant":
        return _render_colorful_flower_plant(chosen_state)
    if prop_id == "golden_seed":
        return _render_golden_seed(chosen_state)
    if prop_id == "wooden_basket":
        return _render_wooden_basket(chosen_state)
    if prop_id == "mango_fruit":
        return _render_mango_fruit()
    if prop_id == "fallen_branch":
        return _render_fallen_branch()
    if prop_id == "forest_stone":
        return _render_forest_stone()
    if prop_id == "large_green_leaf":
        return _render_large_green_leaf()
    if prop_id == "watering_pot":
        return _render_watering_pot(chosen_state)
    if prop_id == "growing_plant":
        return _render_growing_plant(chosen_state)
    if prop_id == "soil_pile":
        return _render_soil_pile()
    raise ValueError(f"Unhandled prop_id: {prop_id}")


def generate_all_props(base_dir: Path | None = None) -> list[dict[str, Any]]:
    """Generate all 10 prop SVG files, state variants, and metadata.json files."""
    target_dir = base_dir or PROPS_BASE_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, Any]] = []

    for spec in PROP_DEFINITIONS:
        prop_id = spec["prop_id"]
        prop_dir = target_dir / prop_id
        prop_dir.mkdir(parents=True, exist_ok=True)

        state_files: dict[str, str] = {}
        for state_name in spec["states"]:
            svg_text = render_prop_svg(prop_id, state_name)
            state_path = prop_dir / f"{state_name}.svg"
            state_path.write_text(svg_text, encoding="utf-8")
            state_files[state_name] = str(state_path.relative_to(ROOT_DIR)).replace("\\", "/")

        default_svg = render_prop_svg(prop_id, spec["default_state"])
        prop_svg_path = prop_dir / "prop.svg"
        prop_svg_path.write_text(default_svg, encoding="utf-8")

        metadata = {
            **spec,
            "theme_id": THEME_ID,
            "asset_path": str(prop_svg_path.relative_to(ROOT_DIR)).replace("\\", "/"),
            "state_files": state_files,
            "preview_path": str((prop_dir / "preview.png").relative_to(ROOT_DIR)).replace("\\", "/"),
            "attachment_points": {
                "gajju_trunk": {
                    "character_id": "gajju_elephant",
                    "joint": "trunk_tip",
                    "local_anchor": spec["hold_anchor"],
                    "recommended_scale": 0.88,
                },
                "chikki_paw": {
                    "character_id": "chikki_squirrel",
                    "joint": "right_paw",
                    "local_anchor": spec["hold_anchor"],
                    "recommended_scale": 0.56,
                },
                "ground_front": {
                    "local_anchor": spec["ground_anchor"],
                    "recommended_scale": 1.0,
                },
            },
            "source_attribution": "StoryToon Phase 2C Procedural Storybook SVG",
            "licensing_info": "Project Original Asset - Internal StoryToon License",
            "approval_status": "pending_review",
        }
        (prop_dir / "metadata.json").write_text(
            json.dumps(metadata, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        results.append(metadata)
    return results


def get_prop_definition(prop_id: str) -> dict[str, Any]:
    meta_path = PROPS_BASE_DIR / prop_id / "metadata.json"
    if meta_path.exists():
        return json.loads(meta_path.read_text(encoding="utf-8"))
    if prop_id in PROP_CATALOG:
        return dict(PROP_CATALOG[prop_id])
    raise KeyError(f"Prop '{prop_id}' not found")


def load_prop_svg(prop_id: str, state: str | None = None) -> str:
    meta = get_prop_definition(prop_id)
    chosen_state = state or meta["default_state"]
    state_rel = meta.get("state_files", {}).get(chosen_state)
    if state_rel:
        path = ROOT_DIR / state_rel
        if path.exists():
            return path.read_text(encoding="utf-8")
    return render_prop_svg(prop_id, chosen_state)


if __name__ == "__main__":
    generated = generate_all_props()
    print(f"Generated {len(generated)} Panchatantra props in {PROPS_BASE_DIR}")
