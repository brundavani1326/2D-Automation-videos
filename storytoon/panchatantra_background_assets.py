"""Generate 4 original, layered 1920x1080 Panchatantra SVG backgrounds & metadata."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ET

from storytoon.background_schema import validate_background_metadata

ROOT = Path(__file__).resolve().parent.parent
THEME_ID = "panchatantra_enchanted_forest_v1"
BG_DIR = ROOT / "assets" / "themes" / "panchatantra" / "backgrounds"


def _organic_leaf_clump(
    cx: float,
    cy: float,
    rx: float,
    ry: float,
    fill_base: str,
    fill_hi: str,
    stroke: str = "#2B2118",
    sw: float = 1.5,
) -> str:
    """Create a scalloped storybook foliage cluster with top highlight and soft shadow belly."""
    pts = []
    lobes = 9
    for i in range(lobes):
        a0 = 2.0 * math.pi * (i / lobes)
        a1 = 2.0 * math.pi * ((i + 0.5) / lobes)
        a2 = 2.0 * math.pi * ((i + 1) / lobes)
        r0 = 0.88 + 0.10 * math.sin(i * 2.3)
        r1 = 1.08 + 0.08 * math.cos(i * 1.7)
        r2 = 0.88 + 0.10 * math.sin((i + 1) * 2.3)
        x0, y0 = cx + math.cos(a0) * rx * r0, cy + math.sin(a0) * ry * r0
        xm, ym = cx + math.cos(a1) * rx * r1, cy + math.sin(a1) * ry * r1
        x2, y2 = cx + math.cos(a2) * rx * r2, cy + math.sin(a2) * ry * r2
        if i == 0:
            pts.append(f"M {x0:.1f} {y0:.1f}")
        pts.append(f"Q {xm:.1f} {ym:.1f} {x2:.1f} {y2:.1f}")
    p = " ".join(pts) + " Z"

    hi = (
        f"M {cx - rx*0.72:.1f} {cy - ry*0.10:.1f} "
        f"C {cx - rx*0.58:.1f} {cy - ry*0.76:.1f}, {cx + rx*0.18:.1f} {cy - ry*0.92:.1f}, {cx + rx*0.64:.1f} {cy - ry*0.40:.1f} "
        f"C {cx + rx*0.30:.1f} {cy - ry*0.28:.1f}, {cx - rx*0.24:.1f} {cy - ry*0.30:.1f}, {cx - rx*0.72:.1f} {cy - ry*0.10:.1f} Z"
    )
    return (
        f'<path d="{p}" fill="{fill_base}" stroke="{stroke}" stroke-width="{sw}" stroke-linejoin="round" />\n'
        f'      <path d="{hi}" fill="{fill_hi}" opacity="0.65" />'
    )


def _storybook_tropical_tree(
    bx: float,
    by: float,
    height: float,
    trunk_w: float,
    bark_grad_id: str,
    *,
    flip: float = 1.0,
    scale: float = 1.0,
) -> str:
    """Build a natural forked tropical tree with root flare, curved boughs, and 3-tone foliage."""
    s = scale
    tw = trunk_w * s
    h = height * s
    f = flip
    trunk = (
        f"M {bx - tw*1.15*f:.1f} {by:.1f} "
        f"C {bx - tw*0.55*f:.1f} {by - h*0.18:.1f}, {bx - tw*0.42*f:.1f} {by - h*0.56:.1f}, {bx - tw*0.55*f:.1f} {by - h*0.86:.1f} "
        f"L {bx - tw*0.12*f:.1f} {by - h*0.92:.1f} "
        f"Q {bx + tw*0.08*f:.1f} {by - h*0.72:.1f} {bx + tw*0.55*f:.1f} {by - h*0.88:.1f} "
        f"L {bx + tw*0.88*f:.1f} {by - h*0.82:.1f} "
        f"C {bx + tw*0.38*f:.1f} {by - h*0.55:.1f}, {bx + tw*0.45*f:.1f} {by - h*0.18:.1f}, {bx + tw*1.05*f:.1f} {by:.1f} Z"
    )
    canopy = "\n      ".join(
        [
            _organic_leaf_clump(bx - 65 * s * f, by - h * 0.90, 128 * s, 82 * s, "#246640", "#4A9A58"),
            _organic_leaf_clump(bx + 78 * s * f, by - h * 0.88, 122 * s, 78 * s, "#2A7548", "#65AA4B"),
            _organic_leaf_clump(bx + 6 * s * f, by - h * 1.04, 142 * s, 90 * s, "#318250", "#76B041"),
        ]
    )
    return (
        f'<g>\n'
        f'      <path d="{trunk}" fill="url(#{bark_grad_id})" stroke="#2B2118" stroke-width="1.9" stroke-linejoin="round" />\n'
        f'      <path d="M {bx - tw*0.15*f:.1f} {by - h*0.12:.1f} Q {bx:.1f} {by - h*0.42:.1f} {bx - tw*0.12*f:.1f} {by - h*0.68:.1f}" '
        f'fill="none" stroke="#4D2E15" stroke-width="2" stroke-linecap="round" opacity="0.55" />\n'
        f'      {canopy}\n'
        f'    </g>'
    )


def _storybook_flower(
    x: float,
    y: float,
    scale: float,
    petal_color: str,
    center_color: str = "#F4B942",
    *,
    tilt_deg: float = 0.0,
    damaged: bool = False,
) -> str:
    """Draw an expressive multi-petal flower (supports healthy/restored and drooping damaged states)."""
    stem_h = 36 * scale
    if damaged:
        stem = f"M 0 0 Q {10*scale:.1f} {-stem_h*0.42:.1f} {18*scale:.1f} {-stem_h*0.48:.1f}"
        hx, hy = 18 * scale, -stem_h * 0.48
    else:
        stem = f"M 0 0 Q {-5*scale:.1f} {-stem_h*0.52:.1f} 0 {-stem_h:.1f}"
        hx, hy = 0.0, -stem_h

    petals = []
    count = 3 if damaged else 6
    for i in range(count):
        ang = math.radians(i * (360 / count) + (28 if damaged else 0))
        px = hx + math.cos(ang) * (10.5 * scale)
        py = hy + math.sin(ang) * (10.5 * scale)
        petals.append(
            f'<ellipse cx="{px:.1f}" cy="{py:.1f}" rx="{6.4*scale:.1f}" ry="{4.5*scale:.1f}" '
            f'transform="rotate({math.degrees(ang):.1f} {px:.1f} {py:.1f})" '
            f'fill="{petal_color}" stroke="#3B2E22" stroke-width="1.3" />'
        )
    if damaged:
        petals.append(
            f'<ellipse cx="{14*scale:.1f}" cy="{4*scale:.1f}" rx="{5.8*scale:.1f}" ry="{3.3*scale:.1f}" '
            f'transform="rotate(26 {14*scale:.1f} {4*scale:.1f})" fill="{petal_color}" stroke="#3B2E22" stroke-width="1.1" opacity="0.92" />'
        )
        petals.append(
            f'<ellipse cx="{-9*scale:.1f}" cy="{5*scale:.1f}" rx="{5.0*scale:.1f}" ry="{2.9*scale:.1f}" '
            f'transform="rotate(-18 {-9*scale:.1f} {5*scale:.1f})" fill="{petal_color}" stroke="#3B2E22" stroke-width="1.0" opacity="0.88" />'
        )

    return (
        f'<g transform="translate({x:.1f} {y:.1f}) rotate({tilt_deg:.1f})">'
        f'<path d="{stem}" fill="none" stroke="#2D6A3E" stroke-width="{2.6*scale:.1f}" stroke-linecap="round" />'
        f'<path d="M 0 {-6*scale:.1f} Q {-12*scale:.1f} {-14*scale:.1f} {-14*scale:.1f} {-6*scale:.1f} Q {-6*scale:.1f} {-2*scale:.1f} 0 {-6*scale:.1f}" fill="#4A8F4D" stroke="#2B2118" stroke-width="1.1" />'
        + "".join(petals)
        + f'<circle cx="{hx:.1f}" cy="{hy:.1f}" r="{4.8*scale:.1f}" fill="{center_color}" stroke="#3B2E22" stroke-width="1.3" />'
        f"</g>"
    )


def _fern_corner_fronds() -> str:
    """Create graceful tropical fern & broad leaves tucked cleanly into extreme bottom corners."""
    return """
  <g id="foreground">
    <g transform="translate(0 1080)">
      <path d="M -8 -18 Q 52 -102 128 -118 Q 92 -56 26 -8 Z" fill="#1F5132" stroke="#2B2118" stroke-width="1.4" />
      <path d="M 8 4 Q 88 -62 178 -60 Q 124 -12 52 8 Z" fill="#2A6B42" stroke="#2B2118" stroke-width="1.4" />
      <path d="M -6 -68 Q 36 -138 78 -155 Q 58 -92 14 -52 Z" fill="#327A4B" stroke="#2B2118" stroke-width="1.3" />
    </g>
    <g transform="translate(1920 1080) scale(-1 1)">
      <path d="M -8 -18 Q 52 -102 128 -118 Q 92 -56 26 -8 Z" fill="#1F5132" stroke="#2B2118" stroke-width="1.4" />
      <path d="M 8 4 Q 88 -62 178 -60 Q 124 -12 52 8 Z" fill="#2A6B42" stroke="#2B2118" stroke-width="1.4" />
      <path d="M -6 -68 Q 36 -138 78 -155 Q 58 -92 14 -52 Z" fill="#327A4B" stroke="#2B2118" stroke-width="1.3" />
    </g>
  </g>"""


def _cloud_group(prefix: str) -> str:
    return f"""
  <g id="clouds" opacity="0.88">
    <g transform="translate(270 124)">
      <path d="M -90 22 C -106 22, -112 0, -90 -8 C -86 -36, -42 -48, -16 -30 C 4 -54, 54 -48, 66 -18 C 94 -16, 104 12, 82 22 Z" fill="url(#{prefix}_cloudGrad)" />
    </g>
    <g transform="translate(890 92) scale(0.90)">
      <path d="M -82 20 C -98 20, -104 -2, -80 -10 C -72 -38, -30 -44, -8 -26 C 14 -46, 58 -38, 68 -14 C 92 -10, 96 14, 76 20 Z" fill="url(#{prefix}_cloudGrad)" />
    </g>
    <g transform="translate(1560 132) scale(1.06)">
      <path d="M -92 22 C -108 22, -114 0, -90 -8 C -86 -36, -42 -48, -16 -30 C 4 -54, 54 -48, 66 -18 C 94 -16, 104 12, 82 22 Z" fill="url(#{prefix}_cloudGrad)" />
    </g>
  </g>"""


def _distant_forest_horizon(y_base: float = 655, fill: str = "#4E835C") -> str:
    """Create a seamless atmospheric treeline silhouette with zero dark stroke."""
    d_parts = [f"M 0 {y_base + 30:.0f} L 0 {y_base - 18:.0f}"]
    x = 0.0
    step = 85.0
    i = 0
    while x < 1920:
        peak = y_base - 48 - 28 * ((i * 37 % 11) / 10.0)
        d_parts.append(f"Q {x + step*0.5:.0f} {peak:.0f} {min(1920, x + step):.0f} {y_base - 15 - (i%3)*8:.0f}")
        x += step
        i += 1
    d_parts.append(f"L 1920 {y_base + 40:.0f} Z")
    return f'<path d="{" ".join(d_parts)}" fill="{fill}" />'


def _grass_tuft(x: float, y: float, s: float = 1.0, fill: str = "#4D8D3E") -> str:
    return (
        f'<path d="M {x:.1f} {y:.1f} Q {x-8*s:.1f} {y-16*s:.1f} {x-12*s:.1f} {y-22*s:.1f} '
        f'Q {x-3*s:.1f} {y-12*s:.1f} {x:.1f} {y-3*s:.1f} '
        f'Q {x+2*s:.1f} {y-19*s:.1f} {x+3*s:.1f} {y-26*s:.1f} '
        f'Q {x+6*s:.1f} {y-12*s:.1f} {x+5*s:.1f} {y-3*s:.1f} '
        f'Q {x+12*s:.1f} {y-15*s:.1f} {x+15*s:.1f} {y-19*s:.1f} '
        f'Q {x+10*s:.1f} {y-7*s:.1f} {x+7*s:.1f} {y:.1f} Z" fill="{fill}" />'
    )


def _lighting_overlay_presets() -> dict[str, dict[str, Any]]:
    return {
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
            "sky_tint_opacity": 0.34,
            "beam_color": "#FFD180",
            "beam_opacity": 0.32,
            "ambient_tint": "#EA7B4A",
            "ambient_opacity": 0.16,
        },
    }


def _common_camera_limits() -> dict[str, Any]:
    return {"min_zoom": 1.0, "max_zoom": 1.35, "max_pan_x": 140, "max_pan_y": 80}


def _common_character_scaling(gajju_h: int = 700, chikki_h: int = 270) -> dict[str, Any]:
    return {
        "gajju_elephant": {"base_stage_height_px": gajju_h, "min_scale": 0.72, "max_scale": 1.18},
        "chikki_squirrel": {"base_stage_height_px": chikki_h, "min_scale": 0.72, "max_scale": 1.18},
        "ratio_gajju_to_chikki": round(gajju_h / chikki_h, 3),
    }


def build_bg01_enchanted_forest_clearing() -> tuple[str, dict[str, Any]]:
    """BG01: Enchanted Forest Clearing with organic gnarled Indian banyan trees and sunlit clearing."""
    px = "bg01"
    trees_markup = f"""
    <g id="banyan_left">
      <path d="M -20 858 C 46 792, 86 675, 96 520 C 102 435, 76 355, 38 290 L 146 285 C 166 365, 208 425, 305 348 L 325 380 C 232 452, 178 492, 180 650 C 182 785, 232 842, 310 872 L 195 876 C 165 832, 145 818, 122 874 L 46 876 C 42 835, 16 842, -20 865 Z"
            fill="url(#{px}_barkGrad)" stroke="#2B2118" stroke-width="2.0" stroke-linejoin="round" />
      <path d="M 122 440 Q 134 585 124 740 M 148 495 Q 158 640 185 790" fill="none" stroke="#4D2F16" stroke-width="2.2" stroke-linecap="round" opacity="0.6" />
      <path d="M 272 340 Q 254 575 268 860" fill="none" stroke="#6E4523" stroke-width="11" stroke-linecap="round" />
      <path d="M 272 340 Q 254 575 268 860" fill="none" stroke="#2B2118" stroke-width="1.8" opacity="0.65" />
      <path d="M 318 332 Q 326 530 302 856" fill="none" stroke="#7E522C" stroke-width="7.5" stroke-linecap="round" />
      {_organic_leaf_clump(92, 220, 185, 118, "#23643E", "#48985A")}
      {_organic_leaf_clump(286, 265, 170, 106, "#2E7D4F", "#6AB04A")}
      {_organic_leaf_clump(172, 145, 165, 102, "#368857", "#76B041")}
      {_organic_leaf_clump(378, 210, 118, 78, "#2A7248", "#65A645")}
    </g>

    <g id="banyan_right">
      <path d="M 1940 858 C 1874 792, 1834 675, 1824 520 C 1818 435, 1844 355, 1882 290 L 1774 285 C 1754 365, 1712 425, 1615 348 L 1595 380 C 1688 452, 1742 492, 1740 650 C 1738 785, 1688 842, 1610 872 L 1725 876 C 1755 832, 1775 818, 1798 874 L 1874 876 C 1878 835, 1904 842, 1940 865 Z"
            fill="url(#{px}_barkGrad)" stroke="#2B2118" stroke-width="2.0" stroke-linejoin="round" />
      <path d="M 1648 340 Q 1666 575 1652 860" fill="none" stroke="#6E4523" stroke-width="10" stroke-linecap="round" />
      <path d="M 1648 340 Q 1666 575 1652 860" fill="none" stroke="#2B2118" stroke-width="1.8" opacity="0.65" />
      {_organic_leaf_clump(1828, 220, 185, 118, "#23643E", "#4D9A5C")}
      {_organic_leaf_clump(1634, 265, 170, 106, "#2E7D4F", "#6EB047")}
      {_organic_leaf_clump(1748, 145, 165, 102, "#358655", "#76B041")}
      {_organic_leaf_clump(1542, 210, 118, 78, "#297046", "#64A545")}
    </g>"""

    bushes_markup = "\n    ".join(
        [
            _organic_leaf_clump(86, 845, 118, 54, "#296F46", "#549D4B", sw=1.6),
            _organic_leaf_clump(330, 862, 92, 44, "#34814E", "#69AC49", sw=1.6),
            _organic_leaf_clump(1834, 845, 118, 54, "#296F46", "#549D4B", sw=1.6),
            _organic_leaf_clump(1590, 862, 92, 44, "#34814E", "#69AC49", sw=1.6),
        ]
    )

    flowers_list = [
        _storybook_flower(185, 898, 1.0, "#F472B6"),
        _storybook_flower(238, 915, 0.86, "#FBBF24"),
        _storybook_flower(360, 895, 0.90, "#FB7185"),
        _storybook_flower(1545, 895, 0.92, "#FBBF24"),
        _storybook_flower(1648, 912, 1.0, "#E76F8B"),
        _storybook_flower(1725, 896, 0.86, "#FFF2A6"),
    ]
    tufts = "".join(
        _grass_tuft(gx, gy, 1.05, "#4A8A3D")
        for gx, gy in ((220, 882), (425, 875), (690, 868), (1180, 872), (1490, 882), (1710, 886))
    )

    svg = f"""<?xml version="1.0" encoding="utf-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="1920" height="1080" viewBox="0 0 1920 1080">
  <defs>
    <linearGradient id="{px}_skyGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#87CEEB" />
      <stop offset="52%" stop-color="#CBEFF2" />
      <stop offset="100%" stop-color="#F6F5C7" />
    </linearGradient>
    <radialGradient id="{px}_sunGlow" cx="0.5" cy="0.5" r="0.5">
      <stop offset="0%" stop-color="#FFFCE0" stop-opacity="0.78" />
      <stop offset="45%" stop-color="#FFF5C0" stop-opacity="0.34" />
      <stop offset="100%" stop-color="#FFF5C0" stop-opacity="0.0" />
    </radialGradient>
    <linearGradient id="{px}_cloudGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#FFFFFF" />
      <stop offset="100%" stop-color="#E7F4FA" />
    </linearGradient>
    <linearGradient id="{px}_hillFar" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#9AC5AA" />
      <stop offset="100%" stop-color="#76A989" />
    </linearGradient>
    <linearGradient id="{px}_hillMid" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#699D6F" />
      <stop offset="100%" stop-color="#4A8054" />
    </linearGradient>
    <linearGradient id="{px}_grassGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#76B041" />
      <stop offset="45%" stop-color="#5B9B42" />
      <stop offset="100%" stop-color="#3F7836" />
    </linearGradient>
    <linearGradient id="{px}_barkGrad" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#7D522D" />
      <stop offset="55%" stop-color="#6B4423" />
      <stop offset="100%" stop-color="#4F3017" />
    </linearGradient>
    <linearGradient id="{px}_beamGrad" x1="0.1" y1="0" x2="0.8" y2="1">
      <stop offset="0%" stop-color="#FFF7D6" stop-opacity="0.30" />
      <stop offset="100%" stop-color="#FFF7D6" stop-opacity="0.0" />
    </linearGradient>
  </defs>

  <g id="sky">
    <rect width="1920" height="1080" fill="url(#{px}_skyGrad)" />
    <circle cx="960" cy="240" r="290" fill="url(#{px}_sunGlow)" />
    <rect id="sky_tint_overlay" width="1920" height="1080" fill="#FFF1C9" opacity="0.0" />
  </g>
  {_cloud_group(px)}

  <g id="distant_landscape">
    <path d="M 0 560 Q 320 450 680 530 Q 1060 610 1440 495 Q 1720 420 1920 510 L 1920 820 L 0 820 Z" fill="url(#{px}_hillFar)" />
    <path d="M 0 640 Q 420 560 880 635 Q 1340 705 1920 595 L 1920 860 L 0 860 Z" fill="url(#{px}_hillMid)" />
  </g>

  <g id="distant_trees" opacity="0.72">
    {_distant_forest_horizon(660, "#4B8258")}
  </g>

  <g id="middle_ground">
    <path d="M 0 770 Q 460 725 960 745 Q 1460 765 1920 730 L 1920 890 L 0 890 Z" fill="#5E9A49" />
    <path d="M 380 835 Q 960 795 1540 835 Q 1480 885 960 888 Q 440 885 380 835 Z" fill="#92C353" opacity="0.45" />
  </g>

  <g id="trees">
    {trees_markup}
  </g>

  <g id="bushes">
    {bushes_markup}
  </g>

  <g id="ground">
    <path d="M 0 845 Q 520 820 960 828 Q 1440 836 1920 822 L 1920 1080 L 0 1080 Z" fill="url(#{px}_grassGrad)" />
    <ellipse cx="960" cy="942" rx="540" ry="68" fill="#D5BC7C" opacity="0.40" />
    <ellipse cx="960" cy="935" rx="430" ry="44" fill="#E9C48A" opacity="0.38" />
    {tufts}
  </g>

  <g id="flowers">
    {''.join(flowers_list)}
  </g>

  <g id="lighting" pointer-events="none">
    <polygon points="340,0 590,0 1060,980 640,980" fill="url(#{px}_beamGrad)" />
    <polygon points="750,0 990,0 1460,980 1120,980" fill="url(#{px}_beamGrad)" opacity="0.72" />
    <rect id="lighting_ambient_overlay" width="1920" height="1080" fill="#FFEBC2" opacity="0.0" />
  </g>
  {_fern_corner_fronds()}
