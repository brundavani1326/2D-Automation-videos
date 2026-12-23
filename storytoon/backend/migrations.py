"""Idempotent, transactional, and reversible Phase 10A SQLite database migrations."""

from __future__ import annotations

import contextlib
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT, compute_sha256, get_connection, utc_now_iso

MIGRATIONS_DIR = ROOT / "database" / "migrations"
MIGRATION_001_ID = "001_phase10a_backend_jobs"
MIGRATION_001_UP = MIGRATIONS_DIR / "001_phase10a_backend_jobs.sql"
MIGRATION_001_DOWN = MIGRATIONS_DIR / "001_phase10a_backend_jobs_rollback.sql"
MIGRATION_002_ID = "002_phase10e_quota_ledger"
MIGRATION_002_UP = MIGRATIONS_DIR / "002_phase10e_quota_ledger.sql"
MIGRATION_002_DOWN = MIGRATIONS_DIR / "002_phase10e_quota_ledger_rollback.sql"
PHASE10A_TABLES: tuple[str, ...] = (
    "schema_migrations",
    "story_blueprints",
    "generation_jobs",
    "generation_job_events",
)
PHASE10E_TABLES: tuple[str, ...] = (
    "gemini_quota_limits",
    "gemini_api_request_ledger",
    "gemini_model_daily_state",
    "generation_job_quota_state",
)
DEFAULT_PHASE10E_QUOTA_LIMITS: tuple[dict[str, Any], ...] = (
    {
        "model_id": "gemini-3.8-flash-tts",
        "rpm_limit": 3,
        "tpm_limit": 10000,
        "rpd_limit": 10,
        "headroom_rpd": 0,
        "min_interval_seconds": 21.0,
        "notes": "Conservative project default (AI Studio free-tier displayed limit 3 RPM / 10k TPM / 10 RPD).",
    },
    {
        "model_id": "gemini-3.8-flash-lite-tts",
        "rpm_limit": 3,
        "tpm_limit": 10000,
        "rpd_limit": 10,
        "headroom_rpd": 0,
        "min_interval_seconds": 21.0,
        "notes": "Conservative project default (AI Studio free-tier displayed limit 3 RPM / 10k TPM / 10 RPD).",
    },
    {
        "model_id": "gemini-3.1-flash-tts-preview",
        "rpm_limit": 3,
        "tpm_limit": 10000,
        "rpd_limit": 10,
        "headroom_rpd": 0,
        "min_interval_seconds": 21.0,
        "notes": "Conservative project default (AI Studio free-tier displayed limit 3 RPM / 10k TPM / 10 RPD).",
    },
    {
        "model_id": "gemini-2.5-flash-preview-tts",
        "rpm_limit": 3,
        "tpm_limit": 10000,
        "rpd_limit": 10,
        "headroom_rpd": 0,
        "min_interval_seconds": 21.0,
        "notes": "Conservative project default (AI Studio free-tier displayed limit 3 RPM / 10k TPM / 10 RPD).",
    },
)


def create_phase10a_sqlite_backup(
    db_path: Path | str = DEFAULT_DB_PATH,
    *,
    backup_dir: Path | None = None,
    tag: str = "pre_phase10a",
) -> dict[str, Any]:
    """Create transactionally consistent SQLite backup using SQLite Online Backup API."""
    src = Path(db_path)
    if not src.is_file():
        raise FileNotFoundError(f"SQLite database not found: {src}")
    target_dir = backup_dir or (ROOT / "database" / "backups")
    target_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    dst = target_dir / f"storytoon_{tag}_{stamp}.db"
    idx = 1
    while dst.exists():
        dst = target_dir / f"storytoon_pre_phase10a_{stamp}_{idx}.db"
        idx += 1

    with contextlib.closing(sqlite3.connect(str(src))) as src_conn, contextlib.closing(sqlite3.connect(str(dst))) as dst_conn:
        src_conn.backup(dst_conn)

    with contextlib.closing(sqlite3.connect(str(dst))) as chk:
        integrity = chk.execute("PRAGMA integrity_check;").fetchone()[0]
    if integrity != "ok":
        raise RuntimeError(f"Backup integrity check failed: {integrity}")

    return {
        "backup_path": str(dst.relative_to(ROOT)).replace("\\", "/") if dst.is_relative_to(ROOT) else str(dst),
        "sha256": compute_sha256(dst),
        "integrity_ok": True,
    }


