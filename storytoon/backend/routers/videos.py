"""Video export listing, metadata inspection, & safe allowlisted MP4 download endpoints."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse

from storytoon.asset_database import get_connection, validate_relative_asset_path
from storytoon.video_config import get_ffmpeg

router = APIRouter(prefix="/api/videos", tags=["videos"])


def _load_registry_exports(registry_path: Path) -> dict[str, Any]:
    if registry_path.is_file():
        return json.loads(registry_path.read_text(encoding="utf-8")).get("exports", {})
    return {}


def _resolve_safe_output_mp4(raw_output_path: str, base_root: Path) -> Path:
    norm = validate_relative_asset_path(raw_output_path)
    assert norm is not None
    if not norm.startswith("output/") or Path(norm).suffix.lower() != ".mp4":
        raise ValueError(f"Unsafe or non-MP4 export path rejected: {raw_output_path!r}")
    if any(part.startswith(".") for part in Path(norm).parts):
        raise ValueError(f"Hidden dotfile path rejected: {raw_output_path!r}")
    output_root = (base_root / "output").resolve()
    candidate = (base_root / norm).resolve()
    if not candidate.is_relative_to(output_root):
        raise ValueError("Resolved video path escapes 'output/' directory.")
    return candidate


def _hydrate_video_row(row: Any, reg_exports: dict[str, Any], base_root: Path) -> dict[str, Any]:
    eid = row["export_id"]
    reg = reg_exports.get(eid, {})
    raw_path = row["output_path"]
    exists = False
    try:
        safe_p = _resolve_safe_output_mp4(raw_path, base_root)
        exists = safe_p.is_file()
    except Exception:
        exists = False
    rev_status = reg.get("review_status") or ("review_only" if row["export_status"] == "validated" else row["export_status"])
    is_test_only = bool(rev_status == "test_only" or row["job_is_test_only"])
    return {
        "video_id": eid,
        "export_id": eid,
        "project_id": row["project_id"],
        "story_id": row["story_id"],
        "title": row["story_title"] or row["project_title"] or eid,
        "language": row["language"],
        "resolution": row["resolution"],
        "fps": int(row["fps"]),
        "output_path": raw_path,
        "file_exists": exists,
        "duration_seconds": row["actual_duration_seconds"],
        "checksum_sha256": row["checksum_sha256"],
        "export_status": row["export_status"],
        "review_status": rev_status,
        "is_test_only": is_test_only,
        "audio_source": reg.get("audio_source"),
        "job_id": row["job_id"],
        "stream_url": f"/api/videos/{eid}/stream",
        "thumbnail_url": f"/api/videos/{eid}/thumbnail",
        "download_url": f"/api/videos/{eid}/download",
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


@router.get("")
def list_videos(request: Request, language: str | None = None, test_only: bool | None = None) -> dict:
    settings = request.app.state.settings
    worker = request.app.state.worker
    reg_exports = _load_registry_exports(worker.registry_json_path)

    sql = """
        SELECT v.*, p.story_id, p.title AS project_title, s.title AS story_title,
               j.job_id, COALESCE(j.is_test_only, 0) AS job_is_test_only
        FROM video_exports v
        JOIN projects p ON p.project_id = v.project_id
        LEFT JOIN stories s ON s.story_id = p.story_id
        LEFT JOIN generation_jobs j ON j.video_export_id = v.export_id
    """
    params: list[Any] = []
    if language:
        sql += " WHERE v.language = ?"
        params.append(language)
    sql += " ORDER BY v.updated_at DESC, v.export_id ASC;"

    with get_connection(settings.db_path) as conn:
        rows = conn.execute(sql, params).fetchall()

    items = [_hydrate_video_row(r, reg_exports, settings.base_root) for r in rows]
    if test_only is not None:
        items = [it for it in items if it["is_test_only"] is test_only]
    return {"count": len(items), "videos": items}


@router.get("/{video_id}")
def get_video(video_id: str, request: Request) -> dict:
    settings = request.app.state.settings
    worker = request.app.state.worker
    reg_exports = _load_registry_exports(worker.registry_json_path)
    with get_connection(settings.db_path) as conn:
        row = conn.execute(
            """
            SELECT v.*, p.story_id, p.title AS project_title, s.title AS story_title,
                   j.job_id, COALESCE(j.is_test_only, 0) AS job_is_test_only
            FROM video_exports v
            JOIN projects p ON p.project_id = v.project_id
            LEFT JOIN stories s ON s.story_id = p.story_id
            LEFT JOIN generation_jobs j ON j.video_export_id = v.export_id
            WHERE v.export_id = ?;
            """,
            (video_id,),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail=f"Unknown video_id: {video_id!r}")
    return _hydrate_video_row(row, reg_exports, settings.base_root)


@router.get("/{video_id}/download")
def download_video(video_id: str, request: Request) -> FileResponse:
    settings = request.app.state.settings
    with get_connection(settings.db_path) as conn:
        row = conn.execute(
            "SELECT export_id, output_path FROM video_exports WHERE export_id = ?;",
            (video_id,),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail=f"Unknown video_id: {video_id!r}")

    try:
        safe_file = _resolve_safe_output_mp4(row["output_path"], settings.base_root.resolve())
    except ValueError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    if not safe_file.is_file():
        raise HTTPException(status_code=404, detail=f"Registered video file missing on disk: {row['output_path']}")

    return FileResponse(
        path=str(safe_file),
        media_type="video/mp4",
        filename=f"{video_id}.mp4",
    )


def _lookup_safe_video_file(video_id: str, request: Request) -> Path:
    settings = request.app.state.settings
    with get_connection(settings.db_path) as conn:
        row = conn.execute(
            "SELECT export_id, output_path FROM video_exports WHERE export_id = ?;",
            (video_id,),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail=f"Unknown video_id: {video_id!r}")
    try:
        safe_file = _resolve_safe_output_mp4(row["output_path"], settings.base_root.resolve())
    except ValueError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if not safe_file.is_file():
        raise HTTPException(status_code=404, detail=f"Registered video file missing on disk: {row['output_path']}")
    return safe_file


@router.get("/{video_id}/stream")
def stream_video(video_id: str, request: Request) -> StreamingResponse:
    """Serve allowlisted MP4 playback with HTTP Range (206 Partial Content) support for browser seeking."""
    safe_file = _lookup_safe_video_file(video_id, request)
    file_size = safe_file.stat().st_size
    range_header = request.headers.get("range") or request.headers.get("Range")

    start = 0
    end = max(0, file_size - 1)
    status_code = 200

    if range_header and file_size > 0:
        m = re.match(r"bytes=(\d*)-(\d*)", range_header.strip())
        if not m:
            raise HTTPException(status_code=416, detail="Invalid Range header.")
        raw_start, raw_end = m.group(1), m.group(2)
        if raw_start:
            start = int(raw_start)
            end = int(raw_end) if raw_end else file_size - 1
        elif raw_end:
            suffix_len = int(raw_end)
            start = max(0, file_size - suffix_len)
            end = file_size - 1
        if start < 0 or start >= file_size or end < start:
            raise HTTPException(status_code=416, detail="Requested Range not satisfiable.")
        end = min(end, file_size - 1)
        status_code = 206

    content_length = max(0, (end - start) + 1) if file_size > 0 else 0

    def _iter_chunks():
        chunk_size = 256 * 1024
        with open(safe_file, "rb") as fh:
            fh.seek(start)
            remaining = content_length
            while remaining > 0:
                data = fh.read(min(chunk_size, remaining))
                if not data:
                    break
                remaining -= len(data)
                yield data

    headers = {
        "Accept-Ranges": "bytes",
        "Content-Length": str(content_length),
        "Content-Disposition": f'inline; filename="{video_id}.mp4"',
    }
    if status_code == 206:
        headers["Content-Range"] = f"bytes {start}-{end}/{file_size}"

    return StreamingResponse(
        _iter_chunks(),
        status_code=status_code,
        media_type="video/mp4",
        headers=headers,
    )


@router.get("/{video_id}/thumbnail")
def get_video_thumbnail(video_id: str, request: Request) -> FileResponse:
    """Return a cached JPEG thumbnail extracted safely from the validated MP4."""
    safe_file = _lookup_safe_video_file(video_id, request)
    base_root = request.app.state.settings.base_root.resolve()
    safe_vid_name = re.sub(r"[^a-zA-Z0-9_-]", "_", video_id)
    thumb_dir = (base_root / "output" / "thumbnails").resolve()
    thumb_dir.mkdir(parents=True, exist_ok=True)
    thumb_path = thumb_dir / f"{safe_vid_name}.jpg"

    needs_gen = (not thumb_path.is_file()) or (thumb_path.stat().st_mtime < safe_file.stat().st_mtime)
    if needs_gen:
        ffmpeg = get_ffmpeg()
        tmp_thumb = thumb_path.with_suffix(".tmp.jpg")
        for seek_ts in ("1.0", "0.2", "0.0"):
            subprocess.run(
                [
                    ffmpeg, "-y", "-v", "error",
                    "-ss", seek_ts, "-i", str(safe_file),
                    "-frames:v", "1", "-vf", "scale=640:360", "-q:v", "4",
                    str(tmp_thumb),
                ],
                check=False,
            )
            if tmp_thumb.is_file() and tmp_thumb.stat().st_size > 0:
                tmp_thumb.replace(thumb_path)
                break
        if not thumb_path.is_file():
            raise HTTPException(status_code=500, detail=f"Unable to extract thumbnail for {video_id!r}.")

    return FileResponse(path=str(thumb_path), media_type="image/jpeg")
