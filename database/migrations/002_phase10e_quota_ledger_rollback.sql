-- StoryToon Phase 10E Migration 002 Rollback: Drop Phase 10E quota tables while preserving Phase 10A and core tables
PRAGMA foreign_keys = ON;

DROP TABLE IF EXISTS generation_job_quota_state;
DROP TABLE IF EXISTS gemini_model_daily_state;
DROP TABLE IF EXISTS gemini_api_request_ledger;
DROP TABLE IF EXISTS gemini_quota_limits;