def apply_phase10a_migrations(
    db_path: Path | str = DEFAULT_DB_PATH,
    *,
    create_backup_if_unapplied: bool = True,
    backup_dir: Path | None = None,
) -> dict[str, Any]:
    """Idempotently apply Phase 10A SQLite tables without touching any existing records."""
    if not MIGRATION_001_UP.is_file():
        raise FileNotFoundError(f"Missing migration SQL: {MIGRATION_001_UP}")

    with get_connection(db_path) as conn:
        existing_tables = {
            r[0]
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table';").fetchall()
        }
        already_applied = all(t in existing_tables for t in PHASE10A_TABLES)

    backup_info = None
    if not already_applied and create_backup_if_unapplied and Path(db_path).is_file():
        backup_info = create_phase10a_sqlite_backup(db_path, backup_dir=backup_dir)

    sql_text = MIGRATION_001_UP.read_text(encoding="utf-8")
    mig_sha = compute_sha256(MIGRATION_001_UP)
    now = utc_now_iso()

    with get_connection(db_path) as conn:
        conn.executescript(sql_text)
        conn.execute(
            """
            INSERT OR IGNORE INTO schema_migrations (migration_id, checksum_sha256, applied_at)
            VALUES (?, ?, ?);
            """,
            (MIGRATION_001_ID, mig_sha, now),
        )
        integrity = conn.execute("PRAGMA integrity_check;").fetchone()[0]
        fk_errors = conn.execute("PRAGMA foreign_key_check;").fetchall()
        tables = sorted(
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%';"
            ).fetchall()
        )

    if integrity != "ok" or fk_errors:
        raise RuntimeError(f"Database check failed after Phase 10A migration: integrity={integrity}, fk={fk_errors}")

    return {
        "migration_id": MIGRATION_001_ID,
        "checksum_sha256": mig_sha,
        "already_applied": already_applied,
        "backup": backup_info,
        "tables_count": len(tables),
        "tables": tables,
        "integrity_ok": True,
        "foreign_key_ok": True,
    }


def rollback_phase10a_migrations(db_path: Path | str = DEFAULT_DB_PATH) -> dict[str, Any]:
    """Safely revert Phase 10A tables while keeping all 16 core asset/story tables intact."""
    if not MIGRATION_001_DOWN.is_file():
        raise FileNotFoundError(f"Missing rollback SQL: {MIGRATION_001_DOWN}")
    with get_connection(db_path) as conn:
        existing_tables = {
            r[0]
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table';").fetchall()
        }
    if any(t in existing_tables for t in PHASE10E_TABLES):
        rollback_phase10e_migrations(db_path)
    sql_text = MIGRATION_001_DOWN.read_text(encoding="utf-8")
    with get_connection(db_path) as conn:
        conn.executescript(sql_text)
        integrity = conn.execute("PRAGMA integrity_check;").fetchone()[0]
        fk_errors = conn.execute("PRAGMA foreign_key_check;").fetchall()
        remaining = sorted(
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%';"
            ).fetchall()
        )
    return {
        "rolled_back": MIGRATION_001_ID,
        "integrity_ok": integrity == "ok",
        "foreign_key_ok": fk_errors == [],
        "remaining_tables_count": len(remaining),
        "remaining_tables": remaining,
    }