</svg>
"""

    meta = {
        "schema_version": "1.0",
        "background_id": "enchanted_forest_clearing",
        "display_name": "Enchanted Forest Clearing (Banyan Grove)",
        "theme_id": THEME_ID,
        "location_type": "forest_clearing",
        "planned_asset_alias": "banyan_grove",
        "resolution": {"width": 1920, "height": 1080, "view_box": "0 0 1920 1080"},
        "source": "assets/themes/panchatantra/backgrounds/enchanted_forest_clearing/base.svg",
        "layers": [
            "sky", "clouds", "distant_landscape", "distant_trees", "middle_ground",
            "trees", "bushes", "ground", "flowers", "lighting", "foreground",
        ],
        "ground_anchors": {
            "default_y": 935,
            "left": {"x": 540, "y": 930},
            "center": {"x": 960, "y": 938},
            "right": {"x": 1380, "y": 932},
        },
        "placement_zones": {
            "left": {"x": 540, "y": 930, "perspective_scale": 0.98, "safe_height_px": 710, "depth_order": "mid"},
            "center": {"x": 960, "y": 938, "perspective_scale": 1.0, "safe_height_px": 720, "depth_order": "mid"},
            "right": {"x": 1380, "y": 932, "perspective_scale": 0.98, "safe_height_px": 710, "depth_order": "mid"},
        },
        "walkable_area": {"x_min": 410, "x_max": 1510, "y_min": 912, "y_max": 968},
        "occlusion_areas": [
            {"id": "banyan_left_roots", "x_range": [0, 310], "y_range": [280, 880], "layer": "trees"},
            {"id": "banyan_right_roots", "x_range": [1590, 1920], "y_range": [280, 880], "layer": "trees"},
        ],
        "character_scaling": _common_character_scaling(700, 270),
        "environmental_animations": {
            "cloud_drift": {"target_id": "clouds", "max_dx": 28, "period_s": 24.0},
            "canopy_sway": {"target_id": "trees", "max_deg": 0.9, "pivot": [960, 820], "period_s": 7.5},
            "flower_sway": {"target_id": "flowers", "max_deg": 1.6, "pivot": [960, 910], "period_s": 4.8},
            "sunbeam_pulse": {"target_id": "lighting", "min_opacity": 0.78, "max_opacity": 1.0, "period_s": 6.5},
        },
        "camera_limits": _common_camera_limits(),
        "lighting_presets": _lighting_overlay_presets(),
        "review_status": "pending_review",
        "version": 1,
    }
    return svg, meta


def build_bg02_forest_riverbank() -> tuple[str, dict[str, Any]]:
    """BG02: Forest Riverbank with lush far-bank trees, smooth river stones, ripples & safe bank."""
    px = "bg02"
    trees_markup = "\n    ".join(
        [
            _storybook_tropical_tree(135, 650, 355, 36, f"{px}_barkGrad", flip=1.0, scale=1.02),
            _storybook_tropical_tree(1765, 655, 375, 38, f"{px}_barkGrad", flip=-1.0, scale=1.05),
        ]
    )

    ripples = """
    <g id="water_ripples" opacity="0.72">
      <path d="M 280 735 Q 410 724 550 736" fill="none" stroke="#BDF0F5" stroke-width="3.5" stroke-linecap="round" />
      <path d="M 760 755 Q 920 744 1080 756" fill="none" stroke="#CCF5FA" stroke-width="4" stroke-linecap="round" />
      <path d="M 1220 740 Q 1390 730 1560 742" fill="none" stroke="#BDF0F5" stroke-width="3.5" stroke-linecap="round" />
      <path d="M 500 795 Q 690 784 880 796" fill="none" stroke="#E0FCFF" stroke-width="3.2" stroke-linecap="round" />
      <path d="M 1090 806 Q 1260 796 1430 806" fill="none" stroke="#CCF5FA" stroke-width="3.2" stroke-linecap="round" />
    </g>"""

    lotus_plants = f"""
    <g transform="translate(390 792)">
      <ellipse cx="0" cy="6" rx="34" ry="11" fill="#3C8D50" stroke="#2B2118" stroke-width="1.6" />
      <path d="M 0 2 Q -12 -14 -4 -22 Q 0 -10 0 2 Q 0 -14 0 -24 Q 6 -12 0 2 Q 12 -14 8 -20 Q 6 -8 0 2 Z" fill="#E76F8B" stroke="#2B2118" stroke-width="1.4" />
    </g>
    <g transform="translate(1480 785) scale(0.95)">
      <ellipse cx="0" cy="6" rx="32" ry="10" fill="#3C8D50" stroke="#2B2118" stroke-width="1.6" />
      <path d="M 0 2 Q -12 -14 -4 -22 Q 0 -10 0 2 Q 0 -14 0 -24 Q 6 -12 0 2 Q 12 -14 8 -20 Q 6 -8 0 2 Z" fill="#F29CB0" stroke="#2B2118" stroke-width="1.4" />
    </g>
    {_storybook_flower(225, 922, 0.95, "#FBBF24")}
    {_storybook_flower(1660, 916, 0.98, "#F472B6")}
    {_storybook_flower(1735, 934, 0.85, "#FBBF24")}"""

    svg = f"""<?xml version="1.0" encoding="utf-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="1920" height="1080" viewBox="0 0 1920 1080">
  <defs>
    <linearGradient id="{px}_skyGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#7EC8EB" />
      <stop offset="60%" stop-color="#C6EEF5" />
      <stop offset="100%" stop-color="#F1F6D4" />
    </linearGradient>
    <radialGradient id="{px}_sunGlow" cx="0.5" cy="0.5" r="0.5">
      <stop offset="0%" stop-color="#FFFCE0" stop-opacity="0.76" />
      <stop offset="48%" stop-color="#FFF5C0" stop-opacity="0.30" />
      <stop offset="100%" stop-color="#FFF5C0" stop-opacity="0.0" />
    </radialGradient>
    <linearGradient id="{px}_cloudGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#FFFFFF" />
      <stop offset="100%" stop-color="#E7F6FC" />
    </linearGradient>
    <linearGradient id="{px}_waterGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#2A9D8F" />
      <stop offset="50%" stop-color="#3BB2C6" />
      <stop offset="100%" stop-color="#5AC6D8" />
    </linearGradient>
    <linearGradient id="{px}_bankGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#E5C185" />
      <stop offset="28%" stop-color="#96BF58" />
      <stop offset="100%" stop-color="#4A853E" />
    </linearGradient>
    <linearGradient id="{px}_barkGrad" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#7B502B" />
      <stop offset="100%" stop-color="#513119" />
    </linearGradient>
  </defs>

  <g id="sky">
    <rect width="1920" height="1080" fill="url(#{px}_skyGrad)" />
    <circle cx="1360" cy="210" r="270" fill="url(#{px}_sunGlow)" />
    <rect id="sky_tint_overlay" width="1920" height="1080" fill="#FFF1C9" opacity="0.0" />
  </g>
  {_cloud_group(px)}

  <g id="distant_landscape">
    <path d="M 0 540 Q 480 430 980 510 Q 1480 580 1920 475 L 1920 710 L 0 710 Z" fill="#92BEA3" />
    <path d="M 0 605 Q 560 545 1120 605 Q 1540 645 1920 575 L 1920 715 L 0 715 Z" fill="#639A6C" />
  </g>

  <g id="distant_trees" opacity="0.72">
    {_distant_forest_horizon(635, "#477E56")}
  </g>

  <g id="middle_ground">
    <path d="M 0 635 Q 480 610 980 632 Q 1460 652 1920 622 L 1920 715 L 0 715 Z" fill="#5E9C4B" />
    <path d="M 0 688 Q 520 668 980 688 Q 1460 706 1920 676 L 1920 712 L 0 712 Z" fill="#DFBE84" />
  </g>

  <g id="water">
    <path d="M 0 692 Q 520 672 980 692 Q 1460 710 1920 680 L 1920 860 Q 1380 830 940 852 Q 460 874 0 835 Z" fill="url(#{px}_waterGrad)" />
    <ellipse cx="1080" cy="770" rx="340" ry="38" fill="#A5EBF2" opacity="0.26" />
    {ripples}
  </g>

  <g id="trees">
    {trees_markup}
  </g>

  <g id="bushes">
    {_organic_leaf_clump(240, 650, 92, 42, "#347E4D", "#64AA4A", sw=1.4)}
    {_organic_leaf_clump(1640, 654, 96, 44, "#347E4D", "#64AA4A", sw=1.4)}
  </g>

  <g id="ground">
    <path d="M 0 835 Q 460 874 940 852 Q 1380 830 1920 860 L 1920 1080 L 0 1080 Z" fill="url(#{px}_bankGrad)" />
    <ellipse cx="940" cy="960" rx="520" ry="52" fill="#8CC153" opacity="0.34" />
    <path d="M 140 874 C 138 844, 185 832, 224 844 C 248 852, 255 872, 238 879 C 198 885, 148 883, 140 874 Z" fill="#929C9A" stroke="#2B2118" stroke-width="1.8" />
    <path d="M 226 882 C 230 862, 268 856, 294 872 C 296 884, 240 888, 226 882 Z" fill="#A9B3B1" stroke="#2B2118" stroke-width="1.6" />
    <path d="M 1642 872 C 1645 842, 1696 832, 1738 844 C 1762 854, 1768 872, 1748 879 C 1705 884, 1650 882, 1642 872 Z" fill="#929C9A" stroke="#2B2118" stroke-width="1.8" />
    {_grass_tuft(340, 932, 1.0, "#49873E")}
    {_grass_tuft(1540, 938, 1.0, "#49873E")}
  </g>

  <g id="flowers">
    {lotus_plants}
  </g>

  <g id="lighting" pointer-events="none">
    <ellipse cx="1180" cy="760" rx="460" ry="65" fill="#FFF7CC" opacity="0.16" />
    <rect id="lighting_ambient_overlay" width="1920" height="1080" fill="#FFEBC2" opacity="0.0" />
  </g>
  {_fern_corner_fronds()}
