"""Generic End-to-End Script-to-Cartoon Video Generation Pipeline & CLI (Phase 8)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT, utc_now_iso
from storytoon.automation.asset_resolver import resolve_blueprint_assets
from storytoon.automation.config_schemas import ScriptApprovalRecord
from storytoon.automation.generic_video_renderer import render_master_timeline_to_mp4
from storytoon.automation.master_timeline_builder import build_master_timeline_bundle
from storytoon.automation.master_timeline_schema import validate_master_timeline_schema
from storytoon.automation.scene_planner import plan_story_from_script
from storytoon.automation.script_analyzer import analyze_script_to_outline
from storytoon.automation.script_input import load_script_input
from storytoon.automation.speech_cache import AUTOMATION_AUDIO_CACHE_DIR
from storytoon.automation.story_blueprint_schema import validate_story_blueprint
from storytoon.automation.video_export_validator import (
    register_phase8_video_export,
    validate_rendered_mp4_comprehensive,
)

PIPELINE_STAGES: tuple[str, ...] = (
    "script_input",
    "script_analysis",
    "blueprint_validation",
    "asset_resolution",
    "capability_validation",
    "approval_validation",
    "audio_synthesis",
    "master_timeline",
    "scene_rendering",
    "video_encoding",
    "final_validation",
    "export_registration",
)


def _persist_pipeline_state(state_path: Path, state: dict[str, Any]) -> None:
    state["updated_at"] = utc_now_iso()
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")


def _mark_stage(
    state: dict[str, Any],
    stage: str,
    status: str,
    detail: str | None = None,
    output: str | None = None,
    progress_callback: Any | None = None,
) -> None:
    entry = state["stages"][stage]
    entry["status"] = status
    if detail is not None:
        entry["detail"] = detail
    if output is not None:
        entry["output_path"] = output
    if progress_callback is not None:
        progress_callback(stage, status, detail, output)


def run_script_to_video_pipeline(
    source_input: Path | str | dict[str, Any],
    *,
    out_dir: Path,
    language: str | None = None,
    mode: str = "review",
    audio_mode: str = "cached_only",
    approval_record: ScriptApprovalRecord | dict[str, Any] | None = None,
    api_authorized: bool = False,
    dry_run: bool = False,
    resume: bool = True,
    selected_scenes: list[str] | tuple[str, ...] | None = None,
    max_frames: int | None = None,
    workers: int = 1,
    register_export: bool = False,
    export_id: str | None = None,
    out_mp4: Path | None = None,
    cache_dir: Path = AUTOMATION_AUDIO_CACHE_DIR,
    db_path: Path | str = DEFAULT_DB_PATH,
    base_root: Path = ROOT,
    progress_callback: Any | None = None,
    quota_manager: Any | None = None,
    job_id: str | None = None,
    max_api_budget: int | None = None,
    allocated_models: dict[str, str] | None = None,
    allow_mid_episode_fallback: bool = False,
    headroom_rpd: int | None = None,
    cancel_check: Any | None = None,
    checkpoint_callback: Any | None = None,
    mock_genai_client: Any | None = None,
) -> dict[str, Any]:
    """Execute staged generic pipeline from script, blueprint, or master timeline through validated MP4."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    state_path = out_dir / "pipeline_state.json"

    def _stage(stage_name: str, st_val: str, detail_val: str | None = None, out_val: str | None = None) -> None:
        _mark_stage(state, stage_name, st_val, detail_val, out_val, progress_callback=progress_callback)

    state: dict[str, Any] = {
        "schema_version": "1.0",
        "mode": mode,
        "audio_mode": audio_mode,
        "dry_run": dry_run,
        "started_at": utc_now_iso(),
        "updated_at": utc_now_iso(),
        "completed": False,
        "blocked_stage": None,
        "error": None,
        "output_mp4": None,
        "stages": {st: {"status": "pending", "detail": None, "output_path": None} for st in PIPELINE_STAGES},
    }
    _persist_pipeline_state(state_path, state)

    resolved_plan: dict[str, Any] | None = None
    master_timeline: dict[str, Any] | None = None
    tl_bundle: dict[str, Any] | None = None

    # Allow resuming cleanly from a pre-built Master Timeline JSON
    is_direct_timeline = (
        isinstance(source_input, dict)
        and "frames" in source_input
        and "scene_boundaries" in source_input
        and "mixed_audio_path" in source_input
    )
    if is_direct_timeline:
        _stage("script_input", "completed", "Provided pre-built master_timeline")
        _stage("script_analysis", "completed", "Provided pre-built master_timeline")
        _stage("blueprint_validation", "completed", "Provided pre-built master_timeline")
        _stage("asset_resolution", "completed", "Resolved in master_timeline")
        _stage("capability_validation", "completed", "Validated in master_timeline")
        rr_in = source_input.get("rendering_readiness", {})
        if mode == "production" and not rr_in.get("ready_for_production"):
            _stage("approval_validation", "blocked", "Timeline not approved for production")
            state["blocked_stage"] = "approval_validation"
            state["error"] = "Production mode blocked: timeline lacks approved script/assets or non-mocked audio."
            _persist_pipeline_state(state_path, state)
            return {"completed": False, "state": state, "pipeline_state_path": state_path.as_posix()}
        _stage("approval_validation", "completed", f"mode={mode}")
        _stage("audio_synthesis", "completed", source_input.get("audio_mode", audio_mode))
        t_val = validate_master_timeline_schema(source_input, raise_on_error=False)
        if not t_val["valid"]:
            _stage("master_timeline", "failed", str(t_val["errors"]))
            state["blocked_stage"] = "master_timeline"
            state["error"] = "Invalid master_timeline schema"
            _persist_pipeline_state(state_path, state)
            return {"completed": False, "state": state, "pipeline_state_path": state_path.as_posix()}
        master_timeline = source_input
        _stage("master_timeline", "completed", f"{master_timeline['total_frames']} frames")
        _persist_pipeline_state(state_path, state)
    else:
        # Step 1-3: Script Input -> Analysis -> Blueprint (unless caller passed a pre-resolved plan or blueprint)
        if isinstance(source_input, dict) and "scenes" in source_input and "selected_characters" in source_input:
            resolved_plan = source_input
            for st in ("script_input", "script_analysis", "blueprint_validation"):
                _stage(st, "completed", "Provided resolved_scene_plan")
        elif isinstance(source_input, dict) and "capability_report" in source_input and "scenes" in source_input:
            blueprint = source_input
            for st in ("script_input", "script_analysis"):
                _stage(st, "completed", "Provided story_blueprint")
            bp_v = validate_story_blueprint(blueprint)
            if not bp_v["valid"]:
                _stage("blueprint_validation", "failed", str(bp_v["errors"]))
                state["blocked_stage"] = "blueprint_validation"
                state["error"] = "Blueprint validation failed"
                _persist_pipeline_state(state_path, state)
                return {"completed": False, "state": state, "pipeline_state_path": state_path.as_posix()}
            _stage("blueprint_validation", "completed")
            resolved_plan = resolve_blueprint_assets(
                blueprint,
                mode=mode,
                approval_record=approval_record,
                db_path=db_path,
                base_root=base_root,
            )["resolved_scene_plan"]
        else:
            try:
                _stage("script_input", "running")
                parsed = load_script_input(source_input, language=language)
                _stage("script_input", "completed", f"lang={parsed.language}")

                _stage("script_analysis", "running")
                analyzed = analyze_script_to_outline(parsed, language=language)
                _stage("script_analysis", "completed", analyzed["story_id"])

                _stage("blueprint_validation", "running")
                blueprint = plan_story_from_script(parsed, language=language, db_path=db_path)
                bp_v = validate_story_blueprint(blueprint)
                if not bp_v["valid"]:
                    _stage("blueprint_validation", "failed", str(bp_v["errors"]))
                    state["blocked_stage"] = "blueprint_validation"
                    state["error"] = "Story blueprint validation failed"
                    _persist_pipeline_state(state_path, state)
                    return {"completed": False, "state": state, "pipeline_state_path": state_path.as_posix()}
                bp_p = out_dir / "story_blueprint.json"
                bp_p.write_text(json.dumps(blueprint, indent=2, ensure_ascii=False), encoding="utf-8")
                _stage("blueprint_validation", "completed", blueprint["story_id"], bp_p.as_posix())
            except Exception as exc:
                state["error"] = str(exc)
                _persist_pipeline_state(state_path, state)
                raise
            resolved_plan = resolve_blueprint_assets(
                blueprint,
                mode=mode,
                approval_record=approval_record,
                db_path=db_path,
                base_root=base_root,
            )["resolved_scene_plan"]

        # Step 4-6: Asset Resolution, Capabilities & Approval Gate
        plan_p = out_dir / "resolved_scene_plan.json"
        plan_p.write_text(json.dumps(resolved_plan, indent=2, ensure_ascii=False), encoding="utf-8")
        rr = resolved_plan["rendering_readiness"]
        _stage("asset_resolution", "completed", rr["readiness_status"], plan_p.as_posix())

        blockers = rr.get("mandatory_blockers", [])
        is_approval_blocker = (
            mode == "production"
            and (
                not rr.get("script_approved")
                or any(
                    "unapproved" in str(b.get("reason", "")).lower()
                    or "approval required" in str(b.get("reason", "")).lower()
                    for b in blockers
                )
            )
        )
        if blockers and not is_approval_blocker:
            _stage("capability_validation", "blocked", f"{len(blockers)} mandatory blockers")
            _stage("approval_validation", "blocked", "Blocked by missing capabilities/assets")
            state["blocked_stage"] = "capability_validation"
            state["error"] = f"Mandatory capability blockers ({len(blockers)}): " + "; ".join(b["reason"] for b in blockers)
            _persist_pipeline_state(state_path, state)
            return {
                "completed": False,
                "reason": "mandatory_capability_blockers",
                "resolved_scene_plan": resolved_plan,
                "state": state,
                "pipeline_state_path": state_path.as_posix(),
            }
        _stage("capability_validation", "completed", "Zero capability blockers")

        if mode == "production" and not rr.get("ready_for_production"):
            _stage("approval_validation", "blocked", rr.get("script_approval_error") or "Assets/script unapproved")
            state["blocked_stage"] = "approval_validation"
            state["error"] = f"Production mode blocked ({len(blockers)} pending approvals): {rr['readiness_status']}"
            _persist_pipeline_state(state_path, state)
            return {
                "completed": False,
                "reason": "approval_gate_blocked",
                "resolved_scene_plan": resolved_plan,
                "state": state,
                "pipeline_state_path": state_path.as_posix(),
            }
        _stage("approval_validation", "completed", f"mode={mode}")
        _persist_pipeline_state(state_path, state)

        # Step 7-8: Audio Synthesis & Master Timeline
        _stage("audio_synthesis", "running")
        tl_bundle = build_master_timeline_bundle(
            resolved_plan,
            plan_mode=mode,
            audio_mode=audio_mode,
            cache_dir=cache_dir,
            out_dir=out_dir / "timeline",
            approval_record=approval_record,
            api_authorized=api_authorized,
            dry_run=dry_run,
            db_path=db_path,
            base_root=base_root,
            quota_manager=quota_manager,
            job_id=job_id,
            max_api_budget=max_api_budget,
            allocated_models=allocated_models,
            allow_mid_episode_fallback=allow_mid_episode_fallback,
            headroom_rpd=headroom_rpd,
            cancel_check=cancel_check,
            checkpoint_callback=checkpoint_callback,
            mock_genai_client=mock_genai_client,
        )
        if tl_bundle.get("paused_for_quota"):
            qpause = tl_bundle.get("quota_pause") or {}
            _stage("audio_synthesis", "quota_wait", qpause.get("pause_reason") or "quota_exhausted")
            state["blocked_stage"] = "audio_synthesis"
            state["error"] = qpause.get("pause_reason") or "Gemini API quota/budget reached; resumable after reset."
            state["quota_pause"] = qpause
            _persist_pipeline_state(state_path, state)
            return {
                "completed": False,
                "paused_for_quota": True,
                "reason": "quota_exhausted",
                "quota_pause": qpause,
                "resolved_scene_plan": resolved_plan,
                "timeline_bundle": tl_bundle,
                "state": state,
                "pipeline_state_path": state_path.as_posix(),
            }
        if not tl_bundle["completed"]:
            _stage("audio_synthesis", "blocked", tl_bundle.get("reason"))
            state["blocked_stage"] = "audio_synthesis"
            state["error"] = f"Audio synthesis blocked: {tl_bundle.get('reason')}"
            _persist_pipeline_state(state_path, state)
            return {
                "completed": False,
                "reason": tl_bundle.get("reason"),
                "resolved_scene_plan": resolved_plan,
                "timeline_bundle": tl_bundle,
                "state": state,
                "pipeline_state_path": state_path.as_posix(),
            }
        _stage("audio_synthesis", "completed", f"hits={tl_bundle['speech_cache_report']['cache_hits']}")
        master_timeline = tl_bundle["master_timeline"]
        _mark_stage(
            state,
            "master_timeline",
            "completed",
            f"{master_timeline['total_frames']} frames ({master_timeline['total_duration_seconds']}s)",
            (out_dir / "timeline" / "master_timeline.json").as_posix(),
        )
        _persist_pipeline_state(state_path, state)

    assert master_timeline is not None
    story_id = master_timeline["story_id"]
    if dry_run:
        _stage("scene_rendering", "completed", "Skipped under dry_run")
        _stage("video_encoding", "completed", "Skipped under dry_run")
        _stage("final_validation", "completed", "Dry-run validated")
        _stage("export_registration", "completed", "Skipped under dry_run")
        state["completed"] = True
        _persist_pipeline_state(state_path, state)
        return {
            "completed": True,
            "dry_run": True,
            "resolved_scene_plan": resolved_plan,
            "master_timeline": master_timeline,
            "timeline_bundle": tl_bundle,
            "state": state,
            "pipeline_state_path": state_path.as_posix(),
        }

    # Step 9-10: Scene Composition + Chromium Frame Capture + FFmpeg Video Encoding
    target_mp4 = Path(out_mp4) if out_mp4 else (out_dir / f"{story_id}.mp4")
    _stage("scene_rendering", "running")
    _stage("video_encoding", "running")
    render_metrics = render_master_timeline_to_mp4(
        master_timeline,
        target_mp4,
        resolved_scene_plan=resolved_plan,
        selected_scenes=selected_scenes,
        max_frames=max_frames,
        resume=resume,
        workers=workers,
        work_dir=out_dir / "render_work",
        base_root=base_root,
    )
    _mark_stage(
        state,
        "scene_rendering",
        "completed",
        f"rendered={render_metrics['newly_rendered_frames']}, skipped={render_metrics['skipped_resumed_frames']}",
        render_metrics["stage_html"],
    )
    _stage("video_encoding", "completed", f"fps={render_metrics['average_rendering_fps']}", render_metrics["output_mp4"])
    _persist_pipeline_state(state_path, state)

    # Step 11: Final Comprehensive FFmpeg + Pixel Inspection Validation
    _stage("final_validation", "running")
    val_res = validate_rendered_mp4_comprehensive(
        target_mp4,
        master_timeline,
        expected_frames=render_metrics["total_frames"],
        expected_duration=render_metrics["expected_duration_seconds"],
        extract_frames_dir=out_dir / "inspected_frames",
        base_root=base_root,
    )
    if not val_res["valid"]:
        _stage("final_validation", "failed", str(val_res))
        state["blocked_stage"] = "final_validation"
        state["error"] = "Rendered MP4 failed comprehensive validation"
        _persist_pipeline_state(state_path, state)
        return {"completed": False, "validation": val_res, "state": state, "pipeline_state_path": state_path.as_posix()}
    _mark_stage(
        state,
        "final_validation",
        "completed",
        f"av_sync_diff={val_res['mp4_inspection']['av_sync_diff_ms']}ms",
        render_metrics["output_mp4"],
    )

    # Step 12: SQLite Review-Only / Test Export Registration
    reg_rec: dict[str, Any] | None = None
    review_label = (
        "test_only"
        if audio_mode == "offline_fixture" or master_timeline.get("audio_mode") == "offline_fixture"
        else ("production_approved" if mode == "production" else "review_only")
    )
    if register_export and review_label != "test_only":
        _stage("export_registration", "running")
        reg_rec = register_phase8_video_export(
            export_id=export_id or f"phase8_{story_id}_{master_timeline['language']}",
            story_id=story_id,
            title=master_timeline["title"],
            moral=(resolved_plan or {}).get("moral", master_timeline["title"]),
            language=master_timeline["language"],
            script_checksum=master_timeline["script_checksum"],
            timeline_checksum=master_timeline["resolved_plan_checksum"],
            audio_source=master_timeline.get("audio_mode", audio_mode),
            selected_assets={
                "backgrounds": sorted({b["background_id"] for b in master_timeline["scene_boundaries"]}),
                "characters": sorted(
                    {cid for pm in master_timeline.get("character_positions", {}).values() for cid in pm.keys()}
                ),
            },
            mp4_validation=val_res,
            render_metrics=render_metrics,
            review_mode=review_label,
            db_path=db_path,
            base_root=base_root,
        )
        _stage("export_registration", "completed", reg_rec["review_status"])
    else:
        _stage("export_registration", "completed", f"Not registered ({review_label})")

    state["completed"] = True
    state["output_mp4"] = render_metrics["output_mp4"]
    state["review_label"] = review_label
    _persist_pipeline_state(state_path, state)

    return {
        "completed": True,
        "review_label": review_label,
        "resolved_scene_plan": resolved_plan,
        "master_timeline": master_timeline,
        "timeline_bundle": tl_bundle,
        "render_metrics": render_metrics,
        "validation": val_res,
        "export_record": reg_rec,
        "state": state,
        "pipeline_state_path": state_path.as_posix(),
    }


