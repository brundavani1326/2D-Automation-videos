"""Story ingestion, Gemini/deterministic analysis, storyboard inspection, & human approval endpoints."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from storytoon.automation.human_approval_workflow import ApprovalWorkflowError, record_script_review
from storytoon.backend.schemas import StoryAnalyzeRequest, StoryApproveRequest, StoryCreateRequest
from storytoon.backend.services.story_analysis_service import (
    analyze_and_persist_story,
    get_latest_persisted_blueprint,
    inspect_story_asset_readiness,
    register_or_update_story_from_api,
)
from storytoon.story_repository import (
    DuplicateStoryError,
    StoryRepository,
    StoryRepositoryError,
    compute_script_checksum,
)

router = APIRouter(prefix="/api/stories", tags=["stories"])


@router.post("", status_code=201)
def create_story(req: StoryCreateRequest, request: Request) -> dict:
    settings = request.app.state.settings
    try:
        return register_or_update_story_from_api(
            req,
            db_path=settings.db_path,
            profile_defaults=settings.cartoon_profile,
        )
    except DuplicateStoryError as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "message": str(exc),
                "existing_story_id": exc.existing_story_id,
                "conflict_field": exc.conflict_field,
                "existing_title": exc.existing_title,
            },
        ) from exc
    except (StoryRepositoryError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("")
def list_stories(request: Request, theme_id: str | None = None, review_status: str | None = None) -> dict:
    settings = request.app.state.settings
    repo = StoryRepository(db_path=settings.db_path)
    items = repo.list_stories(theme_id=theme_id, review_status=review_status)
    return {"count": len(items), "stories": items}


@router.get("/{story_id}")
def get_story(story_id: str, request: Request) -> dict:
    settings = request.app.state.settings
    repo = StoryRepository(db_path=settings.db_path)
    try:
        story = repo.get_story(story_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    latest_bp = get_latest_persisted_blueprint(story_id, db_path=settings.db_path)
    readiness = (
        inspect_story_asset_readiness(
            latest_bp["blueprint"],
            story_id=story_id,
            ledger_path=settings.ledger_path,
            db_path=settings.db_path,
            base_root=settings.base_root,
        )
        if latest_bp
        else None
    )
    return {
        "story": story,
        "latest_blueprint_id": latest_bp["blueprint_id"] if latest_bp else None,
        "dialogue_profile_report": latest_bp["generation_profile"] if latest_bp else None,
        "asset_readiness": readiness,
    }


@router.post("/{story_id}/analyze")
def analyze_story(story_id: str, req: StoryAnalyzeRequest, request: Request) -> dict:
    settings = request.app.state.settings
    injected_client = getattr(request.app.state, "mock_gemini_client", None)
    try:
        return analyze_and_persist_story(
            story_id,
            analysis_mode=req.analysis_mode,
            api_authorized=req.api_authorized,
            allow_live_setting=settings.allow_live_gemini_analysis,
            consolidate_backgrounds=req.consolidate_backgrounds,
            prune_unnecessary_props=req.prune_unnecessary_props,
            force_reanalyze=req.force_reanalyze,
            profile_overrides=req.profile_overrides,
            profile_defaults=settings.cartoon_profile,
            gemini_client=injected_client,
            db_path=settings.db_path,
            ledger_path=settings.ledger_path,
            base_root=settings.base_root,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/{story_id}/storyboard")
def get_storyboard(story_id: str, request: Request) -> dict:
    settings = request.app.state.settings
    repo = StoryRepository(db_path=settings.db_path)
    try:
        story = repo.get_story(story_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    bp_row = get_latest_persisted_blueprint(story_id, db_path=settings.db_path)
    story_lang = "te" if story["language"] == "te" else "en"
    raw_sha = compute_script_checksum(str(story.get("original_script") or "").strip())
    if (
        bp_row is None
        or bp_row["language"] != story_lang
        or (raw_sha and bp_row["script_checksum_sha256"] != raw_sha)
    ):
        analyzed = analyze_and_persist_story(
            story_id,
            analysis_mode="deterministic",
            api_authorized=False,
            db_path=settings.db_path,
            ledger_path=settings.ledger_path,
            base_root=settings.base_root,
        )
        blueprint = analyzed["blueprint"]
        profile_rep = analyzed["dialogue_profile_report"]
        readiness = analyzed["asset_readiness"]
        bp_id = analyzed["blueprint_id"]
    else:
        blueprint = bp_row["blueprint"]
        profile_rep = bp_row["generation_profile"]
        bp_id = bp_row["blueprint_id"]
        readiness = inspect_story_asset_readiness(
            blueprint,
            story_id=story_id,
            ledger_path=settings.ledger_path,
            db_path=settings.db_path,
            base_root=settings.base_root,
        )

    return {
        "story_id": story_id,
        "title": story["title"],
        "language": blueprint["language"],
        "theme_id": story["theme_id"],
        "story_version": story["story_version"],
        "review_status": story["review_status"],
        "target_duration_seconds": story["target_duration_seconds"],
        "original_script": story["original_script"],
        "blueprint_id": bp_id,
        "script_checksum": blueprint["script_checksums"]["normalized_sha256"],
        "script_approval": readiness["script_approval"],
        "moral": blueprint["moral"],
        "scenes": blueprint["scenes"],
        "resolved_scenes": readiness["resolved_scene_plan"]["scenes"],
        "selected_assets": readiness["selected_assets"],
        "missing_assets_report": readiness["missing_assets_report"],
        "pending_approvals": readiness["pending_approvals"],
        "dialogue_profile_report": profile_rep,
    }


@router.post("/{story_id}/approve")
def approve_story(story_id: str, req: StoryApproveRequest, request: Request) -> dict:
    settings = request.app.state.settings
    repo = StoryRepository(db_path=settings.db_path)
    try:
        story = repo.get_story(story_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    # Revalidate current analyzed blueprint checksum on backend (never trust stale checksums!)
    bp_row = get_latest_persisted_blueprint(story_id, db_path=settings.db_path)
    if bp_row is not None:
        actual_sha = bp_row["blueprint"]["script_checksums"]["normalized_sha256"]
        if req.script_checksum != actual_sha:
            raise HTTPException(
                status_code=409,
                detail=f"Script checksum mismatch ({req.script_checksum[:12]} != {actual_sha[:12]}). Refresh storyboard first.",
            )

    try:
        rec = record_script_review(
            story_id=story_id,
            script_checksum=req.script_checksum,
            stage_status=req.stage_status,
            reviewer=req.reviewer,
            language="te" if story["language"] == "te" else "en",
            comments=req.comments,
            script_version=req.script_version,
            explicit_user_action=req.confirm_human_review,
            db_path=settings.db_path,
            ledger_path=settings.ledger_path,
        )
        return {"ok": True, "record": rec}
    except ApprovalWorkflowError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
