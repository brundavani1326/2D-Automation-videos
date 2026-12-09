"""Create editable 2D cartoon SVG, rig.json, expressions, and mango_tree prop for Koko the Monkey."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ET

from storytoon.animal_expressions import generate_expression_assets
from storytoon.animal_rig_schema import (
    STANDARD_ANIMAL_EMOTIONS,
    STANDARD_MOUTH_SHAPES,
    validate_animal_rig_metadata,
)

ROOT = Path(__file__).resolve().parent.parent
PANCHATANTRA_CHARS_DIR = ROOT / "assets" / "themes" / "panchatantra" / "characters"
PANCHATANTRA_PROPS_DIR = ROOT / "assets" / "themes" / "panchatantra" / "props"
THEME_ID = "panchatantra_enchanted_forest_v1"

KOKO_SVG = """<?xml version="1.0" encoding="utf-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="560" height="580" viewBox="0 0 560 580">
  <defs>
    <linearGradient id="kokoFurGrad" x1="0.2" y1="0.05" x2="0.85" y2="0.95">
      <stop offset="0%" stop-color="#C98047" />
      <stop offset="58%" stop-color="#A65E2B" />
      <stop offset="100%" stop-color="#844419" />
    </linearGradient>
    <linearGradient id="kokoFarFurGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#9B5626" />
      <stop offset="100%" stop-color="#763C16" />
    </linearGradient>
    <linearGradient id="kokoFaceGrad" x1="0.1" y1="0.0" x2="0.9" y2="1.0">
      <stop offset="0%" stop-color="#FFE6CA" />
      <stop offset="100%" stop-color="#EDC093" />
    </linearGradient>
    <linearGradient id="kokoBellyGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#FDE3C6" />
      <stop offset="100%" stop-color="#E7B98A" />
    </linearGradient>
  </defs>

  <g id="ground_shadow">
    <ellipse cx="275" cy="530" rx="115" ry="15" fill="#1F2937" opacity="0.14" />
  </g>

  <g id="koko_monkey_body">
    <!-- Long playful S-curled monkey tail -->
    <g id="tail">
      <path d="M214 402 C142 422 96 364 114 294" fill="none" stroke="#2B2118" stroke-width="19" stroke-linecap="round" />
      <path d="M214 402 C142 422 96 364 114 294" fill="none" stroke="#9B5626" stroke-width="13" stroke-linecap="round" />
      <g id="tail_tip">
        <path d="M114 294 C128 232 92 178 142 152 C180 132 206 168 182 194 C166 210 144 196 154 176"
              fill="none" stroke="#2B2118" stroke-width="17" stroke-linecap="round" />
        <path d="M114 294 C128 232 92 178 142 152 C180 132 206 168 182 194 C166 210 144 196 154 176"
              fill="none" stroke="#B66D38" stroke-width="11" stroke-linecap="round" />
      </g>
    </g>

    <!-- Far hindleg -->
    <g id="left_hindleg">
      <path d="M294 406 C322 414 334 456 320 494 C332 500 356 504 358 518 C360 528 308 528 296 518 C286 498 282 446 294 406 Z"
            fill="url(#kokoFarFurGrad)" stroke="#2B2118" stroke-width="2.8" stroke-linejoin="round" />
      <path d="M320 518 C332 508 350 510 356 520" fill="none" stroke="#EDC093" stroke-width="4" stroke-linecap="round" />
    </g>

    <!-- Far arm + hand -->
    <g id="left_foreleg">
      <path d="M312 282 C338 294 356 312 372 326 L356 344 C338 334 320 318 302 302 Z"
            fill="url(#kokoFarFurGrad)" stroke="#2B2118" stroke-width="2.8" stroke-linejoin="round" />
      <g id="left_paw">
        <path d="M358 322 C376 318 390 326 388 338 C386 348 368 352 354 344 Z"
              fill="#EBC094" stroke="#2B2118" stroke-width="2.4" stroke-linejoin="round" />
        <path d="M378 327 L386 326 M380 335 L388 336" stroke="#2B2118" stroke-width="1.8" stroke-linecap="round" />
      </g>
    </g>

    <!-- Agile monkey torso with soft cream belly -->
    <g id="body">
      <path d="M234 248 C264 238 308 244 324 274 C346 318 342 408 292 436 C242 458 202 424 206 362 C210 314 218 272 234 248 Z"
            fill="url(#kokoFurGrad)" stroke="#2B2118" stroke-width="3" stroke-linejoin="round" />
      <path d="M266 258 C300 264 326 330 314 396 C302 426 270 426 254 396 C244 352 248 288 266 258 Z"
            fill="url(#kokoBellyGrad)" />
    </g>

    <!-- Near hindleg -->
    <g id="right_hindleg">
      <path d="M226 382 C262 378 282 426 270 472 C266 490 264 504 282 508 C302 510 316 516 316 526 C316 533 250 533 236 524 C224 512 206 462 210 422 C212 398 216 386 226 382 Z"
            fill="url(#kokoFurGrad)" stroke="#2B2118" stroke-width="2.8" stroke-linejoin="round" />
      <path d="M276 520 C290 510 308 514 314 524" fill="none" stroke="#EDC093" stroke-width="4.5" stroke-linecap="round" />
    </g>

    <!-- Near arm + dexterous paw -->
    <g id="right_foreleg">
      <path d="M254 290 C276 300 296 322 318 338 L302 356 C280 344 256 326 240 308 Z"
            fill="url(#kokoFurGrad)" stroke="#2B2118" stroke-width="2.8" stroke-linejoin="round" />
      <g id="right_paw">
        <path d="M304 334 C324 330 340 340 338 352 C336 362 320 364 306 356 C298 352 296 342 304 334 Z"
              fill="#F3C9A0" stroke="#2B2118" stroke-width="2.4" stroke-linejoin="round" />
        <path d="M328 340 L337 339 M330 348 L338 349 M326 355 L334 357" stroke="#2B2118" stroke-width="1.8" stroke-linecap="round" />
      </g>
    </g>

    <!-- Expressive Monkey Head -->
    <g id="head">
      <!-- Far round monkey ear -->
      <g id="right_ear">
        <circle cx="352" cy="176" r="24" fill="#9E5727" stroke="#2B2118" stroke-width="2.8" />
        <circle cx="352" cy="177" r="14" fill="#F0BD90" />
      </g>

      <!-- Main furry monkey head + cheeky crown tuft -->
      <path d="M214 188 C210 128 256 102 304 110 C346 118 364 156 358 196 C352 234 324 256 284 256 C238 256 216 226 214 188 Z"
            fill="url(#kokoFurGrad)" stroke="#2B2118" stroke-width="3" stroke-linejoin="round" />
      <path d="M276 110 Q284 86 296 104 Q308 86 312 112" fill="none" stroke="#2B2118" stroke-width="3" stroke-linecap="round" />

      <!-- Iconic heart-shaped monkey peach mask + round muzzle -->
      <path d="M244 166 C244 140 278 134 294 152 C310 134 344 140 346 168 C354 186 364 202 356 222 C346 248 312 256 286 252 C256 248 234 228 242 200 C240 186 242 174 244 166 Z"
            fill="url(#kokoFaceGrad)" stroke="#2B2118" stroke-width="2.2" stroke-linejoin="round" />

      <!-- Near large round monkey ear -->
      <g id="left_ear">
        <circle cx="212" cy="182" r="26" fill="#BA723D" stroke="#2B2118" stroke-width="2.8" />
        <circle cx="214" cy="183" r="15" fill="#F3C196" />
      </g>

      <!-- Cute monkey nostrils + soft rosy cheek -->
      <ellipse cx="264" cy="214" rx="12" ry="7" fill="#ED918F" opacity="0.42" />
      <circle cx="322" cy="196" r="3" fill="#462614" />
      <circle cx="332" cy="195" r="2.8" fill="#462614" />

      <!-- Eyebrows -->
      <g id="eyebrows" stroke="#462614" stroke-width="4.5" stroke-linecap="round">
        <path d="M258 148 Q272 140 286 147" fill="none" />
        <path d="M304 146 Q318 138 332 146" fill="none" />
      </g>

      <!-- Large lively eyes -->
      <g id="eyes">
        <g id="left_eye">
          <ellipse cx="274" cy="174" rx="14" ry="17" fill="#FFFFFF" stroke="#2B2118" stroke-width="2.5" />
          <ellipse cx="277" cy="175" rx="8.5" ry="11.5" fill="#4A2A15" />
          <circle cx="278" cy="176" r="4.8" fill="#18110B" />
          <circle cx="274" cy="168" r="3.4" fill="#FFFFFF" />
        </g>
        <g id="right_eye">
          <ellipse cx="316" cy="172" rx="13" ry="16.5" fill="#FFFFFF" stroke="#2B2118" stroke-width="2.5" />
          <ellipse cx="319" cy="173" rx="8.2" ry="11" fill="#4A2A15" />
          <circle cx="320" cy="174" r="4.5" fill="#18110B" />
          <circle cx="316" cy="166" r="3.2" fill="#FFFFFF" />
        </g>
      </g>

      <!-- Mouth inside monkey muzzle -->
      <g id="mouth">
        <path d="M286 222 Q308 238 330 220" fill="none" stroke="#2B2118" stroke-width="3.2" stroke-linecap="round" />
      </g>
    </g>
  </g>
