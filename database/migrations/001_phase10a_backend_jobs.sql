-- StoryToon Phase 10A Migration 001: Persistent Story Blueprints & Generation Jobs
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS schema_migrations (
    migration_id TEXT PRIMARY KEY,
    checksum_sha256 TEXT NOT NULL,
    applied_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS story_blueprints (
    blueprint_id TEXT PRIMARY KEY,
    story_id TEXT NOT NULL REFERENCES stories(story_id) ON DELETE CASCADE,
    story_version INTEGER NOT NULL DEFAULT 1 CHECK (story_version >= 1),
    script_checksum_sha256 TEXT NOT NULL,
    language TEXT NOT NULL CHECK (language IN ('en', 'te')),
    analysis_mode TEXT NOT NULL DEFAULT 'deterministic_parser',
    generation_profile_json TEXT NOT NULL DEFAULT '{}',
    blueprint_json TEXT NOT NULL,
    dialogue_ratio REAL NOT NULL DEFAULT 0.0 CHECK (dialogue_ratio >= 0.0 AND dialogue_ratio <= 1.0),
    scenes_count INTEGER NOT NULL DEFAULT 0 CHECK (scenes_count >= 0),
    estimated_duration_seconds REAL NOT NULL DEFAULT 0.0 CHECK (estimated_duration_seconds >= 0.0 AND estimated_duration_seconds <= 300.0),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (story_id, script_checksum_sha256, language, analysis_mode)
);

CREATE TABLE IF NOT EXISTS generation_jobs (
    job_id TEXT PRIMARY KEY,
    story_id TEXT NOT NULL REFERENCES stories(story_id) ON DELETE RESTRICT,
    story_version INTEGER NOT NULL DEFAULT 1 CHECK (story_version >= 1),
    approved_script_checksum TEXT NOT NULL DEFAULT '',
    language TEXT NOT NULL CHECK (language IN ('en', 'te')),
    mode TEXT NOT NULL CHECK (mode IN ('review', 'production', 'test_fixture')),
    audio_mode TEXT NOT NULL CHECK (audio_mode IN ('cached_only', 'offline_fixture', 'authorized_live', 'production')),
    selected_assets_json TEXT NOT NULL DEFAULT '{}',
    current_stage TEXT NOT NULL DEFAULT 'queued',
    progress_percent REAL NOT NULL DEFAULT 0.0 CHECK (progress_percent >= 0.0 AND progress_percent <= 100.0),
    status TEXT NOT NULL CHECK (
        status IN (
            'queued',
            'running',
            'pending_human_approval',
            'blocked_missing_assets',
            'failed',
            'completed',
            'cancelled'
        )
    ),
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

CREATE INDEX IF NOT EXISTS idx_generation_jobs_story ON generation_jobs (story_id, status);
CREATE INDEX IF NOT EXISTS idx_generation_jobs_idemp ON generation_jobs (idempotency_key, status);

CREATE TABLE IF NOT EXISTS generation_job_events (
    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT NOT NULL REFERENCES generation_jobs(job_id) ON DELETE CASCADE,
    stage TEXT NOT NULL,
    status TEXT NOT NULL,
    progress_percent REAL NOT NULL DEFAULT 0.0 CHECK (progress_percent >= 0.0 AND progress_percent <= 100.0),
    message TEXT NOT NULL DEFAULT '',
    details_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_generation_job_events_job ON generation_job_events (job_id, event_id);