def _rebuild_generation_jobs_status_check(conn: sqlite3.Connection, *, include_quota_wait: bool) -> None:
    """Safely update generation_jobs CHECK constraint while preserving all rows and FK children."""
    statuses = (
        "'queued','running','pending_human_approval','blocked_missing_assets','quota_wait','failed','completed','cancelled'"
        if include_quota_wait
        else "'queued','running','pending_human_approval','blocked_missing_assets','failed','completed','cancelled'"
    )
    conn.execute("PRAGMA foreign_keys = OFF;")
    conn.execute("PRAGMA legacy_alter_table = ON;")
    try:
        if not include_quota_wait:
            conn.execute(
                "UPDATE generation_jobs SET status='failed' WHERE status='quota_wait';"
            )
        gj_row = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='generation_jobs';"
        ).fetchone()
        need_gj_rebuild = gj_row is not None and (
            (include_quota_wait and "'quota_wait'" not in (gj_row["sql"] or ""))
            or (not include_quota_wait and "'quota_wait'" in (gj_row["sql"] or ""))
        )
        if need_gj_rebuild:
            conn.executescript(
                f"""
                ALTER TABLE generation_jobs RENAME TO _generation_jobs_old_mig;
                CREATE TABLE generation_jobs (
                    job_id TEXT PRIMARY KEY,
                    story_id TEXT NOT NULL REFERENCES stories(story_id) ON DELETE RESTRICT,
                    story_version INTEGER NOT NULL DEFAULT 1 CHECK (story_version >= 1),
                    approved_script_checksum TEXT NOT NULL DEFAULT '',
                    language TEXT NOT NULL CHECK (language IN ('en', 'te')),
                    mode TEXT NOT NULL CHECK (mode IN ('review', 'production', 'test_fixture')),
                    audio_mode TEXT NOT NULL CHECK (audio_mode IN ('cached_only', 'offline_fixture', 'authorized_live', 'production')),
                    selected_assets_json TEXT NOT NULL DEFAULT '{{}}',
                    current_stage TEXT NOT NULL DEFAULT 'queued',
                    progress_percent REAL NOT NULL DEFAULT 0.0 CHECK (progress_percent >= 0.0 AND progress_percent <= 100.0),
                    status TEXT NOT NULL CHECK (status IN ({statuses})),
                    error_details TEXT,
                    started_at TEXT,
                    completed_at TEXT,
                    video_export_id TEXT REFERENCES video_exports(export_id) ON DELETE SET NULL,
                    output_dir TEXT NOT NULL,
                    output_file_path TEXT,
                    api_authorized INTEGER NOT NULL DEFAULT 0 CHECK (api_authorized IN (0, 1)),
                    api_attempts_used INTEGER NOT NULL DEFAULT 0 CHECK (api_attempts_used >= 0),
                    max_api_budget INTEGER NOT NULL DEFAULT 0 CHECK (max_api_budget >= 0),
                    checkpoint_path TEXT,
                    cancel_requested INTEGER NOT NULL DEFAULT 0 CHECK (cancel_requested IN (0, 1)),
                    is_test_only INTEGER NOT NULL DEFAULT 0 CHECK (is_test_only IN (0, 1)),
                    idempotency_key TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                INSERT INTO generation_jobs SELECT * FROM _generation_jobs_old_mig;
                DROP TABLE _generation_jobs_old_mig;
                CREATE INDEX IF NOT EXISTS idx_generation_jobs_story ON generation_jobs (story_id, status);
                CREATE INDEX IF NOT EXISTS idx_generation_jobs_idemp ON generation_jobs (idempotency_key, status);
                """
            )
        ev_row = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='generation_job_events';"
        ).fetchone()
        if ev_row and "_generation_jobs_old_mig" in (ev_row["sql"] or ""):
            conn.executescript(
                """
                ALTER TABLE generation_job_events RENAME TO _generation_job_events_old_mig;
                CREATE TABLE generation_job_events (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_id TEXT NOT NULL REFERENCES generation_jobs(job_id) ON DELETE CASCADE,
                    stage TEXT NOT NULL,
                    status TEXT NOT NULL,
                    progress_percent REAL NOT NULL DEFAULT 0.0 CHECK (progress_percent >= 0.0 AND progress_percent <= 100.0),
                    message TEXT NOT NULL DEFAULT '',
                    details_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL
                );
                INSERT INTO generation_job_events SELECT * FROM _generation_job_events_old_mig;
                DROP TABLE _generation_job_events_old_mig;
                CREATE INDEX IF NOT EXISTS idx_generation_job_events_job ON generation_job_events (job_id, event_id);
                """
            )
    finally:
        conn.execute("PRAGMA legacy_alter_table = OFF;")
        conn.execute("PRAGMA foreign_keys = ON;")


