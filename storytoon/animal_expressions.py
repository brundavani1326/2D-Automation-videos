"""Data-driven facial expressions and mouth visemes for Panchatantra SVG animal rigs."""

from __future__ import annotations

import copy
import re
from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ET

from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright

from storytoon.animal_rig import AnimalCharacterRig, SVG_NS
from storytoon.animal_rig_schema import (
    EXTENDED_ANIMAL_EMOTIONS,
    STANDARD_ANIMAL_EMOTIONS,
    STANDARD_MOUTH_SHAPES,
)

ROOT = Path(__file__).resolve().parent.parent
PANCHATANTRA_CHARS_DIR = ROOT / "assets" / "themes" / "panchatantra" / "characters"
PREVIEWS_DIR = ROOT / "assets" / "themes" / "panchatantra" / "previews"


def _strip_xml_decl(svg_text: str) -> str:
    return re.sub(r"<\?xml[^>]*\?>", "", svg_text, count=1).strip()


def _load_font(size: int = 13) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    for candidate in ("arial.ttf", "consola.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(candidate, size=size)
        except OSError:
            continue
    return ImageFont.load_default()


def _find_group(svg_root: ET.Element, group_id: str) -> ET.Element | None:
    for elem in svg_root.iter():
        if elem.attrib.get("id") == group_id:
            return elem
    return None


def _clear_group(group: ET.Element) -> None:
    for child in list(group):
        group.remove(child)


def _add_el(parent: ET.Element, tag: str, **attrs: str) -> ET.Element:
    return ET.SubElement(parent, f"{{{SVG_NS}}}{tag}", attrs)


def _mouth_svg_elements(mouth_cfg: dict[str, Any], shape: str) -> list[tuple[str, dict[str, str]]]:
    cx = float(mouth_cfg["cx"])
    cy = float(mouth_cfg["cy"])
    w = float(mouth_cfg["width"])
    stroke = str(mouth_cfg.get("color", "#2B2118"))
    lip_fill = str(mouth_cfg.get("lip_fill", "#8A353B"))
    tongue_fill = str(mouth_cfg.get("tongue_fill", "#D96F75"))
    sw = str(mouth_cfg.get("stroke_width", 3.2))

    if shape == "closed":
        return [
            (
                "path",
                {
                    "d": f"M {cx - w*0.85:.1f} {cy:.1f} Q {cx:.1f} {cy + 4.5:.1f} {cx + w*0.85:.1f} {cy:.1f}",
                    "fill": "none",
                    "stroke": stroke,
                    "stroke-width": sw,
                    "stroke-linecap": "round",
                },
            )
        ]
    if shape == "neutral":
        return [
            (
                "path",
                {
                    "d": f"M {cx - w*0.95:.1f} {cy - 2:.1f} Q {cx:.1f} {cy + 14:.1f} {cx + w*0.95:.1f} {cy - 3:.1f}",
                    "fill": "none",
                    "stroke": stroke,
                    "stroke-width": sw,
                    "stroke-linecap": "round",
                },
            )
        ]
    if shape == "open":
        return [
            (
                "path",
                {
                    "d": (
                        f"M {cx - w*0.85:.1f} {cy - 5:.1f} "
                        f"Q {cx:.1f} {cy - 9:.1f} {cx + w*0.85:.1f} {cy - 5:.1f} "
                        f"Q {cx + w*0.7:.1f} {cy + 18:.1f} {cx:.1f} {cy + 18:.1f} "
                        f"Q {cx - w*0.7:.1f} {cy + 18:.1f} {cx - w*0.85:.1f} {cy - 5:.1f} Z"
                    ),
                    "fill": lip_fill,
                    "stroke": stroke,
                    "stroke-width": sw,
                    "stroke-linejoin": "round",
                },
            ),
            (
                "ellipse",
                {
                    "cx": f"{cx:.1f}",
                    "cy": f"{cy + 11:.1f}",
                    "rx": f"{w*0.42:.1f}",
                    "ry": "4.5",
                    "fill": tongue_fill,
                },
            ),
        ]
    if shape == "wide":
        return [
            (
                "path",
                {
                    "d": (
                        f"M {cx - w*1.15:.1f} {cy - 4:.1f} "
                        f"Q {cx:.1f} {cy - 1:.1f} {cx + w*1.15:.1f} {cy - 4:.1f} "
                        f"Q {cx + w*0.9:.1f} {cy + 15:.1f} {cx:.1f} {cy + 15:.1f} "
                        f"Q {cx - w*0.9:.1f} {cy + 15:.1f} {cx - w*1.15:.1f} {cy - 4:.1f} Z"
                    ),
                    "fill": lip_fill,
                    "stroke": stroke,
                    "stroke-width": sw,
                    "stroke-linejoin": "round",
                },
            ),
            (
                "path",
                {
                    "d": f"M {cx - w*0.95:.1f} {cy - 3:.1f} Q {cx:.1f} {cy:.1f} {cx + w*0.95:.1f} {cy - 3:.1f}",
                    "fill": "none",
                    "stroke": "#FFFFFF",
                    "stroke-width": "3.2",
                    "stroke-linecap": "round",
                },
            ),
            (
                "ellipse",
                {
                    "cx": f"{cx:.1f}",
                    "cy": f"{cy + 9:.1f}",
                    "rx": f"{w*0.52:.1f}",
                    "ry": "4",
                    "fill": tongue_fill,
                },
            ),
        ]
    if shape == "rounded":
        return [
            (
                "ellipse",
                {
                    "cx": f"{cx:.1f}",
                    "cy": f"{cy + 4:.1f}",
                    "rx": f"{w*0.48:.1f}",
                    "ry": f"{max(7.5, w*0.56):.1f}",
                    "fill": lip_fill,
                    "stroke": stroke,
                    "stroke-width": sw,
                },
            ),
            (
                "ellipse",
                {
                    "cx": f"{cx:.1f}",
                    "cy": f"{cy + 9:.1f}",
                    "rx": f"{w*0.26:.1f}",
                    "ry": "3.2",
                    "fill": tongue_fill,
                },
            ),
        ]
    if shape == "narrow":
        return [
            (
                "ellipse",
                {
                    "cx": f"{cx:.1f}",
                    "cy": f"{cy + 2:.1f}",
                    "rx": f"{w*0.62:.1f}",
                    "ry": "4.2",
                    "fill": lip_fill,
                    "stroke": stroke,
                    "stroke-width": sw,
                },
            )
        ]
    if shape == "happy":
        return [
            (
                "path",
                {
                    "d": (
                        f"M {cx - w*1.05:.1f} {cy - 4:.1f} "
                        f"Q {cx:.1f} {cy + 2:.1f} {cx + w*1.05:.1f} {cy - 4:.1f} "
                        f"Q {cx:.1f} {cy + 24:.1f} {cx - w*1.05:.1f} {cy - 4:.1f} Z"
                    ),
                    "fill": lip_fill,
                    "stroke": stroke,
                    "stroke-width": sw,
                    "stroke-linejoin": "round",
                },
            ),
            (
                "ellipse",
                {
                    "cx": f"{cx:.1f}",
                    "cy": f"{cy + 10:.1f}",
                    "rx": f"{w*0.46:.1f}",
                    "ry": "4.2",
                    "fill": tongue_fill,
                },
            ),
        ]
    if shape == "sad":
        return [
            (
                "path",
                {
                    "d": f"M {cx - w*0.9:.1f} {cy + 10:.1f} Q {cx:.1f} {cy - 6:.1f} {cx + w*0.9:.1f} {cy + 10:.1f}",
                    "fill": "none",
                    "stroke": stroke,
                    "stroke-width": sw,
                    "stroke-linecap": "round",
                },
            )
        ]
    if shape == "angry":
        return [
            (
                "path",
                {
                    "d": (
                        f"M {cx - w*0.95:.1f} {cy + 8:.1f} "
                        f"Q {cx:.1f} {cy - 4:.1f} {cx + w*0.95:.1f} {cy + 8:.1f}"
                    ),
                    "fill": "none",
                    "stroke": stroke,
                    "stroke-width": str(float(sw) + 0.5),
                    "stroke-linecap": "round",
                },
            )
        ]
    if shape == "surprised":
        return _mouth_svg_elements(mouth_cfg, "rounded")
    if shape == "scared":
        return [
            (
                "path",
                {
                    "d": (
                        f"M {cx - w*0.85:.1f} {cy + 4:.1f} "
                        f"Q {cx - w*0.4:.1f} {cy - 5:.1f} {cx:.1f} {cy + 3:.1f} "
                        f"Q {cx + w*0.4:.1f} {cy - 5:.1f} {cx + w*0.85:.1f} {cy + 4:.1f} "
                        f"Q {cx:.1f} {cy + 14:.1f} {cx - w*0.85:.1f} {cy + 4:.1f} Z"
                    ),
                    "fill": lip_fill,
                    "stroke": stroke,
                    "stroke-width": sw,
                    "stroke-linejoin": "round",
                },
            )
        ]
    if shape == "curious":
        return [
            (
                "path",
                {
                    "d": f"M {cx - w*0.65:.1f} {cy + 4:.1f} Q {cx + w*0.15:.1f} {cy + 6:.1f} {cx + w*0.75:.1f} {cy - 3:.1f}",
                    "fill": "none",
                    "stroke": stroke,
                    "stroke-width": sw,
                    "stroke-linecap": "round",
                },
            )
        ]
    if shape == "shy":
        return [
            (
                "path",
                {
                    "d": f"M {cx - w*0.62:.1f} {cy + 2:.1f} Q {cx:.1f} {cy + 10:.1f} {cx + w*0.68:.1f} {cy + 1:.1f}",
                    "fill": "none",
                    "stroke": stroke,
                    "stroke-width": sw,
                    "stroke-linecap": "round",
                },
            )
        ]
    if shape == "excited":
        return [
            (
                "path",
                {
                    "d": (
                        f"M {cx - w*1.15:.1f} {cy - 6:.1f} "
                        f"Q {cx:.1f} {cy + 1:.1f} {cx + w*1.15:.1f} {cy - 6:.1f} "
                        f"Q {cx + w*0.85:.1f} {cy + 25:.1f} {cx:.1f} {cy + 25:.1f} "
                        f"Q {cx - w*0.85:.1f} {cy + 25:.1f} {cx - w*1.15:.1f} {cy - 6:.1f} Z"
                    ),
                    "fill": lip_fill,
                    "stroke": stroke,
                    "stroke-width": sw,
                    "stroke-linejoin": "round",
                },
            ),
            (
                "ellipse",
                {
                    "cx": f"{cx:.1f}",
                    "cy": f"{cy + 14:.1f}",
                    "rx": f"{w*0.52:.1f}",
                    "ry": "5.2",
                    "fill": tongue_fill,
                },
            ),
        ]
    raise ValueError(f"Unsupported mouth shape: {shape!r}")


def apply_mouth_viseme_to_svg_root(
    svg_root: ET.Element,
    rig_metadata: dict[str, Any],
    viseme: str,
) -> None:
    """Apply one of the 6 standard mouth visemes using rig_metadata['mouth_config']."""
    if viseme not in STANDARD_MOUTH_SHAPES:
        raise ValueError(
            f"Unsupported viseme {viseme!r}; expected one of {STANDARD_MOUTH_SHAPES}"
        )
    mouth_group = _find_group(svg_root, "mouth")
    if mouth_group is None:
        raise ValueError("Missing <g id='mouth'> in animal SVG")
    _clear_group(mouth_group)
    for tag, attrs in _mouth_svg_elements(rig_metadata["mouth_config"], viseme):
        _add_el(mouth_group, tag, **attrs)


def _apply_eyebrows(
    svg_root: ET.Element,
    rig_metadata: dict[str, Any],
    emotion: str,
) -> None:
    brows_group = _find_group(svg_root, "eyebrows")
    if brows_group is None:
        return
    cfg = rig_metadata["brow_config"]
    lx1, ly1, lx2, ly2, lx3, ly3 = [float(v) for v in cfg["left_brow"]]
    rx1, ry1, rx2, ry2, rx3, ry3 = [float(v) for v in cfg["right_brow"]]
    color = str(cfg.get("color", "#2B2118"))
    sw = str(cfg.get("stroke_width", 5.0))

    offsets = {
        "neutral": ((0, 0, 0, 0, 0, 0), (0, 0, 0, 0, 0, 0)),
        "happy": ((0, -3, 0, -6, 0, -2), (0, -2, 0, -6, 0, -3)),
        "sad": ((0, 6, 0, 0, 0, -5), (0, -5, 0, 0, 0, 6)),
        "angry": ((0, -4, 0, 4, 0, 12), (0, 12, 0, 4, 0, -4)),
        "surprised": ((0, -8, 0, -13, 0, -8), (0, -8, 0, -13, 0, -8)),
        "scared": ((0, -2, 0, -9, 0, -12), (0, -12, 0, -9, 0, -2)),
        "curious": ((0, -8, 0, -13, 0, -7), (0, 2, 0, 1, 0, 2)),
        "excited": ((0, -5, 0, -9, 0, -4), (0, -4, 0, -9, 0, -5)),
        "shy": ((0, 3, 0, -2, 0, -5), (0, -5, 0, -2, 0, 3)),
    }[emotion]

    _clear_group(brows_group)
    brows_group.attrib["stroke"] = color
    brows_group.attrib["stroke-width"] = sw
    brows_group.attrib["stroke-linecap"] = "round"

    lo, ro = offsets
    _add_el(
        brows_group,
        "path",
        d=f"M {lx1+lo[0]:.1f} {ly1+lo[1]:.1f} Q {lx2+lo[2]:.1f} {ly2+lo[3]:.1f} {lx3+lo[4]:.1f} {ly3+lo[5]:.1f}",
        fill="none",
    )
    _add_el(
        brows_group,
        "path",
        d=f"M {rx1+ro[0]:.1f} {ry1+ro[1]:.1f} Q {rx2+ro[2]:.1f} {ry2+ro[3]:.1f} {rx3+ro[4]:.1f} {ry3+ro[5]:.1f}",
        fill="none",
    )


def _apply_eye_expression(
    svg_root: ET.Element,
    rig_metadata: dict[str, Any],
    emotion: str,
) -> None:
    eye_cfg = rig_metadata["eye_config"]
    lc = eye_cfg["left_center"]
    rc = eye_cfg["right_center"]
    rx = float(eye_cfg.get("rx", 15))
    ry = float(eye_cfg.get("ry", 19))
    brow_color = str(eye_cfg.get("brow_color", "#2B2118"))

    for eye_id, center in (("left_eye", lc), ("right_eye", rc)):
        eye_g = _find_group(svg_root, eye_id)
        if eye_g is None:
            continue
        # Remove any previously overlaid emotion Lid/Sparkle markers
        for ch in list(eye_g):
            if ch.attrib.get("data-expr-overlay") == "1":
                eye_g.remove(ch)

        cx = float(center["x"])
        cy = float(center["y"])
        # Reset eye transform
        eye_g.attrib.pop("transform", None)

        if emotion == "surprised":
            eye_g.attrib["transform"] = f"translate({cx:.1f} {cy:.1f}) scale(1.12 1.15) translate({-cx:.1f} {-cy:.1f})"
        elif emotion == "scared":
            eye_g.attrib["transform"] = f"translate({cx:.1f} {cy:.1f}) scale(1.08 1.12) translate({-cx:.1f} {-cy:.1f})"
        elif emotion == "angry":
            # Crisp slanted brow-lid accent without boxy protruding shadow
            slant = 5 if eye_id == "left_eye" else -5
            _add_el(
                eye_g,
                "line",
                x1=f"{cx - rx - 1:.1f}",
                y1=f"{cy - ry*0.42 - slant:.1f}",
                x2=f"{cx + rx + 1:.1f}",
                y2=f"{cy - ry*0.42 + slant:.1f}",
                stroke=brow_color,
                **{"stroke-width": "3.4", "stroke-linecap": "round", "data-expr-overlay": "1"},
            )
        elif emotion == "happy":
            # Soft joyful lower cheek raise curve cleanly below eye oval
            _add_el(
                eye_g,
                "path",
                d=f"M {cx - rx*0.85:.1f} {cy + ry*1.12:.1f} Q {cx:.1f} {cy + ry*0.88:.1f} {cx + rx*0.85:.1f} {cy + ry*1.12:.1f}",
                fill="none",
                stroke=brow_color,
                **{"stroke-width": "2.4", "stroke-linecap": "round", "data-expr-overlay": "1"},
            )
        elif emotion == "excited":
            # Crisp diamond sparkle highlight inside eye catchlight area
            sx = cx + rx * 0.36
            sy = cy - ry * 0.38
            _add_el(
                eye_g,
                "path",
                d=f"M {sx:.1f} {sy - 4.5:.1f} L {sx + 2.5:.1f} {sy:.1f} L {sx:.1f} {sy + 4.5:.1f} L {sx - 2.5:.1f} {sy:.1f} Z",
                fill="#FFFFFF",
                **{"data-expr-overlay": "1"},
            )
        elif emotion == "sad":
            _add_el(
                eye_g,
                "ellipse",
                cx=f"{cx - rx*0.45:.1f}",
                cy=f"{cy + ry*0.88:.1f}",
                rx="3.4",
                ry="5.2",
                fill="#7DD3FC",
                stroke="#2B2118",
                **{"stroke-width": "1.2", "data-expr-overlay": "1"},
            )
        elif emotion == "curious" and eye_id == "right_eye":
            eye_g.attrib["transform"] = f"translate({cx:.1f} {cy:.1f}) scale(0.95 0.90) translate({-cx:.1f} {-cy:.1f})"
        elif emotion == "shy":
            # Gentle bashful downward glance + soft rosy cheek blush on outer cheek
            eye_g.attrib["transform"] = f"translate({cx:.1f} {cy + 1.5:.1f}) scale(0.96 0.94) translate({-cx:.1f} {-cy:.1f})"
            if eye_id == "left_eye":
                _add_el(
                    eye_g,
                    "ellipse",
                    cx=f"{cx - rx*0.65:.1f}",
                    cy=f"{cy + ry*1.45:.1f}",
                    rx=f"{rx*0.85:.1f}",
                    ry=f"{ry*0.35:.1f}",
                    fill="#F08A84",
                    opacity="0.62",
                    **{"data-expr-overlay": "1"},
                )


def apply_expression_to_svg_root(
    svg_root: ET.Element,
    rig_metadata: dict[str, Any],
    emotion: str,
) -> None:
    """Apply supported animal emotions using rig_metadata configs."""
    if emotion not in EXTENDED_ANIMAL_EMOTIONS:
        raise ValueError(
            f"Unsupported emotion {emotion!r}; expected one of {EXTENDED_ANIMAL_EMOTIONS}"
        )
    _apply_eyebrows(svg_root, rig_metadata, emotion)
    _apply_eye_expression(svg_root, rig_metadata, emotion)
    mouth_group = _find_group(svg_root, "mouth")
    if mouth_group is not None:
        _clear_group(mouth_group)
        for tag, attrs in _mouth_svg_elements(rig_metadata["mouth_config"], emotion):
            _add_el(mouth_group, tag, **attrs)


def generate_expression_assets(
    character_id: str,
    emotions: tuple[str, ...] | list[str] | None = None,
) -> dict[str, list[str]]:
    """Export emotion SVGs (per rig supported_emotions or standard 8) and 6 mouth viseme SVGs."""
    char_dir = PANCHATANTRA_CHARS_DIR / character_id
    expr_dir = char_dir / "expressions"
    expr_dir.mkdir(parents=True, exist_ok=True)
    rig = AnimalCharacterRig(char_dir)

    target_emotions = tuple(
        emotions
        or rig.metadata.get("supported_emotions")
        or STANDARD_ANIMAL_EMOTIONS
    )
    emotion_files: list[str] = []
    for emotion in target_emotions:
        if emotion not in EXTENDED_ANIMAL_EMOTIONS:
            continue
        rig.reset()
        apply_expression_to_svg_root(rig.root, rig.metadata, emotion)
        out_path = expr_dir / f"{emotion}.svg"
        rig.save(out_path)
        emotion_files.append(out_path.relative_to(ROOT).as_posix())

    viseme_files: list[str] = []
    for viseme in STANDARD_MOUTH_SHAPES:
        rig.reset()
        apply_expression_to_svg_root(rig.root, rig.metadata, "neutral")
        apply_mouth_viseme_to_svg_root(rig.root, rig.metadata, viseme)
        out_path = expr_dir / f"mouth_{viseme}.svg"
        rig.save(out_path)
        viseme_files.append(out_path.relative_to(ROOT).as_posix())

    return {"emotions": emotion_files, "visemes": viseme_files}


def _face_crop_viewbox(rig_metadata: dict[str, Any]) -> str:
    """Compute a tight head/face crop viewBox from rig eye & mouth coordinates."""
    eye = rig_metadata["eye_config"]
    mouth = rig_metadata["mouth_config"]
    cx = (float(eye["left_center"]["x"]) + float(eye["right_center"]["x"])) * 0.5
    cy = (float(eye["left_center"]["y"]) + float(mouth["cy"])) * 0.5
    if rig_metadata["character_id"] == "gajju_elephant":
        return f"{cx - 135:.0f} {cy - 130:.0f} 270 250"
    return f"{cx - 95:.0f} {cy - 92:.0f} 195 185"


def render_expression_contact_sheets() -> dict[str, str]:
    """Render facial expression contact sheets and mouth viseme comparison via Chromium."""
    PREVIEWS_DIR.mkdir(parents=True, exist_ok=True)
    out_paths: dict[str, str] = {}

    # 1. Generate SVG assets first
    for cid in ("gajju_elephant", "chikki_squirrel"):
        generate_expression_assets(cid)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 320, "height": 300}, device_scale_factor=1)

        def _rasterize_markup(svg_markup: str, width: int, height: int, dst: Path) -> Image.Image:
            page.set_viewport_size({"width": width, "height": height})
            html = f"""<!DOCTYPE html><html><body style="margin:0;background:#FFFFFF;">
            <div id="box" style="width:{width}px;height:{height}px;">{svg_markup}</div>
            <style>#box svg{{width:100%;height:100%;display:block;}}</style>
            </body></html>"""
            page.set_content(html, wait_until="load")
            page.locator("#box").screenshot(path=str(dst))
            with Image.open(dst) as im:
                return im.convert("RGBA")

        font_t = _load_font(15)
        font_l = _load_font(13)

        # Contact sheet for each character's 8 emotions
        for cid, title, out_name in (
            ("gajju_elephant", "GAJJU — 8 STANDARD ANIMAL EXPRESSIONS", "gajju_facial_expressions.png"),
            ("chikki_squirrel", "CHIKKI — 8 STANDARD ANIMAL EXPRESSIONS", "chikki_facial_expressions.png"),
        ):
            char_dir = PANCHATANTRA_CHARS_DIR / cid
            rig = AnimalCharacterRig(char_dir)
            vb = _face_crop_viewbox(rig.metadata)
            cell_w, cell_h, cols, gap, pad, hdr, lbl_h = 240, 220, 4, 16, 20, 52, 26
            sheet_w = pad * 2 + cols * cell_w + (cols - 1) * gap
            sheet_h = hdr + 2 * (cell_h + lbl_h) + gap + pad
            sheet = Image.new("RGBA", (sheet_w, sheet_h), (241, 245, 249, 255))
            draw = ImageDraw.Draw(sheet)
            draw.text((pad, 14), title, fill=(15, 23, 42, 255), font=font_t)

            tmp_cell = PREVIEWS_DIR / f"_tmp_{cid}_expr.png"
            for idx, emotion in enumerate(STANDARD_ANIMAL_EMOTIONS):
                svg_path = char_dir / "expressions" / f"{emotion}.svg"
                root = ET.parse(svg_path).getroot()
                root.attrib["viewBox"] = vb
                cell_img = _rasterize_markup(_strip_xml_decl(ET.tostring(root, encoding="unicode")), cell_w, cell_h, tmp_cell)
                r, c = divmod(idx, cols)
                x = pad + c * (cell_w + gap)
                y = hdr + r * (cell_h + lbl_h + gap)
                sheet.alpha_composite(cell_img, (x, y))
                draw.rectangle([x, y, x + cell_w - 1, y + cell_h - 1], outline=(148, 163, 184, 255), width=1)
                draw.text((x + 6, y + cell_h + 5), emotion, fill=(30, 41, 59, 255), font=font_l)
            tmp_cell.unlink(missing_ok=True)
            out_file = PREVIEWS_DIR / out_name
            sheet.save(out_file, format="PNG")
            out_paths[out_name.replace(".png", "")] = out_file.relative_to(ROOT).as_posix()

        # Combined 6-viseme comparison sheet (2 rows x 6 cols)
        cell_w, cell_h, gap, pad, hdr, lbl_h = 185, 175, 14, 20, 56, 26
        cols = len(STANDARD_MOUTH_SHAPES)
        sheet_w = pad * 2 + cols * cell_w + (cols - 1) * gap
        sheet_h = hdr + 2 * (cell_h + lbl_h) + gap + pad
        v_sheet = Image.new("RGBA", (sheet_w, sheet_h), (248, 250, 252, 255))
        vdraw = ImageDraw.Draw(v_sheet)
        vdraw.text((pad, 10), "PANCHATANTRA MOUTH VISEMES COMPARISON (Gajju & Chikki)", fill=(15, 23, 42, 255), font=font_t)
        vdraw.text((pad, 32), "6 amplitude/viseme shapes: closed, open, wide, rounded, narrow, neutral", fill=(71, 85, 105, 255), font=_load_font(12))

        tmp_v = PREVIEWS_DIR / "_tmp_viseme.png"
        for row_idx, (cid, label_prefix) in enumerate((("gajju_elephant", "Gajju"), ("chikki_squirrel", "Chikki"))):
            char_dir = PANCHATANTRA_CHARS_DIR / cid
            rig = AnimalCharacterRig(char_dir)
            vb = _face_crop_viewbox(rig.metadata)
            for col_idx, viseme in enumerate(STANDARD_MOUTH_SHAPES):
                svg_path = char_dir / "expressions" / f"mouth_{viseme}.svg"
                root = ET.parse(svg_path).getroot()
                root.attrib["viewBox"] = vb
                cell_img = _rasterize_markup(_strip_xml_decl(ET.tostring(root, encoding="unicode")), cell_w, cell_h, tmp_v)
                x = pad + col_idx * (cell_w + gap)
                y = hdr + row_idx * (cell_h + lbl_h + gap)
                v_sheet.alpha_composite(cell_img, (x, y))
                vdraw.rectangle([x, y, x + cell_w - 1, y + cell_h - 1], outline=(148, 163, 184, 255), width=1)
                vdraw.text((x + 6, y + cell_h + 5), f"{label_prefix}: {viseme}", fill=(30, 41, 59, 255), font=_load_font(12))
        tmp_v.unlink(missing_ok=True)
        vis_file = PREVIEWS_DIR / "mouth_visemes_comparison.png"
        v_sheet.save(vis_file, format="PNG")
        out_paths["mouth_visemes_comparison"] = vis_file.relative_to(ROOT).as_posix()

        browser.close()
    return out_paths


if __name__ == "__main__":
    import json
    print(json.dumps(render_expression_contact_sheets(), indent=2))
