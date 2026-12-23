"""FastAPI application factory for StoryToon Phase 10A Automation Backend."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from storytoon.automation.video_export_validator import EXTENDED_REGISTRY_JSON
from storytoon.backend.config import BackendSettings
from storytoon.backend.migrations import apply_phase10a_migrations, apply_phase10e_migrations
from storytoon.backend.routers import assets, generation, health, stories, videos
from storytoon.backend.services.generation_worker import SingleGenerationWorker


def create_app(
    settings: BackendSettings | None = None,
    *,
    registry_json_path: Path = EXTENDED_REGISTRY_JSON,
    start_worker: bool = True,
    create_migration_backup: bool = True,
) -> FastAPI:
    """Create configured FastAPI app with idempotent DB migration & persistent single worker."""
    cfg = settings or BackendSettings.from_env()
    worker = SingleGenerationWorker(settings=cfg, registry_json_path=registry_json_path)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        apply_phase10a_migrations(cfg.db_path, create_backup_if_unapplied=create_migration_backup)
        apply_phase10e_migrations(cfg.db_path, create_backup_if_unapplied=create_migration_backup)
        if start_worker:
            worker.start()
        try:
            yield
        finally:
            if start_worker:
                worker.stop()

    app = FastAPI(
        title="StoryToon Automation Backend API",
        version="10A.1.0",
        description=(
            "Modular FastAPI backend integrating StoryToon script analysis, dialogue-focused "
            "children's cartoon rules, SQLite asset selection, human approval gates, Google Gemini "
            "voices, and resumable Full HD MP4 video generation."
        ),
        lifespan=lifespan,
    )
    app.state.settings = cfg
    app.state.worker = worker

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(cfg.cors_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "Accept"],
    )

    app.include_router(health.router)
    app.include_router(assets.router)
    app.include_router(stories.router)
    app.include_router(generation.router)
    app.include_router(videos.router)
    return app