def apply_phase10e_migrations(
    db_path: Path | str = DEFAULT_DB_PATH,
    *,
    create_backup_if_unapplied: bool = True,
    backup_dir: Path | None = None,
) -> dict[str, Any]:
    """Idempotently apply Phase 10E persistent Gemini quota tables and 'quota_wait' status cleanly."""
    if not MIGRATION_002_UP.is_file():
        raise FileNotFoundError(f"Missing migration SQL: {MIGRATION_002_UP}")

    with get_connection(db_path) as conn:
        pre_ev = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='generation_job_events';"
        ).fetchone()
        if pre_ev and "_generation_jobs_old_mig" in (pre_ev["sql"] or ""):
            _rebuild_generation_jobs_status_check(conn, include_quota_wait=True)

    apply_phase10a_migrations(db_path, create_backup_if_unapplied=create_backup_if_unapplied, backup_dir=backup_dir)

    with get_connection(db_path) as conn:
        existing_tables = {
            r[0]
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table';").fetchall()
        }
        gj_row = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='generation_jobs';"
        ).fetchone()
        ev_row = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='generation_job_events';"
        ).fetchone()
        has_quota_wait = bool(gj_row and "'quota_wait'" in (gj_row["sql"] or ""))
        events_fk_broken = bool(ev_row and "_generation_jobs_old_mig" in (ev_row["sql"] or ""))
        already_applied = all(t in existing_tables for t in PHASE10E_TABLES) and has_quota_wait and not events_fk_broken

    backup_info = None
    if not already_applied and create_backup_if_unapplied and Path(db_path).is_file():
        backup_info = create_phase10a_sqlite_backup(
            db_path, backup_dir=backup_dir, tag="pre_phase10e"
        )

    sql_text = MIGRATION_002_UP.read_text(encoding="utf-8")
    mig_sha = compute_sha256(MIGRATION_002_UP)
    now = utc_now_iso()

    with get_connection(db_path) as conn:
        if not has_quota_wait or events_fk_broken:
            _rebuild_generation_jobs_status_check(conn, include_quota_wait=True)
        conn.executescript(sql_text)
        for item in DEFAULT_PHASE10E_QUOTA_LIMITS:
            conn.execute(
                """
                INSERT OR IGNORE INTO gemini_quota_limits (
                    project_scope, model_id, rpm_limit, tpm_limit, rpd_limit,
                    headroom_rpd, min_interval_seconds, enabled, notes, updated_at
                ) VALUES ('default', ?, ?, ?, ?, ?, ?, 1, ?, ?);
                """,
                (
                    item["model_id"],
                    int(item["rpm_limit"]),
                    int(item["tpm_limit"]),
                    int(item["rpd_limit"]),
                    int(item["headroom_rpd"]),
                    float(item["min_interval_seconds"]),
                    item["notes"],
                    now,
                ),
            )
        conn.execute(
            """
            INSERT OR IGNORE INTO schema_migrations (migration_id, checksum_sha256, applied_at)
            VALUES (?, ?, ?);
            """,
            (MIGRATION_002_ID, mig_sha, now),
        )
        integrity = conn.execute("PRAGMA integrity_check;").fetchone()[0]
        fk_errors = conn.execute("PRAGMA foreign_key_check;").fetchall()
        tables = sorted(
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%';"
            ).fetchall()
        )

    if integrity != "ok" or fk_errors:
        raise RuntimeError(f"Database check failed after Phase 10E migration: integrity={integrity}, fk={fk_errors}")

    return {
        "migration_id": MIGRATION_002_ID,
        "checksum_sha256": mig_sha,
        "already_applied": already_applied,
        "backup": backup_info,
        "tables_count": len(tables),
        "tables": tables,
        "integrity_ok": True,
        "foreign_key_ok": True,
    }


def rollback_phase10e_migrations(db_path: Path | str = DEFAULT_DB_PATH) -> dict[str, Any]:
    """Safely revert Phase 10E quota tables and restore Phase 10A job status constraint cleanly."""
    if not MIGRATION_002_DOWN.is_file():
        raise FileNotFoundError(f"Missing rollback SQL: {MIGRATION_002_DOWN}")
    sql_text = MIGRATION_002_DOWN.read_text(encoding="utf-8")
    with get_connection(db_path) as conn:
        conn.executescript(sql_text)
        gj_row = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='generation_jobs';"
        ).fetchone()
        if gj_row and "'quota_wait'" in (gj_row["sql"] or ""):
            _rebuild_generation_jobs_status_check(conn, include_quota_wait=False)
        if conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_migrations';"
        ).fetchone():
            conn.execute("DELETE FROM schema_migrations WHERE migration_id = ?;", (MIGRATION_002_ID,))
        integrity = conn.execute("PRAGMA integrity_check;").fetchone()[0]
        fk_errors = conn.execute("PRAGMA foreign_key_check;").fetchall()
        remaining = sorted(
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%';"
            ).fetchall()
        )
    return {
        "rolled_back": MIGRATION_002_ID,
        "integrity_ok": integrity == "ok",
        "foreign_key_ok": fk_errors == [],
        "remaining_tables_count": len(remaining),
        "remaining_tables": remaining,
    }
