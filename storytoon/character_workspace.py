"""Dynamic custom character workspace management with path-safety guarantees."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
from typing import Any

from storytoon.catalog import CHARACTERS as PRODUCTION_CHARACTERS

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CUSTOM_ROOT = ROOT / "assets" / "characters" / "custom"

CUSTOM_SUBFOLDERS: tuple[str, ...] = (
    "original",
    "processed",
    "refined",
    "parts",
    "expressions",
    "actions",
    "variants",
    "rig",
    "previews",
    "metadata",
)

SAFE_ID_PATTERN = re.compile(r"^[a-z][a-z0-9_]{1,47}$")
RESERVED_CHARACTER_IDS = frozenset(PRODUCTION_CHARACTERS.keys()) | {"all", "default", "none", "null"}


def validate_character_name(name: str) -> str:
    """Validate and normalize a character display name."""
    if not isinstance(name, str):
        raise ValueError("Character name must be a string.")
    cleaned = " ".join(name.strip().split())
    if len(cleaned) < 2 or len(cleaned) > 60:
        raise ValueError("Character name must be between 2 and 60 characters.")
    if not any(ch.isalnum() for ch in cleaned):
        raise ValueError("Character name must contain at least one letter or digit.")
    if any(sep in cleaned for sep in ("/", "\\", "\x00")):
        raise ValueError("Character name contains forbidden path characters.")
    return cleaned


def validate_character_id(character_id: str, allow_production_check: bool = True) -> str:
    """Validate a character ID against traversal, reserved names, and safe characters."""
    if not isinstance(character_id, str):
        raise ValueError("Character ID must be a string.")
    if any(tok in character_id for tok in ("/", "\\", "..", "\x00")):
        raise ValueError(f"Unsafe character ID (path traversal rejected): {character_id!r}")
    normalized = character_id.strip()
    if not SAFE_ID_PATTERN.match(normalized):
        raise ValueError(
            f"Invalid character ID {character_id!r}: must start with a lowercase letter and "
            "contain 2-48 lowercase letters, digits, or underscores."
        )
    if allow_production_check and normalized in RESERVED_CHARACTER_IDS:
        raise ValueError(f"Character ID {normalized!r} is reserved and cannot be used for custom characters.")
    return normalized


def generate_character_id(name: str, existing_ids: set[str] | None = None) -> str:
    """Generate a unique, filesystem-safe snake_case character ID from a display name."""
    cleaned = validate_character_name(name)
    slug = re.sub(r"[^a-z0-9]+", "_", cleaned.lower()).strip("_")
    if not slug or not slug[0].isalpha():
        slug = f"char_{slug}" if slug else "char_custom"
    slug = slug[:42].rstrip("_")
    if len(slug) < 2:
        slug = f"{slug}_01"

    taken = set(existing_ids or set()) | set(RESERVED_CHARACTER_IDS)
    if slug not in taken:
        return validate_character_id(slug)

    for suffix in range(2, 1000):
        candidate = f"{slug[:42]}_{suffix:03d}"
        if candidate not in taken:
            return validate_character_id(candidate)
    raise RuntimeError(f"Could not allocate unique character ID for {name!r}")


def resolve_workspace_path(
    character_id: str,
    *relative_parts: str,
    custom_root: Path = DEFAULT_CUSTOM_ROOT,
) -> Path:
    """Resolve a path strictly inside `custom_root/<character_id>/`, blocking traversal."""
    safe_id = validate_character_id(character_id)
    base_dir = (custom_root / safe_id).resolve()
    target = base_dir
    for part in relative_parts:
        if not isinstance(part, str) or not part or "\x00" in part:
            raise ValueError(f"Invalid relative path segment: {part!r}")
        p = Path(part)
        if p.is_absolute() or ".." in p.parts:
            raise ValueError(f"Path traversal blocked: {part!r}")
        target = (target / part).resolve()

    if target != base_dir and base_dir not in target.parents:
        raise ValueError(f"Resolved path escaped character workspace: {target}")
    return target


def create_character_workspace(
    character_id: str,
    custom_root: Path = DEFAULT_CUSTOM_ROOT,
    allow_existing: bool = False,
) -> Path:
    """Create the standardized 10-folder workspace for a custom character."""
    char_dir = resolve_workspace_path(character_id, custom_root=custom_root)
    if char_dir.exists() and not allow_existing:
        has_content = any(char_dir.iterdir())
        if has_content:
            raise FileExistsError(
                f"Character workspace already exists for '{character_id}': {char_dir}"
            )

    for sub in CUSTOM_SUBFOLDERS:
        sub_dir = resolve_workspace_path(character_id, sub, custom_root=custom_root)
        sub_dir.mkdir(parents=True, exist_ok=True)
    return char_dir


def compute_file_sha256(path: Path) -> str:
    """Compute SHA-256 hex digest of a file."""
    if not path.is_file():
        raise FileNotFoundError(f"File not found for checksum: {path}")
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def manifest_path_for(character_id: str, custom_root: Path = DEFAULT_CUSTOM_ROOT) -> Path:
    """Return the safe path to `metadata/character_manifest.json`."""
    return resolve_workspace_path(character_id, "metadata", "character_manifest.json", custom_root=custom_root)


def read_manifest(character_id: str, custom_root: Path = DEFAULT_CUSTOM_ROOT) -> dict[str, Any]:
    """Read and parse a character's JSON manifest."""
    path = manifest_path_for(character_id, custom_root=custom_root)
    if not path.is_file():
        raise FileNotFoundError(f"Character manifest not found for '{character_id}': {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def write_manifest_atomic(
    character_id: str,
    manifest: dict[str, Any],
    custom_root: Path = DEFAULT_CUSTOM_ROOT,
) -> Path:
    """Atomically write `metadata/character_manifest.json` using a temp file + replace."""
    path = manifest_path_for(character_id, custom_root=custom_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp.json")
    try:
        tmp.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
    return path
