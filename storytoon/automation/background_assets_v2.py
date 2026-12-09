"""Handcrafted layered 1920x1080 SVG storybook backgrounds (V2) & Phase 4 metadata."""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from storytoon.asset_database import ROOT
from storytoon.background_schema import validate_background_metadata

BACKGROUNDS_DIR = ROOT / "assets" / "themes" / "panchatantra" / "backgrounds"
THEME_ID = "panchatantra_enchanted_forest_v1"

DEFAULT_LAYER_ORDER: list[str] = [
    "sky",
    "clouds",
    "distant_landscape",
    "distant_trees",
    "water",
    "middle_ground",
    "trees",
    "bushes",
    "ground",
    "flowers",
    "lighting",
    "foreground",
]

DEFAULT_PARALLAX_FACTORS: dict[str, float] = {
    "sky": 0.08,
    "clouds": 0.14,
    "distant_landscape": 0.24,
    "distant_trees": 0.42,
    "water": 0.68,
    "middle_ground": 0.74,
    "trees": 0.90,
    "bushes": 0.94,
    "ground": 1.0,
    "flowers": 1.0,
    "lighting": 0.35,
    "foreground": 1.18,
}

STANDARD_CHAR_SCALING: dict[str, Any] = {
    "gajju_elephant": {"base_stage_height_px": 700, "min_scale": 0.68, "max_scale": 1.18},
    "chikki_squirrel": {"base_stage_height_px": 270, "min_scale": 0.68, "max_scale": 1.18},
    "koko_monkey": {"base_stage_height_px": 410, "min_scale": 0.68, "max_scale": 1.18},
    "ratio_gajju_to_chikki": 2.593,
}

STANDARD_LIGHTING_PRESETS: dict[str, Any] = {
    "morning": {
        "label": "Soft Morning Sunlight",
        "sky_tint": "#FFF1C9",
        "sky_tint_opacity": 0.14,
        "beam_color": "#FFF6CE",
        "beam_opacity": 0.30,
        "ambient_tint": "#FFEBC2",
        "ambient_opacity": 0.08,
    },
    "day": {
        "label": "Bright Enchanted Day",
        "sky_tint": "#E3F6FF",
        "sky_tint_opacity": 0.06,
        "beam_color": "#FFFBEB",
        "beam_opacity": 0.22,
        "ambient_tint": "#FFFFFF",
        "ambient_opacity": 0.02,
    },
    "sunset": {
        "label": "Golden Forest Sunset",
        "sky_tint": "#FF9E64",
        "sky_tint_opacity": 0.32,
        "beam_color": "#FFD180",
        "beam_opacity": 0.30,
        "ambient_tint": "#EA7B4A",
        "ambient_opacity": 0.14,
    },
}


def _svg_wrapper(defs_xml: str, body_layers_xml: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<svg xmlns="http://www.w3.org/2000/svg" width="1920" height="1080" viewBox="0 0 1920 1080">\n'
        f"  <defs>\n{defs_xml}\n  </defs>\n"
        f'  <g id="camera_rig">\n{body_layers_xml}\n  </g>\n'
        "</svg>\n"
    )


def _clouds_layer(tint: str = "#FFFFFF", op: float = 0.86) -> str:
    return (
        '    <g id="clouds">\n'
        f'      <g opacity="{op:.2f}" fill="{tint}">\n'
        '        <path d="M 165 186 Q 155 152 195 148 Q 225 108 282 122 Q 332 95 385 128 Q 438 128 446 172 Q 445 194 410 194 L 195 194 Q 168 194 165 186 Z"/>\n'
        '        <path d="M 770 138 Q 765 108 802 106 Q 832 72 888 86 Q 938 62 988 92 Q 1032 96 1040 132 Q 1038 148 1005 148 L 800 148 Q 772 148 770 138 Z"/>\n'
        '        <path d="M 1395 178 Q 1388 144 1428 140 Q 1465 98 1525 116 Q 1575 90 1630 124 Q 1675 128 1682 168 Q 1680 186 1645 186 L 1428 186 Q 1398 186 1395 178 Z"/>\n'
        "      </g>\n"
        "    </g>"
    )


def _lighting_layer(beam_color: str = "#FFF5CC", orb_x: int = 960, orb_y: int = 195, orb_r: int = 230) -> str:
    return (
        '    <g id="lighting">\n'
        f'      <circle cx="{orb_x}" cy="{orb_y}" r="{orb_r * 1.35:.0f}" fill="url(#sunHaloGrad)" opacity="0.68"/>\n'
        f'      <g opacity="0.16" fill="{beam_color}">\n'
        f'        <polygon points="{orb_x - 140},0 {orb_x + 30},0 {orb_x + 310},900 {orb_x - 70},900"/>\n'
        f'        <polygon points="{orb_x + 70},0 {orb_x + 210},0 {orb_x + 610},880 {orb_x + 330},880"/>\n'
        "      </g>\n"
        '      <rect id="lighting_ambient_overlay" x="0" y="0" width="1920" height="1080" fill="#FFEBC2" opacity="0.05"/>\n'
        "    </g>"
    )


def _banyan_canopy(cx: float, cy: float, rx: float, ry: float, shade_fill: str = "#266439", mid_fill: str = "#38874B", hi_fill: str = "#64B85F") -> str:
    # Layered organic cloud-like crown with single clean outer border and unstroked inner depth shading
    return (
        f'<g>'
        f'<g fill="{shade_fill}" stroke="#2B2118" stroke-width="2.6" stroke-linejoin="round">'
        f'<ellipse cx="{cx:.0f}" cy="{cy + ry*0.20:.0f}" rx="{rx:.0f}" ry="{ry*0.72:.0f}"/>'
        f'<ellipse cx="{cx - rx*0.42:.0f}" cy="{cy + 4:.0f}" rx="{rx*0.58:.0f}" ry="{ry*0.64:.0f}"/>'
        f'<ellipse cx="{cx + rx*0.42:.0f}" cy="{cy + 8:.0f}" rx="{rx*0.56:.0f}" ry="{ry*0.62:.0f}"/>'
        f'<ellipse cx="{cx:.0f}" cy="{cy - ry*0.24:.0f}" rx="{rx*0.68:.0f}" ry="{ry*0.58:.0f}"/>'
        f'</g>'
        f'<g stroke="none">'
        f'<ellipse cx="{cx - rx*0.36:.0f}" cy="{cy - ry*0.04:.0f}" rx="{rx*0.52:.0f}" ry="{ry*0.56:.0f}" fill="{mid_fill}"/>'
        f'<ellipse cx="{cx + rx*0.34:.0f}" cy="{cy:.0f}" rx="{rx*0.50:.0f}" ry="{ry*0.52:.0f}" fill="{mid_fill}"/>'
        f'<ellipse cx="{cx:.0f}" cy="{cy - ry*0.22:.0f}" rx="{rx*0.60:.0f}" ry="{ry*0.48:.0f}" fill="{mid_fill}"/>'
        f'<ellipse cx="{cx - rx*0.10:.0f}" cy="{cy - ry*0.36:.0f}" rx="{rx*0.46:.0f}" ry="{ry*0.32:.0f}" fill="{hi_fill}" opacity="0.78"/>'
        f'</g>'
        f'</g>'
    )


