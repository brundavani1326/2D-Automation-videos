"""Custom character background removal (generalized + Raju-compatible)."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageOps
from rembg import new_session, remove
from scipy import ndimage

from storytoon.character_workspace import (
    DEFAULT_CUSTOM_ROOT,
    compute_file_sha256,
    manifest_path_for,
    read_manifest,
    resolve_workspace_path,
    validate_character_id,
    write_manifest_atomic,
)

ROOT = Path(__file__).resolve().parent.parent
CHARACTER_DIR = ROOT / "assets" / "characters" / "custom" / "raju"
SUPPORTED_IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp")

_REMBG_SESSIONS: dict[str, Any] = {}


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _safe_rel(path: Path, base: Path = ROOT) -> str:
    try:
        return path.resolve().relative_to(base.resolve()).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def get_rembg_session(model_name: str = "u2net") -> Any:
    """Return a cached CPU rembg ONNX session for the requested model."""
    if model_name not in _REMBG_SESSIONS:
        _REMBG_SESSIONS[model_name] = new_session(
            model_name,
            providers=["CPUExecutionProvider"],
        )
    return _REMBG_SESSIONS[model_name]


def has_meaningful_transparency(
    image: Image.Image,
    min_transparent_ratio: float = 0.02,
    alpha_threshold: int = 245,
) -> bool:
    """Detect whether an image already has a non-trivial transparent background."""
    if "A" not in image.getbands():
        return False
    alpha = np.array(image.getchannel("A"), dtype=np.uint8)
    if alpha.size == 0:
        return False
    transparent_ratio = float((alpha < alpha_threshold).mean())
    solid_ratio = float((alpha >= 180).mean())
    return transparent_ratio >= min_transparent_ratio and solid_ratio >= 0.01


def _summarize_alpha(rgba: Image.Image) -> dict[str, Any]:
    alpha = np.array(rgba.getchannel("A"), dtype=np.uint8)
    total = int(alpha.size)
    opaque = int((alpha >= 180).sum())
    semi = int(((alpha > 0) & (alpha < 180)).sum())
    transparent = int((alpha == 0).sum())
    return {
        "alpha_min": int(alpha.min()),
        "alpha_max": int(alpha.max()),
        "pixel_counts": {
            "total": total,
            "opaque_solid": opaque,
            "semi_transparent_halo": semi,
            "fully_transparent": transparent,
        },
        "pixel_percentages": {
            "opaque_solid": round(opaque / total * 100.0, 2),
            "semi_transparent_halo": round(semi / total * 100.0, 2),
            "fully_transparent": round(transparent / total * 100.0, 2),
        },
    }


def remove_solid_background_flood(
    image: Image.Image,
    *,
    bg_tolerance: float = 36.0,
    chroma_tolerance: float = 26.0,
    soft_edge_tolerance: float = 96.0,
    seed_points: list[tuple[int, int]] | list[list[int]] | None = None,
) -> tuple[Image.Image, dict[str, Any]]:
    """Remove a uniform border-connected solid backdrop while protecting enclosed light regions."""
    rgba = image.convert("RGBA")
    arr = np.array(rgba, dtype=np.uint8)
    rgb = arr[:, :, :3].astype(np.float32)
    h, w = rgb.shape[:2]

    border_pixels = np.concatenate(
        [
            rgb[0, :, :],
            rgb[-1, :, :],
            rgb[:, 0, :],
            rgb[:, -1, :],
        ],
        axis=0,
    )
    bg_rgb = np.median(border_pixels, axis=0)
    border_spread = float(np.percentile(np.linalg.norm(border_pixels - bg_rgb, axis=1), 90))
    if border_spread > 28.0:
        raise ValueError(
            f"Image border is non-uniform (90th percentile spread={border_spread:.1f}); solid flood fill unsafe."
        )

    dist = np.linalg.norm(rgb - bg_rgb, axis=2)
    chroma = rgb.max(axis=2) - rgb.min(axis=2)
    cand = (dist <= bg_tolerance) & (chroma <= chroma_tolerance)

    labeled, num_labels = ndimage.label(cand, structure=np.ones((3, 3), dtype=int))
    if num_labels == 0:
        raise ValueError("No uniform background pixels detected on image borders")

    border_labels = np.unique(
        np.concatenate(
            [
                labeled[0, :],
                labeled[-1, :],
                labeled[:, 0],
                labeled[:, -1],
            ]
        )
    )
    selected_labels = set(int(lbl) for lbl in border_labels if lbl > 0)
    seed_hits = 0
    if seed_points:
        for pt in seed_points:
            sx, sy = int(pt[0]), int(pt[1])
            if 0 <= sx < w and 0 <= sy < h:
                lbl = int(labeled[sy, sx])
                if lbl > 0:
                    selected_labels.add(lbl)
                    seed_hits += 1

    if not selected_labels:
        raise ValueError("Uniform background does not connect to image borders")

    bg_mask = np.isin(labeled, list(selected_labels))
    alpha = arr[:, :, 3].astype(np.float32)
    alpha[bg_mask] = 0.0

    # Gentle anti-aliased fringe decontamination (1-2px ring next to background)
    near_ring = ndimage.binary_dilation(bg_mask, iterations=2) & (~bg_mask)
    soft_pixels = near_ring & (dist < soft_edge_tolerance) & (chroma <= max(32.0, chroma_tolerance + 6.0))
    if soft_pixels.any():
        t = np.clip(
            (dist[soft_pixels] - bg_tolerance) / max(1.0, soft_edge_tolerance - bg_tolerance),
            0.12,
            1.0,
        )
        alpha[soft_pixels] = np.minimum(alpha[soft_pixels], np.round(t * 255.0))
        decontam = (rgb[soft_pixels] - (1.0 - t[:, None]) * bg_rgb[None, :]) / t[:, None]
        rgb[soft_pixels] = np.clip(decontam, 0.0, 255.0)

    out = np.empty_like(arr)
    out[:, :, :3] = np.clip(np.round(rgb), 0, 255).astype(np.uint8)
    out[:, :, 3] = np.clip(np.round(alpha), 0, 255).astype(np.uint8)
    return Image.fromarray(out, mode="RGBA"), {
        "detected_bg_rgb": [round(float(c), 1) for c in bg_rgb],
        "border_spread_p90": round(border_spread, 2),
        "bg_removed_ratio": round(float(bg_mask.mean()), 4),
        "seed_points_matched": seed_hits,
    }


def remove_background_image(
    input_path: Path | str,
    transparent_output_path: Path | str,
    cropped_output_path: Path | str | None = None,
    session: Any = None,
    model_name: str = "u2net",
    crop_margin: int = 0,
    preserve_existing_alpha: bool = True,
    method: str = "auto",
    flood_params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Remove background (or preserve valid alpha) for any character source image."""
    src_path = Path(input_path)
    if not src_path.is_file():
        raise FileNotFoundError(f"Source character image not found: {src_path}")

    trans_out = Path(transparent_output_path)
    crop_out = Path(cropped_output_path) if cropped_output_path else None

    with Image.open(src_path) as raw_img:
        transposed = ImageOps.exif_transpose(raw_img)
        original_mode = raw_img.mode
        already_transparent = (
            preserve_existing_alpha and has_meaningful_transparency(transposed)
        )
        rgba = transposed.convert("RGBA")

    orig_w, orig_h = rgba.size
    method_used = "existing_alpha"
    rembg_error: str | None = None
    flood_details: dict[str, Any] | None = None

    flood_kw = dict(flood_params or {})
    if already_transparent:
        result = rgba
    elif method == "border_flood":
        result, flood_details = remove_solid_background_flood(rgba, **flood_kw)
        method_used = "border_flood"
    elif method == "rembg":
        active_session = session if session is not None else get_rembg_session(model_name)
        result = remove(rgba, session=active_session).convert("RGBA")
        method_used = f"rembg:{model_name}"
    elif method == "auto":
        try:
            active_session = session if session is not None else get_rembg_session(model_name)
            result = remove(rgba, session=active_session).convert("RGBA")
            method_used = f"rembg:{model_name}"
        except Exception as exc:
            rembg_error = f"{type(exc).__name__}: {exc}"
            result, flood_details = remove_solid_background_flood(rgba, **flood_kw)
            method_used = "border_flood_solid_bg_fallback"
    else:
        raise ValueError(f"Unsupported background removal method: {method!r}")

    alpha = result.getchannel("A")
    bounds = alpha.getbbox()
    if bounds is None:
        raise ValueError("Character foreground could not be detected after background removal")
    if alpha.getextrema()[0] == 255:
        raise ValueError("Background was not removed: image remains 100% opaque")

    x0, y0, x1, y1 = bounds
    if crop_margin > 0:
        x0 = max(0, x0 - crop_margin)
        y0 = max(0, y0 - crop_margin)
        x1 = min(orig_w, x1 + crop_margin)
        y1 = min(orig_h, y1 + crop_margin)
    crop_box = (x0, y0, x1, y1)

    trans_out.parent.mkdir(parents=True, exist_ok=True)
    result.save(trans_out, format="PNG")

    cropped = result.crop(crop_box)
    if crop_out is not None:
        crop_out.parent.mkdir(parents=True, exist_ok=True)
        cropped.save(crop_out, format="PNG")

    return {
        "input_path": _safe_rel(src_path),
        "transparent_path": _safe_rel(trans_out),
        "cropped_path": _safe_rel(crop_out) if crop_out is not None else None,
        "original_mode": original_mode,
        "original_dimensions": {"width": orig_w, "height": orig_h},
        "cropped_dimensions": {"width": cropped.size[0], "height": cropped.size[1]},
        "crop_bbox": list(crop_box),
        "used_existing_alpha": bool(already_transparent),
        "method_used": method_used,
        "rembg_error": rembg_error,
        "flood_details": flood_details,
        "model_name": model_name if method_used.startswith("rembg") else None,
        "transparency_metrics": _summarize_alpha(result),
        "cropped_metrics": _summarize_alpha(cropped),
    }


