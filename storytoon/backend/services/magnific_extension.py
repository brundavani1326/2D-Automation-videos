"""Clean future-ready Magnific AI image import & registration extension interface (Phase 10A).

NOTE: No live Magnific AI HTTP client or image-generation endpoint is implemented or claimed.
This adapter validates local pre-generated / artist-imported artwork placed under `assets/`
and registers it into SQLite strictly as `pending_review` (never auto-approved).
"""

from __future__ import annotations

import base64
import binascii
import io
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT, compute_sha256, validate_relative_asset_path
from storytoon.asset_repository import AssetRepository
from storytoon.backend.schemas import MagnificAssetBundleRequest, MagnificUploadRequest
from storytoon.background_animation import build_default_raster_metadata

SUPPORTED_MAGNIFIC_IMAGE_EXTENSIONS: frozenset[str] = frozenset({".png", ".jpg", ".jpeg", ".webp", ".svg"})
MAX_MAGNIFIC_UPLOAD_BYTES: int = 12 * 1024 * 1024


@dataclass(frozen=True)
class MagnificExtensionStatus:
    live_image_generation_implemented: bool = False
    external_api_endpoints_configured: bool = False
    import_interface_ready: bool = True
    supported_asset_kinds: tuple[str, ...] = ("background", "character", "prop")
    supported_extensions: tuple[str, ...] = tuple(sorted(SUPPORTED_MAGNIFIC_IMAGE_EXTENSIONS))
    default_approval_status: str = "pending_review"


