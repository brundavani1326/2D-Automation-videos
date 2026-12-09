"""FFmpeg Stream, Frame Inspection & SQLite Review-Only Export Registration (Phase 8)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from PIL import Image, ImageStat

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT, get_connection, utc_now_iso
from storytoon.panchatantra_phase5_validator import inspect_mp4_comprehensive
from storytoon.video_config import get_ffmpeg

EXTENDED_REGISTRY_JSON = ROOT / "output" / "audit" / "video_export_registry.json"


def validate_rendered_mp4_comprehensive(
    mp4_path: Path,
    master_timeline: dict[str, Any],
    *,
    expected_frames: int | None = None,
    expected_duration: float | None = None,
    extract_frames_dir: Path | None = None,
    tolerance_ms: float = 50.0,
    base_root: Path = ROOT,
) -> dict[str, Any]:
    """Run full FFmpeg stream inspection, frame extraction, non-blank/edge checks, and walking delta checks."""
    exp_f = int(expected_frames or master_timeline["total_frames"])
    exp_d = float(expected_duration if expected_duration is not None else (exp_f / float(master_timeline.get("fps", 30))))

    mp4_info = inspect_mp4_comprehensive(
        mp4_path,
        expected_frames=exp_f,
        expected_duration=exp_d,
        tolerance_ms=tolerance_ms,
    )

    frames_checked: list[dict[str, Any]] = []
    blank_frames: list[str] = []
    edge_blackout_frames: list[str] = []
    sequential_motion_deltas: list[dict[str, Any]] = []

    if extract_frames_dir is not None:
        extract_frames_dir.mkdir(parents=True, exist_ok=True)
        ffmpeg = get_ffmpeg()
        # Sample opening, first scene midpoint/walk pair, any additional scenes, & closing frames
        samples: list[tuple[str, float]] = [("opening", min(0.5, exp_d * 0.2))]
        boundaries = master_timeline.get("scene_boundaries", [])
        walk_ts: float | None = None
        for idx, sp in enumerate(boundaries):
            s0, s1 = float(sp["start_s"]), float(sp["end_s"])
            if s0 >= exp_d - 0.15:
                continue
            mid = min(exp_d - 0.2, s0 + min(2.0, (s1 - s0) * 0.5))
            samples.append((f"{sp['scene_id']}_mid", mid))
            if idx == 0 and (s1 - s0) > 1.2:
                walk_ts = min(exp_d - 0.6, s0 + 0.6)
        samples.append(("closing", max(0.0, exp_d - 0.8)))

        for label, ts in samples:
            png_out = extract_frames_dir / f"{label}.png"
            subprocess.run(
                [ffmpeg, "-y", "-v", "error", "-ss", f"{ts:.3f}", "-i", str(mp4_path), "-frames:v", "1", str(png_out)],
                check=True,
            )
            with Image.open(png_out) as im:
                rgb = im.convert("RGB")
                stat = ImageStat.Stat(rgb)
                stddev_mean = sum(stat.stddev) / 3.0
                is_blank = stddev_mean < 4.0
                # Check outer edge 12px border strips for pure-black unmasked canvas exposure
                border_l = ImageStat.Stat(rgb.crop((0, 0, 12, 1080))).mean
                border_r = ImageStat.Stat(rgb.crop((1908, 0, 1920, 1080))).mean
                border_dark = (sum(border_l) / 3.0 < 3.0) and (sum(border_r) / 3.0 < 3.0)
                if is_blank:
                    blank_frames.append(label)
                if border_dark:
                    edge_blackout_frames.append(label)
                rel_png = png_out.relative_to(base_root).as_posix() if png_out.is_relative_to(base_root) else png_out.as_posix()
                frames_checked.append({
                    "label": label,
                    "timestamp_s": round(ts, 3),
                    "width": im.width,
                    "height": im.height,
                    "rgb_stddev": round(stddev_mean, 2),
                    "blank": is_blank,
                    "border_dark": border_dark,
                    "path": rel_png,
                })

        # Verify sequential movement visually across 2 consecutive frames 0.4s apart in walking window
        if walk_ts is not None:
            p_a = extract_frames_dir / "_seq_walk_a.png"
            p_b = extract_frames_dir / "_seq_walk_b.png"
            for out_p, ts_v in ((p_a, walk_ts), (p_b, walk_ts + 0.4)):
                subprocess.run(
                    [ffmpeg, "-y", "-v", "error", "-ss", f"{ts_v:.3f}", "-i", str(mp4_path), "-frames:v", "1", str(out_p)],
                    check=True,
                )
            with Image.open(p_a) as im_a, Image.open(p_b) as im_b:
                arr_a = list(im_a.convert("RGB").resize((160, 90)).getdata())
                arr_b = list(im_b.convert("RGB").resize((160, 90)).getdata())
                mad = sum(
                    abs(a[0] - b[0]) + abs(a[1] - b[1]) + abs(a[2] - b[2])
                    for a, b in zip(arr_a, arr_b)
                ) / (len(arr_a) * 3.0)
                sequential_motion_deltas.append({
                    "window_s": [round(walk_ts, 3), round(walk_ts + 0.4, 3)],
                    "mean_abs_rgb_delta": round(mad, 3),
                    "motion_detected": mad > 0.15,
                })

    passed = (
        not blank_frames
        and not edge_blackout_frames
        and mp4_info["av_sync_diff_ms"] <= tolerance_ms
        and mp4_info["within_300s_limit"]
    )
    return {
        "valid": passed,
        "mp4_inspection": mp4_info,
        "frames_inspected": frames_checked,
        "blank_frames": blank_frames,
        "edge_blackout_frames": edge_blackout_frames,
        "sequential_motion_checks": sequential_motion_deltas,
        "human_review_required": [
            "Confirm natural character acting, facial expression continuity, and Telugu/English subtitle legibility visually.",
            "Human approval gate remains enforced before any production export status.",
        ],
    }


def register_phase8_video_export(
    *,
    export_id: str,
    story_id: str,
    title: str,
    moral: str,
    language: str,
    script_checksum: str,
    timeline_checksum: str,
    audio_source: str,
    selected_assets: dict[str, Any],
    mp4_validation: dict[str, Any],
    render_metrics: dict[str, Any],
    review_mode: str = "review_only",
    db_path: Path | str = DEFAULT_DB_PATH,
    registry_json_path: Path = EXTENDED_REGISTRY_JSON,
    base_root: Path = ROOT,
) -> dict[str, Any]:
    """Register validated Phase 8 export in SQLite (`stories`/`projects`/`video_exports`) + audit registry JSON."""
    if review_mode == "production_approved":
        raise PermissionError("Automated pipelines must never self-mark exports as production_approved.")

    now = utc_now_iso()
    project_id = f"{story_id}_{language}_phase8"
    mp4_info = mp4_validation["mp4_inspection"]
    rel_mp4 = mp4_info["file_path"]
    dur_s = float(mp4_info["video_duration_seconds"])
    sha = mp4_info["checksum_sha256"]

    with get_connection(db_path) as conn:
        # Use dedicated automation_phase8_review_demos theme so panchatantra_enchanted_forest_v1
        # retains its exact 10 seeded stories and Phase 2 rollback remains cleanly isolated.
        demo_theme_id = "automation_phase8_review_demos"
        has_p8_theme = conn.execute(
            "SELECT 1 FROM themes WHERE theme_id = ?;", (demo_theme_id,)
        ).fetchone() is not None
        if not has_p8_theme:
            conn.execute(
                """
                INSERT INTO themes (
                    theme_id, theme_name, description, target_duration_seconds,
                    maximum_duration_seconds, version, created_at, updated_at
                ) VALUES (?, 'StoryToon Automation Phase 8 Review Demos',
                    'Technical review_only exports produced by the generic Phase 8 pipeline.',
                    225.0, 300.0, '1.0', ?, ?);
                """,
                (demo_theme_id, now, now),
            )

        # Ensure story row exists at pending_review (never auto-approved!)
        st_row = conn.execute("SELECT story_id, theme_id FROM stories WHERE story_id = ?;", (story_id,)).fetchone()
        if not st_row:
            conn.execute(
                """
                INSERT INTO stories (
                    story_id, title, normalized_title, origin_type, original_script,
                    script_checksum_sha256, language, moral, theme_id,
                    actual_duration_seconds, review_status, created_at, updated_at
                ) VALUES (?, ?, ?, 'generic_pipeline_technical_demo', ?, ?, ?, ?, ?, ?, 'pending_review', ?, ?);
                """,
                (
                    story_id,
                    title,
                    f"{story_id}_{language}",
                    f"# {title}\n# checksum: {script_checksum}",
                    script_checksum,
                    language,
                    moral,
                    demo_theme_id,
                    dur_s,
                    now,
                    now,
                ),
            )
        elif st_row["theme_id"] != demo_theme_id:
            conn.execute(
                "UPDATE stories SET theme_id = ?, updated_at = ? WHERE story_id = ? AND origin_type = 'generic_pipeline_technical_demo';",
                (demo_theme_id, now, story_id),
            )

        pj_row = conn.execute("SELECT project_id FROM projects WHERE project_id = ?;", (project_id,)).fetchone()
        if not pj_row:
            ws_rel = Path(render_metrics["stage_html"]).parent.as_posix()
            conn.execute(
                """
                INSERT INTO projects (
                    project_id, story_id, theme_id, title, language,
                    actual_duration_seconds, workspace_path, status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'validated', ?, ?);
                """,
                (project_id, story_id, demo_theme_id, title, language, dur_s, ws_rel, now, now),
            )
        else:
            conn.execute(
                "UPDATE projects SET theme_id=?, actual_duration_seconds=?, status='validated', updated_at=? WHERE project_id=?;",
                (demo_theme_id, dur_s, now, project_id),
            )

        ex_row = conn.execute("SELECT export_id FROM video_exports WHERE export_id = ?;", (export_id,)).fetchone()
        if ex_row:
            conn.execute(
                """
                UPDATE video_exports SET
                    output_path=?, actual_duration_seconds=?, duration_validated=1,
                    checksum_sha256=?, export_status='validated', updated_at=?
                WHERE export_id=?;
                """,
                (rel_mp4, dur_s, sha, now, export_id),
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
                (export_id, project_id, language, rel_mp4, dur_s, sha, now, now),
            )

    record = {
        "export_id": export_id,
        "project_id": project_id,
        "story_id": story_id,
        "title": title,
        "language": language,
        "script_checksum": script_checksum,
        "master_timeline_checksum": timeline_checksum,
        "audio_source": audio_source,
        "selected_assets": selected_assets,
        "video_file_path": rel_mp4,
        "duration_seconds": dur_s,
        "resolution": "1920x1080",
        "fps": 30,
        "checksum_sha256": sha,
        "validation_status": "validated" if mp4_validation["valid"] else "failed",
        "review_status": review_mode,
        "rendering_time_seconds": render_metrics["render_wall_seconds"],
        "generated_at": now,
    }
    registry_json_path.parent.mkdir(parents=True, exist_ok=True)
    reg_data: dict[str, Any] = {"schema_version": "1.0", "exports": {}}
    if registry_json_path.is_file():
        reg_data = json.loads(registry_json_path.read_text(encoding="utf-8"))
    reg_data.setdefault("exports", {})[export_id] = record
    registry_json_path.write_text(json.dumps(reg_data, indent=2, ensure_ascii=False), encoding="utf-8")
    return record