def _foreground_frame_foliage(leaf_dark: str = "#1F4F2E", leaf_mid: str = "#2E6D41") -> str:
    return (
        '    <g id="foreground">\n'
        f'      <g stroke="#2B2118" stroke-width="2.2" stroke-linejoin="round">\n'
        f'        <path d="M -20 1085 Q 55 940 165 995 Q 115 1045 140 1085 Z" fill="{leaf_dark}"/>\n'
        f'        <path d="M 35 1085 Q 110 970 215 1025 Q 160 1060 175 1085 Z" fill="{leaf_mid}"/>\n'
        f'        <path d="M 1940 1085 Q 1865 940 1755 995 Q 1805 1045 1780 1085 Z" fill="{leaf_dark}"/>\n'
        f'        <path d="M 1885 1085 Q 1810 970 1705 1025 Q 1760 1060 1745 1085 Z" fill="{leaf_mid}"/>\n'
        "      </g>\n"
        "    </g>"
    )


def _build_forest_clearing_v2_svg() -> str:
    defs = """    <linearGradient id="skyGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#76C4EA"/>
      <stop offset="55%" stop-color="#BEEAF7"/>
      <stop offset="100%" stop-color="#FFF2CC"/>
    </linearGradient>
    <radialGradient id="sunHaloGrad" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#FFFDE7" stop-opacity="0.92"/>
      <stop offset="55%" stop-color="#FFE699" stop-opacity="0.38"/>
      <stop offset="100%" stop-color="#FFE699" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="hillFar" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#79B493"/><stop offset="100%" stop-color="#589373"/>
    </linearGradient>
    <linearGradient id="meadowGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#74BE4E"/><stop offset="45%" stop-color="#58A53D"/><stop offset="100%" stop-color="#3E822D"/>
    </linearGradient>
    <radialGradient id="clearingFloorGrad" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#EBD18D"/><stop offset="72%" stop-color="#D7BC76"/><stop offset="100%" stop-color="#7CB84F" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="trunkGrad" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#5C361B"/><stop offset="52%" stop-color="#87522B"/><stop offset="100%" stop-color="#6B3F20"/>
    </linearGradient>"""
    layers = "\n".join([
        '    <g id="sky">\n      <rect width="1920" height="1080" fill="url(#skyGrad)"/>\n      <rect id="sky_tint_overlay" width="1920" height="1080" fill="#FFF1C9" opacity="0.12"/>\n    </g>',
        _clouds_layer(),
        '    <g id="distant_landscape">\n      <path d="M 0 605 Q 320 515 690 570 Q 1060 620 1440 535 Q 1710 485 1920 555 L 1920 790 L 0 790 Z" fill="url(#hillFar)" opacity="0.88"/>\n    </g>',
        '    <g id="distant_trees">\n      <path d="M 0 650 Q 110 595 220 635 Q 340 580 460 632 Q 590 590 710 640 Q 850 585 980 635 Q 1120 595 1250 640 Q 1390 585 1520 635 Q 1660 590 1790 632 Q 1865 605 1920 630 L 1920 760 L 0 760 Z" fill="#47895A"/>\n    </g>',
        '    <g id="water"></g>',
        '    <g id="middle_ground">\n      <rect x="0" y="695" width="1920" height="110" fill="#529C47"/>\n      <ellipse cx="420" cy="706" rx="140" ry="26" fill="#3B7E45"/>\n      <ellipse cx="1490" cy="708" rx="150" ry="28" fill="#3B7E45"/>\n    </g>',
        '    <g id="ground">\n      <rect x="0" y="745" width="1920" height="335" fill="url(#meadowGrad)"/>\n      <ellipse cx="960" cy="918" rx="640" ry="88" fill="url(#clearingFloorGrad)"/>\n      <path d="M 0 755 Q 960 728 1920 755" fill="none" stroke="#8AD05E" stroke-width="4" opacity="0.55"/>\n    </g>',
        '    <g id="trees">\n'
        '      <path d="M 118 825 Q 146 560 132 325 L 222 325 Q 208 560 258 825 Q 188 840 118 825 Z" fill="url(#trunkGrad)" stroke="#2B2118" stroke-width="2.6"/>\n'
        '      <path d="M 218 430 Q 250 610 245 812 M 265 445 Q 290 615 288 806" stroke="#704423" stroke-width="9" stroke-linecap="round" fill="none"/>\n'
        f'      {_banyan_canopy(195, 255, 235, 130)}\n'
        '      <path d="M 1675 828 Q 1712 565 1700 340 L 1785 340 Q 1775 565 1820 828 Q 1745 842 1675 828 Z" fill="url(#trunkGrad)" stroke="#2B2118" stroke-width="2.6"/>\n'
        '      <path d="M 1648 455 Q 1630 620 1636 808" stroke="#704423" stroke-width="8" stroke-linecap="round" fill="none"/>\n'
        f'      {_banyan_canopy(1725, 270, 225, 125)}\n'
        '    </g>',
        '    <g id="bushes">\n'
        '      <path d="M 0 820 Q 95 755 215 795 Q 290 770 335 832 L 0 845 Z" fill="#2F6E3E" stroke="#2B2118" stroke-width="2.2"/>\n'
        '      <path d="M 1920 820 Q 1825 755 1705 795 Q 1630 770 1585 832 L 1920 845 Z" fill="#2F6E3E" stroke="#2B2118" stroke-width="2.2"/>\n'
        '    </g>',
        '    <g id="flowers">\n'
        '      <g stroke="#2B2118" stroke-width="1.5">\n'
        '        <path d="M 390 885 L 395 862 M 390 885 L 383 866 M 1515 882 L 1520 858" stroke="#2F6E3E" stroke-width="2.4" fill="none"/>\n'
        '        <circle cx="385" cy="860" r="6" fill="#FBBF24"/><circle cx="1520" cy="856" r="6" fill="#F472B6"/>\n'
        '      </g>\n'
        '    </g>',
        _lighting_layer(),
        _foreground_frame_foliage(),
    ])
    return _svg_wrapper(defs, layers)