</svg>
"""


def build_koko_rig_metadata() -> dict[str, Any]:
    """Build schema-valid rig.json metadata for Koko the Monkey."""
    return {
        "schema_version": "1.0",
        "character_id": "koko_monkey",
        "display_name": "Koko the Monkey",
        "species": "Indian Rhesus Macaque",
        "character_category": "small_mammal",
        "rig_type": "small_mammal_curled_tail_svg",
        "canvas_size": {"width": 560, "height": 580, "view_box": "0 0 560 580"},
        "character_orientation": "three_quarter_right",
        "ground_alignment": {"anchor_x": 275, "ground_y": 530},
        "theme_id": THEME_ID,
        "body_wrapper_id": "koko_monkey_body",
        "source": "assets/themes/panchatantra/characters/koko_monkey/base.svg",
        "body_part_groups": [
            "ground_shadow",
            "tail",
            "tail_tip",
            "left_hindleg",
            "left_foreleg",
            "left_paw",
            "body",
            "right_hindleg",
            "right_foreleg",
            "right_paw",
            "head",
            "right_ear",
            "left_ear",
            "eyebrows",
            "eyes",
            "mouth",
        ],
        "joint_pivots": {
            "body": {"x": 270, "y": 360},
            "head": {"x": 286, "y": 248},
            "tail": {"x": 214, "y": 402},
            "tail_tip": {"x": 114, "y": 294},
            "left_foreleg": {"x": 312, "y": 286},
            "right_foreleg": {"x": 254, "y": 294},
            "left_paw": {"x": 370, "y": 334},
            "right_paw": {"x": 320, "y": 346},
            "left_hindleg": {"x": 298, "y": 414},
            "right_hindleg": {"x": 236, "y": 392},
            "left_ear": {"x": 212, "y": 182},
            "right_ear": {"x": 352, "y": 176},
            "eyes": {"x": 295, "y": 173},
            "mouth": {"x": 308, "y": 224},
        },
        "parent_child_relationships": {
            "koko_monkey_body": ["tail", "left_hindleg", "left_foreleg", "body", "right_hindleg", "right_foreleg", "head"],
            "tail": ["tail_tip"],
            "left_foreleg": ["left_paw"],
            "right_foreleg": ["right_paw"],
            "head": ["right_ear", "left_ear", "eyebrows", "eyes", "mouth"],
        },
        "layer_order": [
            "ground_shadow",
            "tail",
            "tail_tip",
            "left_hindleg",
            "left_foreleg",
            "left_paw",
            "body",
            "right_hindleg",
            "right_foreleg",
            "right_paw",
            "right_ear",
            "head",
            "left_ear",
            "eyebrows",
            "eyes",
            "mouth",
        ],
        "supported_emotions": list(STANDARD_ANIMAL_EMOTIONS),
        "supported_movements": [
            "idle",
            "blinking",
            "talking",
            "walking",
            "jumping",
            "climbing",
            "plucking",
            "happy_reaction",
        ],
        "rotation_limits": {
            "head": {"min_deg": -24, "max_deg": 24},
            "tail": {"min_deg": -28, "max_deg": 28},
            "tail_tip": {"min_deg": -30, "max_deg": 30},
            "left_foreleg": {"min_deg": -70, "max_deg": 45},
            "right_foreleg": {"min_deg": -70, "max_deg": 45},
            "left_paw": {"min_deg": -40, "max_deg": 40},
            "right_paw": {"min_deg": -40, "max_deg": 40},
            "left_hindleg": {"min_deg": -35, "max_deg": 35},
            "right_hindleg": {"min_deg": -35, "max_deg": 35},
            "left_ear": {"min_deg": -14, "max_deg": 14},
            "right_ear": {"min_deg": -14, "max_deg": 14},
        },
        "mouth_shapes": list(STANDARD_MOUTH_SHAPES),
        "mouth_config": {
            "cx": 308,
            "cy": 224,
            "width": 21,
            "color": "#2B2118",
            "lip_fill": "#8A353B",
            "tongue_fill": "#E0757A",
            "stroke_width": 3.2,
        },
        "eye_config": {
            "left_center": {"x": 274, "y": 174},
            "right_center": {"x": 316, "y": 172},
            "blink_pivot_y": 173,
            "rx": 14,
            "ry": 17,
            "brow_color": "#462614",
        },
        "brow_config": {
            "left_brow": [258, 148, 272, 140, 286, 147],
            "right_brow": [304, 146, 318, 138, 332, 146],
            "color": "#462614",
            "stroke_width": 4.5,
        },
        "appendages": {
            "tail_segments": ["tail", "tail_tip"],
            "paws": ["left_paw", "right_paw"],
            "ears": ["left_ear", "right_ear"],
        },
        "voice_personality": "energetic_mischievous_expressive_warm",
        "asset_version": "1.0",
        "review_status": "approved",
        "target_stage_height_px": 330,
    }


def _build_selfish_expression(koko_dir: Path) -> Path:
    """Create dedicated `selfish.svg` expression with smug slanted brows & possessive grin."""
    src = koko_dir / "expressions" / "neutral.svg"
    tree = ET.parse(src)
    root = tree.getroot()
    for el in root.iter():
        if el.attrib.get("id") == "eyebrows":
            for idx, ch in enumerate(list(el)):
                if idx == 0:
                    ch.attrib["d"] = "M 258.0 143.0 Q 272.0 144.0 286.0 154.0"
                else:
                    ch.attrib["d"] = "M 304.0 153.0 Q 318.0 142.0 332.0 140.0"
        elif el.attrib.get("id") == "mouth":
            for ch in list(el):
                ch.attrib["d"] = "M 290.0 225.0 Q 310.0 228.0 330.0 215.0"
    out = koko_dir / "expressions" / "selfish.svg"
    tree.write(out, encoding="utf-8", xml_declaration=True)
    return out


def _mango_cluster_svg(coords: list[tuple[int, int, int]]) -> str:
    items = []
    for mx, my, rot in coords:
        items.append(
            f'<g transform="translate({mx} {my}) rotate({rot})">'
            f'<path d="M0 -24 Q3 -15 0 -9" stroke="#3D2614" stroke-width="2.6" fill="none" stroke-linecap="round"/>'
            f'<ellipse cx="5" cy="-16" rx="7" ry="3.5" transform="rotate(-24 5 -16)" fill="#4FA348" stroke="#2B2118" stroke-width="1.4"/>'
            f'<path d="M0 -10 C12 -10 18 4 11 18 C5 27 -7 23 -12 12 C-16 0 -10 -10 0 -10 Z" fill="url(#mangoFruitTreeGrad)" stroke="#2B2118" stroke-width="2.2"/>'
            f'<ellipse cx="-4" cy="2" rx="3.5" ry="7" transform="rotate(-14 -4 2)" fill="#FFE484" opacity="0.55"/>'
            f'</g>'
        )
    return "\n  ".join(items)


def generate_mango_tree_prop_assets() -> dict[str, Any]:
    """Create `mango_tree` layered cartoon prop in 3 fruit states (`full_of_mangoes`, `half_plucked`, `few_left`)."""
    tdir = PANCHATANTRA_PROPS_DIR / "mango_tree"
    tdir.mkdir(parents=True, exist_ok=True)
    states_coords = {
        "full_of_mangoes": [(170, 215, -8), (225, 175, 6), (295, 165, -5), (360, 200, 10), (410, 235, -10), (135, 250, 7), (265, 225, -4), (335, 248, 8)],
        "half_plucked": [(225, 175, 6), (360, 200, 10), (135, 250, 7), (295, 165, -5)],
        "few_left": [(225, 175, 6), (360, 200, 10)],
    }

    for st_name, coords in states_coords.items():
        svg = f"""<?xml version="1.0" encoding="utf-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="540" height="620" viewBox="0 0 540 620">
  <defs>
    <linearGradient id="mangoBarkGrad" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#8B5A2B"/>
      <stop offset="55%" stop-color="#6E431E"/>
      <stop offset="100%" stop-color="#523115"/>
    </linearGradient>
    <linearGradient id="mangoCanopyDark" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#3C9448"/>
      <stop offset="100%" stop-color="#276E32"/>
    </linearGradient>
    <linearGradient id="mangoCanopyLight" x1="0.2" y1="0" x2="0.8" y2="1">
      <stop offset="0%" stop-color="#69C45E"/>
      <stop offset="100%" stop-color="#3B9747"/>
    </linearGradient>
    <linearGradient id="mangoFruitTreeGrad" x1="0.2" y1="0.1" x2="0.8" y2="0.9">
      <stop offset="0%" stop-color="#FFD54F"/>
      <stop offset="60%" stop-color="#FFA726"/>
      <stop offset="100%" stop-color="#E65100"/>
    </linearGradient>
  </defs>
  <ellipse cx="270" cy="586" rx="165" ry="20" fill="#1F2937" opacity="0.16"/>
  <!-- Sturdy roots & bark trunk + perch bough on right/left -->
  <path d="M220 584 C236 530 238 430 234 326 L146 276 C138 268 144 252 158 256 L236 294 C242 260 250 232 258 214 L292 214 C298 242 302 268 306 286 L392 252 C406 248 414 264 402 274 L310 318 C306 420 310 530 330 584 C298 594 250 594 220 584 Z"
        fill="url(#mangoBarkGrad)" stroke="#2B2118" stroke-width="3.5" stroke-linejoin="round"/>
  <path d="M254 370 Q262 440 252 530 M284 345 Q292 435 288 538" fill="none" stroke="#472810" stroke-width="3" stroke-linecap="round" opacity="0.65"/>
  <!-- Layered lush mango foliage (clean outer silhouette without harsh internal ellipse cross-lines) -->
  <g stroke="#2B2118" stroke-width="3.2" stroke-linejoin="round">
    <ellipse cx="145" cy="210" rx="108" ry="82" fill="url(#mangoCanopyDark)"/>
    <ellipse cx="395" cy="212" rx="106" ry="82" fill="url(#mangoCanopyDark)"/>
    <ellipse cx="272" cy="148" rx="145" ry="96" fill="url(#mangoCanopyLight)"/>
    <ellipse cx="185" cy="176" rx="92" ry="66" fill="url(#mangoCanopyLight)"/>
    <ellipse cx="358" cy="178" rx="90" ry="66" fill="url(#mangoCanopyLight)"/>
  </g>
  <g>
    <ellipse cx="145" cy="210" rx="106" ry="80" fill="url(#mangoCanopyDark)"/>
    <ellipse cx="395" cy="212" rx="104" ry="80" fill="url(#mangoCanopyDark)"/>
    <ellipse cx="272" cy="148" rx="143" ry="94" fill="url(#mangoCanopyLight)"/>
    <ellipse cx="185" cy="176" rx="90" ry="64" fill="url(#mangoCanopyLight)"/>
    <ellipse cx="358" cy="178" rx="88" ry="64" fill="url(#mangoCanopyLight)"/>
    <ellipse cx="272" cy="118" rx="95" ry="42" fill="#82D674" opacity="0.38"/>
  </g>
  <!-- Hanging ripe mangoes -->
  {_mango_cluster_svg(coords)}