</svg>
"""

    meta = {
        "schema_version": "1.0",
        "background_id": "forest_riverbank",
        "display_name": "Sunlit Forest Riverbank",
        "theme_id": THEME_ID,
        "location_type": "riverbank",
        "planned_asset_alias": "forest_riverbank",
        "resolution": {"width": 1920, "height": 1080, "view_box": "0 0 1920 1080"},
        "source": "assets/themes/panchatantra/backgrounds/forest_riverbank/base.svg",
        "layers": [
            "sky", "clouds", "distant_landscape", "distant_trees", "middle_ground",
            "water", "trees", "bushes", "ground", "flowers", "lighting", "foreground",
        ],
        "ground_anchors": {
            "default_y": 956,
            "left": {"x": 520, "y": 952},
            "center": {"x": 930, "y": 960},
            "right": {"x": 1390, "y": 954},
        },
        "placement_zones": {
            "left": {"x": 520, "y": 952, "perspective_scale": 0.98, "safe_height_px": 700, "depth_order": "mid"},
            "center": {"x": 930, "y": 960, "perspective_scale": 1.0, "safe_height_px": 710, "depth_order": "mid"},
            "right": {"x": 1390, "y": 954, "perspective_scale": 0.98, "safe_height_px": 700, "depth_order": "mid"},
        },
        "walkable_area": {"x_min": 360, "x_max": 1560, "y_min": 918, "y_max": 1002},
        "occlusion_areas": [
            {"id": "river_channel_hazard", "x_range": [0, 1920], "y_range": [680, 860], "layer": "water"},
            {"id": "left_bank_rocks", "x_range": [135, 305], "y_range": [840, 895], "layer": "ground"},
        ],
        "character_scaling": _common_character_scaling(690, 265),
        "environmental_animations": {
            "cloud_drift": {"target_id": "clouds", "max_dx": 32, "period_s": 22.0},
            "water_flow": {"target_id": "water_ripples", "max_dx": 22, "period_s": 4.2},
            "canopy_sway": {"target_id": "trees", "max_deg": 0.85, "pivot": [960, 720], "period_s": 7.0},
            "lotus_bob": {"target_id": "flowers", "max_deg": 1.4, "pivot": [960, 850], "period_s": 5.0},
            "sun_shimmer": {"target_id": "lighting", "min_opacity": 0.72, "max_opacity": 1.0, "period_s": 5.5},
        },
        "camera_limits": _common_camera_limits(),
        "lighting_presets": _lighting_overlay_presets(),
        "review_status": "pending_review",
        "version": 1,
    }
    return svg, meta


def build_bg03_forest_pathway() -> tuple[str, dict[str, Any]]:
    """BG03: Winding Forest Pathway with forked avenue trees and open sunlit trail."""
    px = "bg03"
    trees_markup = "\n    ".join(
        [
            _storybook_tropical_tree(445, 780, 385, 36, f"{px}_barkGrad", flip=1.0, scale=0.82),
            _storybook_tropical_tree(1475, 780, 390, 36, f"{px}_barkGrad", flip=-1.0, scale=0.84),
            _storybook_tropical_tree(155, 875, 595, 52, f"{px}_barkGrad", flip=1.0, scale=1.08),
            _storybook_tropical_tree(1775, 875, 600, 52, f"{px}_barkGrad", flip=-1.0, scale=1.08),
        ]
    )

    flowers_list = [
        _storybook_flower(310, 888, 1.0, "#F59E0B"),
        _storybook_flower(378, 916, 0.88, "#E76F8B"),
        _storybook_flower(465, 845, 0.72, "#FBBF24"),
        _storybook_flower(1440, 845, 0.74, "#E76F8B"),
        _storybook_flower(1545, 908, 0.92, "#F59E0B"),
        _storybook_flower(1618, 885, 0.98, "#FB7185"),
    ]

    svg = f"""<?xml version="1.0" encoding="utf-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="1920" height="1080" viewBox="0 0 1920 1080">
  <defs>
    <linearGradient id="{px}_skyGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#8BD3EF" />
      <stop offset="60%" stop-color="#D7F2EE" />
      <stop offset="100%" stop-color="#F7F4CB" />
    </linearGradient>
    <radialGradient id="{px}_sunGlow" cx="0.5" cy="0.5" r="0.5">
      <stop offset="0%" stop-color="#FFFCE0" stop-opacity="0.78" />
      <stop offset="48%" stop-color="#FFF5C0" stop-opacity="0.32" />
      <stop offset="100%" stop-color="#FFF5C0" stop-opacity="0.0" />
    </radialGradient>
    <linearGradient id="{px}_cloudGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#FFFFFF" />
      <stop offset="100%" stop-color="#E7F4FA" />
    </linearGradient>
    <linearGradient id="{px}_grassGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#76B041" />
      <stop offset="100%" stop-color="#3E7735" />
    </linearGradient>
    <linearGradient id="{px}_pathGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#D7B27A" />
      <stop offset="55%" stop-color="#E9C48A" />
      <stop offset="100%" stop-color="#CCA066" />
    </linearGradient>
    <linearGradient id="{px}_barkGrad" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#7D522D" />
      <stop offset="100%" stop-color="#4F3017" />
    </linearGradient>
    <linearGradient id="{px}_beamGrad" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#FFF7D6" stop-opacity="0.30" />
      <stop offset="100%" stop-color="#FFF7D6" stop-opacity="0.0" />
    </linearGradient>
  </defs>

  <g id="sky">
    <rect width="1920" height="1080" fill="url(#{px}_skyGrad)" />
    <circle cx="960" cy="340" r="280" fill="url(#{px}_sunGlow)" />
    <rect id="sky_tint_overlay" width="1920" height="1080" fill="#FFF1C9" opacity="0.0" />
  </g>
  {_cloud_group(px)}

  <g id="distant_landscape">
    <path d="M 0 580 Q 480 480 960 555 Q 1440 620 1920 520 L 1920 820 L 0 820 Z" fill="#95C1A5" />
    <path d="M 0 645 Q 480 600 960 650 Q 1440 695 1920 615 L 1920 850 L 0 850 Z" fill="#689E6F" />
  </g>

  <g id="distant_trees" opacity="0.72">
    {_distant_forest_horizon(710, "#4F875C")}
  </g>

  <g id="middle_ground">
    <path d="M 0 740 Q 480 715 960 725 Q 1440 735 1920 710 L 1920 880 L 0 880 Z" fill="#5D9A49" />
  </g>

  <g id="trees">
    {trees_markup}
  </g>

  <g id="bushes">
    {_organic_leaf_clump(235, 845, 118, 52, "#2E7848", "#65AA4A", sw=1.6)}
    {_organic_leaf_clump(1685, 845, 118, 52, "#2E7848", "#65AA4A", sw=1.6)}
  </g>

  <g id="ground">
    <path d="M 0 770 Q 480 755 960 760 Q 1440 765 1920 755 L 1920 1080 L 0 1080 Z" fill="url(#{px}_grassGrad)" />
    <path d="M 905 760 C 890 800, 795 835, 710 885 C 600 945, 360 1005, 190 1080 L 1730 1080 C 1560 995, 1290 935, 1150 875 C 1060 835, 1005 795, 985 760 Z"
          fill="url(#{px}_pathGrad)" stroke="#9C7A4D" stroke-width="2" />
    <ellipse cx="945" cy="952" rx="340" ry="38" fill="#F6D9A5" opacity="0.48" />
    <ellipse cx="640" cy="975" rx="18" ry="8" fill="#B68B56" opacity="0.45" />
    <ellipse cx="1280" cy="968" rx="22" ry="9" fill="#B68B56" opacity="0.42" />
    {_grass_tuft(350, 868, 1.0, "#46843C")}
    {_grass_tuft(1560, 868, 1.0, "#46843C")}
  </g>

  <g id="flowers">
    {''.join(flowers_list)}
  </g>

  <g id="lighting" pointer-events="none">
    <polygon points="480,0 740,0 1160,1040 740,1040" fill="url(#{px}_beamGrad)" />
    <polygon points="880,0 1120,0 1540,1040 1200,1040" fill="url(#{px}_beamGrad)" opacity="0.7" />
    <rect id="lighting_ambient_overlay" width="1920" height="1080" fill="#FFEBC2" opacity="0.0" />
  </g>
  {_fern_corner_fronds()}