def _build_forest_pathway_v2_svg() -> str:
    defs = """    <linearGradient id="skyGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#6EBCE8"/><stop offset="60%" stop-color="#C8ECF8"/><stop offset="100%" stop-color="#FFF0C2"/>
    </linearGradient>
    <radialGradient id="sunHaloGrad" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#FFFBE6" stop-opacity="0.92"/><stop offset="100%" stop-color="#FFD97D" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="pathGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#DEC087"/><stop offset="50%" stop-color="#E7CD97"/><stop offset="100%" stop-color="#CEAA6E"/>
    </linearGradient>
    <linearGradient id="grassGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#69B349"/><stop offset="100%" stop-color="#3E802E"/>
    </linearGradient>"""
    layers = "\n".join([
        '    <g id="sky">\n      <rect width="1920" height="1080" fill="url(#skyGrad)"/>\n      <rect id="sky_tint_overlay" width="1920" height="1080" fill="#FFF1C9" opacity="0.12"/>\n    </g>',
        _clouds_layer(),
        '    <g id="distant_landscape">\n      <path d="M 0 580 Q 480 485 960 555 Q 1420 615 1920 510 L 1920 760 L 0 760 Z" fill="#77B193"/>\n    </g>',
        '    <g id="distant_trees">\n      <path d="M 0 645 Q 240 580 510 628 Q 760 595 960 645 Q 1200 585 1470 625 Q 1720 580 1920 630 L 1920 755 L 0 755 Z" fill="#468657"/>\n    </g>',
        '    <g id="water"></g>',
        '    <g id="middle_ground">\n      <path d="M 520 738 Q 545 550 540 445 L 585 445 Q 582 550 612 738 Z" fill="#7C4D2A" stroke="#2B2118" stroke-width="2"/>\n'
        f'      {_banyan_canopy(565, 395, 130, 75, "#2F7241", "#449154", "#66B463")}\n'
        '      <path d="M 1340 742 Q 1365 555 1360 450 L 1405 450 Q 1400 555 1432 742 Z" fill="#7C4D2A" stroke="#2B2118" stroke-width="2"/>\n'
        f'      {_banyan_canopy(1382, 405, 128, 74, "#2F7241", "#449154", "#66B463")}\n'
        '    </g>',
        '    <g id="ground">\n      <rect x="0" y="725" width="1920" height="355" fill="url(#grassGrad)"/>\n'
        '      <!-- Winding S-curve trail guiding eyes cleanly through clearing without blocking characters -->\n'
        '      <path d="M 885 725 C 830 785 1030 825 1015 880 C 1000 940 310 950 180 1080 L 1740 1080 C 1540 960 1160 935 1135 875 C 1110 818 965 785 1015 725 Z" fill="url(#pathGrad)" stroke="#8B6E43" stroke-width="2" opacity="0.95"/>\n'
        '      <ellipse cx="960" cy="942" rx="580" ry="44" fill="#F4D79C" opacity="0.28"/>\n'
        '    </g>',
        '    <g id="trees">\n'
        '      <path d="M 95 845 Q 130 520 120 265 L 208 265 Q 200 520 245 845 Z" fill="#6F4322" stroke="#2B2118" stroke-width="2.6"/>\n'
        f'      {_banyan_canopy(175, 220, 210, 118)}\n'
        '      <path d="M 1685 845 Q 1720 520 1710 265 L 1798 265 Q 1788 520 1835 845 Z" fill="#6F4322" stroke="#2B2118" stroke-width="2.6"/>\n'
        f'      {_banyan_canopy(1755, 225, 205, 116)}\n'
        '    </g>',
        '    <g id="bushes">\n'
        '      <path d="M 0 835 Q 120 770 250 825 Q 305 845 310 865 L 0 865 Z" fill="#2E6F3E" stroke="#2B2118" stroke-width="2.2"/>\n'
        '      <path d="M 1920 835 Q 1800 770 1670 825 Q 1615 845 1610 865 L 1920 865 Z" fill="#2E6F3E" stroke="#2B2118" stroke-width="2.2"/>\n'
        '      <ellipse cx="325" cy="872" rx="34" ry="18" fill="#8A8E91" stroke="#2B2118" stroke-width="2"/>\n'
        '      <ellipse cx="1595" cy="870" rx="38" ry="19" fill="#8A8E91" stroke="#2B2118" stroke-width="2"/>\n'
        '    </g>',
        '    <g id="flowers">\n'
        '      <circle cx="370" cy="848" r="5" fill="#FBBF24" stroke="#2B2118" stroke-width="1.4"/>\n'
        '      <circle cx="1548" cy="848" r="5" fill="#FB7185" stroke="#2B2118" stroke-width="1.4"/>\n'
        '    </g>',
        _lighting_layer(orb_x=960, orb_y=175),
        _foreground_frame_foliage(),
    ])
    return _svg_wrapper(defs, layers)


