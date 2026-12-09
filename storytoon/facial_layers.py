"""Step 4: Independent facial feature extraction, skin reconstruction, and expression layers."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage

from storytoon.character_analyzer import create_checkerboard
from storytoon.refined_parts import _inpaint_skin_patch

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CHARACTER_DIR = ROOT / "assets" / "characters" / "custom" / "raju"


def _load_font(size: int = 11) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    for candidate in ("arial.ttf", "consola.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(candidate, size=size)
        except OSError:
            continue
    return ImageFont.load_default()


def _bbox_from_mask(mask: np.ndarray) -> list[int]:
    ys, xs = np.where(mask)
    if not len(ys):
        raise ValueError("Cannot compute bounding box of empty mask")
    return [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1]


def _save_layer_from_mask(
    source_arr: np.ndarray,
    mask: np.ndarray,
    output_path: Path,
    pad: int = 1,
) -> dict[str, Any]:
    """Extract a feature layer using a boolean mask and save as RGBA PNG."""
    x0, y0, x1, y1 = _bbox_from_mask(mask)
    h, w = source_arr.shape[:2]
    x0 = max(0, x0 - pad)
    y0 = max(0, y0 - pad)
    x1 = min(w, x1 + pad)
    y1 = min(h, y1 + pad)

    patch = np.zeros((y1 - y0, x1 - x0, 4), dtype=np.uint8)
    local_mask = mask[y0:y1, x0:x1]
    patch[local_mask, :3] = source_arr[y0:y1, x0:x1, :3][local_mask]
    patch[local_mask, 3] = 255

    # Soften 1px outer border using original pixels where dark/bright feature transitions to skin
    aa_ring = ndimage.binary_dilation(local_mask, iterations=1) & (~local_mask)
    if aa_ring.any():
        patch[aa_ring, :3] = source_arr[y0:y1, x0:x1, :3][aa_ring]
        patch[aa_ring, 3] = 95

    output_path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(patch, mode="RGBA").save(output_path, format="PNG")
    return {
        "file": output_path.relative_to(ROOT).as_posix(),
        "offset_in_refined": [x0, y0, x1, y1],
        "dimensions": {"width": x1 - x0, "height": y1 - y0},
    }


def _render_mouth_viseme(
    viseme: str,
    width: int,
    height: int,
    outline_rgb: tuple[int, int, int],
) -> Image.Image:
    """Render an anti-aliased 4x supersampled cartoon mouth viseme matching Raju's palette."""
    scale = 4
    sw, sh = width * scale, height * scale
    img = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    cx, cy = sw // 2, sh // 2
    stroke = max(6, int(round(2.1 * scale)))
    lip_fill = (112, 42, 38, 255)
    tongue_fill = (182, 86, 82, 255)
    teeth_fill = (246, 242, 236, 255)
    stroke_rgba = (*outline_rgb, 255)

    if viseme == "closed":
        # Calm closed smile arc matching Raju's stroke weight and gentle curve
        pts = []
        rx = int(sw * 0.28)
        for i in range(25):
            t = -1.0 + 2.0 * (i / 24.0)
            px = cx + int(round(t * rx))
            py = cy + int(round((1.0 - t * t) * (sh * 0.14))) - int(sh * 0.05)
            pts.append((px, py))
        draw.line(pts, fill=stroke_rgba, width=stroke, joint="curve")

    elif viseme == "open":
        rx, ry = int(sw * 0.21), int(sh * 0.34)
        draw.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=lip_fill, outline=stroke_rgba, width=stroke)
        draw.chord([cx - rx + stroke, cy - ry + stroke // 2, cx + rx - stroke, cy + ry // 2], 180, 360, fill=teeth_fill)
        draw.chord([cx - int(rx * 0.7), cy, cx + int(rx * 0.7), cy + ry], 0, 180, fill=tongue_fill)

    elif viseme == "wide":
        rx, ry = int(sw * 0.32), int(sh * 0.24)
        draw.rounded_rectangle([cx - rx, cy - ry, cx + rx, cy + ry], radius=ry, fill=lip_fill, outline=stroke_rgba, width=stroke)
        draw.rounded_rectangle([cx - rx + stroke, cy - ry + stroke // 2, cx + rx - stroke, cy - 1], radius=3, fill=teeth_fill)

    elif viseme == "rounded":
        rx, ry = int(sw * 0.14), int(sh * 0.30)
        draw.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=lip_fill, outline=stroke_rgba, width=stroke)
        draw.ellipse([cx - int(rx * 0.55), cy + int(ry * 0.1), cx + int(rx * 0.55), cy + int(ry * 0.7)], fill=tongue_fill)

    elif viseme == "narrow":
        rx, ry = int(sw * 0.12), int(sh * 0.18)
        draw.rounded_rectangle([cx - rx, cy - ry, cx + rx, cy + ry], radius=ry, fill=lip_fill, outline=stroke_rgba, width=stroke)

    else:
        raise ValueError(f"Unsupported viseme: {viseme}")

    return img.resize((width, height), resample=Image.Resampling.LANCZOS)


def _render_closed_eyelid(
    width: int,
    height: int,
    skin_rgb: tuple[int, int, int],
    outline_rgb: tuple[int, int, int],
) -> Image.Image:
    """Render a closed-eye blink sprite (skin-filled lid + curved lash line)."""
    scale = 4
    sw, sh = width * scale, height * scale
    img = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    cx, cy = sw // 2, sh // 2
    rx, ry = int(sw * 0.42), int(sh * 0.38)
    draw.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=(*skin_rgb, 255))

    stroke = max(6, int(round(2.2 * scale)))
    pts = []
    for i in range(21):
        t = -1.0 + 2.0 * (i / 20.0)
        px = cx + int(round(t * rx))
        py = cy + int(round((1.0 - t * t) * (sh * 0.18)))
        pts.append((px, py))
    draw.line(pts, fill=(*outline_rgb, 255), width=stroke, joint="curve")
    return img.resize((width, height), resample=Image.Resampling.LANCZOS)


def prepare_facial_layers(character_dir: Path = DEFAULT_CHARACTER_DIR) -> dict[str, Any]:
    """Extract independent eyes/eyebrows/mouth, reconstruct head skin, and build visemes."""
    refined_path = character_dir / "refined" / "raju_refined.png"
    parts_meta_path = character_dir / "refined" / "parts_metadata.json"
    head_part_path = character_dir / "refined" / "parts" / "head.png"

    if not refined_path.is_file() or not parts_meta_path.is_file() or not head_part_path.is_file():
        raise FileNotFoundError("Run character_refinement and refined_parts before facial_layers")

    with Image.open(refined_path) as im:
        refined_arr = np.array(im.convert("RGBA"), dtype=np.uint8)
    with Image.open(head_part_path) as him:
        head_arr = np.array(him.convert("RGBA"), dtype=np.uint8)

    parts_meta = json.loads(parts_meta_path.read_text(encoding="utf-8"))
    head_offset = parts_meta["parts"]["head"]["crop_offset_in_refined"]
    hx0, hy0, hx1, hy1 = head_offset
    mid_x = int(parts_meta["midline_x"])

    h, w = refined_arr.shape[:2]
    r, g, b, a = (
        refined_arr[:, :, 0].astype(int),
        refined_arr[:, :, 1].astype(int),
        refined_arr[:, :, 2].astype(int),
        refined_arr[:, :, 3],
    )
    yy_grid, xx_grid = np.indices((h, w))
    solid = a >= 180

    # 1. Eyebrow masks (excluding hair temples)
    vl_brow_mask = (
        solid
        & (yy_grid >= 50)
        & (yy_grid <= 60)
        & (xx_grid >= mid_x - 36)
        & (xx_grid <= mid_x - 8)
        & (r < 105)
        & (g < 85)
    )
    vr_brow_mask = (
        solid
        & (yy_grid >= 50)
        & (yy_grid <= 60)
        & (xx_grid >= mid_x + 8)
        & (xx_grid <= mid_x + 36)
        & (r < 105)
        & (g < 85)
    )
    eyebrows_mask = vl_brow_mask | vr_brow_mask

    # 2. Eye masks (fill enclosed white sclera inside eye outlines)
    def _build_eye_mask(x_min: int, x_max: int) -> np.ndarray:
        roi = solid & (yy_grid >= 60) & (yy_grid <= 79) & (xx_grid >= x_min) & (xx_grid <= x_max)
        dark_or_sclera = roi & (((r < 120) & (g < 95)) | ((r > 180) & (g > 175)))
        filled = ndimage.binary_fill_holes(dark_or_sclera)
        labeled, n = ndimage.label(filled)
        if n > 1:
            counts = np.bincount(labeled.ravel())
            counts[0] = 0
            filled = labeled == int(counts.argmax())
        return filled

    vl_eye_mask = _build_eye_mask(mid_x - 37, mid_x - 7)
    vr_eye_mask = _build_eye_mask(mid_x + 7, mid_x + 37)

    # 3. Neutral mouth mask
    mouth_mask = (
        solid
        & (yy_grid >= 92)
        & (yy_grid <= 106)
        & (xx_grid >= mid_x - 23)
        & (xx_grid <= mid_x + 23)
        & (r < 140)
        & (g < 100)
    )

    # Save extracted facial layers in refined/expressions/
    expr_dir = character_dir / "refined" / "expressions"
    expr_dir.mkdir(parents=True, exist_ok=True)

    layers_meta: dict[str, Any] = {}
    layers_meta["eyebrows"] = _save_layer_from_mask(refined_arr, eyebrows_mask, expr_dir / "eyebrows.png", pad=1)
    # Anatomical naming + clear viewer side
    layers_meta["right_eye"] = _save_layer_from_mask(refined_arr, vl_eye_mask, expr_dir / "right_eye.png", pad=1)
    layers_meta["right_eye"].update({"anatomical_side": "anatomical_right", "viewer_side": "viewer_left"})
    layers_meta["left_eye"] = _save_layer_from_mask(refined_arr, vr_eye_mask, expr_dir / "left_eye.png", pad=1)
    layers_meta["left_eye"].update({"anatomical_side": "anatomical_left", "viewer_side": "viewer_right"})
    layers_meta["mouth_neutral"] = _save_layer_from_mask(refined_arr, mouth_mask, expr_dir / "mouth_neutral.png", pad=1)

    # Reconstruct underlying skin cleanly inside `refined/parts/head.png` so NO original eyes/brows/mouth remain!
    # Map full-image feature masks into head_arr local coords
    removal_full = ndimage.binary_dilation(eyebrows_mask | vl_eye_mask | vr_eye_mask | mouth_mask, iterations=2)
    removal_local = removal_full[hy0:hy1, hx0:hx1]
    head_solid_local = head_arr[:, :, 3] >= 180
    reconstructed_head_rgb = _inpaint_skin_patch(
        head_arr[:, :, :3],
        head_solid_local,
        removal_local & head_solid_local,
        iterations=55,
    )
    clean_head_arr = head_arr.copy()
    clean_head_arr[:, :, :3] = reconstructed_head_rgb
    Image.fromarray(clean_head_arr, mode="RGBA").save(head_part_path, format="PNG")

    # Sample local skin & dark stroke tones for generated visemes & closed eyelids
    mouth_box = layers_meta["mouth_neutral"]["offset_in_refined"]
    mx0, my0, mx1, my1 = mouth_box
    mouth_cx = int(round((mx0 + mx1) / 2))
    mouth_cy = int(round((my0 + my1) / 2))

    # Mouth viseme canvas centered slightly above neutral lower-lip shadow so open mouths stay clear of chin
    viseme_w = max(44, mx1 - mx0 + 2)
    viseme_h = 16
    vx0 = mouth_cx - viseme_w // 2
    vy0 = (mouth_cy - 2) - viseme_h // 2
    mouth_outline_rgb = (68, 38, 22)

    for viseme in ("closed", "open", "wide", "rounded", "narrow"):
        vis_img = _render_mouth_viseme(viseme, viseme_w, viseme_h, mouth_outline_rgb)
        vis_path = expr_dir / f"mouth_{viseme}.png"
        vis_img.save(vis_path, format="PNG")
        layers_meta[f"mouth_{viseme}"] = {
            "file": vis_path.relative_to(ROOT).as_posix(),
            "offset_in_refined": [vx0, vy0, vx0 + viseme_w, vy0 + viseme_h],
            "dimensions": {"width": viseme_w, "height": viseme_h},
            "generated_viseme": True,
        }

    # Closed eye sprites for crisp cartoon blink animation
    eye_skin_rgb = tuple(int(round(v)) for v in np.median(clean_head_arr[60 - hy0 : 78 - hy0, 114 - hx0 : 142 - hx0, :3], axis=(0, 1)))
    eye_outline_rgb = (42, 26, 16)
    for eye_key in ("right_eye", "left_eye"):
        ebox = layers_meta[eye_key]["offset_in_refined"]
        ew, eh = ebox[2] - ebox[0], ebox[3] - ebox[1]
        closed_img = _render_closed_eyelid(ew, eh, eye_skin_rgb, eye_outline_rgb)
        closed_path = expr_dir / f"{eye_key}_closed.png"
        closed_img.save(closed_path, format="PNG")
        layers_meta[f"{eye_key}_closed"] = {
            "file": closed_path.relative_to(ROOT).as_posix(),
            "offset_in_refined": list(ebox),
            "dimensions": {"width": ew, "height": eh},
            "anatomical_side": layers_meta[eye_key]["anatomical_side"],
            "viewer_side": layers_meta[eye_key]["viewer_side"],
            "generated_blink_sprite": True,
        }

    # Generate blinking and talking previews on Raju's reconstructed head
    hair_meta = parts_meta["parts"]["hair"]
    with Image.open(ROOT / hair_meta["file"]) as hair_im:
        hair_rgba = hair_im.convert("RGBA")
    clean_head_rgba = Image.fromarray(clean_head_arr, mode="RGBA")

    blink_preview_path = character_dir / "previews" / "raju_blinking_preview.png"
    talk_preview_path = character_dir / "previews" / "raju_talking_preview.png"
    _render_blinking_preview(
        clean_head=clean_head_rgba,
        hair=hair_rgba,
        head_offset=(hx0, hy0),
        hair_offset=tuple(hair_meta["crop_offset_in_refined"][:2]),
        layers_meta=layers_meta,
        output_path=blink_preview_path,
    )
    _render_talking_preview(
        clean_head=clean_head_rgba,
        hair=hair_rgba,
        head_offset=(hx0, hy0),
        hair_offset=tuple(hair_meta["crop_offset_in_refined"][:2]),
        layers_meta=layers_meta,
        output_path=talk_preview_path,
    )

    facial_manifest = {
        "head_base_clean": head_part_path.relative_to(ROOT).as_posix(),
        "head_skin_reconstructed": True,
        "layers": layers_meta,
        "previews": {
            "blinking": blink_preview_path.relative_to(ROOT).as_posix(),
            "talking": talk_preview_path.relative_to(ROOT).as_posix(),
        },
        "limitations": [
            "Neutral eyes, eyebrows, and neutral mouth are extracted from Raju's original pixels and skin-reconstructed underneath.",
            "Viseme mouths (closed, open, wide, rounded, narrow) and closed-blink eyelids are synthetic cartoon sprites matched to Raju's stroke weight and palette.",
        ],
    }
    (character_dir / "refined" / "facial_layers.json").write_text(
        json.dumps(facial_manifest, indent=2), encoding="utf-8"
    )
    return facial_manifest


def _compose_head_frame(
    clean_head: Image.Image,
    hair: Image.Image,
    head_offset: tuple[int, int],
    hair_offset: tuple[int, int],
    layers_meta: dict[str, Any],
    eye_openness: float,
    mouth_key: str,
) -> Image.Image:
    """Compose a 120x125 head-portrait frame with given eye openness and mouth viseme."""
    hx0, hy0 = head_offset
    hw, hh = clean_head.size
    canvas = Image.new("RGBA", (hw + 16, hh + 16), (0, 0, 0, 0))
    ox, oy = 8 - hx0, 8 - hy0

    canvas.alpha_composite(clean_head, (ox + hx0, oy + hy0))
    canvas.alpha_composite(hair, (ox + hair_offset[0], oy + hair_offset[1]))

    with Image.open(ROOT / layers_meta["eyebrows"]["file"]) as brow_im:
        bx, by = layers_meta["eyebrows"]["offset_in_refined"][:2]
        canvas.alpha_composite(brow_im.convert("RGBA"), (ox + bx, oy + by))

    for eye_key in ("right_eye", "left_eye"):
        if eye_openness <= 0.15:
            emeta = layers_meta[f"{eye_key}_closed"]
            with Image.open(ROOT / emeta["file"]) as e_im:
                ex, ey = emeta["offset_in_refined"][:2]
                canvas.alpha_composite(e_im.convert("RGBA"), (ox + ex, oy + ey))
        else:
            emeta = layers_meta[eye_key]
            with Image.open(ROOT / emeta["file"]) as e_im:
                er = e_im.convert("RGBA")
                ex, ey = emeta["offset_in_refined"][:2]
                ew, eh = er.size
                scaled_h = max(2, int(round(eh * eye_openness)))
                scaled = er.resize((ew, scaled_h), Image.Resampling.LANCZOS)
                dy = (eh - scaled_h) // 2
                canvas.alpha_composite(scaled, (ox + ex, oy + ey + dy))

    mmeta = layers_meta[mouth_key]
    with Image.open(ROOT / mmeta["file"]) as m_im:
        mx, my = mmeta["offset_in_refined"][:2]
        canvas.alpha_composite(m_im.convert("RGBA"), (ox + mx, oy + my))

    return canvas


def _render_blinking_preview(
    clean_head: Image.Image,
    hair: Image.Image,
    head_offset: tuple[int, int],
    hair_offset: tuple[int, int],
    layers_meta: dict[str, Any],
    output_path: Path,
) -> None:
    states = [("Open (1.0)", 1.0), ("Half (0.45)", 0.45), ("Closed (0.04)", 0.04), ("Reopen (0.55)", 0.55)]
    sample = _compose_head_frame(clean_head, hair, head_offset, hair_offset, layers_meta, 1.0, "mouth_neutral")
    fw, fh = sample.size
    pad, gap, header_h, footer_h = 20, 16, 48, 30
    cw = pad * 2 + fw * len(states) + gap * (len(states) - 1)
    ch = header_h + fh + footer_h
    canvas = Image.new("RGBA", (cw, ch), (248, 250, 252, 255))
    draw = ImageDraw.Draw(canvas)
    draw.text((pad, 10), "RAJU FACIAL LAYERS | Blinking Preview (Independent Eyes Over Reconstructed Skin)", fill=(15, 23, 42, 255), font=_load_font(12))

    for i, (label, openness) in enumerate(states):
        x = pad + i * (fw + gap)
        checker = create_checkerboard(fw, fh, square_size=12)
        canvas.alpha_composite(checker, (x, header_h))
        frame = _compose_head_frame(clean_head, hair, head_offset, hair_offset, layers_meta, openness, "mouth_neutral")
        canvas.alpha_composite(frame, (x, header_h))
        draw.text((x + 6, header_h + fh + 6), label, fill=(30, 41, 59, 255), font=_load_font(10))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(output_path, format="PNG")


def _render_talking_preview(
    clean_head: Image.Image,
    hair: Image.Image,
    head_offset: tuple[int, int],
    hair_offset: tuple[int, int],
    layers_meta: dict[str, Any],
    output_path: Path,
) -> None:
    visemes = [
        ("neutral", "mouth_neutral"),
        ("closed", "mouth_closed"),
        ("open", "mouth_open"),
        ("wide", "mouth_wide"),
        ("rounded", "mouth_rounded"),
        ("narrow", "mouth_narrow"),
    ]
    sample = _compose_head_frame(clean_head, hair, head_offset, hair_offset, layers_meta, 1.0, "mouth_neutral")
    fw, fh = sample.size
    pad, gap, header_h, footer_h = 18, 12, 48, 30
    cw = pad * 2 + fw * len(visemes) + gap * (len(visemes) - 1)
    ch = header_h + fh + footer_h
    canvas = Image.new("RGBA", (cw, ch), (248, 250, 252, 255))
    draw = ImageDraw.Draw(canvas)
    draw.text((pad, 10), "RAJU FACIAL LAYERS | Talking Viseme Preview (Independent Mouth Layers)", fill=(15, 23, 42, 255), font=_load_font(12))

    for i, (label, mkey) in enumerate(visemes):
        x = pad + i * (fw + gap)
        checker = create_checkerboard(fw, fh, square_size=12)
        canvas.alpha_composite(checker, (x, header_h))
        frame = _compose_head_frame(clean_head, hair, head_offset, hair_offset, layers_meta, 1.0, mkey)
        canvas.alpha_composite(frame, (x, header_h))
        draw.text((x + 12, header_h + fh + 6), label, fill=(30, 41, 59, 255), font=_load_font(10))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(output_path, format="PNG")


if __name__ == "__main__":
    manifest = prepare_facial_layers()
    print(f"[OK] Prepared {len(manifest['layers'])} facial expression layers and previews")