def main(argv: list[str] | None = None) -> int:
    """Reusable generic CLI supporting script, blueprint, or master_timeline -> MP4 video."""
    parser = argparse.ArgumentParser(
        prog="python -m storytoon.automation.video_generation_pipeline",
        description="StoryToon Generic End-to-End Script-to-Cartoon Video Generation CLI.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    p_gen = sub.add_parser("generate", help="Run full generic video generation pipeline.")
    p_gen.add_argument("--input", required=True, help="Path to script (.txt/.md/.json), blueprint, or master_timeline.json.")
    p_gen.add_argument("--out-dir", default="output/automation_phase8/cli_run")
    p_gen.add_argument("--out-mp4", default=None)
    p_gen.add_argument("--language", choices=["en", "te"], default=None)
    p_gen.add_argument("--mode", choices=["review", "production"], default="review")
    p_gen.add_argument(
        "--audio-mode",
        choices=["cached_only", "offline_fixture", "authorized_live", "production"],
        default="cached_only",
    )
    p_gen.add_argument("--cache-dir", default=None)
    p_gen.add_argument("--approval-json", default=None)
    p_gen.add_argument("--api-authorized", action="store_true")
    p_gen.add_argument("--dry-run", action="store_true")
    p_gen.add_argument("--no-resume", action="store_true")
    p_gen.add_argument("--scenes", nargs="*", default=None, help="Optional scene_id list to render.")
    p_gen.add_argument("--max-frames", type=int, default=None)
    p_gen.add_argument("--workers", type=int, default=1)
    p_gen.add_argument("--register-export", action="store_true")
    p_gen.add_argument("--export-id", default=None)

    args = parser.parse_args(argv)
    if args.command == "generate":
        in_p = Path(args.input)
        src: Path | dict[str, Any] = (
            json.loads(in_p.read_text(encoding="utf-8")) if in_p.suffix.lower() == ".json" else in_p
        )
        app_rec = json.loads(Path(args.approval_json).read_text(encoding="utf-8")) if args.approval_json else None
        res = run_script_to_video_pipeline(
            src,
            out_dir=Path(args.out_dir),
            out_mp4=Path(args.out_mp4) if args.out_mp4 else None,
            language=args.language,
            mode=args.mode,
            audio_mode=args.audio_mode,
            approval_record=app_rec,
            api_authorized=args.api_authorized,
            dry_run=args.dry_run,
            resume=not args.no_resume,
            selected_scenes=args.scenes,
            max_frames=args.max_frames,
            workers=args.workers,
            register_export=args.register_export,
            export_id=args.export_id,
            cache_dir=Path(args.cache_dir) if args.cache_dir else AUTOMATION_AUDIO_CACHE_DIR,
        )
        print(
            json.dumps(
                {
                    "completed": res["completed"],
                    "reason": res.get("reason") or res["state"].get("error"),
                    "output_mp4": res["state"].get("output_mp4"),
                    "review_label": res.get("review_label"),
                    "pipeline_state_path": res["pipeline_state_path"],
                },
                indent=2,
            )
        )
        return 0 if res["completed"] else 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