</svg>
"""

    meta = {
        "schema_version": "1.0",
        "background_id": "forest_pathway",
        "display_name": "Sunlit Winding Forest Pathway",
        "theme_id": THEME_ID,
        "location_type": "forest_pathway",
        "planned_asset_alias": "forest_pathway",
        "resolution": {"width": 1920, "height": 1080, "view_box": "0 0 1920 1080"},
        "source": "assets/themes/panchatantra/backgrounds/forest_pathway/base.svg",
        "layers": [
            "sky", "clouds", "distant_landscape", "distant_trees", "middle_ground",
            "trees", "bushes", "ground", "flowers", "lighting", "foreground",
        ],
        "ground_anchors": {
            "default_y": 948,
            "left": {"x": 560, "y": 945},
            "center": {"x": 960, "y": 950},
            "right": {"x": 1360, "y": 945},
        },
        "placement_zones": {
            "left": {"x": 560, "y": 945, "perspective_scale": 0.98, "safe_height_px": 705, "depth_order": "mid"},
            "center": {"x": 960, "y": 950, "perspective_scale": 1.0, "safe_height_px": 715, "depth_order": "mid"},
            "right": {"x": 1360, "y": 945, "perspective_scale": 0.98, "safe_height_px": 705, "depth_order": "mid"},
        },
        "walkable_area": {"x_min": 320, "x_max": 1600, "y_min": 900, "y_max": 995},
        "occlusion_areas": [
            {"id": "near_left_trunk", "x_range": [60, 240], "y_range": [200, 885], "layer": "trees"},
            {"id": "near_right_trunk", "x_range": [1705, 1880], "y_range": [200, 885], "layer": "trees"},
        ],
        "character_scaling": _common_character_scaling(700, 270),
        "environmental_animations": {
            "cloud_drift": {"target_id": "clouds", "max_dx": 26, "period_s": 24.0},
            "canopy_sway": {"target_id": "trees", "max_deg": 0.9, "pivot": [960, 820], "period_s": 7.2},
            "flower_sway": {"target_id": "flowers", "max_deg": 1.7, "pivot": [960, 900], "period_s": 4.6},
            "sunbeam_pulse": {"target_id": "lighting", "min_opacity": 0.75, "max_opacity": 1.0, "period_s": 6.0},
        },
        "camera_limits": _common_camera_limits(),
        "lighting_presets": _lighting_overlay_presets(),
        "review_status": "pending_review",
        "version": 1,
    }
    return svg, meta


def _build_flower_bed_markup(*, damaged: bool = False) -> str:
    """Build lush overlapping editable flower clusters for BG04 Chikki's Flower Garden."""
    left_specs = [
        (195, 940, 1.05, "#F472B6", -24 if damaged else 0),
        (242, 922, 1.18, "#FBBF24", 0),
        (285, 955, 1.02, "#FB7185", 26 if damaged else 0),
        (332, 928, 1.15, "#E76F8B", -22 if damaged else 0),
        (378, 952, 1.08, "#FB923C", 0),
        (422, 938, 1.05, "#FBBF24", 22 if damaged else 0),
    ]
    right_specs = [
        (1480, 948, 1.02, "#FBBF24", -20 if damaged else 0),
        (1528, 928, 1.16, "#E76F8B", 0),
        (1572, 956, 1.06, "#FB923C", 24 if damaged else 0),
        (1618, 930, 1.14, "#F472B6", -22 if damaged else 0),
        (1665, 952, 1.04, "#FBBF24", 0),
        (1710, 932, 1.10, "#FB7185", 20 if damaged else 0),
    ]
    mid_rim_specs = [
        (655, 886, 0.85, "#FBBF24", 0),
        (745, 882, 0.90, "#F472B6", -22 if damaged else 0),
        (850, 878, 0.84, "#FB923C", 0),
        (1070, 878, 0.84, "#E76F8B", 20 if damaged else 0),
        (1175, 882, 0.90, "#FBBF24", 0),
        (1268, 886, 0.86, "#FB7185", -18 if damaged else 0),
    ]

    def _render_group(gid: str, specs: list[tuple[float, float, float, str, float]]) -> str:
        foliage = []
        leaf_col = "#6E7F43" if damaged else "#3F8E46"
        for x, y, s, _, _ in specs:
            foliage.append(
                f'<ellipse cx="{x:.1f}" cy="{y + 2:.1f}" rx="{16*s:.1f}" ry="{7*s:.1f}" fill="{leaf_col}" opacity="0.88" />'
            )
        items = "".join(
            _storybook_flower(x, y, s, col, tilt_deg=tilt, damaged=(damaged and i % 2 == 1))
            for i, (x, y, s, col, tilt) in enumerate(specs)
        )
        return f'<g id="{gid}">{"".join(foliage)}{items}</g>'

    return "\n    ".join(
        [
            _render_group("flower_bed_left", left_specs),
            _render_group("flower_bed_right", right_specs),
            _render_group("flower_bed_rim", mid_rim_specs),
        ]
    )