def _find_source_for_workspace(character_dir: Path) -> Path:
    normalized = character_dir / "processed" / "normalized_source.png"
    if normalized.is_file():
        return normalized
    original_dir = character_dir / "original"
    if not original_dir.is_dir():
        raise FileNotFoundError(f"Original directory not found: {original_dir}")
    matches = sorted(
        file
        for file in original_dir.iterdir()
        if file.is_file() and file.suffix.lower() in SUPPORTED_IMAGE_EXTENSIONS
    )
    if not matches:
        raise FileNotFoundError(f"No character image found in {original_dir}")
    if len(matches) != 1:
        raise ValueError(f"Expected 1 character image in {original_dir}, found {len(matches)}")
    return matches[0]


def process_character_background(
    character_id: str,
    custom_root: Path = DEFAULT_CUSTOM_ROOT,
    source_path: Path | None = None,
    session: Any = None,
    model_name: str = "u2net",
    preserve_existing_alpha: bool = True,
    method: str = "auto",
    update_manifest: bool = True,
) -> dict[str, Any]:
    """Run background removal inside a character workspace without modifying the original."""
    clean_id = validate_character_id(character_id, allow_production_check=True)
    character_dir = resolve_workspace_path(clean_id, custom_root=custom_root)
    if not character_dir.is_dir():
        raise FileNotFoundError(f"Character workspace does not exist: {character_dir}")

    src_path = Path(source_path) if source_path is not None else _find_source_for_workspace(character_dir)
    processed_dir = resolve_workspace_path(clean_id, "processed", custom_root=custom_root)
    transparent_path = processed_dir / "character_transparent.png"
    cropped_path = processed_dir / "character_cropped.png"

    bg_params_file = character_dir / "metadata" / "background_params.json"
    flood_params = None
    if bg_params_file.is_file():
        import json as _json

        flood_params = _json.loads(bg_params_file.read_text(encoding="utf-8"))

    report = remove_background_image(
        input_path=src_path,
        transparent_output_path=transparent_path,
        cropped_output_path=cropped_path,
        session=session,
        model_name=model_name,
        preserve_existing_alpha=preserve_existing_alpha,
        method=method,
        flood_params=flood_params,
    )
    report["character_id"] = clean_id
    report["transparent_sha256"] = compute_file_sha256(transparent_path)
    report["cropped_sha256"] = compute_file_sha256(cropped_path)

    manifest_file = manifest_path_for(clean_id, custom_root=custom_root)
    if update_manifest and manifest_file.is_file():
        manifest = read_manifest(clean_id, custom_root=custom_root)
        processed_block = dict(manifest.get("processed", {}))
        processed_block["transparent_png"] = report["transparent_path"]
        processed_block["cropped_png"] = report["cropped_path"]
        processed_block["cropped_dimensions"] = report["cropped_dimensions"]
        processed_block["crop_bbox"] = report["crop_bbox"]
        manifest["processed"] = processed_block
        manifest["background_removal"] = {
            "completed_at": _now_iso(),
            "used_existing_alpha": report["used_existing_alpha"],
            "method_used": report["method_used"],
            "rembg_error": report["rembg_error"],
            "model_name": report["model_name"],
            "transparent_sha256": report["transparent_sha256"],
            "cropped_sha256": report["cropped_sha256"],
            "cropped_metrics": report["cropped_metrics"],
        }
        if manifest.get("lifecycle_status") in (None, "", "imported", "background_processed"):
            manifest["lifecycle_status"] = "background_processed"
        manifest["updated_at"] = _now_iso()
        write_manifest_atomic(clean_id, manifest, custom_root=custom_root)

    return report


