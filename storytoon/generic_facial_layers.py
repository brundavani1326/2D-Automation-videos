"""Generic data-driven facial feature extraction and expression layer builder."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from storytoon.character_analyzer import create_checkerboard
from storytoon.character_workspace import (
    DEFAULT_CUSTOM_ROOT,
    resolve_workspace_path,
    validate_character_id,
)

ROOT = Path(__file__).resolve().parent.parent
VISEME_ORDER: tuple[str, ...] = ("neutral", "closed", "open", "wide", "rounded", "narrow")


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _safe_rel(path: Path, base: Path = ROOT) -> str:
    try:
        return path.resolve().relative_to(base.resolve()).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def _load_font(size: int = 11) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    for candidate in ("arial.ttf", "consola.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(candidate, size=size)
        except OSError:
            continue
    return ImageFont.load_default()


def _resolve_input(path_or_rel: str | Path, base_root: Path = ROOT) -> Path:
    p = Path(path_or_rel)
    return p if p.is_absolute() else (base_root / p)


def _crop_feature_rgba(
    src_rgba: Image.Image,
    bbox: list[int],
    output_path: Path,
) -> dict[str, Any]:
    x0, y0, x1, y1 = [int(round(v)) for v in bbox]
    w, h = src_rgba.size
    x0 = max(0, min(w - 1, x0))
    y0 = max(0, min(h - 1, y0))
    x1 = max(x0 + 1, min(w, x1))
    y1 = max(y0 + 1, min(h, y1))

    crop = src_rgba.crop((x0, y0, x1, y1))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    crop.save(output_path, format="PNG")
    return {
        "bbox": [x0, y0, x1, y1],
        "dimensions": {"width": x1 - x0, "height": y1 - y0},
    }


def _sample_border_skin(src_arr: np.ndarray, bbox: list[int]) -> tuple[int, int, int]:
    x0, y0, x1, y1 = [int(round(v)) for v in bbox]
    h, w = src_arr.shape[:2]
    rx0, ry0 = max(0, x0 - 4), max(0, y0 - 4)
    rx1, ry1 = min(w, x1 + 4), min(h, y1 + 4)
    ring = src_arr[ry0:ry1, rx0:rx1].copy()
    mask = np.ones((ry1 - ry0, rx1 - rx0), dtype=bool)
    mask[y0 - ry0 : y1 - ry0, x0 - rx0 : x1 - rx0] = False
    valid = mask & (ring[:, :, 3] >= 200)
    pixels = ring[valid, :3]
    if not len(pixels):
        return (235, 195, 165)
    med = np.median(pixels, axis=0)
    return (int(round(med[0])), int(round(med[1])), int(round(med[2])))


def _sample_dark_feature_color(src_arr: np.ndarray, bbox: list[int]) -> tuple[int, int, int]:
    x0, y0, x1, y1 = [int(round(v)) for v in bbox]
    patch = src_arr[y0:y1, x0:x1]
    opaque = patch[patch[:, :, 3] >= 180, :3]
    if not len(opaque):
        return (36, 26, 22)
    lum = opaque.mean(axis=1)
    darkest = opaque[np.argsort(lum)[: max(1, len(lum) // 6)]]
    med = np.median(darkest, axis=0)
    return (int(round(med[0])), int(round(med[1])), int(round(med[2])))


def _generate_synthetic_closed_eye(width: int, height: int, stroke_rgb: tuple[int, int, int]) -> Image.Image:
    scale = 4
    sw, sh = max(8, width * scale), max(8, height * scale)
    im = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)
    stroke = max(4, int(round(2.0 * scale)))
    cy = int(round(sh * 0.6))
    pts = []
    for i in range(17):
        t = -1.0 + 2.0 * (i / 16.0)
        px = int(round(sw * (0.12 + 0.76 * (i / 16.0))))
        py = int(round(cy + (1.0 - t * t) * sh * 0.2))
        pts.append((px, py))
    draw.line(pts, fill=(*stroke_rgb, 255), width=stroke, joint="curve")
    return im.resize((width, height), Image.Resampling.LANCZOS)


def _generate_synthetic_mouth(
    viseme: str,
    width: int,
    height: int,
    stroke_rgb: tuple[int, int, int],
) -> Image.Image:
    scale = 4
    sw, sh = max(12, width * scale), max(8, height * scale)
    im = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)
    cx, cy = sw // 2, sh // 2
    stroke = max(4, int(round(2.0 * scale)))
    lip_fill = (118, 44, 40, 255)
    tongue_fill = (186, 86, 82, 255)
    teeth_fill = (245, 240, 234, 255)
    stroke_rgba = (*stroke_rgb, 255)

    if viseme == "closed":
        rx = int(sw * 0.30)
        pts = [
            (
                cx + int(round((-1.0 + 2.0 * i / 16.0) * rx)),
                cy + int(round((1.0 - (-1.0 + 2.0 * i / 16.0) ** 2) * (sh * 0.14))) - int(sh * 0.05),
            )
            for i in range(17)
        ]
        draw.line(pts, fill=stroke_rgba, width=stroke, joint="curve")
    elif viseme == "open":
        rx, ry = max(4, int(sw * 0.22)), max(3, int(sh * 0.34))
        draw.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=lip_fill, outline=stroke_rgba, width=stroke)
        draw.chord([cx - rx + stroke, cy - ry + stroke // 2, cx + rx - stroke, cy + ry // 2], 180, 360, fill=teeth_fill)
    elif viseme == "wide":
        rx, ry = max(5, int(sw * 0.32)), max(3, int(sh * 0.24))
        draw.rounded_rectangle([cx - rx, cy - ry, cx + rx, cy + ry], radius=ry, fill=lip_fill, outline=stroke_rgba, width=stroke)
        draw.rounded_rectangle([cx - rx + stroke, cy - ry + stroke // 2, cx + rx - stroke, cy - 1], radius=2, fill=teeth_fill)
    elif viseme == "rounded":
        rx, ry = max(4, int(sw * 0.15)), max(3, int(sh * 0.30))
        draw.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=lip_fill, outline=stroke_rgba, width=stroke)
        draw.ellipse([cx - int(rx * 0.5), cy + int(ry * 0.1), cx + int(rx * 0.5), cy + int(ry * 0.65)], fill=tongue_fill)
    else:  # narrow
        rx, ry = max(3, int(sw * 0.13)), max(2, int(sh * 0.20))
        draw.rounded_rectangle([cx - rx, cy - ry, cx + rx, cy + ry], radius=ry, fill=lip_fill, outline=stroke_rgba, width=stroke)
    return im.resize((width, height), Image.Resampling.LANCZOS)


def build_facial_layers(
    character_id: str,
    segmentation_metadata: dict[str, Any],
    *,
    source_image_path: Path | str | None = None,
    head_part_path: Path | str | None = None,
    head_crop_offset: dict[str, int] | None = None,
    generate_synthetic_fallbacks: bool = True,
    custom_root: Path = DEFAULT_CUSTOM_ROOT,
    base_root: Path = ROOT,
) -> dict[str, Any]:
    """Prepare facial expression layers from character-specific reviewed coordinates."""
    clean_id = validate_character_id(character_id, allow_production_check=True)
    ws = resolve_workspace_path(clean_id, custom_root=custom_root)
    expr_dir = ws / "expressions"
    expr_dir.mkdir(parents=True, exist_ok=True)
    metadata_dir = ws / "metadata"
    metadata_dir.mkdir(parents=True, exist_ok=True)

    facial_regions = segmentation_metadata.get("facial_feature_regions") or {}
    if not facial_regions:
        disabled = {
            "character_id": clean_id,
            "generated_at": _now_iso(),
            "facial_animation_enabled": False,
            "blinking_enabled": False,
            "lip_sync_enabled": False,
            "disabled_reasons": [
                "No user-reviewed facial_feature_regions defined in segmentation metadata."
            ],
            "layers": {},
            "head_skin_reconstructed": False,
            "reconstructed_regions": [],
            "contact_sheet_path": None,
        }
        out_path = metadata_dir / "facial_layers.json"
        out_path.write_text(json.dumps(disabled, indent=2), encoding="utf-8")
        disabled["metadata_path"] = _safe_rel(out_path, base_root)
        return disabled

    src_path = Path(source_image_path) if source_image_path else _resolve_input(segmentation_metadata["source_image_path"], base_root)
    with Image.open(src_path) as im:
        src_rgba = im.convert("RGBA")
    src_arr = np.array(src_rgba, dtype=np.uint8)

    layers: dict[str, Any] = {}
    reconstructed: list[str] = []
    disabled_reasons: list[str] = []

    # Optional clean skin reconstruction under eyes/mouth on a copy of head.png (never touching original image)
    clean_head_path: str | None = None
    skin_reconstructed = False
    if head_part_path and Path(head_part_path).is_file() and head_crop_offset is not None:
        hx_off = int(head_crop_offset.get("x", 0))
        hy_off = int(head_crop_offset.get("y", 0))
        with Image.open(head_part_path) as him:
            head_arr = np.array(him.convert("RGBA"), dtype=np.uint8)
        hh, hw = head_arr.shape[:2]

        for feat_name in ("left_eye", "right_eye", "mouth", "eyebrows"):
            f_info = facial_regions.get(feat_name)
            if f_info and isinstance(f_info.get("bbox"), list) and len(f_info["bbox"]) == 4:
                bx0, by0, bx1, by1 = [int(round(v)) for v in f_info["bbox"]]
                skin_rgb = _sample_border_skin(src_arr, [bx0, by0, bx1, by1])
                lx0 = max(0, bx0 - hx_off)
                ly0 = max(0, by0 - hy_off)
                lx1 = min(hw, bx1 - hx_off)
                ly1 = min(hh, by1 - hy_off)
                if lx1 > lx0 and ly1 > ly0:
                    opaque_slice = head_arr[ly0:ly1, lx0:lx1, 3] > 0
                    head_arr[ly0:ly1, lx0:lx1, 0][opaque_slice] = skin_rgb[0]
                    head_arr[ly0:ly1, lx0:lx1, 1][opaque_slice] = skin_rgb[1]
                    head_arr[ly0:ly1, lx0:lx1, 2][opaque_slice] = skin_rgb[2]
                    skin_reconstructed = True
                    reconstructed.append(f"head_skin_under_{feat_name}")

        clean_head_out = expr_dir / "head_clean.png"
        Image.fromarray(head_arr, mode="RGBA").save(clean_head_out, format="PNG")
        clean_head_path = _safe_rel(clean_head_out, base_root)

    # Extract or link individual facial feature layers
    for feat_name in ("eyebrows", "left_eye", "right_eye"):
        f_info = facial_regions.get(feat_name)
        if not f_info:
            continue
        out_png = expr_dir / f"{feat_name}.png"
        if f_info.get("file") and _resolve_input(f_info["file"], base_root).is_file():
            src_f = _resolve_input(f_info["file"], base_root)
            with Image.open(src_f) as fim:
                fim.convert("RGBA").save(out_png, format="PNG")
                bbox = list(f_info.get("bbox") or [0, 0, fim.size[0], fim.size[1]])
            meta = {"bbox": bbox, "dimensions": {"width": bbox[2] - bbox[0], "height": bbox[3] - bbox[1]}}
            source_type = f_info.get("source_type", "extracted")
        elif isinstance(f_info.get("bbox"), list) and len(f_info["bbox"]) == 4:
            meta = _crop_feature_rgba(src_rgba, f_info["bbox"], out_png)
            source_type = "extracted"
        else:
            continue

        layers[feat_name] = {
            "file": _safe_rel(out_png, base_root),
            "bbox": meta["bbox"],
            "dimensions": meta["dimensions"],
            "source_type": source_type,
            "synthetic_approximation": source_type == "synthetic",
        }

        if feat_name in ("left_eye", "right_eye"):
            closed_key = f"{feat_name}_closed"
            closed_out = expr_dir / f"{closed_key}.png"
            closed_spec = facial_regions.get(closed_key)
            if closed_spec and closed_spec.get("file") and _resolve_input(closed_spec["file"], base_root).is_file():
                with Image.open(_resolve_input(closed_spec["file"], base_root)) as cim:
                    cim.convert("RGBA").save(closed_out, format="PNG")
                    cbbox = list(closed_spec.get("bbox") or meta["bbox"])
                layers[closed_key] = {
                    "file": _safe_rel(closed_out, base_root),
                    "bbox": cbbox,
                    "dimensions": {"width": cbbox[2] - cbbox[0], "height": cbbox[3] - cbbox[1]},
                    "source_type": "extracted",
                    "synthetic_approximation": False,
                }
            elif generate_synthetic_fallbacks:
                stroke_rgb = _sample_dark_feature_color(src_arr, meta["bbox"])
                syn = _generate_synthetic_closed_eye(
                    meta["dimensions"]["width"],
                    meta["dimensions"]["height"],
                    stroke_rgb,
                )
                syn.save(closed_out, format="PNG")
                layers[closed_key] = {
                    "file": _safe_rel(closed_out, base_root),
                    "bbox": meta["bbox"],
                    "dimensions": meta["dimensions"],
                    "source_type": "synthetic",
                    "synthetic_approximation": True,
                }
                reconstructed.append(f"synthetic_{closed_key}")

    # Mouth neutral + visemes
    mouth_info = facial_regions.get("mouth")
    if mouth_info and (mouth_info.get("file") or mouth_info.get("bbox")):
        neutral_out = expr_dir / "mouth_neutral.png"
        if mouth_info.get("file") and _resolve_input(mouth_info["file"], base_root).is_file():
            with Image.open(_resolve_input(mouth_info["file"], base_root)) as mim:
                mim.convert("RGBA").save(neutral_out, format="PNG")
                mbbox = list(mouth_info.get("bbox") or [0, 0, mim.size[0], mim.size[1]])
            m_meta = {"bbox": mbbox, "dimensions": {"width": mbbox[2] - mbbox[0], "height": mbbox[3] - mbbox[1]}}
            m_src_type = mouth_info.get("source_type", "extracted")
        else:
            m_meta = _crop_feature_rgba(src_rgba, mouth_info["bbox"], neutral_out)
            m_src_type = "extracted"

        layers["mouth_neutral"] = {
            "file": _safe_rel(neutral_out, base_root),
            "bbox": m_meta["bbox"],
            "dimensions": m_meta["dimensions"],
            "source_type": m_src_type,
            "synthetic_approximation": m_src_type == "synthetic",
        }

        stroke_rgb = _sample_dark_feature_color(src_arr, m_meta["bbox"])
        for viseme in VISEME_ORDER[1:]:
            v_key = f"mouth_{viseme}"
            v_out = expr_dir / f"{v_key}.png"
            v_spec = facial_regions.get(v_key)
            if v_spec and v_spec.get("file") and _resolve_input(v_spec["file"], base_root).is_file():
                with Image.open(_resolve_input(v_spec["file"], base_root)) as vim:
                    vim.convert("RGBA").save(v_out, format="PNG")
                    vbbox = list(v_spec.get("bbox") or m_meta["bbox"])
                layers[v_key] = {
                    "file": _safe_rel(v_out, base_root),
                    "bbox": vbbox,
                    "dimensions": {"width": vbbox[2] - vbbox[0], "height": vbbox[3] - vbbox[1]},
                    "source_type": "extracted",
                    "synthetic_approximation": False,
                }
            elif generate_synthetic_fallbacks:
                syn = _generate_synthetic_mouth(
                    viseme,
                    m_meta["dimensions"]["width"],
                    m_meta["dimensions"]["height"],
                    stroke_rgb,
                )
                syn.save(v_out, format="PNG")
                layers[v_key] = {
                    "file": _safe_rel(v_out, base_root),
                    "bbox": m_meta["bbox"],
                    "dimensions": m_meta["dimensions"],
                    "source_type": "synthetic",
                    "synthetic_approximation": True,
                }
                reconstructed.append(f"synthetic_{v_key}")

    blinking_enabled = all(k in layers for k in ("left_eye", "right_eye", "left_eye_closed", "right_eye_closed"))
    if not blinking_enabled:
        disabled_reasons.append("Missing left_eye/right_eye or closed blink layers; blinking disabled.")

    supported_visemes = [v for v in VISEME_ORDER if f"mouth_{v}" in layers]
    lip_sync_enabled = len(supported_visemes) >= 2
    if not lip_sync_enabled:
        disabled_reasons.append("Fewer than 2 mouth viseme layers available; lip-sync disabled.")

    contact_sheet = _render_facial_contact_sheet(
        layers,
        ws / "previews" / "facial_expression_contact_sheet.png",
        clean_id,
        base_root=base_root,
    )

    doc = {
        "character_id": clean_id,
        "generated_at": _now_iso(),
        "facial_animation_enabled": blinking_enabled or lip_sync_enabled,
        "blinking_enabled": blinking_enabled,
        "lip_sync_enabled": lip_sync_enabled,
        "supported_mouth_shapes": supported_visemes,
        "disabled_reasons": disabled_reasons,
        "head_base_clean": clean_head_path,
        "head_skin_reconstructed": skin_reconstructed,
        "reconstructed_regions": reconstructed,
        "layers": layers,
        "contact_sheet_path": _safe_rel(contact_sheet, base_root),
    }

    out_json = metadata_dir / "facial_layers.json"
    out_json.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    doc["metadata_path"] = _safe_rel(out_json, base_root)
    return doc


def _render_facial_contact_sheet(
    layers: dict[str, Any],
    output_path: Path,
    character_id: str,
    base_root: Path = ROOT,
) -> Path:
    items = list(layers.items())
    cols = 4
    rows = max(1, (len(items) + cols - 1) // cols)
    cell_w, cell_h = 150, 95
    pad, gap, header_h, lbl_h = 16, 12, 46, 30
    sheet_w = max(480, pad * 2 + cols * cell_w + (cols - 1) * gap)
    sheet_h = header_h + rows * (cell_h + lbl_h + gap) + pad

    canvas = Image.new("RGBA", (sheet_w, sheet_h), (248, 250, 252, 255))
    draw = ImageDraw.Draw(canvas)
    font_title = _load_font(12)
    font_sm = _load_font(10)

    draw.text((pad, 10), f"{character_id.upper()} FACIAL EXPRESSION LAYERS ({len(items)} layers)", fill=(15, 23, 42, 255), font=font_title)
    draw.text((pad, 26), "Distinguishes extracted original features vs synthetic blink/viseme approximations", fill=(71, 85, 105, 255), font=font_sm)

    for idx, (layer_id, info) in enumerate(items):
        r, c = divmod(idx, cols)
        x = pad + c * (cell_w + gap)
        y = header_h + r * (cell_h + lbl_h + gap)
        canvas.alpha_composite(create_checkerboard(cell_w, cell_h, square_size=10), (x, y))
        p = _resolve_input(info["file"], base_root)
        if p.is_file():
            with Image.open(p) as im:
                rgba = im.convert("RGBA")
                scale = min((cell_w - 20) / max(1, rgba.size[0]), (cell_h - 20) / max(1, rgba.size[1]), 3.0)
                nw, nh = max(1, int(round(rgba.size[0] * scale))), max(1, int(round(rgba.size[1] * scale)))
                resized = rgba.resize((nw, nh), Image.Resampling.NEAREST if scale > 2 else Image.Resampling.LANCZOS)
                canvas.alpha_composite(resized, (x + (cell_w - nw) // 2, y + (cell_h - nh) // 2))
        draw.rectangle([x, y, x + cell_w - 1, y + cell_h - 1], outline=(148, 163, 184, 255), width=1)
        src_tag = "synthetic" if info.get("synthetic_approximation") else "extracted"
        draw.text((x + 2, y + cell_h + 3), f"{layer_id} [{src_tag}]", fill=(15, 23, 42, 255), font=font_sm)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(output_path, format="PNG")
    return output_path