def build_bg04_chikki_flower_garden() -> tuple[str, dict[str, Any], dict[str, str]]:
    """BG04: Chikki's Flower Garden with clearly separated lush flower beds & editable states."""
    px = "bg04"
    flowers_healthy = _build_flower_bed_markup(damaged=False)
    flowers_damaged = _build_flower_bed_markup(damaged=True)

    standalone_variants = {
        "flowers_healthy.svg": (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<svg xmlns="http://www.w3.org/2000/svg" width="1920" height="1080" viewBox="0 0 1920 1080">\n'
            f'  <g id="flowers">{flowers_healthy}</g>\n</svg>\n'
        ),
        "flowers_damaged.svg": (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<svg xmlns="http://www.w3.org/2000/svg" width="1920" height="1080" viewBox="0 0 1920 1080">\n'
            f'  <g id="flowers">{flowers_damaged}</g>\n</svg>\n'
        ),
        "flowers_restored.svg": (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<svg xmlns="http://www.w3.org/2000/svg" width="1920" height="1080" viewBox="0 0 1920 1080">\n'
            f'  <g id="flowers">{flowers_healthy}\n    '
            '<g id="restored_dew_sparkles" opacity="0.92">'
            '<circle cx="290" cy="885" r="4.5" fill="#FFFDF7" />'
            '<circle cx="1570" cy="888" r="4.5" fill="#FFFDF7" />'
            '<circle cx="745" cy="842" r="4" fill="#FFFDF7" />'
            '<circle cx="1175" cy="842" r="4" fill="#FFFDF7" />'
            '</g>\n  </g>\n</svg>\n'
        ),
    }

    trees_markup = "\n    ".join(
        [
            _storybook_tropical_tree(145, 838, 560, 46, f"{px}_barkGrad", flip=1.0, scale=1.02),
            _storybook_tropical_tree(1775, 838, 560, 46, f"{px}_barkGrad", flip=-1.0, scale=1.02),
        ]
    )

    svg = f"""<?xml version="1.0" encoding="utf-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="1920" height="1080" viewBox="0 0 1920 1080">
  <defs>
    <linearGradient id="{px}_skyGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#8BD3EF" />
      <stop offset="56%" stop-color="#D4F2EC" />
      <stop offset="100%" stop-color="#FAF3CA" />
    </linearGradient>
    <radialGradient id="{px}_sunGlow" cx="0.5" cy="0.5" r="0.5">
      <stop offset="0%" stop-color="#FFFCE0" stop-opacity="0.78" />
      <stop offset="48%" stop-color="#FFF5C0" stop-opacity="0.32" />
      <stop offset="100%" stop-color="#FFF5C0" stop-opacity="0.0" />
    </radialGradient>
    <linearGradient id="{px}_cloudGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#FFFFFF" />
      <stop offset="100%" stop-color="#E7F4FA" />
    </linearGradient>
    <linearGradient id="{px}_grassGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#84BD4B" />
      <stop offset="50%" stop-color="#65A143" />
      <stop offset="100%" stop-color="#457E37" />
    </linearGradient>
    <linearGradient id="{px}_soilGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#8E603A" />
      <stop offset="100%" stop-color="#694225" />
    </linearGradient>
    <linearGradient id="{px}_barkGrad" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#7D522D" />
      <stop offset="100%" stop-color="#4F3017" />
    </linearGradient>
    <linearGradient id="{px}_beamGrad" x1="0.2" y1="0" x2="0.8" y2="1">
      <stop offset="0%" stop-color="#FFF7D6" stop-opacity="0.30" />
      <stop offset="100%" stop-color="#FFF7D6" stop-opacity="0.0" />
    </linearGradient>
  </defs>

  <g id="sky">
    <rect width="1920" height="1080" fill="url(#{px}_skyGrad)" />
    <circle cx="960" cy="215" r="280" fill="url(#{px}_sunGlow)" />
    <rect id="sky_tint_overlay" width="1920" height="1080" fill="#FFF1C9" opacity="0.0" />
  </g>
  {_cloud_group(px)}

  <g id="distant_landscape">
    <path d="M 0 560 Q 440 470 960 535 Q 1480 595 1920 495 L 1920 820 L 0 820 Z" fill="#9BC6AA" />
    <path d="M 0 640 Q 460 580 960 635 Q 1460 685 1920 600 L 1920 845 L 0 845 Z" fill="#6AA070" />
  </g>

  <g id="distant_trees" opacity="0.72">
    {_distant_forest_horizon(665, "#4E855C")}
  </g>

  <g id="middle_ground">
    <path d="M 0 745 Q 480 715 960 725 Q 1440 735 1920 715 L 1920 880 L 0 880 Z" fill="#63A04A" />
    <g id="garden_bamboo_edging" stroke="#3B2E22" stroke-width="1.6" fill="#C99B63">
      <rect x="490" y="790" width="14" height="58" rx="4" />
      <rect x="570" y="788" width="14" height="58" rx="4" />
      <rect x="650" y="786" width="14" height="58" rx="4" />
      <rect x="1256" y="786" width="14" height="58" rx="4" />
      <rect x="1336" y="788" width="14" height="58" rx="4" />
      <rect x="1416" y="790" width="14" height="58" rx="4" />
      <path d="M 480 806 H 675 M 480 828 H 675 M 1245 806 H 1440 M 1245 828 H 1440" stroke="#B68750" stroke-width="6" stroke-linecap="round" />
    </g>
  </g>

  <g id="trees">
    {trees_markup}
  </g>

  <g id="bushes">
    {_organic_leaf_clump(195, 825, 118, 52, "#2F7B4A", "#66AB49", sw=1.6)}
    {_organic_leaf_clump(1725, 825, 118, 52, "#2F7B4A", "#66AB49", sw=1.6)}
  </g>

  <g id="ground">
    <path d="M 0 830 Q 480 812 960 815 Q 1440 818 1920 828 L 1920 1080 L 0 1080 Z" fill="url(#{px}_grassGrad)" />
    <ellipse cx="320" cy="954" rx="195" ry="48" fill="url(#{px}_soilGrad)" stroke="#9A9E99" stroke-width="5" />
    <ellipse cx="1600" cy="954" rx="195" ry="48" fill="url(#{px}_soilGrad)" stroke="#9A9E99" stroke-width="5" />
    <path d="M 615 888 Q 960 865 1305 888 Q 1295 908 960 894 Q 625 908 615 888 Z" fill="url(#{px}_soilGrad)" stroke="#9A9E99" stroke-width="3.5" />
    <ellipse cx="960" cy="966" rx="420" ry="52" fill="#A2CF64" opacity="0.34" />
    {_grass_tuft(565, 950, 1.0, "#4B8B3F")}
    {_grass_tuft(1355, 950, 1.0, "#4B8B3F")}
  </g>

  <g id="flowers">
    {flowers_healthy}
  </g>

  <g id="lighting" pointer-events="none">
    <polygon points="410,0 710,0 1180,1040 690,1040" fill="url(#{px}_beamGrad)" />
    <rect id="lighting_ambient_overlay" width="1920" height="1080" fill="#FFEBC2" opacity="0.0" />
  </g>
  {_fern_corner_fronds()}
</svg>
"""

    meta = {
        "schema_version": "1.0",
        "background_id": "chikki_flower_garden",
        "display_name": "Chikki's Forest Flower Garden",
        "theme_id": THEME_ID,
        "location_type": "flower_garden",
        "planned_asset_alias": "sunlit_meadow",
        "resolution": {"width": 1920, "height": 1080, "view_box": "0 0 1920 1080"},
        "source": "assets/themes/panchatantra/backgrounds/chikki_flower_garden/base.svg",
        "layers": [
            "sky", "clouds", "distant_landscape", "distant_trees", "middle_ground",
            "trees", "bushes", "ground", "flowers", "lighting", "foreground",
        ],
        "ground_anchors": {
            "default_y": 964,
            "left": {"x": 670, "y": 962},
            "center": {"x": 960, "y": 966},
            "right": {"x": 1245, "y": 962},
        },
        "placement_zones": {
            "left": {"x": 670, "y": 962, "perspective_scale": 0.98, "safe_height_px": 700, "depth_order": "mid"},
            "center": {"x": 960, "y": 966, "perspective_scale": 1.0, "safe_height_px": 715, "depth_order": "mid"},
            "right": {"x": 1245, "y": 962, "perspective_scale": 0.98, "safe_height_px": 700, "depth_order": "mid"},
        },
        "walkable_area": {"x_min": 530, "x_max": 1390, "y_min": 924, "y_max": 1005},
        "occlusion_areas": [
            {"id": "left_flower_bed", "x_range": [125, 515], "y_range": [880, 998], "layer": "flowers"},
            {"id": "right_flower_bed", "x_range": [1405, 1795], "y_range": [880, 998], "layer": "flowers"},
        ],
        "editable_assets": {
            "flowers_layer_id": "flowers",
            "flower_bed_ids": ["flower_bed_left", "flower_bed_right", "flower_bed_rim"],
            "states": {
                "healthy": "assets/themes/panchatantra/backgrounds/chikki_flower_garden/flowers_healthy.svg",
                "damaged": "assets/themes/panchatantra/backgrounds/chikki_flower_garden/flowers_damaged.svg",
                "restored": "assets/themes/panchatantra/backgrounds/chikki_flower_garden/flowers_restored.svg",
            },
        },
        "character_scaling": _common_character_scaling(700, 270),
        "environmental_animations": {
            "cloud_drift": {"target_id": "clouds", "max_dx": 26, "period_s": 24.0},
            "canopy_sway": {"target_id": "trees", "max_deg": 0.85, "pivot": [960, 820], "period_s": 7.5},
            "flower_sway": {"target_id": "flowers", "max_deg": 1.8, "pivot": [960, 935], "period_s": 4.4},
            "sunbeam_pulse": {"target_id": "lighting", "min_opacity": 0.78, "max_opacity": 1.0, "period_s": 6.2},
        },
        "camera_limits": _common_camera_limits(),
        "lighting_presets": _lighting_overlay_presets(),
        "review_status": "pending_review",
        "version": 1,
    }
    return svg, meta, standalone_variants


