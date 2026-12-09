"""Phase 5 input validation, review-mode approval gate, FFmpeg MP4 verification,
and SQLite video_exports registration."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from PIL import Image, ImageStat

from storytoon.asset_database import DEFAULT_DB_PATH, compute_sha256, get_connection, utc_now_iso
from storytoon.panchatantra_audio_library import verify_mp3_with_ffmpeg
from storytoon.scene_video_encoder import validate_video
from storytoon.video_audio_sync import validate_audio_stream
from storytoon.video_config import get_ffmpeg

ROOT_DIR = Path(__file__).resolve().parent.parent
PLAN_DIR = ROOT_DIR / "output" / "panchatantra" / "the_elephant_who_forgot_his_strength"
REVIEW_VIDEO_DIR = PLAN_DIR / "videos" / "review"

RENDER_CONFIG: dict[str, Any] = {
    "width": 1920,
    "height": 1080,
    "fps": 30,
    "video_format": "mp4",
    "video_codec": "libx264",
    "pixel_format": "yuv420p",
    "crf": 18,
    "preset": "medium",
    "audio_codec": "aac",
    "audio_bitrate": "192k",
    "audio_sample_rate": 48000,
    "audio_channels": 1,
    "max_duration_seconds": 300.0,
}


def verify_phase5_inputs(plan_dir: Path | None = None) -> dict[str, Any]:
    """Verify all Phase 4 timelines, audio mixes, resolves, and disk capacity."""
    p_dir = plan_dir or PLAN_DIR
    required_files = [
        p_dir / "timelines" / "master_timeline_en.json",
        p_dir / "timelines" / "master_timeline_te.json",
        p_dir / "audio" / "story" / "en_complete_mixed.mp3",
        p_dir / "audio" / "story" / "te_complete_mixed.mp3",
        p_dir / "validation" / "duration_verification.json",
        p_dir / "scene_plan_en.json",
        p_dir / "scene_plan_te.json",
        p_dir / "resolved_assets_en.json",
        p_dir / "resolved_assets_te.json",
        p_dir / "required_asset_approval_checklist.json",
    ]
    missing = [str(p) for p in required_files if not p.is_file()]
    if missing:
        raise FileNotFoundError(f"Missing Phase 5 prerequisite file(s): {missing}")

    checklist = json.loads((p_dir / "required_asset_approval_checklist.json").read_text(encoding="utf-8"))
    dur_ver = json.loads((p_dir / "validation" / "duration_verification.json").read_text(encoding="utf-8"))

    # Verify FFmpeg decode & continuity for both master timelines
    summaries: dict[str, Any] = {}
    for lang in ("en", "te"):
        tl = json.loads((p_dir / "timelines" / f"master_timeline_{lang}.json").read_text(encoding="utf-8"))
        aud_p = ROOT_DIR / tl["audio"]["complete_mixed_path"]
        if not verify_mp3_with_ffmpeg(aud_p):
            raise RuntimeError(f"Audio FFmpeg check failed for {aud_p}")

        total_dur = float(tl["actual_duration_seconds"])
        if total_dur > 300.0:
            raise ValueError(f"{lang} duration {total_dur}s exceeds 300.0s cap!")

        prev_end = 0.0
        for sc in tl["scenes"]:
            if sc["start_seconds"] < prev_end - 0.02:
                raise ValueError(f"Timeline discontinuity in {lang}:{sc['scene_id']}")
            prev_end = sc["end_seconds"]

        exact_frames = round(total_dur * RENDER_CONFIG["fps"])
        summaries[lang] = {
            "actual_duration_seconds": total_dur,
            "timeline_total_frames": int(tl["total_frames"]),
            "exact_calculated_frames": exact_frames,
            "audio_path": tl["audio"]["complete_mixed_path"],
            "scene_count": len(tl["scenes"]),
        }

    disk = shutil.disk_usage(p_dir)
    free_gb = round(disk.free / (1024 ** 3), 2)
    if free_gb < 1.5:
        raise RuntimeError(f"Insufficient disk space ({free_gb} GB free); require at least 1.5 GB.")

    return {
        "inputs_verified": True,
        "free_disk_gb": free_gb,
        "approval_gate": {
            "approved_count": checklist["approved_count"],
            "total_required_assets": checklist["total_required_assets"],
            "production_gate_ready": checklist["production_gate_ready"],
            "export_mode": "review_only",
        },
        "duration_verification": dur_ver,
        "languages": summaries,
    }


def check_export_mode_allowed(*, production_mode: bool, checklist_path: Path | None = None) -> str:
    """Block production exports when assets are unapproved; allow labeled review exports."""
    ck_path = checklist_path or (PLAN_DIR / "required_asset_approval_checklist.json")
    ck = json.loads(ck_path.read_text(encoding="utf-8"))
    if production_mode and not ck.get("production_gate_ready", False):
        raise PermissionError(
            f"Production export blocked: only {ck.get('approved_count', 0)}/{ck.get('total_required_assets', 40)} "
            "required assets are formally approved."
        )
    return "production_approved" if production_mode else "review_only"


def inspect_mp4_comprehensive(
    mp4_path: Path,
    *,
    expected_frames: int,
    expected_duration: float,
    tolerance_ms: float = 50.0,
) -> dict[str, Any]:
    """Run full FFmpeg stream inspection, frame count check, and A/V sync audit."""
    if not mp4_path.is_file() or mp4_path.stat().st_size == 0:
        raise FileNotFoundError(f"Missing or empty MP4: {mp4_path}")

    ffmpeg = get_ffmpeg()
    probe = subprocess.run([ffmpeg, "-hide_banner", "-i", str(mp4_path)], capture_output=True, text=True, errors="replace")
    info = probe.stderr

    v_lines = [l.strip() for l in info.splitlines() if "Stream #" in l and "Video:" in l]
    a_lines = [l.strip() for l in info.splitlines() if "Stream #" in l and "Audio:" in l]
    if len(v_lines) != 1 or len(a_lines) != 1:
        raise ValueError(f"Expected 1 video and 1 audio stream in {mp4_path}; got v={len(v_lines)}, a={len(a_lines)}")
    if "Video: h264" not in v_lines[0]:
        raise ValueError(f"Expected H.264 video codec, got: {v_lines[0]}")
    if "Audio: aac" not in a_lines[0]:
        raise ValueError(f"Expected AAC audio codec, got: {a_lines[0]}")
    if "1920x1080" not in v_lines[0]:
        raise ValueError(f"Expected 1920x1080 resolution, got: {v_lines[0]}")
    if "30 fps" not in v_lines[0]:
        raise ValueError(f"Expected 30 fps frame rate, got: {v_lines[0]}")

    v_dec = validate_video(mp4_path, expected_frames)
    a_dec = validate_audio_stream(mp4_path, expected_duration, RENDER_CONFIG)
    video_dur = expected_frames / float(RENDER_CONFIG["fps"])
    a_dur = float(a_dec["decoded_audio_duration"])
    av_diff_ms = round(abs(video_dur - a_dur) * 1000.0, 2)

    if av_diff_ms > tolerance_ms:
        raise ValueError(f"A/V sync diff {av_diff_ms} ms exceeds tolerance {tolerance_ms} ms")

    return {
        "file_path": str(mp4_path.relative_to(ROOT_DIR)).replace("\\", "/"),
        "file_size_bytes": mp4_path.stat().st_size,
        "file_size_mb": round(mp4_path.stat().st_size / (1024 ** 2), 2),
        "checksum_sha256": compute_sha256(mp4_path),
        "video_stream": v_lines[0],
        "audio_stream": a_lines[0],
        "decoded_frames": v_dec["decoded_frames"],
        "video_duration_seconds": round(video_dur, 3),
        "audio_duration_seconds": round(a_dur, 3),
        "av_sync_diff_ms": av_diff_ms,
        "within_300s_limit": video_dur <= 300.0 and a_dur <= 300.0,
    }


def extract_and_check_representative_frames(
    mp4_path: Path,
    timeline: dict[str, Any],
    out_dir: Path,
) -> dict[str, Any]:
    """Extract PNG frames from Intro + all 10 Scenes + Ending directly from MP4 and check non-blank."""
    out_dir.mkdir(parents=True, exist_ok=True)
    ffmpeg = get_ffmpeg()
    targets: list[tuple[str, float]] = [("intro", 1.2)]
    for sc in timeline["scenes"]:
        mid = sc["dialogue"][0]["start_seconds"] + 0.55 if sc.get("dialogue") else (sc["start_seconds"] + sc["end_seconds"]) / 2.0
        targets.append((sc["scene_id"], mid))
    targets.append(("ending", max(0.0, float(timeline["actual_duration_seconds"]) - 1.2)))

    extracted: list[dict[str, Any]] = []
    blank_frames: list[str] = []
    for label, ts in targets:
        png_out = out_dir / f"{label}.png"
        subprocess.run(
            [ffmpeg, "-y", "-v", "error", "-ss", f"{ts:.3f}", "-i", str(mp4_path), "-frames:v", "1", str(png_out)],
            check=True,
        )
        with Image.open(png_out) as im:
            stat = ImageStat.Stat(im.convert("RGB"))
            stddev_mean = sum(stat.stddev) / 3.0
            is_blank = stddev_mean < 4.0
            if is_blank:
                blank_frames.append(label)
            extracted.append({
                "label": label,
                "timestamp_s": round(ts, 3),
                "width": im.width,
                "height": im.height,
                "rgb_stddev": round(stddev_mean, 2),
                "blank": is_blank,
                "path": str(png_out.relative_to(ROOT_DIR)).replace("\\", "/"),
            })
    return {
        "checked_count": len(extracted),
        "blank_frames": blank_frames,
        "frames": extracted,
    }


def register_review_export_in_db(
    *,
    language: str,
    mp4_verification: dict[str, Any],
    export_id: str | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Register review MP4 export cleanly in SQLite video_exports table."""
    target_db = db_path or DEFAULT_DB_PATH
    project_id = f"panchatantra_001_elephant_strength_{language}_phase3"
    exp_id = export_id or f"review_elephant_strength_{language}_v1"
    now = utc_now_iso()

    with get_connection(target_db) as conn:
        existing = conn.execute("SELECT export_id FROM video_exports WHERE export_id = ?;", (exp_id,)).fetchone()
        if existing:
            conn.execute(
                """
                UPDATE video_exports SET
                    output_path=?, actual_duration_seconds=?, duration_validated=1,
                    checksum_sha256=?, export_status='validated', updated_at=?
                WHERE export_id=?;
                """,
                (
                    mp4_verification["file_path"],
                    float(mp4_verification["video_duration_seconds"]),
                    mp4_verification["checksum_sha256"],
                    now,
                    exp_id,
                ),
            )
        else:
            conn.execute(
                """
                INSERT INTO video_exports (
                    export_id, project_id, language, resolution, fps, output_path,
                    actual_duration_seconds, maximum_duration_seconds, duration_validated,
                    checksum_sha256, export_status, created_at, updated_at
                ) VALUES (?, ?, ?, '1920x1080', 30, ?, ?, 300.0, 1, ?, 'validated', ?, ?);
                """,
                (
                    exp_id,
                    project_id,
                    language,
                    mp4_verification["file_path"],
                    float(mp4_verification["video_duration_seconds"]),
                    mp4_verification["checksum_sha256"],
                    now,
                    now,
                ),
            )
    return {"export_id": exp_id, "project_id": project_id, "approval_status": "review_only", "export_status": "validated"}