def remove_background() -> None:
    """Backward-compatible entrypoint for legacy Raju processing."""
    original_dir = CHARACTER_DIR / "original"
    supported = set(SUPPORTED_IMAGE_EXTENSIONS)
    images = [
        file
        for file in original_dir.iterdir()
        if file.is_file() and file.suffix.lower() in supported
    ]
    if not images:
        raise FileNotFoundError("No character image found in original folder")
    if len(images) != 1:
        raise ValueError("Keep exactly one character image in original folder")

    source = images[0]
    processed_dir = CHARACTER_DIR / "processed"
    transparent_path = processed_dir / "raju_transparent.png"
    cropped_path = processed_dir / "raju_cropped.png"

    print(f"[INPUT] {source.name}")
    report = remove_background_image(
        input_path=source,
        transparent_output_path=transparent_path,
        cropped_output_path=cropped_path,
        preserve_existing_alpha=False,
    )
    print(f"[OK] Original dimensions: {tuple(report['original_dimensions'].values())}")
    print(f"[OK] Transparent image: {transparent_path}")
    print(f"[OK] Cropped image: {cropped_path}")
    print(f"[OK] Cropped dimensions: {tuple(report['cropped_dimensions'].values())}")
    print("[OK] Original image preserved")
    print("[SUCCESS] Background removal completed")


def main() -> None:
    parser = argparse.ArgumentParser(description="Remove background for a StoryToon custom character.")
    parser.add_argument("--character-id", help="Custom character ID in assets/characters/custom/<id>")
    parser.add_argument("--custom-root", type=Path, default=DEFAULT_CUSTOM_ROOT)
    parser.add_argument("--no-preserve-alpha", action="store_true", help="Force rembg even if PNG already has alpha")
    args = parser.parse_args()

    if not args.character_id:
        remove_background()
        return

    report = process_character_background(
        character_id=args.character_id,
        custom_root=args.custom_root,
        preserve_existing_alpha=not args.no_preserve_alpha,
    )
    print(f"[OK] Processed background for {report['character_id']}")
    print(f"[OK] Transparent: {report['transparent_path']}")
    print(f"[OK] Cropped: {report['cropped_path']} ({report['cropped_dimensions']['width']}x{report['cropped_dimensions']['height']})")


if __name__ == "__main__":
    main()
