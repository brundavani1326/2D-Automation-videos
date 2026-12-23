-- StoryToon Phase 10A Migration 001 Rollback: Drop Phase 10A tables only, preserving all 16 core tables
PRAGMA foreign_keys = ON;

DROP TABLE IF EXISTS generation_job_events;
DROP TABLE IF EXISTS generation_jobs;
DROP TABLE IF EXISTS story_blueprints;
DROP TABLE IF EXISTS schema_migrations;
