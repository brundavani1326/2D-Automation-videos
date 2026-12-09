"""Generalized custom character image importer and initial manifest generator."""

from __future__ import annotations

import argparse
from datetime import datetime
import json
from pathlib import Path
import re
import shutil
import sys
from typing import Any

from PIL import Image, ImageOps, UnidentifiedImageError

from storytoon.character_workspace import (
    DEFAULT_CUSTOM_ROOT,
    compute_file_sha256,
    create_character_workspace,
    generate_character_id,
    resolve_workspace_path,
    validate_character_id,
    validate_character_name,
    write_manifest_atomic,
)

ROOT = Path(__file__).resolve().parent.parent

SUPPORTED_IMAGE_FORMATS: dict[str, str] = {
    ".png": "PNG",
    ".jpg": "JPEG",
    ".jpeg": "JPEG",
    ".webp": "WEBP",
}
DEFAULT_MAX_FILE_BYTES = 25 * 1024 * 1024  # 25 MiB
DEFAULT_MIN_DIMENSION = 64
DEFAULT_MAX_DIMENSION = 4096


def _sanitize_filename(original_name: str, fallback_stem: str) -> str:
    stem = re.sub(r"[^a-zA-Z0-9._-]+", "_", Path(original_name).stem).strip("._-")
    ext = Path(original_name).suffix.lower()
    if not stem:
        stem = fallback_stem
    return f"{stem}{ext}"


def _list_existing_ids(custom_root: Path) -> set[str]:
    if not custom_root.is_dir():
        return set()
    return {p.name for p in custom_root.iterdir() if p.is_dir()}


def validate_source_image(
    image_path: Path,
    max_file_bytes: int = DEFAULT_MAX_FILE_BYTES,
    min_dim: int = DEFAULT_MIN_DIMENSION,
    max_dim: int = DEFAULT_MAX_DIMENSION,
) -> dict[str, Any]:
    """Validate existence, extension, actual format, size, and pixel dimensions."""
    if not image_path.is_file():
        raise FileNotFoundError(f"Source image not found: {image_path}")

    ext = image_path.suffix.lower()
    if ext not in SUPPORTED_IMAGE_FORMATS:
        raise ValueError(
            f"Unsupported image extension '{ext}'. Supported: {', '.join(sorted(SUPPORTED_IMAGE_FORMATS))}"
        )

    size_bytes = image_path.stat().st_size
    if size_bytes <= 0:
        raise ValueError(f"Source image file is empty: {image_path}")
    if size_bytes > max_file_bytes:
        raise ValueError(
            f"Source image exceeds maximum allowed size ({size_bytes} > {max_file_bytes} bytes)."
        )

    try:
        with Image.open(image_path) as img:
            img.verify()
        with Image.open(image_path) as img:
            actual_format = (img.format or "").upper()
            width, height = img.size
            mode = img.mode
    except (UnidentifiedImageError, OSError, SyntaxError) as exc:
        raise ValueError(f"Unreadable or corrupted image '{image_path}': {exc}") from exc

    expected_format = SUPPORTED_IMAGE_FORMATS[ext]
    if actual_format != expected_format:
        raise ValueError(
            f"Image format mismatch for '{image_path.name}': extension expects {expected_format}, "
            f"actual file format is {actual_format or 'UNKNOWN'}."
        )

    if width < min_dim or height < min_dim:
        raise ValueError(
            f"Image dimensions {width}x{height} are smaller than minimum {min_dim}x{min_dim}."
        )
    if width > max_dim or height > max_dim:
        raise ValueError(
            f"Image dimensions {width}x{height} exceed maximum {max_dim}x{max_dim}."
        )

    return {
        "format": actual_format,
        "mode": mode,
        "dimensions": {"width": width, "height": height},
        "size_bytes": size_bytes,
    }