def _bamboo_stalk(x: float, w: float, top_y: float, bot_y: float, fill: str, stroke: str, sw: float) -> str:
    segs = []
    step = 115
    y = top_y
    while y < bot_y:
        nxt = min(bot_y, y + step)
        segs.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{nxt - y - 4:.1f}" rx="4" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>')
        segs.append(f'<line x1="{x - 2:.1f}" y1="{nxt - 2:.1f}" x2="{x + w + 2:.1f}" y2="{nxt - 2:.1f}" stroke="{stroke}" stroke-width="{max(1.5, sw)}"/>')
        y = nxt
    # Multi-blade bamboo leaf sprays on alternating nodes for organic grove depth
    for ly in (top_y + 115, top_y + 230, top_y + 345):
        if ly < bot_y - 90:
            segs.append(
                f'<g fill="{fill}" stroke="{stroke}" stroke-width="{max(1.0, sw*0.7)}">'
                f'<path d="M {x + w:.1f} {ly:.1f} Q {x + w + 42:.1f} {ly - 32:.1f} {x + w + 76:.1f} {ly - 8:.1f} Q {x + w + 38:.1f} {ly - 4:.1f} {x + w:.1f} {ly:.1f} Z"/>'
                f'<path d="M {x + w:.1f} {ly + 4:.1f} Q {x + w + 46:.1f} {ly + 8:.1f} {x + w + 64:.1f} {ly + 32:.1f} Q {x + w + 30:.1f} {ly + 18:.1f} {x + w:.1f} {ly + 4:.1f} Z"/>'
                f'<path d="M {x:.1f} {ly + 18:.1f} Q {x - 38:.1f} {ly - 6:.1f} {x - 68:.1f} {ly + 18:.1f} Q {x - 32:.1f} {ly + 14:.1f} {x:.1f} {ly + 18:.1f} Z"/>'
                f'</g>'
            )
    return "".join(segs)


def _build_bamboo_forest_v2_svg() -> str:
    defs = """    <linearGradient id="skyGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#9BE3DE"/><stop offset="58%" stop-color="#D7F4DF"/><stop offset="100%" stop-color="#F7F8D2"/>
    </linearGradient>
    <radialGradient id="sunHaloGrad" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#FFFDF0" stop-opacity="0.90"/><stop offset="100%" stop-color="#D9F99D" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="bambooFloor" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#70AE4A"/><stop offset="50%" stop-color="#58973C"/><stop offset="100%" stop-color="#3F742C"/>
    </linearGradient>"""
    far_culms = "".join(_bamboo_stalk(x, 18, 90, 740, "#8FC79A", "#568C64", 1.0) for x in (90, 210, 420, 670, 880, 1110, 1340, 1590, 1790))
    mid_culms = "".join(_bamboo_stalk(x, 26, 20, 795, "#69B568", "#2B2118", 1.8) for x in (55, 165, 290, 1595, 1715, 1835))
    main_culms = "".join(_bamboo_stalk(x, 36, -10, 855, "#4E9C4F", "#2B2118", 2.6) for x in (20, 125, 230, 1655, 1765, 1865))

    layers = "\n".join([
        '    <g id="sky">\n      <rect width="1920" height="1080" fill="url(#skyGrad)"/>\n      <rect id="sky_tint_overlay" width="1920" height="1080" fill="#FFF1C9" opacity="0.10"/>\n    </g>',
        _clouds_layer("#F4FFF9", 0.72),
        '    <g id="distant_landscape">\n      <path d="M 0 585 Q 520 535 960 570 Q 1460 600 1920 535 L 1920 770 L 0 770 Z" fill="#9ED3B0" opacity="0.80"/>\n    </g>',
        f'    <g id="distant_trees">\n      {far_culms}\n    </g>',
        '    <g id="water"></g>',
        f'    <g id="middle_ground">\n      {mid_culms}\n    </g>',
        '    <g id="ground">\n      <rect x="0" y="745" width="1920" height="335" fill="url(#bambooFloor)"/>\n      <ellipse cx="960" cy="928" rx="610" ry="68" fill="#B6D678" opacity="0.45"/>\n    </g>',
        f'    <g id="trees">\n      {main_culms}\n    </g>',
        '    <g id="bushes">\n'
        '      <path d="M 0 855 Q 140 785 275 840 L 295 875 L 0 875 Z" fill="#2F6E3E" stroke="#2B2118" stroke-width="2.2"/>\n'
        '      <path d="M 1920 855 Q 1780 785 1645 840 L 1625 875 L 1920 875 Z" fill="#2F6E3E" stroke="#2B2118" stroke-width="2.2"/>\n'
        '    </g>',
        '    <g id="flowers"></g>',
        _lighting_layer("#F7FCE0", 960, 140, 250),
        _foreground_frame_foliage("#1D4B2B", "#2C6B3E"),
    ])
    return _svg_wrapper(defs, layers)


