"""Health & Dashboard summary routes."""

from __future__ import annotations

from fastapi import APIRouter, Request

from storytoon.asset_database import get_connection
from storytoon.automation.human_approval_workflow import build_asset_approval_inventory
from storytoon.automation.production_preflight import inspect_gemini_api_readiness
from storytoon.backend.services.magnific_extension import MagnificRegistryAdapter

router = APIRouter(prefix="/api", tags=["health-and-dashboard"])


@router.get("/health")
def get_health(request: Request) -> dict:
    settings = request.app.state.settings
    worker = request.app.state.worker
    with get_connection(settings.db_path) as conn:
        integrity = conn.execute("PRAGMA integrity_check;").fetchone()[0]
    return {
        "ok": True,
        "service": "storytoon-phase10a-backend",
        "host": settings.host,
        "port": settings.port,
        "worker_running": worker.is_running,
        "active_job_id": worker.active_job_id,
        "database_integrity": integrity,
        "live_gemini_calls_during_boot": 0,
    }


@router.get("/dashboard")
def get_dashboard(request: Request) -> dict:
    settings = request.app.state.settings
    worker = request.app.state.worker
    inv = build_asset_approval_inventory(
        db_path=settings.db_path,
        ledger_path=settings.ledger_path,
        base_root=settings.base_root,
    )
    gemini = inspect_gemini_api_readiness(db_path=settings.db_path)
    with get_connection(settings.db_path) as conn:
        stories_cnt = conn.execute("SELECT COUNT(*) FROM stories;").fetchone()[0]
        approved_stories = conn.execute("SELECT COUNT(*) FROM stories WHERE review_status='approved';").fetchone()[0]
        videos_cnt = conn.execute("SELECT COUNT(*) FROM video_exports;").fetchone()[0]
        job_rows = conn.execute("SELECT status, COUNT(*) AS cnt FROM generation_jobs GROUP BY status;").fetchall()
    return {
        "assets": {
            "total": inv["total_assets"],
            "summary_counts": inv["summary_counts"],
        },
        "stories": {
            "total": stories_cnt,
            "approved": approved_stories,
        },
        "videos": {
            "total_exports": videos_cnt,
        },
        "generation_jobs_by_status": {r["status"]: r["cnt"] for r in job_rows},
        "worker": {
            "running": worker.is_running,
            "active_job_id": worker.active_job_id,
        },
        "gemini": {
            "api_key_configured": gemini["api_key_configured"],
            "text_generation_model": gemini["text_generation_model"],
            "primary_tts_model": gemini["primary_tts_model"],
            "edge_tts_fallback_disabled": True,
            "preserved_voices": gemini["preserved_voice_identities"],
        },
        "magnific_extension": MagnificRegistryAdapter.capabilities(),
    }