def _rel_or_posix(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def import_character(
    image_path: str | Path,
    name: str,
    character_id: str | None = None,
    description: str = "",
    source_attribution: str | None = None,
    licensing_status: str | None = None,
    en_voice: str | None = None,
    te_voice: str | None = None,
    custom_root: Path = DEFAULT_CUSTOM_ROOT,
    max_file_bytes: int = DEFAULT_MAX_FILE_BYTES,
) -> dict[str, Any]:
    """Import an external character image into an isolated custom workspace."""
    src_path = Path(image_path)
    img_info = validate_source_image(src_path, max_file_bytes=max_file_bytes)
    display_name = validate_character_name(name)

    existing_ids = _list_existing_ids(custom_root)
    if character_id is not None:
        resolved_id = validate_character_id(character_id)
        if resolved_id in existing_ids:
            raise FileExistsError(f"Duplicate character ID '{resolved_id}' already exists.")
    else:
        resolved_id = generate_character_id(display_name, existing_ids=existing_ids)

    create_character_workspace(resolved_id, custom_root=custom_root, allow_existing=False)

    # Preserve exact original image byte-for-byte inside original/
    safe_orig_name = _sanitize_filename(src_path.name, fallback_stem=resolved_id)
    dest_original = resolve_workspace_path(resolved_id, "original", safe_orig_name, custom_root=custom_root)
    shutil.copy2(src_path, dest_original)
    checksum = compute_file_sha256(dest_original)

    # Create normalized working PNG separately (EXIF-transposed RGBA/RGB PNG)
    dest_normalized = resolve_workspace_path(
        resolved_id, "processed", "normalized_source.png", custom_root=custom_root
    )
    with Image.open(dest_original) as orig_im:
        transposed = ImageOps.exif_transpose(orig_im)
        has_alpha = "A" in transposed.getbands()
        norm_im = transposed.convert("RGBA" if has_alpha else "RGB")
        norm_dims = {"width": norm_im.size[0], "height": norm_im.size[1]}
        norm_mode = norm_im.mode
        norm_im.save(dest_normalized, format="PNG")

    manifest: dict[str, Any] = {
        "character_id": resolved_id,
        "display_name": display_name,
        "character_name": display_name,
        "description": description.strip() or f"Custom imported character '{display_name}'.",
        "original_file": {
            "filename": safe_orig_name,
            "path": _rel_or_posix(dest_original),
            "format": img_info["format"],
            "mode": img_info["mode"],
            "size_bytes": img_info["size_bytes"],
            "dimensions": img_info["dimensions"],
        },
        "original_checksum_sha256": checksum,
        "normalized_image": {
            "path": _rel_or_posix(dest_normalized),
            "mode": norm_mode,
            "dimensions": norm_dims,
        },
        "dimensions": norm_dims,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "source_attribution": source_attribution,
        "licensing_status": licensing_status or "unspecified",
        "voice_preferences": {
            "en": en_voice,
            "te": te_voice,
        },
        "lifecycle_status": "imported",
        "preparation_status": "imported",
        "segmentation_status": "pending_review",
        "rigging_status": "not_ready",
        "validation_status": "source_validated",
        "registration_status": "unregistered",
        "production_registered": False,
    }

    write_manifest_atomic(resolved_id, manifest, custom_root=custom_root)
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="storytoon.character_importer",
        description="Import a custom character image into an isolated StoryToon workspace.",
    )
    parser.add_argument("--image", required=True, type=Path, help="Path to PNG/JPG/JPEG/WebP image.")
    parser.add_argument("--name", required=True, type=str, help="Display name for the character.")
    parser.add_argument("--id", dest="character_id", default=None, help="Optional safe character ID.")
    parser.add_argument("--description", default="", help="Optional character description.")
    parser.add_argument("--attribution", default=None, help="Optional source attribution.")
    parser.add_argument("--license", dest="licensing_status", default=None, help="Optional license note.")
    parser.add_argument("--en-voice", default=None, help="Optional English Edge-TTS voice preference.")
    parser.add_argument("--te-voice", default=None, help="Optional Telugu Edge-TTS voice preference.")
    args = parser.parse_args(argv)

    try:
        manifest = import_character(
            image_path=args.image,
            name=args.name,
            character_id=args.character_id,
            description=args.description,
            source_attribution=args.attribution,
            licensing_status=args.licensing_status,
            en_voice=args.en_voice,
            te_voice=args.te_voice,
        )
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(manifest, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