def _build_peaceful_riverbank_v2_svg() -> str:
    defs = """    <linearGradient id="skyGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#6BBBE8"/><stop offset="65%" stop-color="#BDE9F9"/><stop offset="100%" stop-color="#FFF0CA"/>
    </linearGradient>
    <radialGradient id="sunHaloGrad" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#FFFCE6" stop-opacity="0.90"/><stop offset="100%" stop-color="#FFE082" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="riverGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#38A8B8"/><stop offset="55%" stop-color="#2792A8"/><stop offset="100%" stop-color="#1E798F"/>
    </linearGradient>
    <linearGradient id="bankGrassGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#DFC487"/><stop offset="18%" stop-color="#76BF4F"/><stop offset="100%" stop-color="#418430"/>
    </linearGradient>"""
    layers = "\n".join([
        '    <g id="sky">\n      <rect width="1920" height="1080" fill="url(#skyGrad)"/>\n      <rect id="sky_tint_overlay" width="1920" height="1080" fill="#FFF1C9" opacity="0.12"/>\n    </g>',
        _clouds_layer(),
        '    <g id="distant_landscape">\n      <path d="M 0 545 Q 480 480 960 530 Q 1450 570 1920 495 L 1920 675 L 0 675 Z" fill="#77B493"/>\n    </g>',
        '    <g id="distant_trees">\n      <path d="M 0 585 Q 250 535 520 578 Q 780 545 1060 582 Q 1340 538 1620 575 Q 1780 550 1920 575 L 1920 665 L 0 665 Z" fill="#468657"/>\n    </g>',
        '    <g id="water">\n'
        '      <path d="M 0 625 Q 960 605 1920 625 L 1920 825 Q 960 855 0 820 Z" fill="url(#riverGrad)" stroke="#1D6478" stroke-width="2"/>\n'
        '      <g stroke="#B8F2F8" stroke-width="3" stroke-linecap="round" opacity="0.58">\n'
        '        <path d="M 280 690 Q 430 682 580 692"/><path d="M 790 735 Q 980 725 1180 738"/><path d="M 1340 695 Q 1510 688 1680 698"/>\n'
        '      </g>\n'
        '    </g>',
        '    <g id="middle_ground">\n'
        '      <ellipse cx="290" cy="825" rx="68" ry="22" fill="#92999E" stroke="#2B2118" stroke-width="2"/>\n'
        '      <ellipse cx="1635" cy="832" rx="74" ry="24" fill="#92999E" stroke="#2B2118" stroke-width="2"/>\n'
        '    </g>',
        '    <g id="ground">\n'
        '      <path d="M 0 818 Q 960 848 1920 815 L 1920 1080 L 0 1080 Z" fill="url(#bankGrassGrad)" stroke="#9A7C4A" stroke-width="2"/>\n'
        '      <ellipse cx="960" cy="956" rx="620" ry="52" fill="#82C956" opacity="0.55"/>\n'
        '    </g>',
        '    <g id="trees">\n'
        '      <path d="M 85 835 Q 115 510 105 260 L 185 260 Q 178 510 220 835 Z" fill="#6F4322" stroke="#2B2118" stroke-width="2.5"/>\n'
        f'      {_banyan_canopy(150, 225, 195, 112)}\n'
        '      <path d="M 1705 835 Q 1735 510 1725 260 L 1805 260 Q 1798 510 1840 835 Z" fill="#6F4322" stroke="#2B2118" stroke-width="2.5"/>\n'
        f'      {_banyan_canopy(1765, 225, 195, 112)}\n'
        '    </g>',
        '    <g id="bushes">\n'
        '      <path d="M 225 815 Q 240 770 255 815 M 240 815 Q 262 765 275 815" stroke="#2F6E3E" stroke-width="4" fill="none"/>\n'
        '      <path d="M 1675 820 Q 1690 775 1705 820 M 1692 820 Q 1712 770 1726 820" stroke="#2F6E3E" stroke-width="4" fill="none"/>\n'
        '    </g>',
        '    <g id="flowers">\n'
        '      <circle cx="385" cy="905" r="5" fill="#FBBF24" stroke="#2B2118" stroke-width="1.4"/>\n'
        '      <circle cx="1540" cy="902" r="5" fill="#F472B6" stroke="#2B2118" stroke-width="1.4"/>\n'
        '    </g>',
        _lighting_layer(orb_x=1360, orb_y=180),
        _foreground_frame_foliage(),
    ])
    return _svg_wrapper(defs, layers)


def _build_forest_waterfall_v2_svg() -> str:
    defs = """    <linearGradient id="skyGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#70C3EA"/><stop offset="65%" stop-color="#C2EDFA"/><stop offset="100%" stop-color="#EEF8D8"/>
    </linearGradient>
    <radialGradient id="sunHaloGrad" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#FFFDE7" stop-opacity="0.88"/><stop offset="100%" stop-color="#D9F99D" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="cliffGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#6B7278"/><stop offset="100%" stop-color="#4B5259"/>
    </linearGradient>
    <linearGradient id="fallGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#E0FBFF"/><stop offset="45%" stop-color="#84E3F2"/><stop offset="100%" stop-color="#D4FCFF"/>
    </linearGradient>
    <linearGradient id="poolGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#2FA5B8"/><stop offset="100%" stop-color="#1E7B8F"/>
    </linearGradient>"""
    layers = "\n".join([
        '    <g id="sky">\n      <rect width="1920" height="1080" fill="url(#skyGrad)"/>\n      <rect id="sky_tint_overlay" width="1920" height="1080" fill="#FFF1C9" opacity="0.10"/>\n    </g>',
        _clouds_layer(),
        '    <g id="distant_landscape">\n      <path d="M 0 560 Q 420 500 890 545 L 1380 545 L 1920 480 L 1920 820 L 0 820 Z" fill="#6AA887"/>\n    </g>',
        '    <g id="distant_trees">\n      <path d="M 0 605 Q 320 545 640 595 Q 920 555 1240 600 L 1240 820 L 0 820 Z" fill="#438455"/>\n    </g>',
        '    <g id="middle_ground">\n'
        '      <!-- Sculpted mossy basalt cascade cliff on right side leaving wide dry forest terrace on left-center -->\n'
        '      <path d="M 1165 855 L 1218 465 Q 1275 405 1395 402 Q 1525 365 1695 375 Q 1825 360 1920 390 L 1920 885 L 1165 885 Z" fill="url(#cliffGrad)" stroke="#2B2118" stroke-width="2.5"/>\n'
        '      <path d="M 1240 565 L 1345 552 M 1620 595 L 1785 578 M 1650 690 L 1850 675" stroke="#3F454A" stroke-width="3" stroke-linecap="round" opacity="0.6"/>\n'
        '      <path d="M 1212 455 Q 1345 385 1515 405 Q 1705 360 1920 392 L 1920 452 Q 1695 424 1495 458 Q 1335 432 1208 485 Z" fill="#448B47" stroke="#2B2118" stroke-width="2.2"/>\n'
        '    </g>',
        '    <g id="water">\n'
        '      <!-- Plunge pool cleanly separated on right bank (zero white seam gaps) -->\n'
        '      <path d="M 1110 825 Q 1520 795 1920 820 L 1920 965 Q 1480 975 1135 920 Q 1075 868 1110 825 Z" fill="url(#poolGrad)" stroke="#1B5D6E" stroke-width="2.2"/>\n'
        '      <g id="waterfall_cascade">\n'
        '        <path d="M 1365 415 Q 1465 408 1565 415 L 1605 842 Q 1465 865 1330 842 Z" fill="url(#fallGrad)" opacity="0.92"/>\n'
        '        <path d="M 1405 422 L 1388 835 M 1465 418 L 1465 842 M 1525 422 L 1545 835" stroke="#FFFFFF" stroke-width="5" stroke-linecap="round" opacity="0.72"/>\n'
        '        <ellipse cx="1465" cy="848" rx="195" ry="38" fill="#E8FCFF" opacity="0.78"/>\n'
        '        <ellipse cx="1395" cy="856" rx="95" ry="22" fill="#FFFFFF" opacity="0.62"/>\n'
        '        <ellipse cx="1540" cy="856" rx="95" ry="22" fill="#FFFFFF" opacity="0.62"/>\n'
        '      </g>\n'
        '    </g>',
        '    <g id="ground">\n'
        '      <!-- Wide dry green terrace safe across left and center foreground -->\n'
        '      <path d="M 0 770 L 1180 798 Q 1120 875 1190 935 L 1920 942 L 1920 1080 L 0 1080 Z" fill="#59A33D" stroke="#2B2118" stroke-width="1.8"/>\n'
        '      <ellipse cx="660" cy="928" rx="495" ry="56" fill="#C7C87D" opacity="0.40"/>\n'
        '    </g>',
        '    <g id="trees">\n'
        '      <path d="M 75 855 Q 108 525 98 255 L 182 255 Q 174 525 215 855 Z" fill="#6F4322" stroke="#2B2118" stroke-width="2.6"/>\n'
        f'      {_banyan_canopy(145, 215, 198, 112)}\n'
        '    </g>',
        '    <g id="bushes">\n'
        '      <ellipse cx="1160" cy="918" rx="58" ry="26" fill="#7D858C" stroke="#2B2118" stroke-width="2.2"/>\n'
        '      <ellipse cx="1235" cy="935" rx="46" ry="22" fill="#8E969C" stroke="#2B2118" stroke-width="2.2"/>\n'
        '    </g>',
        '    <g id="flowers"></g>',
        _lighting_layer(orb_x=640, orb_y=185),
        _foreground_frame_foliage(),
    ])
    return _svg_wrapper(defs, layers)