class MagnificRegistryAdapter:
    """Validates and registers local artist-imported Magnific AI artwork into SQLite without auto-approval."""

    def __init__(self, *, db_path: Path | str = DEFAULT_DB_PATH, base_root: Path = ROOT) -> None:
        self.db_path = Path(db_path)
        self.base_root = Path(base_root).resolve()
        self.repo = AssetRepository(db_path=self.db_path, base_root=self.base_root)

    @staticmethod
    def capabilities() -> dict[str, Any]:
        st = MagnificExtensionStatus()
        return {
            "live_image_generation_implemented": st.live_image_generation_implemented,
            "external_api_endpoints_configured": st.external_api_endpoints_configured,
            "import_interface_ready": st.import_interface_ready,
            "supported_asset_kinds": list(st.supported_asset_kinds),
            "supported_extensions": list(st.supported_extensions),
            "default_approval_status": st.default_approval_status,
            "note": (
                "Prepared extension interface only: accepts locally imported image/SVG files under assets/ "
                "and registers them as pending_review. Does not invoke external Magnific APIs."
            ),
        }

    def validate_bundle_manifest(self, req: MagnificAssetBundleRequest) -> dict[str, Any]:
        norm = validate_relative_asset_path(req.relative_asset_path)
        assert norm is not None
        if not norm.startswith("assets/"):
            raise ValueError("Magnific imported assets must live under 'assets/'.")
        if norm.split("/")[-1].startswith("."):
            raise ValueError("Hidden dotfiles are not allowed.")
        ext = Path(norm).suffix.lower()
        if ext not in SUPPORTED_MAGNIFIC_IMAGE_EXTENSIONS:
            raise ValueError(f"Unsupported image extension {ext!r}; allowed: {sorted(SUPPORTED_MAGNIFIC_IMAGE_EXTENSIONS)}")

        abs_file = (self.base_root / norm).resolve()
        if not abs_file.is_relative_to((self.base_root / "assets").resolve()):
            raise ValueError("Resolved asset path escapes 'assets/' root.")
        file_exists = abs_file.is_file()
        checksum = compute_sha256(abs_file) if file_exists else None
        if req.asset_kind == "background" and (req.width < 1920 or req.height < 1080):
            raise ValueError("Background assets must be at least 1920x1080 resolution.")

        return {
            "valid_manifest": True,
            "file_exists_on_disk": file_exists,
            "ready_to_register": file_exists,
            "relative_asset_path": norm,
            "checksum_sha256": checksum,
            "target_approval_status": "pending_review",
            "live_image_generation_implemented": False,
        }

    def register_imported_bundle(self, req: MagnificAssetBundleRequest) -> dict[str, Any]:
        chk = self.validate_bundle_manifest(req)
        if not chk["file_exists_on_disk"]:
            raise FileNotFoundError(
                f"Prepared artwork file not found at {chk['relative_asset_path']}. "
                "Place exported Magnific artwork under assets/ before registration."
            )
        norm = chk["relative_asset_path"]
        # Register strictly as pending_review (NEVER auto-approved!)
        if req.asset_kind == "background":
            meta_payload = build_default_raster_metadata(
                background_id=req.asset_id,
                display_name=req.display_name,
                theme_id=req.theme_id,
                location_type=req.location_type,
                source_rel_path=norm,
                img_width=req.width,
                img_height=req.height,
                ground_alignment_y=req.ground_alignment_y,
                scene_description=req.scene_description or req.source_prompt_notes,
                source_attribution="magnific_ai_imported",
                approval_status="pending_review",
                version=1,
            )
            meta_dest = (
                self.base_root
                / "assets"
                / "themes"
                / "panchatantra"
                / "magnific_imports"
                / "backgrounds"
                / f"{req.asset_id}.metadata.json"
            )
            meta_dest.parent.mkdir(parents=True, exist_ok=True)
            meta_dest.write_text(json.dumps(meta_payload, indent=2), encoding="utf-8")

            rec = self.repo.register_background(
                background_id=req.asset_id,
                theme_id=req.theme_id,
                display_name=req.display_name,
                location_type=req.location_type,
                scene_description=req.scene_description or req.source_prompt_notes,
                width=req.width,
                height=req.height,
                ground_alignment_y=req.ground_alignment_y,
                placement_zones=meta_payload["placement_zones"],
                asset_path=norm,
                approval_status="pending_review",
                source_attribution="magnific_ai_imported",
                licensing_info=req.licensing_info,
                upsert=True,
            )
        elif req.asset_kind == "prop":
            rec = self.repo.register_prop(
                prop_id=req.asset_id,
                theme_id=req.theme_id,
                display_name=req.display_name,
                category="story_prop",
                width=req.width,
                height=req.height,
                asset_path=norm,
                approval_status="pending_review",
                source_attribution="magnific_ai_imported",
                licensing_info=req.licensing_info,
                upsert=True,
            )
        else:
            raise ValueError(
                f"Character bundle import for '{req.asset_id}' requires full multi-joint SVG rig & expressions; "
                "use character rigging workflow after placing base artwork."
            )
        return {
            "registered": True,
            "asset_kind": req.asset_kind,
            "asset_id": req.asset_id,
            "approval_status": "pending_review",
            "checksum_sha256": chk["checksum_sha256"],
            "record": rec,
        }

    def upload_and_register(self, req: MagnificUploadRequest) -> dict[str, Any]:
        """Validate browser-uploaded Magnific export (type, size, dimensions), store under assets/, and register pending_review."""
        ext = Path(req.filename.strip()).suffix.lower()
        if ext not in SUPPORTED_MAGNIFIC_IMAGE_EXTENSIONS:
            raise ValueError(f"Unsupported upload file type {ext!r}; allowed: {sorted(SUPPORTED_MAGNIFIC_IMAGE_EXTENSIONS)}")

        b64_data = req.content_base64.strip()
        if "," in b64_data and b64_data.lower().startswith("data:"):
            b64_data = b64_data.split(",", 1)[1]
        try:
            raw = base64.b64decode(b64_data, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ValueError("Invalid base64 file content.") from exc

        if not raw or len(raw) > MAX_MAGNIFIC_UPLOAD_BYTES:
            raise ValueError(f"Uploaded file size ({len(raw)} bytes) must be between 1 byte and {MAX_MAGNIFIC_UPLOAD_BYTES} bytes.")

        width, height = 1920, 1080
        if ext == ".svg":
            svg_txt = raw.decode("utf-8", errors="strict")
            low = svg_txt.lower()
            if "<svg" not in low or "<script" in low:
                raise ValueError("SVG upload must contain valid <svg> markup without embedded <script> tags.")
        else:
            try:
                with Image.open(io.BytesIO(raw)) as im:
                    im.verify()
                with Image.open(io.BytesIO(raw)) as im2:
                    width, height = im2.size
            except Exception as exc:
                raise ValueError("Uploaded binary is not a valid PNG/JPEG/WEBP image.") from exc

        if req.asset_kind == "background" and (width < 1920 or height < 1080):
            raise ValueError(f"Uploaded background dimensions ({width}x{height}) must be at least 1920x1080.")

        rel_path = f"assets/themes/panchatantra/magnific_imports/{req.asset_kind}s/{req.asset_id}{ext}"
        abs_dest = (self.base_root / rel_path).resolve()
        assets_root = (self.base_root / "assets").resolve()
        if not abs_dest.is_relative_to(assets_root):
            raise ValueError("Resolved upload destination escapes 'assets/' root.")
        abs_dest.parent.mkdir(parents=True, exist_ok=True)
        abs_dest.write_bytes(raw)

        bundle_req = MagnificAssetBundleRequest(
            asset_kind=req.asset_kind,
            asset_id=req.asset_id,
            display_name=req.display_name,
            theme_id=req.theme_id,
            relative_asset_path=rel_path,
            location_type=req.location_type,
            scene_description=req.scene_description,
            width=width,
            height=height,
            ground_alignment_y=req.ground_alignment_y,
            source_prompt_notes=req.source_prompt_notes,
            licensing_info=req.licensing_info,
            metadata={"uploaded_filename": req.filename, "byte_size": len(raw)},
        )
        if not req.register_asset:
            out = self.validate_bundle_manifest(bundle_req)
            out["stored_relative_path"] = rel_path
            out["width"] = width
            out["height"] = height
            return out
        out = self.register_imported_bundle(bundle_req)
        out["stored_relative_path"] = rel_path
        out["width"] = width
        out["height"] = height
        return out
