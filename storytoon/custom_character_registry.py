"""Dynamic custom character registry separated from core StoryToon production catalog."""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from storytoon.character_workspace import (
    DEFAULT_CUSTOM_ROOT,
    PRODUCTION_CHARACTERS,
    manifest_path_for,
    read_manifest,
    resolve_workspace_path,
    validate_character_id,
    validate_character_name,
    write_manifest_atomic,
)
from storytoon.custom_character_voices import (
    DEFAULT_CUSTOM_VOICE_STORE,
    load_custom_voice_store,
    register_custom_character_voices,
    register_existing_raju_voices,
    remove_custom_character_voices,
)
from storytoon.rig_schema import (
    adapt_raju_rig_to_schema,
    validate_rig_metadata,
)

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_REGISTRY_PATH = DEFAULT_CUSTOM_ROOT / "registry.json"

LIFECYCLE_STATUSES = (
    "imported",
    "background_processed",
    "analyzed",
    "segmentation_pending",
    "rigging_pending",
    "experimental_rig_ready",
    "validated",
    "approved",
)


class RegistryError(ValueError):
    """Raised on invalid custom character registry operations."""


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _safe_rel(path: Path, base: Path = ROOT) -> str:
    try:
        return path.resolve().relative_to(base.resolve()).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def _write_json_atomic(path: Path, data: dict[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, indent=2, ensure_ascii=False)
    fd, tmp_name = tempfile.mkstemp(prefix=".registry_", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
    return path


class CustomCharacterRegistry:
    """Manage multiple custom characters independently in assets/characters/custom/registry.json."""

    def __init__(
        self,
        registry_path: Path = DEFAULT_REGISTRY_PATH,
        custom_root: Path = DEFAULT_CUSTOM_ROOT,
        voice_store_path: Path = DEFAULT_CUSTOM_VOICE_STORE,
    ) -> None:
        self.registry_path = Path(registry_path)
        self.custom_root = Path(custom_root)
        self.voice_store_path = Path(voice_store_path)

    def load(self) -> dict[str, Any]:
        if not self.registry_path.is_file():
            return {
                "schema_version": "1.0",
                "isolated_from_production": True,
                "production_characters_reserved": sorted(PRODUCTION_CHARACTERS.keys()),
                "updated_at": _now_iso(),
                "characters": {},
            }
        data = json.loads(self.registry_path.read_text(encoding="utf-8"))
        if not isinstance(data.get("characters"), dict):
            raise RegistryError(f"Malformed registry JSON at {self.registry_path}")
        return data

    def save(self, data: dict[str, Any]) -> Path:
        data["updated_at"] = _now_iso()
        data["isolated_from_production"] = True
        data["production_characters_reserved"] = sorted(PRODUCTION_CHARACTERS.keys())
        return _write_json_atomic(self.registry_path, data)

    def has_character(self, character_id: str) -> bool:
        clean_id = validate_character_id(character_id, allow_production_check=True)
        return clean_id in self.load()["characters"]

    def get_character(self, character_id: str) -> dict[str, Any]:
        clean_id = validate_character_id(character_id, allow_production_check=True)
        entry = self.load()["characters"].get(clean_id)
        if not entry:
            raise KeyError(f"Custom character {clean_id!r} is not registered")
        return dict(entry)

    def list_characters(
        self,
        *,
        include_disabled: bool = True,
        approved_only: bool = False,
    ) -> list[dict[str, Any]]:
        chars = list(self.load()["characters"].values())
        if not include_disabled:
            chars = [c for c in chars if c.get("enabled", True)]
        if approved_only:
            chars = [
                c
                for c in chars
                if c.get("approved") is True and c.get("lifecycle_status") == "approved"
            ]
        return sorted(chars, key=lambda c: c.get("character_id", ""))

    def resolve_asset_paths(self, character_id: str) -> dict[str, Any]:
        """Resolve canonical file paths inside a custom character workspace."""
        clean_id = validate_character_id(character_id, allow_production_check=True)
        ws = resolve_workspace_path(clean_id, custom_root=self.custom_root)
        if not ws.is_dir():
            raise FileNotFoundError(f"Workspace directory not found for {clean_id!r}: {ws}")

        original_files = sorted(
            p for p in (ws / "original").iterdir() if p.is_file()
        ) if (ws / "original").is_dir() else []

        trans_path = next(
            (
                p
                for p in (
                    ws / "processed" / "character_transparent.png",
                    ws / "processed" / f"{clean_id}_transparent.png",
                )
                if p.is_file()
            ),
            None,
        )
        crop_path = next(
            (
                p
                for p in (
                    ws / "processed" / "character_cropped.png",
                    ws / "processed" / f"{clean_id}_cropped.png",
                )
                if p.is_file()
            ),
            None,
        )
        grid_path = next(
            (
                p
                for p in (
                    ws / "previews" / "coordinate_grid.png",
                    ws / "previews" / f"{clean_id}_coordinate_grid.png",
                )
                if p.is_file()
            ),
            None,
        )
        trans_prev_path = next(
            (
                p
                for p in (
                    ws / "previews" / "transparency_preview.png",
                    ws / "previews" / f"{clean_id}_transparency_preview.png",
                )
                if p.is_file()
            ),
            None,
        )

        rig_json = ws / "rig" / "rig.json"
        base_svg = ws / "rig" / "base.svg"
        manifest_file = manifest_path_for(clean_id, custom_root=self.custom_root)
        norm_src = ws / "processed" / "normalized_source.png"

        return {
            "workspace": _safe_rel(ws),
            "original": _safe_rel(original_files[0]) if original_files else None,
            "normalized_source": _safe_rel(norm_src) if norm_src.is_file() else None,
            "transparent_png": _safe_rel(trans_path) if trans_path else None,
            "cropped_png": _safe_rel(crop_path) if crop_path else None,
            "coordinate_grid": _safe_rel(grid_path) if grid_path else None,
            "transparency_preview": _safe_rel(trans_prev_path) if trans_prev_path else None,
            "base_svg": _safe_rel(base_svg) if base_svg.is_file() else None,
            "rig_json": _safe_rel(rig_json) if rig_json.is_file() else None,
            "manifest": _safe_rel(manifest_file) if manifest_file.is_file() else None,
        }

    def _load_voice_status(self, character_id: str) -> dict[str, bool]:
        store = load_custom_voice_store(self.voice_store_path)
        langs = store.get("characters", {}).get(character_id, {}).get("languages", {})
        return {
            "en": "en" in langs,
            "te": "te" in langs,
        }

    def inspect_readiness(self, character_id: str) -> dict[str, Any]:
        """Inspect a custom character's files, rig schema validity, and approval readiness."""
        clean_id = validate_character_id(character_id, allow_production_check=True)
        data = self.load()
        entry = data["characters"].get(clean_id)
        assets = self.resolve_asset_paths(clean_id)
        manifest_file = manifest_path_for(clean_id, custom_root=self.custom_root)
        manifest = read_manifest(clean_id, custom_root=self.custom_root) if manifest_file.is_file() else {}

        rig_meta = (entry or {}).get("rig_metadata")
        rig_check = (
            validate_rig_metadata(rig_meta, check_asset_files=True, base_root=ROOT)
            if rig_meta
            else {"valid": False, "errors": ["No validated rig_metadata present"], "warnings": []}
        )

        voice_status = self._load_voice_status(clean_id)
        segmentation_status = manifest.get(
            "segmentation_status",
            "completed" if rig_meta else "pending_review",
        )
        rigging_status = manifest.get(
            "rigging_status",
            rig_meta.get("rig_validation_status", "not_ready") if rig_meta else "not_ready",
        )

        lifecycle = (entry or {}).get("lifecycle_status") or manifest.get("lifecycle_status") or "imported"
        blockers: list[str] = []
        if not assets["original"]:
            blockers.append("Missing source image in original/")
        if not assets["cropped_png"]:
            blockers.append("Missing background-removed cropped PNG in processed/")
        if segmentation_status in ("pending_review", "not_started"):
            blockers.append(f"segmentation_status is {segmentation_status!r}")
        if rigging_status in ("not_ready", "not_ready_pending_manual_review"):
            blockers.append(f"rigging_status is {rigging_status!r}")
        if not rig_check["valid"]:
            blockers.extend(rig_check["errors"])
        elif rig_meta and rig_meta.get("rig_validation_status") not in ("validated", "approved"):
            blockers.append(
                f"rig_validation_status is {rig_meta.get('rig_validation_status')!r} (must be 'validated' before approval)"
            )
        if not voice_status["en"]:
            blockers.append("Missing English voice profile")
        if not voice_status["te"]:
            blockers.append("Missing Telugu voice profile")

        return {
            "character_id": clean_id,
            "registered": entry is not None,
            "lifecycle_status": lifecycle,
            "segmentation_status": segmentation_status,
            "rigging_status": rigging_status,
            "rig_valid": rig_check["valid"],
            "rig_errors": rig_check["errors"],
            "has_en_voice": voice_status["en"],
            "has_te_voice": voice_status["te"],
            "approved": bool((entry or {}).get("approved", False)),
            "production_registered": False,
            "enabled": bool((entry or {}).get("enabled", True)),
            "ready_for_approval": len(blockers) == 0,
            "blockers": blockers,
            "assets": assets,
        }

    def register_character(
        self,
        character_id: str,
        *,
        name: str | None = None,
        description: str = "",
        lifecycle_status: str | None = None,
        rig_metadata: dict[str, Any] | None = None,
        en_voice: dict[str, Any] | None = None,
        te_voice: dict[str, Any] | None = None,
        overwrite: bool = False,
    ) -> dict[str, Any]:
        """Register or update a custom character without auto-approving it."""
        clean_id = validate_character_id(character_id, allow_production_check=True)
        data = self.load()
        if clean_id in data["characters"] and not overwrite:
            raise RegistryError(f"Custom character {clean_id!r} is already registered")

        manifest_file = manifest_path_for(clean_id, custom_root=self.custom_root)
        manifest = read_manifest(clean_id, custom_root=self.custom_root) if manifest_file.is_file() else {}

        display_name = validate_character_name(
            name
            or manifest.get("display_name")
            or manifest.get("character_name")
            or manifest.get("name")
            or clean_id.replace("_", " ").title()
        )
        assets = self.resolve_asset_paths(clean_id)

        if rig_metadata is not None:
            if rig_metadata.get("character_id") != clean_id:
                raise RegistryError(
                    f"rig_metadata.character_id ({rig_metadata.get('character_id')!r}) != {clean_id!r}"
                )
            validate_rig_metadata(rig_metadata, check_asset_files=True, base_root=ROOT, raise_on_error=True)

        if en_voice is not None or te_voice is not None:
            register_custom_character_voices(
                clean_id,
                en_profile=en_voice,
                te_profile=te_voice,
                store_path=self.voice_store_path,
            )

        resolved_status = (
            lifecycle_status
            or manifest.get("lifecycle_status")
            or ("experimental_rig_ready" if rig_metadata else "imported")
        )
        if resolved_status == "approved":
            raise RegistryError("Characters cannot be registered directly as 'approved'; use approve_character()")
        if resolved_status not in LIFECYCLE_STATUSES:
            raise RegistryError(f"Invalid lifecycle_status: {resolved_status!r}")

        voice_status = self._load_voice_status(clean_id)
        existing_entry = data["characters"].get(clean_id, {})

        entry: dict[str, Any] = {
            "character_id": clean_id,
            "name": display_name,
            "description": description or manifest.get("description", ""),
            "workspace": assets["workspace"],
            "lifecycle_status": resolved_status,
            "segmentation_status": manifest.get("segmentation_status", "pending_review"),
            "rigging_status": manifest.get("rigging_status", "not_ready"),
            "rig_validated": rig_metadata is not None,
            "rig_metadata": rig_metadata,
            "voice_languages": [lang for lang, ok in voice_status.items() if ok],
            "enabled": existing_entry.get("enabled", True),
            "approved": False,
            "production_registered": False,
            "assets": assets,
            "created_at": existing_entry.get("created_at") or _now_iso(),
            "updated_at": _now_iso(),
        }
        data["characters"][clean_id] = entry
        self.save(data)
        return dict(entry)

    def rename_character(self, character_id: str, new_name: str) -> dict[str, Any]:
        """Update display name in registry (and manifest if present)."""
        clean_id = validate_character_id(character_id, allow_production_check=True)
        clean_name = validate_character_name(new_name)
        data = self.load()
        if clean_id not in data["characters"]:
            raise KeyError(f"Custom character {clean_id!r} is not registered")

        entry = data["characters"][clean_id]
        entry["name"] = clean_name
        entry["updated_at"] = _now_iso()
        self.save(data)

        manifest_file = manifest_path_for(clean_id, custom_root=self.custom_root)
        if manifest_file.is_file():
            manifest = read_manifest(clean_id, custom_root=self.custom_root)
            manifest["name"] = clean_name
            manifest["updated_at"] = _now_iso()
            write_manifest_atomic(clean_id, manifest, custom_root=self.custom_root)
        return dict(entry)

    def set_enabled(self, character_id: str, enabled: bool) -> dict[str, Any]:
        clean_id = validate_character_id(character_id, allow_production_check=True)
        data = self.load()
        if clean_id not in data["characters"]:
            raise KeyError(f"Custom character {clean_id!r} is not registered")
        data["characters"][clean_id]["enabled"] = bool(enabled)
        data["characters"][clean_id]["updated_at"] = _now_iso()
        self.save(data)
        return dict(data["characters"][clean_id])

    def enable_character(self, character_id: str) -> dict[str, Any]:
        return self.set_enabled(character_id, True)

    def disable_character(self, character_id: str) -> dict[str, Any]:
        return self.set_enabled(character_id, False)

    def assign_voices(
        self,
        character_id: str,
        *,
        en_voice: dict[str, Any] | None = None,
        te_voice: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        clean_id = validate_character_id(character_id, allow_production_check=True)
        data = self.load()
        if clean_id not in data["characters"]:
            raise KeyError(f"Custom character {clean_id!r} is not registered")
        register_custom_character_voices(
            clean_id,
            en_profile=en_voice,
            te_profile=te_voice,
            store_path=self.voice_store_path,
        )
        voice_status = self._load_voice_status(clean_id)
        data["characters"][clean_id]["voice_languages"] = [
            lang for lang, ok in voice_status.items() if ok
        ]
        data["characters"][clean_id]["updated_at"] = _now_iso()
        self.save(data)
        return dict(data["characters"][clean_id])

    def approve_character(self, character_id: str) -> dict[str, Any]:
        """Promote a validated custom character to 'approved' inside the custom registry."""
        clean_id = validate_character_id(character_id, allow_production_check=True)
        data = self.load()
        if clean_id not in data["characters"]:
            raise KeyError(f"Custom character {clean_id!r} is not registered")

        readiness = self.inspect_readiness(clean_id)
        if not readiness["ready_for_approval"]:
            raise RegistryError(
                f"Cannot approve character {clean_id!r}; unresolved blockers: "
                + "; ".join(readiness["blockers"])
            )

        entry = data["characters"][clean_id]
        entry["approved"] = True
        entry["lifecycle_status"] = "approved"
        entry["production_registered"] = False
        entry["updated_at"] = _now_iso()
        self.save(data)
        return dict(entry)

    def remove_character(self, character_id: str, *, remove_voices: bool = True) -> bool:
        """Unregister a custom character from the registry JSON (never deletes original assets)."""
        clean_id = validate_character_id(character_id, allow_production_check=True)
        data = self.load()
        if clean_id not in data["characters"]:
            return False
        del data["characters"][clean_id]
        self.save(data)
        if remove_voices:
            remove_custom_character_voices(clean_id, store_path=self.voice_store_path)
        return True

    def register_existing_raju(self, overwrite: bool = True) -> dict[str, Any]:
        """Register Raju cleanly using his existing verified rig and voice files without altering them."""
        raju_dir = self.custom_root / "raju"
        adapted_rig = adapt_raju_rig_to_schema(raju_dir)
        register_existing_raju_voices(store_path=self.voice_store_path)

        entry = self.register_character(
            "raju",
            name="Raju",
            description="Magnific AI experimental custom character (raster puppet in SVG)",
            lifecycle_status="experimental_rig_ready",
            rig_metadata=adapted_rig,
            overwrite=overwrite,
        )
        data = self.load()
        data["characters"]["raju"]["experimental"] = True
        data["characters"]["raju"]["approved"] = False
        data["characters"]["raju"]["production_registered"] = False
        data["characters"]["raju"]["rig_validation_status"] = adapted_rig["rig_validation_status"]
        self.save(data)
        return dict(data["characters"]["raju"])