def _build_sunset_hill_v2_svg() -> str:
    defs = """    <linearGradient id="skyGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#4A5A9E"/><stop offset="38%" stop-color="#DF7A78"/>
      <stop offset="72%" stop-color="#F8B064"/><stop offset="100%" stop-color="#FFE49C"/>
    </linearGradient>
    <radialGradient id="sunHaloGrad" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#FFFCE0" stop-opacity="0.96"/><stop offset="55%" stop-color="#FFB74D" stop-opacity="0.45"/>
      <stop offset="100%" stop-color="#FF8A65" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="valleyFar" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#9A7D9B"/><stop offset="100%" stop-color="#75617D"/>
    </linearGradient>
    <linearGradient id="hillMid" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#6B8356"/><stop offset="100%" stop-color="#4D663F"/>
    </linearGradient>
    <linearGradient id="hillTopGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#79AF4B"/><stop offset="100%" stop-color="#46722D"/>
    </linearGradient>"""
    layers = "\n".join([
        '    <g id="sky">\n      <rect width="1920" height="1080" fill="url(#skyGrad)"/>\n      <circle cx="960" cy="485" r="95" fill="#FFF7C2" opacity="0.92"/>\n      <rect id="sky_tint_overlay" width="1920" height="1080" fill="#FF9E64" opacity="0.16"/>\n    </g>',
        _clouds_layer("#FFE3C2", 0.72),
        '    <g id="distant_landscape">\n      <path d="M 0 605 Q 380 515 860 570 Q 1340 620 1920 535 L 1920 910 L 0 910 Z" fill="url(#valleyFar)" opacity="0.92"/>\n    </g>',
        '    <g id="distant_trees">\n      <path d="M 0 680 Q 320 620 680 665 Q 1080 618 1480 668 Q 1740 635 1920 660 L 1920 925 L 0 925 Z" fill="url(#hillMid)"/>\n    </g>',
        '    <g id="water"></g>',
        '    <g id="middle_ground"></g>',
        '    <g id="ground">\n      <!-- Sweeping golden hilltop lookout crest smoothly supporting all 3 animals -->\n      <path d="M 0 885 Q 960 830 1920 895 L 1920 1080 L 0 1080 Z" fill="url(#hillTopGrad)" stroke="#334B22" stroke-width="2.4"/>\n      <path d="M 0 888 Q 960 833 1920 898" fill="none" stroke="#F8D27C" stroke-width="5" opacity="0.65"/>\n      <ellipse cx="960" cy="935" rx="630" ry="48" fill="#DFBE68" opacity="0.28"/>\n    </g>',
        '    <g id="trees">\n'
        '      <path d="M 65 895 Q 95 570 82 325 L 165 325 Q 158 570 202 895 Z" fill="#59351C" stroke="#2B2118" stroke-width="2.5"/>\n'
        f'      {_banyan_canopy(135, 285, 195, 108, "#3B6235", "#517C42", "#8AA856")}\n'
        '    </g>',
        '    <g id="bushes">\n'
        '      <path d="M 1715 910 Q 1795 855 1920 885 L 1920 935 L 1705 935 Z" fill="#3B6235" stroke="#2B2118" stroke-width="2"/>\n'
        '    </g>',
        '    <g id="flowers">\n'
        '      <circle cx="395" cy="928" r="5" fill="#FDE047" stroke="#2B2118" stroke-width="1.4"/>\n'
        '      <circle cx="1510" cy="928" r="5" fill="#FDBA74" stroke="#2B2118" stroke-width="1.4"/>\n'
        '    </g>',
        _lighting_layer("#FFD58A", 960, 485, 280),
        _foreground_frame_foliage("#264423", "#3B6235"),
    ])
    return _svg_wrapper(defs, layers)


