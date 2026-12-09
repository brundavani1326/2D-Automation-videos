"""Reusable polygon & raster-mask body part extraction for StoryToon custom characters."""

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
    compute_file_sha256,
    manifest_path_for,
    read_manifest,
    resolve_workspace_path,
    validate_character_id,
    write_manifest_atomic,
)
from storytoon.segmentation_schema import (
    REQUIRED_HUMANOID_PARTS,
    SegmentationValidationError,
    validate_segmentation_metadata,
)

ROOT = Path(__file__).resolve().parent.parent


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


def _rasterize_part_mask(
    part_info: dict[str, Any],
    width: int,
    height: int,
    base_root: Path,
) -> tuple[np.ndarray, str]:
    """Build a uint8 [0..255] alpha multiplier mask from raster mask or polygon(s)."""
    raster_ref = part_info.get("raster_mask_path")
    if raster_ref:
        mask_path = _resolve_input(raster_ref, base_root)
        if not mask_path.is_file():
            raise FileNotFoundError(f"Raster mask file missing for {part_info['part_id']}: {mask_path}")
        with Image.open(mask_path) as m_img:
            if m_img.size != (width, height):
                m_img = m_img.resize((width, height), Image.Resampling.NEAREST)
            if "A" in m_img.getbands():
                mask_arr = np.array(m_img.getchannel("A"), dtype=np.uint8)
            else:
                mask_arr = np.array(m_img.convert("L"), dtype=np.uint8)
        return mask_arr, "raster_mask"

    polys: list[list[list[float]]] = []
    if "polygon" in part_info:
        polys.append(part_info["polygon"])
    if "polygons" in part_info:
        polys.extend(part_info["polygons"])

    if polys:
        mask_img = Image.new("L", (width, height), 0)
        draw = ImageDraw.Draw(mask_img)
        for poly in polys:
            pts = [(float(pt[0]), float(pt[1])) for pt in poly]
            draw.polygon(pts, fill=255)
        return np.array(mask_img, dtype=np.uint8), "polygon"

    crop_bbox = part_info.get("crop_bbox")
    if crop_bbox:
        x0, y0, x1, y1 = [int(round(v)) for v in crop_bbox]
        mask_arr = np.zeros((height, width), dtype=np.uint8)
        mask_arr[max(0, y0) : min(height, y1), max(0, x0) : min(width, x1)] = 255
        return mask_arr, "bbox_fallback"

    raise SegmentationValidationError(
        f"Part {part_info['part_id']!r} lacks polygon, raster_mask_path, or crop_bbox"
    )