</svg>
"""
        (tdir / f"{st_name}.svg").write_text(svg.strip() + "\n", encoding="utf-8")

    meta = {
        "prop_id": "mango_tree",
        "display_name": "Indian Mango Tree",
        "theme": THEME_ID,
        "states": list(states_coords.keys()),
        "ground_anchor": {"x": 270, "y": 586},
        "perch_point": {"x": 385, "y": 262},
        "canvas_size": {"width": 540, "height": 620},
    }
    (tdir / "prop.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta


def generate_koko_and_mango_tree_assets() -> dict[str, Any]:
    """Generate & validate Koko character rig + expressions and mango_tree prop."""
    kdir = PANCHATANTRA_CHARS_DIR / "koko_monkey"
    kdir.mkdir(parents=True, exist_ok=True)
    svg_p = kdir / "base.svg"
    svg_p.write_text(KOKO_SVG.strip() + "\n", encoding="utf-8")
    ET.parse(svg_p)

    rig_meta = build_koko_rig_metadata()
    (kdir / "rig.json").write_text(json.dumps(rig_meta, indent=2), encoding="utf-8")
    validate_animal_rig_metadata(rig_meta, check_svg_file=True, base_root=ROOT, raise_on_error=True)

    expr_summary = generate_expression_assets("koko_monkey")
    selfish_path = _build_selfish_expression(kdir)
    tree_meta = generate_mango_tree_prop_assets()
    return {
        "koko_rig": "assets/themes/panchatantra/characters/koko_monkey/rig.json",
        "koko_expressions_count": len(expr_summary.get("expression_files", [])) + 1,
        "selfish_expression": str(selfish_path.relative_to(ROOT)).replace("\\", "/"),
        "mango_tree_states": tree_meta["states"],
    }


def render_koko_asset_previews() -> list[str]:
    """Rasterize Koko base, selfish expression, and mango tree to PNGs for visual review."""
    from playwright.sync_api import sync_playwright

    out_dir = ROOT / "output" / "koko_story" / "previews"
    out_dir.mkdir(parents=True, exist_ok=True)
    jobs = [
        (PANCHATANTRA_CHARS_DIR / "koko_monkey" / "base.svg", out_dir / "koko_base.png", 560, 580),
        (PANCHATANTRA_CHARS_DIR / "koko_monkey" / "expressions" / "selfish.svg", out_dir / "koko_selfish.png", 560, 580),
        (PANCHATANTRA_PROPS_DIR / "mango_tree" / "full_of_mangoes.svg", out_dir / "mango_tree.png", 540, 620),
    ]
    paths: list[str] = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        for src, dst, w, h in jobs:
            page = browser.new_page(viewport={"width": w, "height": h}, device_scale_factor=1)
            svg_txt = src.read_text(encoding="utf-8")
            page.set_content(f'<html><body style="margin:0;background:#eef7ea;">{svg_txt}</body></html>')
            page.screenshot(path=str(dst))
            page.close()
            paths.append(dst.relative_to(ROOT).as_posix())
        browser.close()
    return paths


if __name__ == "__main__":
    import sys

    res = generate_koko_and_mango_tree_assets()
    if "--preview" in sys.argv:
        res["previews"] = render_koko_asset_previews()
    print(json.dumps(res, indent=2))
