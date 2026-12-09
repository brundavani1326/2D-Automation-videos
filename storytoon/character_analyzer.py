"""Character image analysis, coordinate grid, and transparency preview generator."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from storytoon.character_workspace import (
    DEFAULT_CUSTOM_ROOT,
    manifest_path_for,
    read_manifest,
    resolve_workspace_path,
    validate_character_id,
    write_manifest_atomic,
)

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CHARACTER_DIR = ROOT / "assets" / "characters" / "custom" / "raju"
SUPPORTED_EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp")


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _safe_rel(path: Path, base: Path = ROOT) -> str:
    try:
        return path.resolve().relative_to(base.resolve()).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def find_original_image(original_dir: Path) -> Path:
    """Locate the single source character image in `original_dir`."""
    if not original_dir.is_dir():
        raise FileNotFoundError(f"Original directory not found: {original_dir}")

    matches = sorted(
        path
        for path in original_dir.iterdir()
        if path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS
    )
    if not matches:
        raise FileNotFoundError(
            f"No supported character image ({', '.join(SUPPORTED_EXTENSIONS)}) found in {original_dir}"
        )
    if len(matches) > 1:
        raise ValueError(
            f"Expected exactly 1 source image in {original_dir}, found {len(matches)}: "
            + ", ".join(p.name for p in matches)
        )
    return matches[0]


def _load_font(size: int = 11) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    """Load a crisp readable font, falling back to Pillow's default font."""
    for candidate in ("arial.ttf", "consola.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(candidate, size=size)
        except OSError:
            continue
    return ImageFont.load_default()


def create_checkerboard(
    width: int,
    height: int,
    square_size: int = 16,
    color_a: tuple[int, int, int, int] = (232, 235, 240, 255),
    color_b: tuple[int, int, int, int] = (204, 209, 218, 255),
) -> Image.Image:
    """Create an RGBA checkerboard background image using vectorized NumPy tiling."""
    yy, xx = np.indices((height, width))
    pattern = ((xx // square_size) + (yy // square_size)) % 2
    canvas = np.empty((height, width, 4), dtype=np.uint8)
    canvas[pattern == 0] = color_a
    canvas[pattern == 1] = color_b
    return Image.fromarray(canvas, mode="RGBA")


def compute_alpha_metrics(image: Image.Image, solid_threshold: int = 180) -> dict[str, Any]:
    """Measure alpha channel distribution and bounding boxes for an RGBA image."""
    rgba = image.convert("RGBA")
    alpha = np.array(rgba.getchannel("A"), dtype=np.uint8)
    total_pixels = int(alpha.size)

    nonzero_bbox = rgba.getchannel("A").getbbox()
    solid_mask = alpha >= solid_threshold
    sy, sx = np.where(solid_mask)
    solid_bbox = (
        [int(sx.min()), int(sy.min()), int(sx.max()) + 1, int(sy.max()) + 1]
        if len(sy)
        else None
    )

    opaque_count = int((alpha >= solid_threshold).sum())
    semi_count = int(((alpha > 0) & (alpha < solid_threshold)).sum())
    transparent_count = int((alpha == 0).sum())

    return {
        "alpha_min": int(alpha.min()),
        "alpha_max": int(alpha.max()),
        "alpha_nonzero_bbox": list(nonzero_bbox) if nonzero_bbox else None,
        "solid_core_threshold": solid_threshold,
        "solid_core_bbox": solid_bbox,
        "pixel_counts": {
            "total": total_pixels,
            "opaque_solid": opaque_count,
            "semi_transparent_halo": semi_count,
            "fully_transparent": transparent_count,
        },
        "pixel_percentages": {
            "opaque_solid": round(opaque_count / total_pixels * 100.0, 2),
            "semi_transparent_halo": round(semi_count / total_pixels * 100.0, 2),
            "fully_transparent": round(transparent_count / total_pixels * 100.0, 2),
        },
    }


def _choose_grid_steps(width: int, height: int) -> tuple[int, int]:
    max_dim = max(width, height)
    if max_dim <= 450:
        return 50, 25
    if max_dim <= 950:
        return 100, 25
    return 200, 50


def render_coordinate_grid(
    cropped_rgba: Image.Image,
    original_size: tuple[int, int],
    crop_offset_bbox: list[int] | None,
    solid_bbox: list[int] | None,
    output_path: Path,
    major_step: int = 50,
    minor_step: int = 25,
    character_label: str = "RAJU",
) -> dict[str, Any]:
    """Render a 1:1 pixel-accurate coordinate grid preview with ruler margins."""
    w, h = cropped_rgba.size
    margin_left = 56
    margin_top = 68
    margin_right = 44
    margin_bottom = 44

    canvas_w = margin_left + w + margin_right
    canvas_h = margin_top + h + margin_bottom

    canvas = Image.new("RGBA", (canvas_w, canvas_h), (248, 250, 252, 255))
    checker = create_checkerboard(
        w,
        h,
        square_size=16,
        color_a=(244, 246, 249, 255),
        color_b=(230, 234, 240, 255),
    )
    canvas.alpha_composite(checker, (margin_left, margin_top))
    canvas.alpha_composite(cropped_rgba, (margin_left, margin_top))

    overlay = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    font_title = _load_font(13)
    font_axis = _load_font(10)

    title_prefix = character_label.strip().upper() or "CHARACTER"
    header_line1 = f"{title_prefix} COORDINATE GRID | {w}x{h} px (1:1 scale)"
    header_line2 = f"Orig: {original_size[0]}x{original_size[1]} px"
    if crop_offset_bbox:
        header_line2 += f" | Offset: ({crop_offset_bbox[0]}, {crop_offset_bbox[1]})"
    header_line2 += f" | Grid: {major_step}/{minor_step} px"
    draw.text((14, 8), header_line1, fill=(15, 23, 42, 255), font=font_title)
    draw.text((14, 24), header_line2, fill=(51, 65, 85, 255), font=font_axis)
    draw.text(
        (14, 37),
        "Viewer Left = Anatomical Right | Viewer Right = Anatomical Left",
        fill=(71, 85, 105, 255),
        font=font_axis,
    )

    for x in range(0, w + 1, minor_step):
        gx = margin_left + x
        is_major = x % major_step == 0
        color = (37, 99, 235, 115) if is_major else (148, 163, 184, 70)
        draw.line([(gx, margin_top), (gx, margin_top + h)], fill=color, width=1)
        if is_major:
            draw.line([(gx, margin_top - 6), (gx, margin_top)], fill=(30, 41, 59, 220), width=1)
            draw.line([(gx, margin_top + h), (gx, margin_top + h + 6)], fill=(30, 41, 59, 220), width=1)
            label = str(x)
            draw.text((gx - 8, margin_top - 20), label, fill=(30, 41, 59, 255), font=font_axis)
            draw.text((gx - 8, margin_top + h + 10), label, fill=(30, 41, 59, 255), font=font_axis)

    for y in range(0, h + 1, minor_step):
        gy = margin_top + y
        is_major = y % major_step == 0
        color = (37, 99, 235, 115) if is_major else (148, 163, 184, 70)
        draw.line([(margin_left, gy), (margin_left + w, gy)], fill=color, width=1)
        if is_major:
            draw.line([(margin_left - 6, gy), (margin_left, gy)], fill=(30, 41, 59, 220), width=1)
            draw.line([(margin_left + w, gy), (margin_left + w + 6, gy)], fill=(30, 41, 59, 220), width=1)
            label = f"{y:>3d}"
            draw.text((16, gy - 6), label, fill=(30, 41, 59, 255), font=font_axis)
            draw.text((margin_left + w + 10, gy - 6), str(y), fill=(30, 41, 59, 255), font=font_axis)

    draw.rectangle(
        [margin_left, margin_top, margin_left + w - 1, margin_top + h - 1],
        outline=(15, 23, 42, 220),
        width=1,
    )

    if solid_bbox:
        sx0, sy0, sx1, sy1 = solid_bbox
        draw.rectangle(
            [
                margin_left + sx0,
                margin_top + sy0,
                margin_left + sx1 - 1,
                margin_top + sy1 - 1,
            ],
            outline=(220, 38, 38, 190),
            width=1,
        )

    final = Image.alpha_composite(canvas, overlay)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    final.save(output_path, format="PNG")

    return {
        "preview_path": _safe_rel(output_path),
        "preview_dimensions": {"width": canvas_w, "height": canvas_h},
        "character_origin_in_grid": {"x": margin_left, "y": margin_top},
        "scale_factor": 1.0,
        "preserves_aspect_ratio": True,
        "major_step_px": major_step,
        "minor_step_px": minor_step,
    }


def render_transparency_preview(
    cropped_rgba: Image.Image,
    alpha_metrics: dict[str, Any],
    output_path: Path,
    character_label: str = "RAJU",
) -> dict[str, Any]:
    """Render a side-by-side transparency preview (checkerboard vs dark slate)."""
    w, h = cropped_rgba.size
    pad = 24
    gap = 24
    header_h = 56
    footer_h = 36

    canvas_w = max(460, pad * 2 + w * 2 + gap)
    canvas_h = header_h + h + footer_h

    canvas = Image.new("RGBA", (canvas_w, canvas_h), (248, 250, 252, 255))
    checker = create_checkerboard(w, h, square_size=16)
    dark_bg = Image.new("RGBA", (w, h), (30, 41, 59, 255))

    left_x = pad
    right_x = pad + w + gap
    top_y = header_h

    canvas.alpha_composite(checker, (left_x, top_y))
    canvas.alpha_composite(cropped_rgba, (left_x, top_y))

    canvas.alpha_composite(dark_bg, (right_x, top_y))
    canvas.alpha_composite(cropped_rgba, (right_x, top_y))

    draw = ImageDraw.Draw(canvas)
    font_title = _load_font(13)
    font_small = _load_font(11)

    pct = alpha_metrics["pixel_percentages"]
    title_prefix = character_label.strip().upper() or "CHARACTER"
    draw.text(
        (pad, 10),
        f"{title_prefix} TRANSPARENCY PREVIEW | Cropped RGBA: {w}x{h} px",
        fill=(15, 23, 42, 255),
        font=font_title,
    )
    draw.text(
        (pad, 30),
        f"Solid (alpha>=180): {pct['opaque_solid']}% | Soft halo (1..179): {pct['semi_transparent_halo']}% | "
        f"Transparent (0): {pct['fully_transparent']}%",
        fill=(71, 85, 105, 255),
        font=font_small,
    )

    draw.rectangle([left_x, top_y, left_x + w - 1, top_y + h - 1], outline=(100, 116, 139, 255), width=1)
    draw.rectangle([right_x, top_y, right_x + w - 1, top_y + h - 1], outline=(100, 116, 139, 255), width=1)

    draw.text((left_x, top_y + h + 10), "Checkerboard Transparency Check", fill=(30, 41, 59, 255), font=font_small)
    draw.text((right_x, top_y + h + 10), "Dark Background Edge/Halo Check", fill=(30, 41, 59, 255), font=font_small)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(output_path, format="PNG")
    return {
        "preview_path": _safe_rel(output_path),
        "preview_dimensions": {"width": canvas_w, "height": canvas_h},
    }


def evaluate_character_suitability(
    orig_size: tuple[int, int],
    crop_size: tuple[int, int],
    crop_metrics: dict[str, Any],
    trans_metrics: dict[str, Any],
) -> dict[str, Any]:
    """Assess image quality and basic rigging suitability without inventing joints."""
    cw, ch = crop_size
    ow, oh = orig_size
    pct = crop_metrics["pixel_percentages"]
    bbox = trans_metrics.get("alpha_nonzero_bbox")

    edge_clipped = False
    if bbox is not None:
        edge_clipped = bbox[0] == 0 or bbox[1] == 0 or bbox[2] >= ow or bbox[3] >= oh

    warnings: list[str] = []
    if cw < 64 or ch < 120:
        warnings.append(f"Low cropped foreground resolution ({cw}x{ch}); recommend >= 120 px height.")
    if pct["opaque_solid"] < 20.0:
        warnings.append(f"Sparse opaque core ({pct['opaque_solid']}%); check background removal quality.")
    if pct["semi_transparent_halo"] > 12.0:
        warnings.append(
            f"Noticeable semi-transparent halo ({pct['semi_transparent_halo']}% of cropped pixels); "
            "alpha cleanup recommended before segmentation."
        )
    if edge_clipped:
        warnings.append("Foreground touches source canvas border; verify head/feet are not clipped.")

    suitable = cw >= 48 and ch >= 64 and crop_metrics["solid_core_bbox"] is not None
    quality_tier = "ready_for_manual_segmentation" if suitable and not warnings else "needs_visual_review"
    return {
        "suitable_for_manual_rigging": suitable,
        "quality_tier": quality_tier,
        "edge_clipped": edge_clipped,
        "warnings": warnings,
        "rigging_readiness_note": (
            "Analysis measures image geometry and alpha cleanliness only. "
            "Body-part segmentation and joint placement require character-specific rigging."
        ),
    }


def _resolve_processed_pair(character_id: str, character_dir: Path) -> tuple[Path, Path]:
    processed_dir = character_dir / "processed"
    trans_candidates = [
        processed_dir / "character_transparent.png",
        processed_dir / f"{character_id}_transparent.png",
    ]
    crop_candidates = [
        processed_dir / "character_cropped.png",
        processed_dir / f"{character_id}_cropped.png",
    ]
    transparent_path = next((p for p in trans_candidates if p.is_file()), None)
    cropped_path = next((p for p in crop_candidates if p.is_file()), None)
    if transparent_path is None:
        raise FileNotFoundError(
            f"Transparent PNG missing in {processed_dir} (run background removal first)"
        )
    if cropped_path is None:
        raise FileNotFoundError(
            f"Cropped PNG missing in {processed_dir} (run background removal first)"
        )
    return transparent_path, cropped_path


def analyze_custom_character(
    character_id: str,
    custom_root: Path = DEFAULT_CUSTOM_ROOT,
    update_manifest: bool = True,
) -> dict[str, Any]:
    """Run generic alpha/dimension/grid analysis on any custom character workspace."""
    clean_id = validate_character_id(character_id, allow_production_check=True)
    character_dir = resolve_workspace_path(clean_id, custom_root=custom_root)
    if not character_dir.is_dir():
        raise FileNotFoundError(f"Character workspace does not exist: {character_dir}")

    manifest_file = manifest_path_for(clean_id, custom_root=custom_root)
    manifest = read_manifest(clean_id, custom_root=custom_root) if manifest_file.is_file() else {}
    character_name = (
        manifest.get("display_name")
        or manifest.get("character_name")
        or manifest.get("name")
        or clean_id.replace("_", " ").title()
    )

    original_path = find_original_image(character_dir / "original")
    transparent_path, cropped_path = _resolve_processed_pair(clean_id, character_dir)
    previews_dir = character_dir / "previews"
    previews_dir.mkdir(parents=True, exist_ok=True)

    with Image.open(original_path) as orig_img:
        orig_format = orig_img.format
        orig_mode = orig_img.mode
        orig_size = orig_img.size

    with Image.open(transparent_path) as trans_img:
        trans_rgba = trans_img.convert("RGBA")
        trans_size = trans_rgba.size
        trans_metrics = compute_alpha_metrics(trans_rgba)

    with Image.open(cropped_path) as crop_img:
        crop_rgba = crop_img.convert("RGBA")
        crop_size = crop_rgba.size
        crop_metrics = compute_alpha_metrics(crop_rgba)

    major_step, minor_step = _choose_grid_steps(crop_size[0], crop_size[1])
    grid_path = previews_dir / "coordinate_grid.png"
    grid_meta = render_coordinate_grid(
        cropped_rgba=crop_rgba,
        original_size=orig_size,
        crop_offset_bbox=trans_metrics["alpha_nonzero_bbox"],
        solid_bbox=crop_metrics["solid_core_bbox"],
        output_path=grid_path,
        major_step=major_step,
        minor_step=minor_step,
        character_label=clean_id,
    )

    trans_preview_path = previews_dir / "transparency_preview.png"
    trans_preview_meta = render_transparency_preview(
        cropped_rgba=crop_rgba,
        alpha_metrics=crop_metrics,
        output_path=trans_preview_path,
        character_label=clean_id,
    )

    solid_bbox = crop_metrics["solid_core_bbox"]
    solid_dims = (
        {"width": solid_bbox[2] - solid_bbox[0], "height": solid_bbox[3] - solid_bbox[1]}
        if solid_bbox
        else None
    )
    suitability = evaluate_character_suitability(orig_size, crop_size, crop_metrics, trans_metrics)

    report = {
        "character_id": clean_id,
        "character_name": character_name,
        "analyzed_at": _now_iso(),
        "source_image": {
            "path": _safe_rel(original_path),
            "format": orig_format,
            "mode": orig_mode,
            "dimensions": {"width": orig_size[0], "height": orig_size[1]},
            "aspect_ratio": round(orig_size[0] / orig_size[1], 4),
        },
        "transparent_image": {
            "path": _safe_rel(transparent_path),
            "mode": "RGBA",
            "dimensions": {"width": trans_size[0], "height": trans_size[1]},
            "metrics": trans_metrics,
        },
        "cropped_image": {
            "path": _safe_rel(cropped_path),
            "mode": "RGBA",
            "dimensions": {"width": crop_size[0], "height": crop_size[1]},
            "aspect_ratio": round(crop_size[0] / crop_size[1], 4),
            "crop_bbox_in_original": trans_metrics["alpha_nonzero_bbox"],
            "solid_core_dimensions": solid_dims,
            "metrics": crop_metrics,
        },
        "previews": {
            "coordinate_grid": grid_meta,
            "transparency_preview": trans_preview_meta,
        },
        "suitability": suitability,
        "orientation_convention": {
            "viewer_left_corresponds_to": "character_anatomical_right",
            "viewer_right_corresponds_to": "character_anatomical_left",
            "note": (
                "Existing StoryToon SVG rigs use viewer-relative IDs (left_arm on viewer left, "
                "right_arm on viewer right). Explicit mapping is required before rigging."
            ),
        },
    }

    report_path = previews_dir / "character_analysis.json"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    if update_manifest and manifest_file.is_file():
        manifest["analysis"] = {
            "report_path": _safe_rel(report_path),
            "coordinate_grid": grid_meta["preview_path"],
            "transparency_preview": trans_preview_meta["preview_path"],
            "cropped_dimensions": report["cropped_image"]["dimensions"],
            "solid_core_dimensions": solid_dims,
            "suitability": suitability,
            "analyzed_at": report["analyzed_at"],
        }
        if manifest.get("lifecycle_status") in (None, "", "imported", "background_processed", "analyzed"):
            manifest["lifecycle_status"] = "analyzed"
        manifest["updated_at"] = _now_iso()
        write_manifest_atomic(clean_id, manifest, custom_root=custom_root)

    return report


def analyze_character(character_dir: Path = DEFAULT_CHARACTER_DIR) -> dict[str, Any]:
    """Run full Raju character image analysis and generate previews + JSON report."""
    original_path = find_original_image(character_dir / "original")
    transparent_path = character_dir / "processed" / "raju_transparent.png"
    cropped_path = character_dir / "processed" / "raju_cropped.png"
    previews_dir = character_dir / "previews"
    previews_dir.mkdir(parents=True, exist_ok=True)

    if not transparent_path.is_file():
        raise FileNotFoundError(f"Transparent PNG missing: {transparent_path}")
    if not cropped_path.is_file():
        raise FileNotFoundError(f"Cropped PNG missing: {cropped_path}")

    with Image.open(original_path) as orig_img:
        orig_format = orig_img.format
        orig_mode = orig_img.mode
        orig_size = orig_img.size

    with Image.open(transparent_path) as trans_img:
        trans_rgba = trans_img.convert("RGBA")
        trans_size = trans_rgba.size
        trans_metrics = compute_alpha_metrics(trans_rgba)

    with Image.open(cropped_path) as crop_img:
        crop_rgba = crop_img.convert("RGBA")
        crop_size = crop_rgba.size
        crop_metrics = compute_alpha_metrics(crop_rgba)

    grid_path = previews_dir / "raju_coordinate_grid.png"
    grid_meta = render_coordinate_grid(
        cropped_rgba=crop_rgba,
        original_size=orig_size,
        crop_offset_bbox=trans_metrics["alpha_nonzero_bbox"],
        solid_bbox=crop_metrics["solid_core_bbox"],
        output_path=grid_path,
    )

    trans_preview_path = previews_dir / "raju_transparency_preview.png"
    trans_preview_meta = render_transparency_preview(
        cropped_rgba=crop_rgba,
        alpha_metrics=crop_metrics,
        output_path=trans_preview_path,
    )

    orig_ratio = round(orig_size[0] / orig_size[1], 4)
    crop_ratio = round(crop_size[0] / crop_size[1], 4)

    solid_bbox = crop_metrics["solid_core_bbox"]
    solid_dims = (
        {"width": solid_bbox[2] - solid_bbox[0], "height": solid_bbox[3] - solid_bbox[1]}
        if solid_bbox
        else None
    )

    observations = [
        "Character is in a clean front-facing A-pose with arms angled away from torso and legs separated.",
        "Full body from hair crown to shoe soles is visible without edge clipping.",
    ]
    if crop_metrics["pixel_percentages"]["semi_transparent_halo"] > 5.0:
        observations.append(
            f"rembg left a soft semi-transparent drop-shadow/halo ({crop_metrics['pixel_percentages']['semi_transparent_halo']}% "
            f"of cropped pixels with alpha 1..179); solid character core spans {solid_bbox}."
        )

    crop_arr = np.array(crop_rgba)
    shoe_region_alpha = crop_arr[max(0, crop_size[1] - 66):, :, 3]
    shoe_nonzero = shoe_region_alpha[shoe_region_alpha > 0]
    if len(shoe_nonzero) and float((shoe_nonzero < 220).mean()) > 0.25:
        pct_soft_shoe = round(float((shoe_nonzero < 220).mean()) * 100.0, 1)
        observations.append(
            f"White shoes show partial alpha transparency ({pct_soft_shoe}% of non-zero shoe pixels have alpha < 220) "
            "due to white-on-white background removal; alpha matte cleanup is recommended before final compositing."
        )

    report = {
        "character_id": "raju",
        "character_name": "Raju",
        "source_image": {
            "path": _safe_rel(original_path),
            "format": orig_format,
            "mode": orig_mode,
            "dimensions": {"width": orig_size[0], "height": orig_size[1]},
            "aspect_ratio": orig_ratio,
        },
        "transparent_image": {
            "path": _safe_rel(transparent_path),
            "mode": "RGBA",
            "dimensions": {"width": trans_size[0], "height": trans_size[1]},
            "metrics": trans_metrics,
        },
        "cropped_image": {
            "path": _safe_rel(cropped_path),
            "mode": "RGBA",
            "dimensions": {"width": crop_size[0], "height": crop_size[1]},
            "aspect_ratio": crop_ratio,
            "crop_bbox_in_original": trans_metrics["alpha_nonzero_bbox"],
            "solid_core_dimensions": solid_dims,
            "metrics": crop_metrics,
        },
        "previews": {
            "coordinate_grid": grid_meta,
            "transparency_preview": trans_preview_meta,
        },
        "orientation_convention": {
            "pose": "front_facing_a_pose",
            "viewer_left_corresponds_to": "character_anatomical_right",
            "viewer_right_corresponds_to": "character_anatomical_left",
            "note": (
                "Anatomical left/right are from Raju's perspective facing the viewer. "
                "Existing StoryToon SVG rigs (leo/maya/pip/professor_oakley) use viewer-relative "
                "group IDs (left_arm on viewer left, right_arm on viewer right), so conversion "
                "must map side names explicitly before production rigging."
            ),
        },
        "observations": observations,
    }

    report_path = previews_dir / "character_analysis.json"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Analyze a StoryToon custom character workspace.")
    parser.add_argument("--character-id", help="Custom character ID in assets/characters/custom/<id>")
    parser.add_argument("--custom-root", type=Path, default=DEFAULT_CUSTOM_ROOT)
    args = parser.parse_args()

    if not args.character_id:
        report = analyze_character()
        print(
            json.dumps(
                {
                    "original": report["source_image"]["dimensions"],
                    "cropped": report["cropped_image"]["dimensions"],
                    "solid_core": report["cropped_image"]["solid_core_dimensions"],
                    "grid": report["previews"]["coordinate_grid"]["preview_path"],
                    "transparency_preview": report["previews"]["transparency_preview"]["preview_path"],
                },
                indent=2,
            )
        )
        return

    report = analyze_custom_character(args.character_id, custom_root=args.custom_root)
    print(
        json.dumps(
            {
                "character_id": report["character_id"],
                "cropped": report["cropped_image"]["dimensions"],
                "suitability": report["suitability"],
                "grid": report["previews"]["coordinate_grid"]["preview_path"],
                "transparency_preview": report["previews"]["transparency_preview"]["preview_path"],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