V2_BACKGROUND_SPECS: tuple[dict[str, Any], ...] = (
    {
        "background_id": "forest_clearing_v2",
        "display_name": "Sunlit Forest Clearing (V2)",
        "replaces_v1": "enchanted_forest_clearing",
        "environment_type": "forest_clearing",
        "time_of_day": "morning",
        "lighting": "soft_morning_sunbeams",
        "narrative_tags": ["forest", "clearing", "banyan", "gathering", "dialogue"],
        "walk_area": {"x_min": 340, "x_max": 1580, "y_min": 912, "y_max": 968, "default_y": 935},
        "obstacle_areas": [
            {"id": "left_banyan_trunk", "x_min": 0, "x_max": 325, "y_min": 740, "y_max": 1080, "reason": "tree_trunk_and_bushes"},
            {"id": "right_banyan_trunk", "x_min": 1595, "x_max": 1920, "y_min": 740, "y_max": 1080, "reason": "tree_trunk_and_bushes"},
        ],
        "env_anims": {
            "cloud_drift": {"target_id": "clouds", "max_dx": 26, "period_s": 24.0},
            "canopy_sway": {"target_id": "trees", "max_deg": 0.7, "pivot": [960, 820], "period_s": 8.0},
            "flower_sway": {"target_id": "flowers", "max_deg": 1.3, "pivot": [960, 880], "period_s": 5.0},
            "sunbeam_pulse": {"target_id": "lighting", "min_opacity": 0.80, "max_opacity": 1.0, "period_s": 7.0},
        },
        "svg_builder": _build_forest_clearing_v2_svg,
    },
    {
        "background_id": "forest_pathway_v2",
        "display_name": "Winding Forest Pathway (V2)",
        "replaces_v1": "forest_pathway",
        "environment_type": "forest_pathway",
        "time_of_day": "day",
        "lighting": "dappled_trail_sunlight",
        "narrative_tags": ["pathway", "journey", "walking", "travel", "trees"],
        "walk_area": {"x_min": 320, "x_max": 1600, "y_min": 918, "y_max": 972, "default_y": 942},
        "obstacle_areas": [
            {"id": "left_trail_boulder_bush", "x_min": 0, "x_max": 310, "y_min": 760, "y_max": 1080, "reason": "boulder_and_bush"},
            {"id": "right_trail_boulder_bush", "x_min": 1610, "x_max": 1920, "y_min": 760, "y_max": 1080, "reason": "boulder_and_bush"},
        ],
        "env_anims": {
            "cloud_drift": {"target_id": "clouds", "max_dx": 28, "period_s": 22.0},
            "canopy_sway": {"target_id": "trees", "max_deg": 0.65, "pivot": [960, 840], "period_s": 8.5},
            "sunbeam_pulse": {"target_id": "lighting", "min_opacity": 0.82, "max_opacity": 1.0, "period_s": 6.5},
        },
        "svg_builder": _build_forest_pathway_v2_svg,
    },
    {
        "background_id": "bamboo_forest_v2",
        "display_name": "Indian Emerald Bamboo Forest (V2)",
        "replaces_v1": None,
        "environment_type": "bamboo_forest",
        "time_of_day": "morning",
        "lighting": "emerald_mist_filtering",
        "narrative_tags": ["bamboo", "grove", "calm", "conversation", "shade"],
        "walk_area": {"x_min": 310, "x_max": 1610, "y_min": 912, "y_max": 968, "default_y": 935},
        "obstacle_areas": [
            {"id": "left_bamboo_thicket", "x_min": 0, "x_max": 295, "y_min": 0, "y_max": 1080, "reason": "dense_bamboo_culms"},
            {"id": "right_bamboo_thicket", "x_min": 1625, "x_max": 1920, "y_min": 0, "y_max": 1080, "reason": "dense_bamboo_culms"},
        ],
        "env_anims": {
            "cloud_drift": {"target_id": "clouds", "max_dx": 22, "period_s": 26.0},
            "bamboo_sway": {"target_id": "trees", "max_deg": 0.85, "pivot": [960, 860], "period_s": 6.8},
            "mid_bamboo_sway": {"target_id": "middle_ground", "max_deg": 0.55, "pivot": [960, 800], "period_s": 8.2},
            "sunbeam_pulse": {"target_id": "lighting", "min_opacity": 0.80, "max_opacity": 1.0, "period_s": 7.5},
        },
        "svg_builder": _build_bamboo_forest_v2_svg,
    },
    {
        "background_id": "peaceful_riverbank_v2",
        "display_name": "Peaceful Forest Riverbank (V2)",
        "replaces_v1": "forest_riverbank",
        "environment_type": "riverbank",
        "time_of_day": "day",
        "lighting": "cool_riverside_daylight",
        "narrative_tags": ["river", "water", "reeds", "drinking", "calm"],
        "walk_area": {"x_min": 330, "x_max": 1590, "y_min": 925, "y_max": 978, "default_y": 952},
        "obstacle_areas": [
            {"id": "river_channel", "x_min": 0, "x_max": 1920, "y_min": 615, "y_max": 850, "reason": "deep_river_water"},
            {"id": "left_bank_rock", "x_min": 0, "x_max": 320, "y_min": 790, "y_max": 1080, "reason": "riverbank_boulder"},
            {"id": "right_bank_rock", "x_min": 1600, "x_max": 1920, "y_min": 790, "y_max": 1080, "reason": "riverbank_boulder"},
        ],
        "env_anims": {
            "cloud_drift": {"target_id": "clouds", "max_dx": 26, "period_s": 24.0},
            "river_ripples": {"target_id": "water", "max_dx": 8, "period_s": 4.2},
            "canopy_sway": {"target_id": "trees", "max_deg": 0.65, "pivot": [960, 830], "period_s": 8.5},
            "sunbeam_pulse": {"target_id": "lighting", "min_opacity": 0.84, "max_opacity": 1.0, "period_s": 7.2},
        },
        "svg_builder": _build_peaceful_riverbank_v2_svg,
    },
    {
        "background_id": "forest_waterfall_v2",
        "display_name": "Enchanted Forest Waterfall (V2)",
        "replaces_v1": None,
        "environment_type": "forest_waterfall",
        "time_of_day": "day",
        "lighting": "mist_lit_daylight",
        "narrative_tags": ["waterfall", "cliff", "pool", "discovery", "nature"],
        "walk_area": {"x_min": 280, "x_max": 1080, "y_min": 912, "y_max": 968, "default_y": 935},
        "obstacle_areas": [
            {"id": "waterfall_plunge_pool", "x_min": 1095, "x_max": 1920, "y_min": 790, "y_max": 970, "reason": "waterfall_plunge_pool_and_rocks"},
            {"id": "waterfall_cliff", "x_min": 1180, "x_max": 1920, "y_min": 350, "y_max": 830, "reason": "steep_basalt_cliff"},
            {"id": "left_terrace_tree", "x_min": 0, "x_max": 245, "y_min": 740, "y_max": 1080, "reason": "tree_trunk"},
        ],
        "env_anims": {
            "cloud_drift": {"target_id": "clouds", "max_dx": 24, "period_s": 25.0},
            "waterfall_flow": {"target_id": "waterfall_cascade", "max_dy": 6, "min_opacity": 0.86, "max_opacity": 1.0, "period_s": 1.6},
            "canopy_sway": {"target_id": "trees", "max_deg": 0.7, "pivot": [140, 840], "period_s": 7.8},
            "sunbeam_pulse": {"target_id": "lighting", "min_opacity": 0.80, "max_opacity": 1.0, "period_s": 6.8},
        },
        "svg_builder": _build_forest_waterfall_v2_svg,
    },
    {
        "background_id": "sunset_hill_v2",
        "display_name": "Golden Sunset Hill Viewpoint (V2)",
        "replaces_v1": None,
        "environment_type": "sunset_hill",
        "time_of_day": "sunset",
        "lighting": "golden_hour_rim_light",
        "narrative_tags": ["sunset", "hill", "viewpoint", "valley", "reflection", "ending"],
        "walk_area": {"x_min": 280, "x_max": 1620, "y_min": 908, "y_max": 962, "default_y": 932},
        "ground_profile": {"type": "parabolic_crest", "center_x": 960.0, "center_y": 925.0, "edge_drop_px": 14.0, "half_span_px": 800.0},
        "obstacle_areas": [
            {"id": "left_crest_tree", "x_min": 0, "x_max": 240, "y_min": 760, "y_max": 1080, "reason": "hilltop_tree"},
            {"id": "right_crest_shrub", "x_min": 1690, "x_max": 1920, "y_min": 830, "y_max": 1080, "reason": "hill_edge_bush"},
        ],
        "env_anims": {
            "cloud_drift": {"target_id": "clouds", "max_dx": 28, "period_s": 26.0},
            "canopy_sway": {"target_id": "trees", "max_deg": 0.65, "pivot": [135, 880], "period_s": 8.0},
            "sunset_glow": {"target_id": "lighting", "min_opacity": 0.78, "max_opacity": 1.0, "period_s": 7.5},
        },
        "svg_builder": _build_sunset_hill_v2_svg,
    },
)


