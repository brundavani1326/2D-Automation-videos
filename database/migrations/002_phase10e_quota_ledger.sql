-- StoryToon Phase 10E Migration 002: Persistent Gemini Quota Limits, Request Ledger & Job Quota Checkpoints
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS gemini_quota_limits (
    project_scope TEXT NOT NULL DEFAULT 'default',
    model_id TEXT NOT NULL,
    rpm_limit INTEGER NOT NULL DEFAULT 3 CHECK (rpm_limit >= 1),
    tpm_limit INTEGER NOT NULL DEFAULT 10000 CHECK (tpm_limit >= 1),
    rpd_limit INTEGER NOT NULL DEFAULT 10 CHECK (rpd_limit >= 0),
    headroom_rpd INTEGER NOT NULL DEFAULT 0 CHECK (headroom_rpd >= 0),
    min_interval_seconds REAL NOT NULL DEFAULT 21.0 CHECK (min_interval_seconds >= 0.0),
    enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    notes TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL,
    PRIMARY KEY (project_scope, model_id)
);

CREATE TABLE IF NOT EXISTS gemini_api_request_ledger (
    request_id TEXT PRIMARY KEY,
    job_id TEXT REFERENCES generation_jobs(job_id) ON DELETE SET NULL,
    story_id TEXT,
    project_scope TEXT NOT NULL DEFAULT 'default',
    model_id TEXT NOT NULL,
    voice_profile_id TEXT,
    voice_id TEXT,
    character_id TEXT,
    turn_id TEXT,
    cache_key TEXT,
    quota_day_pt TEXT NOT NULL,
    requested_at_epoch REAL NOT NULL,
    requested_at_iso TEXT NOT NULL,
    estimated_tokens INTEGER NOT NULL DEFAULT 0 CHECK (estimated_tokens >= 0),
    status TEXT NOT NULL CHECK (
        status IN (
            'reserved',
            'succeeded',
            'rate_limited_429',
            'daily_quota_exhausted',
            'unavailable_503',
            'network_error',
            'failed',
            'local_error'
        )
    ),
    http_status INTEGER,
    retry_delay_seconds REAL,
    error_category TEXT,
    error_message TEXT,
    completed_at_iso TEXT
);

CREATE INDEX IF NOT EXISTS idx_gemini_ledger_model_day
    ON gemini_api_request_ledger (project_scope, model_id, quota_day_pt, requested_at_epoch);
CREATE INDEX IF NOT EXISTS idx_gemini_ledger_job
    ON gemini_api_request_ledger (job_id, status);

CREATE TABLE IF NOT EXISTS gemini_model_daily_state (
    project_scope TEXT NOT NULL DEFAULT 'default',
    model_id TEXT NOT NULL,
    quota_day_pt TEXT NOT NULL,
    local_reserved_count INTEGER NOT NULL DEFAULT 0 CHECK (local_reserved_count >= 0),
    local_succeeded_count INTEGER NOT NULL DEFAULT 0 CHECK (local_succeeded_count >= 0),
    provider_daily_exhausted INTEGER NOT NULL DEFAULT 0 CHECK (provider_daily_exhausted IN (0, 1)),
    provider_cooldown_until_epoch REAL NOT NULL DEFAULT 0.0,
    next_eligible_retry_iso TEXT,
    last_error_category TEXT,
    last_error_message TEXT,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (project_scope, model_id, quota_day_pt)
);

CREATE TABLE IF NOT EXISTS generation_job_quota_state (
    job_id TEXT PRIMARY KEY REFERENCES generation_jobs(job_id) ON DELETE CASCADE,
    project_scope TEXT NOT NULL DEFAULT 'default',
    allocation_json TEXT NOT NULL DEFAULT '{}',
    completed_turns_count INTEGER NOT NULL DEFAULT 0 CHECK (completed_turns_count >= 0),
    total_turns_count INTEGER NOT NULL DEFAULT 0 CHECK (total_turns_count >= 0),
    completed_turn_ids_json TEXT NOT NULL DEFAULT '[]',
    remaining_turn_ids_json TEXT NOT NULL DEFAULT '[]',
    blocked_model_id TEXT,
    quota_category TEXT,
    next_eligible_retry_iso TEXT,
    pause_reason TEXT,
    updated_at TEXT NOT NULL
);
