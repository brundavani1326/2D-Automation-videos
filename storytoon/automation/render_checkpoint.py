"""Preservation Manifest, Disk Check & Resumable Scene Render Checkpointing (Phase 8)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

from storytoon.asset_database import ROOT, compute_sha256, utc_now_iso
from storytoon.automation.fs_safety import atomic_write_text
from storytoon.scene_video_encoder import validate_video

PHASE7_DIR = ROOT / "output" / "automation_phase7"
PHASE7_MANIFEST_PATH = ROOT / "output" / "audit" / "phase7_outputs_preservation_manifest.json"


def capture_phase7_preservation_manifest(
    *,
    phase7_dir: Path = PHASE7_DIR,
    out_path: Path = PHASE7_MANIFEST_PATH,
    base_root: Path = ROOT,
) -> dict[str, Any]:
    """Record SHA-256 checksums and byte sizes for all current Phase 7 output artifacts."""
    files_list: list[dict[str, Any]] = []
    if phase7_dir.is_dir():
        for fp in sorted(p for p in phase7_dir.rglob("*") if p.is_file()):
            rel = fp.relative_to(base_root).as_posix() if fp.is_relative_to(base_root) else fp.as_posix()
            files_list.append({
                "path": rel,
                "size_bytes": fp.stat().st_size,
                "sha256": compute_sha256(fp),
            })
    manifest = {
        "schema_version": "1.0",
        "captured_at": utc_now_iso(),
        "phase7_file_count": len(files_list),
        "files": files_list,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def check_disk_space(target_dir: Path, *, min_free_gb: float = 1.5) -> dict[str, Any]:
    """Verify sufficient free disk space before launching headless frame capture or encoding."""
    probe = target_dir
    while not probe.exists() and probe.parent != probe:
        probe = probe.parent
    usage = shutil.disk_usage(probe)
    free_gb = round(usage.free / (1024 ** 3), 2)
    if free_gb < min_free_gb:
        raise RuntimeError(f"Insufficient disk space ({free_gb:.2f} GB free); require at least {min_free_gb:.2f} GB.")
    return {"free_gb": free_gb, "min_free_gb": min_free_gb, "sufficient": True}


def partition_timeline_segments(
    master_timeline: dict[str, Any],
    *,
    selected_scenes: list[str] | tuple[str, ...] | None = None,
    max_frames: int | None = None,
    scene_frame_offsets: dict[str, int] | None = None,
) -> list[dict[str, Any]]:
    """Partition master_timeline frames cleanly into deterministic contiguous scene render segments."""
    fps = int(master_timeline.get("fps", 30))
    frames = master_timeline.get("frames", [])
    total_frames = int(master_timeline["total_frames"])
    if not frames or total_frames <= 0:
        raise ValueError("Cannot partition empty master timeline.")

    raw_spans: list[tuple[str, int, int]] = []
    cur_sid = frames[0]["scene_id"]
    s_i = 0
    for idx, fr in enumerate(frames):
        if fr["scene_id"] != cur_sid:
            raw_spans.append((cur_sid, s_i, idx))
            cur_sid = fr["scene_id"]
            s_i = idx
    raw_spans.append((cur_sid, s_i, len(frames)))

    selected_set = set(selected_scenes) if selected_scenes else None
    remaining_cap = int(max_frames) if max_frames is not None else None
    offsets = dict(scene_frame_offsets or {})
    segments: list[dict[str, Any]] = []
    seg_idx = 0
    for sid, f0, f1 in raw_spans:
        if selected_set is not None and sid not in selected_set:
            continue
        if sid in offsets:
            off = max(0, int(offsets[sid]))
            f0 = min(f1, f0 + off)
        if remaining_cap is not None:
            if remaining_cap <= 0:
                break
            f1 = min(f1, f0 + remaining_cap)
            remaining_cap -= (f1 - f0)
        if f1 <= f0:
            continue
        seg_idx += 1
        segments.append({
            "seg_index": seg_idx,
            "seg_id": f"seg_{seg_idx:02d}_{sid}",
            "scene_id": sid,
            "start_frame": f0,
            "end_frame": f1,
            "frame_count": f1 - f0,
            "start_seconds": round(f0 / float(fps), 4),
            "end_seconds": round(f1 / float(fps), 4),
            "duration_seconds": round((f1 - f0) / float(fps), 4),
        })

    if not segments:
        raise ValueError(f"No timeline segments matched selection selected_scenes={selected_scenes}, max_frames={max_frames}")
    return segments


def load_or_init_checkpoint(
    checkpoint_path: Path,
    *,
    timeline_checksum: str,
    segments: list[dict[str, Any]],
) -> dict[str, Any]:
    """Load existing checkpoint matching timeline_checksum & segment geometry, or initialize fresh."""
    seg_sig = [(s["seg_id"], s["start_frame"], s["end_frame"]) for s in segments]
    if checkpoint_path.is_file():
        data = json.loads(checkpoint_path.read_text(encoding="utf-8"))
        prev_sig = [(s["seg_id"], s["start_frame"], s["end_frame"]) for s in data.get("segments", [])]
        if data.get("timeline_checksum") == timeline_checksum and prev_sig == seg_sig:
            return data

    fresh = {
        "schema_version": "1.0",
        "timeline_checksum": timeline_checksum,
        "updated_at": utc_now_iso(),
        "segments": [
            {
                **s,
                "status": "pending",
                "mp4_path": None,
                "sha256": None,
                "decoded_frames": None,
            }
            for s in segments
        ],
    }
    checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(checkpoint_path, json.dumps(fresh, indent=2), encoding="utf-8")
    return fresh


def verify_resumable_segments(
    checkpoint: dict[str, Any],
    *,
    seg_dir: Path,
    resume: bool,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Identify which segments already have valid FFmpeg-verified MP4 checkpoints vs need rendering."""
    completed: list[dict[str, Any]] = []
    pending: list[dict[str, Any]] = []
    for seg in checkpoint["segments"]:
        mp4_p = seg_dir / f"{seg['seg_id']}.mp4"
        ok = False
        if resume and seg.get("status") == "completed" and mp4_p.is_file() and mp4_p.stat().st_size > 1024:
            if seg.get("sha256") and compute_sha256(mp4_p) == seg["sha256"]:
                try:
                    vchk = validate_video(mp4_p, int(seg["frame_count"]))
                    if int(vchk["decoded_frames"]) == int(seg["frame_count"]):
                        ok = True
                except Exception:
                    ok = False
        if ok:
            completed.append(seg)
        else:
            seg["status"] = "pending"
            pending.append(seg)
    return completed, pending


def mark_segment_completed(
    checkpoint: dict[str, Any],
    checkpoint_path: Path,
    *,
    seg_id: str,
    mp4_path: Path,
    decoded_frames: int,
) -> None:
    """Persist verified segment completion checksum cleanly to checkpoint file."""
    for seg in checkpoint["segments"]:
        if seg["seg_id"] == seg_id:
            seg["status"] = "completed"
            seg["mp4_path"] = mp4_path.as_posix()
            seg["sha256"] = compute_sha256(mp4_path)
            seg["decoded_frames"] = int(decoded_frames)
            break
    checkpoint["updated_at"] = utc_now_iso()
    atomic_write_text(checkpoint_path, json.dumps(checkpoint, indent=2), encoding="utf-8")