def generate_all_backgrounds(base_root: Path = ROOT) -> dict[str, Any]:
    """Generate and validate all 4 Panchatantra 1920x1080 SVG backgrounds & metadata."""
    bg_root = base_root / "assets" / "themes" / "panchatantra" / "backgrounds"
    bg_root.mkdir(parents=True, exist_ok=True)
    summary: dict[str, Any] = {}

    builders = [
        build_bg01_enchanted_forest_clearing,
        build_bg02_forest_riverbank,
        build_bg03_forest_pathway,
    ]
    for fn in builders:
        svg_txt, meta = fn()
        bid = meta["background_id"]
        bdir = bg_root / bid
        bdir.mkdir(parents=True, exist_ok=True)
        (bdir / "base.svg").write_text(svg_txt, encoding="utf-8")
        (bdir / "metadata.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
        validate_background_metadata(meta, check_svg_file=True, base_root=base_root, raise_on_error=True)
        summary[bid] = {"layers": len(meta["layers"]), "default_y": meta["ground_anchors"]["default_y"]}

    svg_txt, meta, variants = build_bg04_chikki_flower_garden()
    bid = meta["background_id"]
    bdir = bg_root / bid
    bdir.mkdir(parents=True, exist_ok=True)
    (bdir / "base.svg").write_text(svg_txt, encoding="utf-8")
    (bdir / "metadata.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    for fname, content in variants.items():
        vpath = bdir / fname
        vpath.write_text(content, encoding="utf-8")
        ET.parse(vpath)
    validate_background_metadata(meta, check_svg_file=True, base_root=base_root, raise_on_error=True)
    summary[bid] = {
        "layers": len(meta["layers"]),
        "default_y": meta["ground_anchors"]["default_y"],
        "editable_variants": list(variants.keys()),
    }
    return summary


if __name__ == "__main__":
    print(json.dumps(generate_all_backgrounds(), indent=2))
