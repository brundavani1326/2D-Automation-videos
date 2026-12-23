"""Preflight & generation job lifecycle routes."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from storytoon.backend.schemas import GenerationJobCreateRequest, JobResumeRequest, PreflightRequest
from storytoon.backend.services.generation_worker import DuplicateJobConflictError, JobStateTransitionError

router = APIRouter(prefix="/api/generation", tags=["generation"])


@router.get("/quota")
def get_quota_status(request: Request, headroom_rpd: int | None = None) -> dict:
    worker = request.app.state.worker
    return worker.get_quota_status(headroom_rpd=headroom_rpd)


@router.post("/preflight")
def post_preflight(req: PreflightRequest, request: Request) -> dict:
    worker = request.app.state.worker
    try:
        return worker.run_preflight(
            story_id=req.story_id,
            language=req.language,
            mode=req.mode,
            audio_mode=req.audio_mode,
            api_authorized=req.api_authorized,
            max_api_budget=req.max_api_budget,
            allow_mid_episode_fallback=req.allow_mid_episode_fallback,
            headroom_rpd=req.headroom_rpd,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/jobs", status_code=201)
def create_generation_job(req: GenerationJobCreateRequest, request: Request) -> dict:
    worker = request.app.state.worker
    try:
        return worker.create_job(
            story_id=req.story_id,
            language=req.language,
            mode=req.mode,
            audio_mode=req.audio_mode,
            api_authorized=req.api_authorized,
            max_api_budget=req.max_api_budget,
            workers=req.workers,
            max_frames=req.max_frames,
            allow_mid_episode_fallback=req.allow_mid_episode_fallback,
            headroom_rpd=req.headroom_rpd,
        )
    except DuplicateJobConflictError as exc:
        raise HTTPException(status_code=409, detail={"message": str(exc), "existing_job_id": exc.existing_job_id}) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/jobs")
def list_generation_jobs(request: Request, story_id: str | None = None, status: str | None = None) -> dict:
    worker = request.app.state.worker
    jobs = worker.list_jobs(story_id=story_id, status=status)
    return {"count": len(jobs), "jobs": jobs}


@router.get("/jobs/{job_id}")
def get_generation_job(job_id: str, request: Request) -> dict:
    worker = request.app.state.worker
    try:
        return worker.get_job(job_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/jobs/{job_id}/resume")
def resume_generation_job(job_id: str, request: Request, req: JobResumeRequest | None = None) -> dict:
    worker = request.app.state.worker
    try:
        return worker.resume_job(
            job_id,
            api_authorized=req.api_authorized if req else None,
            max_api_budget=req.max_api_budget if req else None,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except JobStateTransitionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/jobs/{job_id}/cancel")
def cancel_generation_job(job_id: str, request: Request) -> dict:
    worker = request.app.state.worker
    try:
        return worker.cancel_job(job_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except JobStateTransitionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
