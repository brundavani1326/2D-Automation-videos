# StoryToon Phase 10A — FastAPI Backend & Automation Integration

## Overview

Modular FastAPI backend (`storytoon/backend/`) connecting StoryToon's SQLite asset registry, human approval ledger, dialogue-focused Panchatantra script analysis, Google Gemini voice synthesis, and resumable Full HD Chromium/FFmpeg rendering pipeline behind a loopback-only HTTP JSON API.

## Architecture Modules

- `storytoon/backend/app.py`: FastAPI application factory (`create_app`) with lifespan DB migration and persistent single worker lifecycle.
- `storytoon/backend/config.py`: `BackendSettings` (loopback binding `127.0.0.1:8000`, CORS for local React dev servers, per-job API budgets) and `DialogueCartoonProfile` (ages 4–12, 180–240s target, `>=80%` dialogue, max 3 principal characters, 5–6 scenes, simple actions only).
- `storytoon/backend/migrations.py` + `database/migrations/001_phase10a_backend_jobs.sql`: Idempotent transactional migration adding `schema_migrations`, `story_blueprints`, `generation_jobs`, and `generation_job_events` (with verified pre-migration SQLite backup and reversible rollback SQL).
- `storytoon/backend/schemas.py`: Strict Pydantic v2 schemas (`extra="forbid"`) rejecting client-supplied `ready_for_production`, timeline payloads, or output paths.
- `storytoon/backend/services/story_analysis_service.py`: Plain story prose & structured script ingestion, blueprint persistence/deduplication, Gemini/deterministic analysis, dialogue profile evaluation, and DB-driven asset/missing-asset reporting.
- `storytoon/backend/services/generation_worker.py`: Single persistent queue worker executing staged pipelines into isolated `output/backend_jobs/<job_id>/` directories with duplicate-job guards, cooperative cancellation, checkpoint resume, restart recovery, and per-job API budget accounting.
- `storytoon/backend/services/magnific_extension.py`: Future-ready local import & manifest validator (`MagnificRegistryAdapter`) registering locally placed artist assets under `assets/` strictly as `pending_review` (does not invent or call live Magnific APIs).
- `storytoon/backend/server.py` + `start_backend.ps1`: Loopback-only Uvicorn launcher.

## API Endpoints

- `GET /api/health` — Backend health, worker liveness, SQLite integrity check.
- `GET /api/dashboard` — Counts for assets, approvals, stories, exports, worker state, Gemini readiness, and Magnific adapter status.
- `GET /api/assets` — Combined human-approval inventory across all tracked assets.
- `GET /api/assets/characters` — Characters with expressions and animations.
- `GET /api/assets/backgrounds` — Backgrounds (`v1` and `v2`) with walkable metadata.
- `GET /api/assets/voices` — Active Google Gemini voice profiles (`sulafat`, `achird`, `leda`, `puck`).
- `POST /api/assets/review` — Explicit human review action (`confirm_human_review=true` required).
- `GET /api/assets/magnific` & `POST /api/assets/magnific/import-manifest` — Magnific extension readiness & local artwork manifest validation/registration (`pending_review`).
- `POST /api/stories`, `GET /api/stories`, `GET /api/stories/{story_id}` — Submit plain prose or structured scripts cleanly without auto-approval.
- `POST /api/stories/{story_id}/analyze` — Analyze once and persist blueprint; reuses cached blueprint for unchanged script/mode.
- `GET /api/stories/{story_id}/storyboard` — Resolved scene breakdown, selected assets, dialogue profile metrics, and missing-asset report.
- `POST /api/stories/{story_id}/approve` — Explicit human script approval tied strictly to current SHA-256 checksum.
- `POST /api/generation/preflight` — Authoritative backend validation of script approval, asset checksums, speech cache coverage, and per-job API budget.
- `POST /api/generation/jobs`, `GET /api/generation/jobs`, `GET /api/generation/jobs/{job_id}` — Enqueue jobs, inspect progress `%` and granular stage events.
- `POST /api/generation/jobs/{job_id}/resume`, `POST /api/generation/jobs/{job_id}/cancel` — Cooperative cancellation & checkpoint resume.
- `GET /api/videos`, `GET /api/videos/{video_id}`, `GET /api/videos/{video_id}/download` — Safe allowlisted MP4 metadata & downloads (explicitly flagging `is_test_only` and `review_status`).

## Windows Startup Command

```powershell
.venv\Scripts\python.exe -W error::RuntimeWarning -m storytoon.backend.server --host 127.0.0.1 --port 8000
```
Or detached launcher:
```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\start_backend.ps1
```