def _build_metadata_for_spec(spec: dict[str, Any]) -> dict[str, Any]:
    bid = spec["background_id"]
    wa = spec["walk_area"]
    x_min, x_max = float(wa["x_min"]), float(wa["x_max"])
    def_y = float(wa["default_y"])
    span = x_max - x_min
    left_x = round(x_min + span * 0.18, 1)
    center_x = round(x_min + span * 0.50, 1)
    right_x = round(x_min + span * 0.82, 1)

    return {
        "schema_version": "2.0",
        "background_id": bid,
        "display_name": spec["display_name"],
        "theme_id": THEME_ID,
        "location_type": spec["environment_type"],
        "environment_type": spec["environment_type"],
        "replaces_v1": spec.get("replaces_v1"),
        "time_of_day": spec["time_of_day"],
        "lighting": spec["lighting"],
        "narrative_tags": spec["narrative_tags"],
        "walkable": True,
        "conversation_suitability": {
            "two_characters": True,
            "three_characters": True,
            "recommended_zones": ["left", "center", "right"],
        },
        "resolution": {"width": 1920, "height": 1080, "view_box": "0 0 1920 1080"},
        "source": f"assets/themes/panchatantra/backgrounds/{bid}/base.svg",
        "preview_path": f"assets/themes/panchatantra/previews/v2_{bid}.png",
        "layers": list(DEFAULT_LAYER_ORDER),
        "parallax_factors": dict(DEFAULT_PARALLAX_FACTORS),
        "ground_anchors": {
            "default_y": def_y,
            "left": {"x": left_x, "y": def_y - 2.0},
            "center": {"x": center_x, "y": def_y},
            "right": {"x": right_x, "y": def_y - 2.0},
        },
        "ground_profile": spec.get(
            "ground_profile",
            {"type": "flat_plane", "default_y": def_y, "y_min": wa["y_min"], "y_max": wa["y_max"]},
        ),
        "placement_zones": {
            "left": {"x": left_x, "y": def_y - 2.0, "perspective_scale": 0.98, "safe_height_px": 705, "depth_order": "mid"},
            "center": {"x": center_x, "y": def_y, "perspective_scale": 1.0, "safe_height_px": 715, "depth_order": "mid"},
            "right": {"x": right_x, "y": def_y - 2.0, "perspective_scale": 0.98, "safe_height_px": 705, "depth_order": "mid"},
        },
        "walkable_area": {"x_min": wa["x_min"], "x_max": wa["x_max"], "y_min": wa["y_min"], "y_max": wa["y_max"]},
        "obstacle_areas": spec["obstacle_areas"],
        "occlusion_areas": [
            {"id": "left_fg_frame", "x_range": [0, 215], "y_range": [940, 1080], "layer": "foreground"},
            {"id": "right_fg_frame", "x_range": [1705, 1920], "y_range": [940, 1080], "layer": "foreground"},
        ],
        "character_scaling": dict(STANDARD_CHAR_SCALING),
        "environmental_animations": spec["env_anims"],
        "camera_limits": {"min_zoom": 1.0, "max_zoom": 1.32, "max_pan_x": 120, "max_pan_y": 65},
        "camera_safe_bounds": {"x_min": 140, "x_max": 1780, "y_top_min": 75, "y_bottom_max": 1035},
        "lighting_presets": dict(STANDARD_LIGHTING_PRESETS),
        "review_status": "pending_review",
        "version": 2,
    }


def generate_v2_backgrounds(*, base_root: Path = ROOT) -> dict[str, Any]:
    """Generate and validate all 6 handcrafted v2 layered SVG backgrounds without touching v1 assets."""
    out_summary: dict[str, Any] = {}
    bg_root = base_root / "assets" / "themes" / "panchatantra" / "backgrounds"
    for spec in V2_BACKGROUND_SPECS:
        bid = spec["background_id"]
        bdir = bg_root / bid
        bdir.mkdir(parents=True, exist_ok=True)
        svg_path = bdir / "base.svg"
        svg_txt = spec["svg_builder"]()
        svg_path.write_text(svg_txt, encoding="utf-8")
        ET.parse(svg_path)

        meta = _build_metadata_for_spec(spec)
        meta_path = bdir / "metadata.json"
        meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
        val = validate_background_metadata(meta, check_svg_file=True, base_root=base_root, raise_on_error=True)

        out_summary[bid] = {
            "svg_path": svg_path.relative_to(base_root).as_posix(),
            "metadata_path": meta_path.relative_to(base_root).as_posix(),
            "valid": val["valid"],
            "review_status": meta["review_status"],
            "version": meta["version"],
        }
    return out_summary


if __name__ == "__main__":
    print(json.dumps(generate_v2_backgrounds(), indent=2))