def _render_parts_contact_sheet(
    extracted_parts: dict[str, dict[str, Any]],
    output_path: Path,
    character_id: str,
    base_root: Path = ROOT,
) -> Path:
    items = sorted(
        extracted_parts.values(),
        key=lambda p: (int(p.get("layer_order", 0)), p["part_id"]),
    )
    cols = 4
    rows = max(1, (len(items) + cols - 1) // cols)
    cell_w, cell_h = 180, 190
    pad, gap, header_h, lbl_h = 16, 12, 46, 34
    sheet_w = pad * 2 + cols * cell_w + (cols - 1) * gap
    sheet_h = header_h + rows * (cell_h + lbl_h + gap) + pad

    canvas = Image.new("RGBA", (sheet_w, sheet_h), (248, 250, 252, 255))
    draw = ImageDraw.Draw(canvas)
    font_title = _load_font(13)
    font_sm = _load_font(10)

    draw.text(
        (pad, 12),
        f"{character_id.upper()} EXTRACTED BODY PARTS ({len(items)} parts)",
        fill=(15, 23, 42, 255),
        font=font_title,
    )
    draw.text(
        (pad, 28),
        "Tightly cropped RGBA PNGs with preserved alpha and explicit crop offsets",
        fill=(71, 85, 105, 255),
        font=font_sm,
    )

    for idx, info in enumerate(items):
        r, c = divmod(idx, cols)
        x = pad + c * (cell_w + gap)
        y = header_h + r * (cell_h + lbl_h + gap)
        checker = create_checkerboard(cell_w, cell_h, square_size=12)
        canvas.alpha_composite(checker, (x, y))

        part_file = _resolve_input(info["file"], base_root)
        with Image.open(part_file) as pim:
            p_rgba = pim.convert("RGBA")
            pw, ph = p_rgba.size
            scale = min((cell_w - 16) / max(1, pw), (cell_h - 16) / max(1, ph), 1.5)
            nw, nh = max(1, int(round(pw * scale))), max(1, int(round(ph * scale)))
            resized = p_rgba.resize((nw, nh), Image.Resampling.LANCZOS)
            canvas.alpha_composite(resized, (x + (cell_w - nw) // 2, y + (cell_h - nh) // 2))

        draw.rectangle([x, y, x + cell_w - 1, y + cell_h - 1], outline=(148, 163, 184, 255), width=1)
        dims = info["dimensions"]
        draw.text((x + 2, y + cell_h + 4), f"{info['part_id']} (z={info['layer_order']})", fill=(15, 23, 42, 255), font=font_sm)
        draw.text((x + 2, y + cell_h + 17), f"{dims['width']}x{dims['height']} | {info['mask_type']}", fill=(71, 85, 105, 255), font=font_sm)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(output_path, format="PNG")
    return output_path


def _render_annotated_segmentation(
    src_rgba: Image.Image,
    seg_meta: dict[str, Any],
    output_path: Path,
) -> Path:
    w, h = src_rgba.size
    header_h = 44
    canvas = Image.new("RGBA", (max(420, w + 32), header_h + h + 16), (248, 250, 252, 255))
    ox = (canvas.size[0] - w) // 2
    oy = header_h
    canvas.alpha_composite(create_checkerboard(w, h, square_size=16), (ox, oy))
    canvas.alpha_composite(src_rgba, (ox, oy))

    overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    font_title = _load_font(12)
    font_sm = _load_font(10)

    cid = seg_meta["character_id"].upper()
    draw.text((12, 10), f"{cid} SEGMENTATION OVERLAY", fill=(15, 23, 42, 255), font=font_title)
    draw.text((12, 26), f"Image: {w}x{h} | Reviewed: {seg_meta['review_status'].get('manually_reviewed')}", fill=(71, 85, 105, 255), font=font_sm)

    palette = [
        (37, 99, 235), (22, 163, 74), (234, 88, 12), (147, 51, 234),
        (13, 148, 136), (219, 39, 119), (245, 158, 11), (14, 165, 233),
    ]
    for idx, (pid, pinfo) in enumerate(sorted(seg_meta["body_parts"].items())):
        col = palette[idx % len(palette)]
        polys = []
        if "polygon" in pinfo:
            polys.append(pinfo["polygon"])
        if "polygons" in pinfo:
            polys.extend(pinfo["polygons"])
        for poly in polys:
            pts = [(ox + float(pt[0]), oy + float(pt[1])) for pt in poly]
            draw.polygon(pts, outline=(*col, 230), fill=(*col, 45))
        bbox = pinfo.get("crop_bbox")
        if bbox:
            draw.text((ox + bbox[0] + 2, oy + bbox[1] + 2), pid, fill=(*col, 255), font=font_sm)

    final = Image.alpha_composite(canvas, overlay)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    final.save(output_path, format="PNG")
    return output_path


def extract_body_parts(
    character_id: str,
    source_image_path: Path | str,
    segmentation_metadata: dict[str, Any] | Path | str,
    *,
    custom_root: Path = DEFAULT_CUSTOM_ROOT,
    base_root: Path = ROOT,
    require_all_required_parts: bool = False,
    require_reviewed: bool = False,
    update_manifest: bool = True,
) -> dict[str, Any]:
    """Extract tightly cropped transparent PNG body parts from reviewed segmentation."""
    clean_id = validate_character_id(character_id, allow_production_check=True)
    src_path = Path(source_image_path)
    if not src_path.is_file():
        raise FileNotFoundError(f"Source transparent image not found: {src_path}")

    if isinstance(segmentation_metadata, (str, Path)):
        seg_data = json.loads(Path(segmentation_metadata).read_text(encoding="utf-8"))
    else:
        seg_data = dict(segmentation_metadata)

    if seg_data.get("character_id") != clean_id:
        raise SegmentationValidationError(
            f"Segmentation character_id {seg_data.get('character_id')!r} != {clean_id!r}"
        )

    validate_segmentation_metadata(
        seg_data,
        check_asset_files=False,
        base_root=base_root,
        require_all_required_parts=require_all_required_parts,
        require_reviewed=require_reviewed,
        raise_on_error=True,
    )

    ws = resolve_workspace_path(clean_id, custom_root=custom_root)
    parts_dir = ws / "parts"
    previews_dir = ws / "previews"
    metadata_dir = ws / "metadata"
    parts_dir.mkdir(parents=True, exist_ok=True)
    previews_dir.mkdir(parents=True, exist_ok=True)
    metadata_dir.mkdir(parents=True, exist_ok=True)

    with Image.open(src_path) as im:
        src_rgba = im.convert("RGBA")
        width, height = src_rgba.size

    if (width, height) != (seg_data["image_width"], seg_data["image_height"]):
        raise SegmentationValidationError(
            f"Source image dimensions {width}x{height} do not match segmentation "
            f"{seg_data['image_width']}x{seg_data['image_height']}"
        )

    src_arr = np.array(src_rgba, dtype=np.uint8)
    extracted: dict[str, Any] = {}
    empty_parts: list[str] = []

    for part_id, part_info in sorted(
        seg_data["body_parts"].items(),
        key=lambda kv: (int(kv[1].get("layer_order", 0)), kv[0]),
    ):
        mask_arr, mask_type = _rasterize_part_mask(part_info, width, height, base_root)
        combined_alpha = np.round(
            src_arr[:, :, 3].astype(np.float32) * (mask_arr.astype(np.float32) / 255.0)
        ).astype(np.uint8)
        ys, xs = np.where(combined_alpha > 0)
        if not len(ys):
            empty_parts.append(part_id)
            continue

        x0, y0, x1, y1 = int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1
        cropped_arr = src_arr[y0:y1, x0:x1].copy()
        cropped_arr[:, :, 3] = combined_alpha[y0:y1, x0:x1]

        out_png = parts_dir / f"{part_id}.png"
        Image.fromarray(cropped_arr, mode="RGBA").save(out_png, format="PNG")

        rel_file = _safe_rel(out_png, base_root)
        extracted[part_id] = {
            "part_id": part_id,
            "file": rel_file,
            "mask_type": mask_type,
            "crop_bbox": [x0, y0, x1, y1],
            "crop_offset": {"x": x0, "y": y0},
            "dimensions": {"width": x1 - x0, "height": y1 - y0},
            "anatomical_side": part_info["anatomical_side"],
            "viewer_side": part_info["viewer_side"],
            "parent": part_info.get("parent"),
            "layer_order": int(part_info.get("layer_order", 0)),
            "reconstructed_regions": list(part_info.get("reconstructed_regions", [])),
            "pixel_count": int((combined_alpha[y0:y1, x0:x1] > 0).sum()),
            "sha256": compute_file_sha256(out_png),
        }

    missing_required = [
        req for req in REQUIRED_HUMANOID_PARTS if req not in extracted
    ]
    if require_all_required_parts and missing_required:
        raise SegmentationValidationError(
            "Required body parts missing after extraction: " + ", ".join(missing_required)
        )

    contact_sheet = _render_parts_contact_sheet(
        extracted,
        previews_dir / "parts_contact_sheet.png",
        clean_id,
        base_root=base_root,
    )
    annotated = _render_annotated_segmentation(
        src_rgba,
        seg_data,
        previews_dir / "segmentation_annotated.png",
    )

    output_summary: dict[str, Any] = {
        "character_id": clean_id,
        "generated_at": _now_iso(),
        "source_image_path": _safe_rel(src_path, base_root),
        "source_image_dimensions": {"width": width, "height": height},
        "layer_order": list(seg_data.get("layer_order", list(extracted.keys()))),
        "parent_child_relationships": dict(seg_data.get("parent_child_relationships", {})),
        "parts": extracted,
        "missing_required_parts": missing_required,
        "empty_mask_parts": empty_parts,
        "reconstructed_regions": {
            pid: info["reconstructed_regions"]
            for pid, info in extracted.items()
            if info["reconstructed_regions"]
        },
        "previews": {
            "parts_contact_sheet": _safe_rel(contact_sheet, base_root),
            "segmentation_annotated": _safe_rel(annotated, base_root),
        },
    }

    extracted_json_path = metadata_dir / "extracted_parts.json"
    extracted_json_path.write_text(json.dumps(output_summary, indent=2), encoding="utf-8")
    output_summary["metadata_path"] = _safe_rel(extracted_json_path, base_root)

    manifest_file = manifest_path_for(clean_id, custom_root=custom_root)
    if update_manifest and manifest_file.is_file():
        manifest = read_manifest(clean_id, custom_root=custom_root)
        manifest["extracted_parts_count"] = len(extracted)
        manifest["missing_required_parts"] = missing_required
        manifest["extracted_parts_path"] = output_summary["metadata_path"]
        manifest["updated_at"] = _now_iso()
        write_manifest_atomic(clean_id, manifest, custom_root=custom_root)

    return output_summary

