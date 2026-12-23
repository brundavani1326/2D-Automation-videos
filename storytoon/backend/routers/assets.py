"""Asset inventory, character/background/voice listings, approval reuse, & Magnific import extension."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse

from storytoon.asset_database import get_connection, validate_relative_asset_path
from storytoon.asset_repository import AssetRepository
from storytoon.automation.human_approval_workflow import (
    ApprovalWorkflowError,
    build_asset_approval_inventory,
    record_asset_review,
)
from storytoon.backend.schemas import AssetReviewRequest, MagnificAssetBundleRequest, MagnificUploadRequest
from storytoon.backend.services.magnific_extension import (
    SUPPORTED_MAGNIFIC_IMAGE_EXTENSIONS,
    MagnificRegistryAdapter,
)

router = APIRouter(prefix="/api/assets", tags=["assets"])


@router.get("")
def get_all_assets(request: Request) -> dict:
    settings = request.app.state.settings
    inv = build_asset_approval_inventory(
        db_path=settings.db_path,
        ledger_path=settings.ledger_path,
        base_root=settings.base_root,
    )
    return {
        "total_assets": inv["total_assets"],
        "summary_counts": inv["summary_counts"],
        "items": inv["items"],
    }


@router.get("/characters")
def get_characters(request: Request, approval_status: str | None = None) -> dict:
    settings = request.app.state.settings
    repo = AssetRepository(db_path=settings.db_path, base_root=settings.base_root)
    chars = repo.list_characters(approval_status=approval_status)
    with get_connection(settings.db_path) as conn:
        exprs = [dict(r) for r in conn.execute("SELECT * FROM character_expressions ORDER BY character_id, emotion_name;").fetchall()]
        anims = [dict(r) for r in conn.execute("SELECT * FROM character_animations ORDER BY character_id, animation_name;").fetchall()]
    for c in chars:
        cid = c["character_id"]
        c["expressions"] = [e for e in exprs if e["character_id"] == cid]
        c["animations"] = [a for a in anims if a["character_id"] == cid]
    return {"count": len(chars), "characters": chars}


@router.get("/backgrounds")
def get_backgrounds(request: Request, approval_status: str | None = None) -> dict:
    settings = request.app.state.settings
    repo = AssetRepository(db_path=settings.db_path, base_root=settings.base_root)
    bgs = repo.list_backgrounds(approval_status=approval_status)
    return {"count": len(bgs), "backgrounds": bgs}


@router.get("/themes")
def get_themes(request: Request) -> dict:
    settings = request.app.state.settings
    with get_connection(settings.db_path) as conn:
        rows = conn.execute(
            """
            SELECT theme_id, theme_name, description, target_audience, minimum_age, maximum_age,
                   target_duration_seconds, maximum_duration_seconds, version, created_at, updated_at
            FROM themes
            ORDER BY theme_id;
            """
        ).fetchall()
    return {"count": len(rows), "themes": [dict(r) for r in rows]}


@router.get("/media")
def get_allowlisted_asset_media(request: Request, path: str = Query(..., min_length=1, max_length=320)) -> FileResponse:
    """Safely serve validated image/SVG files strictly inside 'assets/' for frontend previews."""
    settings = request.app.state.settings
    try:
        norm = validate_relative_asset_path(path)
    except ValueError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if not norm or not norm.startswith("assets/"):
        raise HTTPException(status_code=403, detail="Access denied: asset preview path must live under 'assets/'.")
    parts = Path(norm).parts
    if any(p.startswith(".") for p in parts):
        raise HTTPException(status_code=403, detail="Access denied: hidden dotfiles are restricted.")
    ext = Path(norm).suffix.lower()
    if ext not in SUPPORTED_MAGNIFIC_IMAGE_EXTENSIONS:
        raise HTTPException(status_code=403, detail=f"Access denied: unsupported preview file type {ext!r}.")

    base_root = settings.base_root.resolve()
    assets_root = (base_root / "assets").resolve()
    candidate = (base_root / norm).resolve()
    if not candidate.is_relative_to(assets_root):
        raise HTTPException(status_code=403, detail="Access denied: resolved path escapes 'assets/' root.")
    if not candidate.is_file():
        raise HTTPException(status_code=404, detail=f"Asset file not found: {norm}")

    mime_map = {
        ".svg": "image/svg+xml",
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
    }
    return FileResponse(path=str(candidate), media_type=mime_map.get(ext, "application/octet-stream"))


@router.get("/voices")
def get_voices(request: Request, language: str | None = None) -> dict:
    settings = request.app.state.settings
    base_root = settings.base_root.resolve()
    clauses = ["voice_provider = 'google_gemini_tts'", "is_active = 1"]
    params: list = []
    if language:
        clauses.append("language = ?")
        params.append(language)
    where = "WHERE " + " AND ".join(clauses)
    with get_connection(settings.db_path) as conn:
        rows = conn.execute(f"SELECT * FROM voice_profiles {where} ORDER BY voice_profile_id;", params).fetchall()
    items = []
    for r in rows:
        d = dict(r)
        d["supported_emotions"] = json.loads(d.pop("supported_emotions_json", "[]") or "[]")
        d["supported_models"] = json.loads(d.pop("supported_models_json", "[]") or "[]")
        sample_rel = d.get("preview_audio_path") or ""
        sample_ok = False
        if sample_rel:
            try:
                norm = validate_relative_asset_path(sample_rel)
                if norm and (norm.startswith("output/") or norm.startswith("assets/")):
                    sample_ok = (base_root / norm).resolve().is_file()
            except Exception:
                sample_ok = False
        d["sample_available"] = sample_ok
        d["sample_url"] = f"/api/assets/voices/{d['voice_profile_id']}/sample" if sample_ok else None
        items.append(d)
    return {"count": len(items), "provider": "google_gemini_tts", "voices": items}


@router.get("/voices/{voice_profile_id}/sample")
def get_voice_sample(voice_profile_id: str, request: Request) -> FileResponse:
    """Stream existing verified voice preview sample (.mp3/.wav) safely by DB voice_profile_id."""
    settings = request.app.state.settings
    with get_connection(settings.db_path) as conn:
        row = conn.execute(
            "SELECT voice_profile_id, preview_audio_path FROM voice_profiles WHERE voice_profile_id = ? AND voice_provider = 'google_gemini_tts';",
            (voice_profile_id,),
        ).fetchone()
    if not row or not row["preview_audio_path"]:
        raise HTTPException(status_code=404, detail=f"No sample audio registered for voice profile {voice_profile_id!r}.")
    try:
        norm = validate_relative_asset_path(row["preview_audio_path"])
    except ValueError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if not norm or not (norm.startswith("output/") or norm.startswith("assets/")):
        raise HTTPException(status_code=403, detail="Access denied: voice sample outside allowed directories.")
    ext = Path(norm).suffix.lower()
    if ext not in (".mp3", ".wav"):
        raise HTTPException(status_code=403, detail=f"Unsupported voice sample format {ext!r}.")

    base_root = settings.base_root.resolve()
    cand = (base_root / norm).resolve()
    if not (cand.is_relative_to((base_root / "output").resolve()) or cand.is_relative_to((base_root / "assets").resolve())):
        raise HTTPException(status_code=403, detail="Access denied: resolved voice sample escapes allowed roots.")
    if not cand.is_file():
        raise HTTPException(status_code=404, detail=f"Voice sample file missing on disk: {norm}")
    return FileResponse(path=str(cand), media_type="audio/mpeg" if ext == ".mp3" else "audio/wav")


@router.post("/review")
def post_asset_review(req: AssetReviewRequest, request: Request) -> dict:
    settings = request.app.state.settings
    try:
        rec = record_asset_review(
            asset_type=req.asset_type,
            asset_id=req.asset_id,
            review_status=req.review_status,
            reviewer=req.reviewer,
            comments=req.comments,
            explicit_user_action=req.confirm_human_review,
            db_path=settings.db_path,
            ledger_path=settings.ledger_path,
            base_root=settings.base_root,
        )
        return {"ok": True, "record": rec}
    except ApprovalWorkflowError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/magnific")
def get_magnific_extension_status() -> dict:
    return MagnificRegistryAdapter.capabilities()


@router.post("/magnific/import-manifest")
def post_magnific_import(req: MagnificAssetBundleRequest, request: Request, register: bool = False) -> dict:
    settings = request.app.state.settings
    adapter = MagnificRegistryAdapter(db_path=settings.db_path, base_root=settings.base_root)
    try:
        if not register:
            return adapter.validate_bundle_manifest(req)
        return adapter.register_imported_bundle(req)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/magnific/upload")
def post_magnific_upload(req: MagnificUploadRequest, request: Request) -> dict:
    settings = request.app.state.settings
    adapter = MagnificRegistryAdapter(db_path=settings.db_path, base_root=settings.base_root)
    try:
        return adapter.upload_and_register(req)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
