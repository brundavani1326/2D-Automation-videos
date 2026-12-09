"""Centralized SQLite connection, idempotent initialization, and path safety helpers."""

from __future__ import annotations

from contextlib import contextmanager
import hashlib
import sqlite3
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Iterable, Iterator

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = ROOT / "database" / "storytoon.db"
DEFAULT_SCHEMA_PATH = ROOT / "database" / "schema.sql"

EXPECTED_TABLES: tuple[str, ...] = (
    "themes",
    "characters",
    "character_expressions",
    "character_animations",
    "backgrounds",
    "props",
    "voice_profiles",
    "music_tracks",
    "sound_effects",
    "asset_tags",
    "asset_tag_links",
    "stories",
    "projects",
    "scenes",
    "scene_assets",
    "video_exports",
)


class DatabasePathError(ValueError):
    """Raised when an asset path violates project-relative safety constraints."""


def utc_now_iso() -> str:
    """Return an ISO-8601 UTC timestamp without microseconds."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def compute_sha256(path: Path) -> str:
    """Compute hex SHA-256 checksum for an existing file."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_relative_asset_path(
    raw_path: str | None,
    *,
    allow_none: bool = False,
) -> str | None:
    """Validate and normalize a safe project-relative POSIX path (rejects absolutes & '..')."""
    if raw_path is None:
        if allow_none:
            return None
        raise DatabasePathError("Asset path cannot be None.")

    if not isinstance(raw_path, str) or not raw_path.strip():
        raise DatabasePathError("Asset path must be a non-empty string.")

    cleaned = raw_path.strip().replace("\\", "/")
    if cleaned.startswith("/") or (len(cleaned) >= 2 and cleaned[1] == ":"):
        raise DatabasePathError(f"Asset path must be relative to project root, got: {raw_path!r}")
    if "\x00" in cleaned:
        raise DatabasePathError("Asset path contains null byte.")

    posix = PurePosixPath(cleaned)
    if ".." in posix.parts:
        raise DatabasePathError(f"Asset path cannot contain '..' traversal segments: {raw_path!r}")

    return posix.as_posix()


@contextmanager
def get_connection(db_path: Path | str = DEFAULT_DB_PATH) -> Iterator[sqlite3.Connection]:
    """Open a SQLite connection with foreign keys enabled, commit/rollback, and auto-close."""
    resolved = Path(db_path)
    resolved.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(resolved))
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        with conn:
            yield conn
    finally:
        conn.close()


def initialize_database(
    db_path: Path | str = DEFAULT_DB_PATH,
    schema_path: Path | str = DEFAULT_SCHEMA_PATH,
) -> dict[str, object]:
    """Idempotently initialize SQLite schema and verify all expected tables exist."""
    schema_file = Path(schema_path)
    if not schema_file.is_file():
        raise FileNotFoundError(f"Schema SQL file not found: {schema_file}")

    sql_text = schema_file.read_text(encoding="utf-8")
    with get_connection(db_path) as conn:
        conn.executescript(sql_text)
        conn.execute("PRAGMA foreign_keys = ON;")
        rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name;"
        ).fetchall()
        tables = [row["name"] for row in rows]

    missing = [tbl for tbl in EXPECTED_TABLES if tbl not in tables]
    if missing:
        raise RuntimeError(f"Database initialization missing expected tables: {missing}")

    return {
        "db_path": str(Path(db_path)),
        "tables": tables,
        "table_count": len(tables),
        "foreign_keys_enforced": True,
    }


def list_database_tables(db_path: Path | str = DEFAULT_DB_PATH) -> list[str]:
    """List user tables present in the SQLite database."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name;"
        ).fetchall()
        return [row["name"] for row in rows]


def check_foreign_keys_enabled(db_path: Path | str = DEFAULT_DB_PATH) -> bool:
    """Return True if PRAGMA foreign_keys is active on new connections."""
    with get_connection(db_path) as conn:
        row = conn.execute("PRAGMA foreign_keys;").fetchone()
        return bool(row and int(row[0]) == 1)


def ensure_tables_present(conn: sqlite3.Connection, required: Iterable[str] = EXPECTED_TABLES) -> None:
    """Assert that required tables are initialized on an open connection."""
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%';"
    ).fetchall()
    existing = {row["name"] for row in rows}
    missing = [name for name in required if name not in existing]
    if missing:
        raise RuntimeError(f"Missing required tables: {missing}")
