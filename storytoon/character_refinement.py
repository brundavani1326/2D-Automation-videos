"""Refine Raju background removal: remove shadow halo and restore white-shoe opacity."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage

from storytoon.character_analyzer import (
    compute_alpha_metrics,
    create_checkerboard,
    find_original_image,
)

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CHARACTER_DIR = ROOT / "assets" / "characters" / "custom" / "raju"


def _load_font(size: int = 12) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    for candidate in ("arial.ttf", "consola.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(candidate, size=size)
        except OSError:
            continue
    return ImageFont.load_default()


def _estimate_background_rgb(orig_rgb: np.ndarray) -> np.ndarray:
    """Estimate background RGB from the four outer 20x20 image corners."""
    corners = np.concatenate(
        [
            orig_rgb[:20, :20].reshape(-1, 3),
            orig_rgb[:20, -20:].reshape(-1, 3),
            orig_rgb[-20:, :20].reshape(-1, 3),
            orig_rgb[-20:, -20:].reshape(-1, 3),
        ],
        axis=0,
    )
    return np.median(corners, axis=0).astype(np.float32)


def refine_raju_background(character_dir: Path = DEFAULT_CHARACTER_DIR) -> dict[str, Any]:
    """Produce halo-free, shoe-opaque `raju_refined.png` and before/after comparisons."""
    orig_path = find_original_image(character_dir / "original")
    rembg_trans_path = character_dir / "processed" / "raju_transparent.png"
    rembg_crop_path = character_dir / "processed" / "raju_cropped.png"
    if not rembg_trans_path.is_file() or not rembg_crop_path.is_file():
        raise FileNotFoundError("Expected existing rembg processed PNGs in processed/")

    with Image.open(orig_path) as orig_im:
        orig_rgb = np.array(orig_im.convert("RGB"), dtype=np.uint8)
    with Image.open(rembg_trans_path) as trans_im:
        rembg_rgba = np.array(trans_im.convert("RGBA"), dtype=np.uint8)
    with Image.open(rembg_crop_path) as crop_im:
        rembg_cropped = crop_im.convert("RGBA")

    if orig_rgb.shape[:2] != rembg_rgba.shape[:2]:
        raise ValueError("Original and rembg transparent dimensions do not match")

    bg_rgb = _estimate_background_rgb(orig_rgb)
    dist = np.linalg.norm(orig_rgb.astype(np.float32) - bg_rgb, axis=2)
    rembg_a = rembg_rgba[:, :, 3]

    # 1. Core silhouette mask: strong contrast against background OR confident rembg foreground
    # Near the floor (y >= 655 in 1280x720), use stricter contrast so floor shadow is excluded
    # while dark shoe outlines (dist >= 45) still close cleanly for binary_fill_holes.
    yy_full = np.arange(orig_rgb.shape[0])[:, None]
    floor_zone = yy_full >= 655
    core_seed = (
        ((~floor_zone) & (dist >= 32.0))
        | (floor_zone & (dist >= 45.0))
        | ((~floor_zone) & (rembg_a >= 200) & (dist >= 16.0))
    )
    # Fill enclosed white/light regions inside closed dark outlines (e.g. white sneakers, eye sclera)
    filled_core = ndimage.binary_fill_holes(core_seed)

    # Keep only the main character connected component (removes isolated dust specks)
    labeled, num_features = ndimage.label(filled_core)
    if num_features > 1:
        counts = np.bincount(labeled.ravel())
        counts[0] = 0
        filled_core = labeled == int(counts.argmax())

    # 2. Clean outer anti-aliased edge:
    # Any outer 1px border pixel of filled_core that is bright neutral off-white (lum > 145, sat < 30)
    # is a white-blended AA edge pixel; convert it to smooth alpha over its darker inward neighbor.
    eroded_1px = ndimage.binary_erosion(filled_core, iterations=1)
    outer_border = filled_core & (~eroded_1px)
    rgb_f = orig_rgb.astype(np.float32)
    lum = rgb_f.mean(axis=2)
    sat = rgb_f.max(axis=2) - rgb_f.min(axis=2)
    bright_aa_edge = outer_border & (lum > 145.0) & (sat < 30.0) & (yy_full < 645)

    solid_core = filled_core & (~bright_aa_edge)

    h, w = orig_rgb.shape[:2]
    refined_full = np.zeros((h, w, 4), dtype=np.uint8)
    refined_full[solid_core, :3] = orig_rgb[solid_core]
    refined_full[solid_core, 3] = 255

    if bright_aa_edge.any():
        _, nearest_idx = ndimage.distance_transform_edt(~solid_core, return_indices=True)
        ny = nearest_idx[0][bright_aa_edge]
        nx = nearest_idx[1][bright_aa_edge]
        aa_alpha = np.clip((242.0 - lum[bright_aa_edge]) / 110.0 * 255.0, 25, 220).astype(np.uint8)
        refined_full[bright_aa_edge, :3] = orig_rgb[ny, nx]
        refined_full[bright_aa_edge, 3] = aa_alpha

    # Tightly crop refined image to non-zero alpha bounds (plus 2px clean transparent padding)
    refined_full_im = Image.fromarray(refined_full, mode="RGBA")
    bbox = refined_full_im.getchannel("A").getbbox()
    if bbox is None:
        raise ValueError("Refined character mask is empty")
    pad = 2
    crop_bbox = [
        max(0, bbox[0] - pad),
        max(0, bbox[1] - pad),
        min(w, bbox[2] + pad),
        min(h, bbox[3] + pad),
    ]
    refined_cropped_im = refined_full_im.crop(tuple(crop_bbox))

    refined_dir = character_dir / "refined"
    refined_dir.mkdir(parents=True, exist_ok=True)
    refined_path = refined_dir / "raju_refined.png"
    refined_cropped_im.save(refined_path, format="PNG")

    # Compute before/after metrics
    before_metrics = compute_alpha_metrics(rembg_cropped)
    after_metrics = compute_alpha_metrics(refined_cropped_im)

    # Measure shoe region opacity improvement specifically (lower 66 px of cropped image)
    before_arr = np.array(rembg_cropped)
    after_arr = np.array(refined_cropped_im)
    before_shoe_a = before_arr[max(0, before_arr.shape[0] - 66) :, :, 3]
    after_shoe_a = after_arr[max(0, after_arr.shape[0] - 66) :, :, 3]
    before_shoe_soft_pct = round(
        float((before_shoe_a[before_shoe_a > 0] < 220).mean()) * 100.0, 2
    )
    after_shoe_soft_pct = round(
        float((after_shoe_a[after_shoe_a > 0] < 220).mean()) * 100.0, 2
    )

    # Render before-and-after comparisons on white, dark, and checkerboard backgrounds
    comparisons_dir = refined_dir / "comparisons"
    comparisons_dir.mkdir(parents=True, exist_ok=True)
    comparison_paths = _render_comparisons(
        before_im=rembg_cropped,
        after_im=refined_cropped_im,
        before_metrics=before_metrics,
        after_metrics=after_metrics,
        before_shoe_soft_pct=before_shoe_soft_pct,
        after_shoe_soft_pct=after_shoe_soft_pct,
        comparisons_dir=comparisons_dir,
    )

    summary = {
        "source_image": orig_path.relative_to(ROOT).as_posix(),
        "refined_image": refined_path.relative_to(ROOT).as_posix(),
        "original_dimensions": {"width": w, "height": h},
        "crop_bbox_in_original": crop_bbox,
        "refined_dimensions": {
            "width": refined_cropped_im.size[0],
            "height": refined_cropped_im.size[1],
        },
        "estimated_background_rgb": [round(float(c), 1) for c in bg_rgb],
        "before_metrics": before_metrics,
        "after_metrics": after_metrics,
        "shoe_opacity_improvement": {
            "before_soft_shoe_pixels_pct": before_shoe_soft_pct,
            "after_soft_shoe_pixels_pct": after_shoe_soft_pct,
        },
        "comparison_images": comparison_paths,
    }

    report_path = refined_dir / "refinement_metrics.json"
    report_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def _render_comparisons(
    before_im: Image.Image,
    after_im: Image.Image,
    before_metrics: dict[str, Any],
    after_metrics: dict[str, Any],
    before_shoe_soft_pct: float,
    after_shoe_soft_pct: float,
    comparisons_dir: Path,
) -> dict[str, str]:
    """Generate white, dark, and checkerboard before-vs-after comparison PNGs."""
    bw, bh = before_im.size
    aw, ah = after_im.size
    panel_w = max(bw, aw)
    panel_h = max(bh, ah)

    pad = 24
    gap = 28
    header_h = 62
    footer_h = 34
    canvas_w = pad * 2 + panel_w * 2 + gap
    canvas_h = header_h + panel_h + footer_h

    font_title = _load_font(13)
    font_small = _load_font(11)

    outputs: dict[str, str] = {}
    configs = {
        "white": (255, 255, 255, 255),
        "dark": (24, 33, 47, 255),
        "checkerboard": None,
    }

    for bg_name, bg_color in configs.items():
        canvas = Image.new("RGBA", (canvas_w, canvas_h), (248, 250, 252, 255))
        if bg_color is None:
            left_bg = create_checkerboard(panel_w, panel_h, square_size=16)
            right_bg = create_checkerboard(panel_w, panel_h, square_size=16)
        else:
            left_bg = Image.new("RGBA", (panel_w, panel_h), bg_color)
            right_bg = Image.new("RGBA", (panel_w, panel_h), bg_color)

        lx = pad
        rx = pad + panel_w + gap
        ty = header_h

        canvas.alpha_composite(left_bg, (lx, ty))
        canvas.alpha_composite(right_bg, (rx, ty))

        # Center both characters cleanly inside equal-sized comparison panels
        canvas.alpha_composite(before_im, (lx + (panel_w - bw) // 2, ty + (panel_h - bh) // 2))
        canvas.alpha_composite(after_im, (rx + (panel_w - aw) // 2, ty + (panel_h - ah) // 2))

        draw = ImageDraw.Draw(canvas)
        draw.text(
            (pad, 10),
            f"RAJU REFINEMENT ({bg_name.upper()} BG) | Before vs After",
            fill=(15, 23, 42, 255),
            font=font_title,
        )
        draw.text(
            (pad, 30),
            f"Halo alpha(1..179): {before_metrics['pixel_percentages']['semi_transparent_halo']}% -> "
            f"{after_metrics['pixel_percentages']['semi_transparent_halo']}% | "
            f"Soft shoe pixels: {before_shoe_soft_pct}% -> {after_shoe_soft_pct}%",
            fill=(71, 85, 105, 255),
            font=font_small,
        )

        draw.rectangle([lx, ty, lx + panel_w - 1, ty + panel_h - 1], outline=(148, 163, 184, 255), width=1)
        draw.rectangle([rx, ty, rx + panel_w - 1, ty + panel_h - 1], outline=(148, 163, 184, 255), width=1)
        draw.text((lx, ty + panel_h + 8), f"Before (rembg {bw}x{bh})", fill=(30, 41, 59, 255), font=font_small)
        draw.text((rx, ty + panel_h + 8), f"After (refined {aw}x{ah})", fill=(21, 128, 61, 255), font=font_small)

        out_path = comparisons_dir / f"raju_comparison_{bg_name}.png"
        canvas.save(out_path, format="PNG")
        outputs[bg_name] = out_path.relative_to(ROOT).as_posix()

    return outputs


if __name__ == "__main__":
    res = refine_raju_background()
    print(
        f"[OK] Refined Raju saved ({res['refined_dimensions']['width']}x{res['refined_dimensions']['height']}) | "
        f"Halo: {res['before_metrics']['pixel_percentages']['semi_transparent_halo']}% -> "
        f"{res['after_metrics']['pixel_percentages']['semi_transparent_halo']}% | "
        f"Soft shoes: {res['shoe_opacity_improvement']['before_soft_shoe_pixels_pct']}% -> "
        f"{res['shoe_opacity_improvement']['after_soft_shoe_pixels_pct']}%"
    )
