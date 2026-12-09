"""End-to-End Phase 7 Generic Audio & 30 FPS Master Timeline Builder + CLI."""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import tempfile
from pathlib import Path
from typing import Any

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT
from storytoon.automation.animation_state_machine import StateSegment, evaluate_character_track
from storytoon.automation.asset_resolver import resolve_blueprint_assets
from storytoon.automation.audio_synthesis import synthesize_story_dialogue_audio
from storytoon.automation.audio_validation import (
    validate_audio_manifest_and_mix,
    validate_master_timeline_integrity,
)
from storytoon.automation.automatic_lip_sync import compute_dialogue_lip_sync_tracks
from storytoon.automation.background_engine import (
    evaluate_environmental_layer_transforms,
    evaluate_ground_y,
)
from storytoon.automation.camera_engine import CameraShotSpec, evaluate_camera_shot
from storytoon.automation.config_schemas import ScriptApprovalRecord
from storytoon.automation.conversation_engine import (
    compute_conversational_gaze,
    is_blinking_at_time,
)
from storytoon.automation.dialogue_timing import compute_actual_dialogue_timings
from storytoon.automation.locomotion_profiles import get_locomotion_profile
from storytoon.automation.master_timeline_schema import validate_master_timeline_schema
from storytoon.automation.speech_cache import AUTOMATION_AUDIO_CACHE_DIR
from storytoon.automation.story_audio_mixer import mix_story_audio_track
from storytoon.automation.subtitle_engine import (
    generate_subtitles_from_timing,
    write_subtitle_files,
)
from storytoon.background_animation import load_background
from storytoon.character_orientation import compute_facing_direction
from storytoon.gemini_tts_provider import PRIMARY_GEMINI_TTS_MODEL


def build_master_timeline_bundle(
    resolved_or_source: dict[str, Any] | Path | str,
    *,
    plan_mode: str = "review",
    audio_mode: str = "offline_fixture",
    tts_model: str = PRIMARY_GEMINI_TTS_MODEL,
    cache_dir: Path = AUTOMATION_AUDIO_CACHE_DIR,
    out_dir: Path | None = None,
    approval_record: ScriptApprovalRecord | dict[str, Any] | None = None,
    api_authorized: bool = False,
    mock_genai_client: Any | None = None,
    dry_run: bool = False,
    db_path: Path | str = DEFAULT_DB_PATH,
    base_root: Path = ROOT,
) -> dict[str, Any]:
    """Convert any Phase 6 resolved plan (or script/blueprint) into a synchronized 30 FPS master timeline."""
    if isinstance(resolved_or_source, dict) and "resolved_scene_plan" in resolved_or_source:
        plan = resolved_or_source["resolved_scene_plan"]
    elif isinstance(resolved_or_source, dict) and "scenes" in resolved_or_source and "selected_characters" in resolved_or_source:
        plan = resolved_or_source
    else:
        plan = resolve_blueprint_assets(
            resolved_or_source,
            mode=plan_mode,
            approval_record=approval_record,
            db_path=db_path,
            base_root=base_root,
        )["resolved_scene_plan"]

    story_id = plan["story_id"]
    run_out_dir = out_dir or (base_root / "output" / "automation_phase7" / story_id)

    with contextlib.ExitStack() as stack:
        if dry_run:
            tmp_dir = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="storytoon_dry_")))
            effective_out_dir = tmp_dir
            effective_cache_dir = (tmp_dir / "cache") if audio_mode == "offline_fixture" else cache_dir
        else:
            effective_out_dir = run_out_dir
            # Keep mocked offline_fixture audio isolated from production/real Gemini speech cache
            if audio_mode == "offline_fixture" and cache_dir == AUTOMATION_AUDIO_CACHE_DIR:
                effective_cache_dir = effective_out_dir / "fixture_cache"
            else:
                effective_cache_dir = cache_dir
        audio_dir = effective_out_dir / "audio"

        audio_manifest = synthesize_story_dialogue_audio(
            plan,
            mode=audio_mode,
            model=tts_model,
            cache_dir=effective_cache_dir,
            output_audio_dir=audio_dir,
            api_authorized=api_authorized,
            mock_genai_client=mock_genai_client,
        )
        cache_report = {
            "story_id": story_id,
            "language": plan["language"],
            "mode": audio_mode,
            "cache_hits": audio_manifest["cache_hits"],
            "cache_misses": audio_manifest["cache_misses"],
            "live_api_calls": audio_manifest["live_api_calls"],
            "mocked_api_calls": audio_manifest["mocked_api_calls"],
            "retry_events": audio_manifest["retry_events"],
            "contains_mocked_audio": audio_manifest["contains_mocked_audio"],
            "missing_lines": [
                {
                    "scene_id": e["scene_id"],
                    "turn_id": e["turn_id"],
                    "status": e["status"],
                    "text": e.get("text") or e.get("spoken_text", ""),
                }
                for e in audio_manifest["entries"]
                if not e.get("wav_path")
            ],
        }

        if cache_report["missing_lines"]:
            audio_val = validate_audio_manifest_and_mix(audio_manifest=audio_manifest, base_root=base_root)
            return {
                "completed": False,
                "reason": "missing_cached_audio",
                "resolved_scene_plan": plan,
                "audio_manifest": audio_manifest,
                "speech_cache_report": cache_report,
                "audio_validation_report": audio_val,
                "dialogue_timing": None,
                "subtitles": None,
                "mix_result": None,
                "master_timeline": None,
                "timeline_validation_report": None,
                "output_dir": run_out_dir.as_posix(),
            }

        fps = 30
        timing = compute_actual_dialogue_timings(
            resolved_scene_plan=plan,
            audio_manifest=audio_manifest,
            fps=fps,
            base_root=base_root,
        )
        lip_bundle = compute_dialogue_lip_sync_tracks(dialogue_timing=timing, fps=fps, base_root=base_root)
        sub_bundle = generate_subtitles_from_timing(dialogue_timing=timing, language=plan["language"])

        mixed_wav_path = effective_out_dir / "mixed_audio.wav"
        mix_result = mix_story_audio_track(dialogue_timing=timing, output_wav=mixed_wav_path, base_root=base_root)

        # Evaluate audio & timeline inside ExitStack so dry_run temp files still exist during validation!
        master_timeline, audio_val, tl_val = _assemble_and_validate_master_timeline(
            plan=plan,
            audio_mode=audio_mode,
            audio_manifest=audio_manifest,
            timing=timing,
            lip_bundle=lip_bundle,
            sub_bundle=sub_bundle,
            mix_result=mix_result,
            fps=fps,
            base_root=base_root,
        )

        if not dry_run:
            run_out_dir.mkdir(parents=True, exist_ok=True)
            write_subtitle_files(
                sub_bundle,
                srt_path=run_out_dir / "subtitles.srt",
                vtt_path=run_out_dir / "subtitles.vtt",
            )
            for fname, obj in (
                ("audio_manifest.json", audio_manifest),
                ("speech_cache_report.json", cache_report),
                ("dialogue_timing.json", timing),
                ("master_timeline.json", master_timeline),
                ("audio_validation_report.json", audio_val),
                ("timeline_validation_report.json", tl_val),
            ):
                (run_out_dir / fname).write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf-8")

        return {
            "completed": True,
            "resolved_scene_plan": plan,
            "audio_manifest": audio_manifest,
            "speech_cache_report": cache_report,
            "dialogue_timing": timing,
            "subtitles": sub_bundle,
            "mix_result": mix_result,
            "master_timeline": master_timeline,
            "audio_validation_report": audio_val,
            "timeline_validation_report": tl_val,
            "output_dir": run_out_dir.as_posix(),
        }

def _assemble_and_validate_master_timeline(
    *,
    plan: dict[str, Any],
    audio_mode: str,
    audio_manifest: dict[str, Any],
    timing: dict[str, Any],
    lip_bundle: dict[str, Any],
    sub_bundle: dict[str, Any],
    mix_result: dict[str, Any],
    fps: int,
    base_root: Path,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Assemble continuous 30 FPS character/camera/lip-sync frames and run full schema & audio validation."""
    story_id = plan["story_id"]
    # Build per-scene StateSegments integrated with Phase 3/4 engines
    sc_by_id = {sc["scene_id"]: sc for sc in plan["scenes"]}
    events_by_scene: dict[str, list[dict[str, Any]]] = {}
    for ev in timing["events"]:
        events_by_scene.setdefault(ev["scene_id"], []).append(ev)

    bg_meta_cache: dict[str, dict[str, Any]] = {}
    for sp in timing["scene_spans"]:
        bid = sp["background_id"]
        if bid not in bg_meta_cache:
            _, bg_meta_cache[bid] = load_background(bid, base_root=base_root)

    # Construct continuous tracks per participant per scene & evaluate at 30 FPS
    tracks_by_scene: dict[str, dict[str, list[StateSegment]]] = {}
    shots_by_scene: dict[str, CameraShotSpec] = {}
    all_walk_trajs: dict[str, Any] = {}

    for sp in timing["scene_spans"]:
        sid = sp["scene_id"]
        sc = sc_by_id[sid]
        bid = sp["background_id"]
        bg_meta = bg_meta_cache[bid]
        sc_start = float(sp["start_s"])
        sc_end = float(sp["end_s"])
        walk_end = sp.get("walk_window_end_s")
        pos_map = sc["character_positions"]
        walk_map = sc.get("walking_destinations", {})
        cids = sorted(pos_map.keys())
        sc_tracks: dict[str, list[StateSegment]] = {cid: [] for cid in cids}

        cur_x = {cid: float(pos_map[cid]["start_x"]) for cid in cids}
        cur_f = {cid: str(sc["facing_targets"].get(cid, "right")) for cid in cids}

        # Walk-in segment ending cleanly before first spoken beat
        content_start = float(walk_end if walk_end else sc_start)
        if walk_end and content_start > sc_start:
            for cid in cids:
                w = walk_map.get(cid)
                dx = float(w["x1"]) if w else cur_x[cid]
                gy = evaluate_ground_y(bg_meta, dx)
                if w and abs(dx - cur_x[cid]) > 2.0:
                    wdir = "right" if dx > cur_x[cid] else "left"
                    sc_tracks[cid].append(
                        StateSegment(
                            state="walking", start_s=sc_start, end_s=content_start,
                            x0=cur_x[cid], x1=dx, y=gy, facing=wdir, emotion="happy",
                        )
                    )
                    cur_x[cid] = dx
                    cur_f[cid] = wdir
                else:
                    sc_tracks[cid].append(
                        StateSegment(
                            state="idle", start_s=sc_start, end_s=content_start,
                            x0=cur_x[cid], x1=cur_x[cid], y=gy, facing=cur_f[cid], emotion="neutral",
                        )
                    )
            all_walk_trajs[sid] = walk_map

        # Dialogue & inter-line listening beats
        cursor = content_start
        for ev in events_by_scene.get(sid, []):
            es, ee = float(ev["start_s"]), float(ev["end_s"])
            if es > cursor:
                for cid in cids:
                    sc_tracks[cid].append(
                        StateSegment(
                            state="listening", start_s=cursor, end_s=es,
                            x0=cur_x[cid], x1=cur_x[cid], y=evaluate_ground_y(bg_meta, cur_x[cid]),
                            facing=cur_f[cid], emotion="neutral",
                        )
                    )
            spk = ev["speaker_id"]
            fmap = ev.get("facing_map", {})
            for cid in cids:
                f_use = fmap.get(cid) or (
                    compute_facing_direction(actor_x=cur_x[cid], partner_x=cur_x[spk])
                    if (spk in cur_x and cid != spk)
                    else cur_f[cid]
                )
                cur_f[cid] = f_use
                st = "talking" if cid == spk else "listening"
                emo = ev["emotion"] if cid == spk else ("happy" if ev["emotion"] in ("happy", "excited") else "neutral")
                sc_tracks[cid].append(
                    StateSegment(
                        state=st, start_s=es, end_s=ee,
                        x0=cur_x[cid], x1=cur_x[cid], y=evaluate_ground_y(bg_meta, cur_x[cid]),
                        facing=f_use, emotion=emo,
                    )
                )
            cursor = ee

        if cursor < sc_end:
            for cid in cids:
                sc_tracks[cid].append(
                    StateSegment(
                        state="listening", start_s=cursor, end_s=sc_end,
                        x0=cur_x[cid], x1=cur_x[cid], y=evaluate_ground_y(bg_meta, cur_x[cid]),
                        facing=cur_f[cid], emotion="neutral",
                    )
                )
        tracks_by_scene[sid] = sc_tracks

        cam_type = sc.get("camera_configuration", {}).get("shot_type", "static_wide")
        shots_by_scene[sid] = CameraShotSpec(
            shot_id=f"{sid}_shot",
            shot_type=cam_type,
            background_id=bid,
            start_s=sc_start,
            end_s=sc_end,
            start_zoom=1.0,
            end_zoom=1.08 if cam_type in ("slow_zoom", "medium_conversation") else 1.0,
            start_pan_x=-16.0 if cam_type in ("pan", "establishing_pan") else 0.0,
            end_pan_x=16.0 if cam_type in ("pan", "establishing_pan") else 0.0,
        )

    total_frames = int(timing["total_frames"])
    frames_out: list[dict[str, Any]] = []
    lip_tracks = lip_bundle["event_tracks"]
    env_anims_enabled = True

    for f_idx in range(total_frames):
        t = f_idx / float(fps)
        sp = next((s for s in timing["scene_spans"] if float(s["start_s"]) <= t < float(s["end_s"])), timing["scene_spans"][-1])
        sid = sp["scene_id"]
        bid = sp["background_id"]
        bg_meta = bg_meta_cache[bid]
        sc = sc_by_id[sid]

        active_ev = next(
            (e for e in events_by_scene.get(sid, []) if int(e["start_frame"]) <= f_idx < int(e["end_frame"])),
            None,
        )
        spk_id = active_ev["speaker_id"] if active_ev else "narrator"
        subtitle_txt = active_ev["text"] if active_ev else ""

        sc_tracks = tracks_by_scene[sid]
        cids = sorted(sc_tracks.keys())
        eval_poses = {
            cid: evaluate_character_track(
                character_id=cid,
                segments=sc_tracks[cid],
                time_s=t,
                scale=float(sc["character_positions"][cid]["scale"]),
            )
            for cid in cids
        }

        chars_frame: dict[str, Any] = {}
        draw_boxes: list[dict[str, float]] = []
        for cid in cids:
            pose = eval_poses[cid]
            is_spk = bool(active_ev is not None and spk_id == cid and spk_id != "narrator")
            if is_spk:
                lt = lip_tracks[(sid, active_ev["turn_id"])]
                lf_i = min(len(lt) - 1, max(0, f_idx - int(active_ev["start_frame"])))
                viseme = lt[lf_i]["mouth_shape"]
                openness = lt[lf_i]["openness"]
            else:
                viseme = "closed"
                openness = 0.0

            others = [c for c in cids if c != cid]
            tgt_cid = spk_id if (spk_id in eval_poses and spk_id != cid) else (others[0] if others else None)
            gaze = compute_conversational_gaze(
                actor_id=cid,
                actor_x=pose["x"],
                actor_y=pose["y"],
                actor_facing=pose["facing"],
                target_id=tgt_cid,
                target_x=eval_poses[tgt_cid]["x"] if tgt_cid else None,
                target_y=eval_poses[tgt_cid]["y"] if tgt_cid else None,
            )
            c_info = plan["selected_characters"].get(cid, {})
            emo_now = pose["emotion"]
            expr_svg = c_info.get("expression_files", {}).get(emo_now) or f"assets/themes/panchatantra/characters/{cid}/expressions/{emo_now}.svg"

            chars_frame[cid] = {
                "visible": True,
                "x": pose["x"],
                "y": pose["y"],
                "scale": pose["scale"],
                "scale_x_mult": pose["scale_x_mult"],
                "facing": pose["facing"],
                "body_dx": pose["body_dx"],
                "body_dy": pose["body_dy"],
                "tilt_deg": pose["tilt_deg"],
                "state": pose["state"],
                "emotion": emo_now,
                "expression_svg": expr_svg,
                "joint_rotations": pose["joint_rotations"],
                "viseme": viseme,
                "mouth_openness": openness,
                "is_speaking": is_spk,
                "blink": is_blinking_at_time(cid, t),
                "gaze": gaze,
                "looking_at": tgt_cid,
            }
            draw_boxes.append({
                "character_id": cid,
                "x": float(pose["x"]) - 140.0 * float(pose["scale"]),
                "y": float(pose["y"]) - 420.0 * float(pose["scale"]),
                "width": 280.0 * float(pose["scale"]),
                "height": 420.0 * float(pose["scale"]),
            })

        frames_out.append({
            "frame": f_idx,
            "time_seconds": round(t, 4),
            "scene_id": sid,
            "background_id": bid,
            "lighting_preset": sp["lighting_preset"],
            "speaker_id": spk_id,
            "subtitle": subtitle_txt,
            "camera": evaluate_camera_shot(bg_meta, shots_by_scene[sid], t, character_boxes=draw_boxes),
            "env_state": evaluate_environmental_layer_transforms(bg_meta, t, enabled=env_anims_enabled, intensity=0.85),
            "characters": chars_frame,
        })

    plan_sha = hashlib.sha256(json.dumps(plan, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
    master_timeline: dict[str, Any] = {
        "schema_version": "1.0",
        "story_id": story_id,
        "title": plan["title"],
        "language": plan["language"],
        "script_checksum": plan["script_checksums"]["normalized_sha256"],
        "resolved_plan_checksum": plan_sha,
        "audio_mode": audio_mode,
        "fps": fps,
        "total_duration_seconds": timing["total_duration_seconds"],
        "total_frames": total_frames,
        "rendering_readiness": {
            **plan["rendering_readiness"],
            "audio_ready": True,
            "contains_mocked_audio": audio_manifest["contains_mocked_audio"],
            "ready_for_production": bool(plan["rendering_readiness"]["ready_for_production"] and audio_manifest["production_audio_ready"]),
        },
        "scene_boundaries": timing["scene_spans"],
        "character_positions": {sc["scene_id"]: sc["character_positions"] for sc in plan["scenes"]},
        "walking_trajectories": all_walk_trajs,
        "dialogue_audio_paths": [e["wav_path"] for e in timing["events"]],
        "dialogue_timings": timing["events"],
        "lip_sync_note": lip_bundle["limitation_note"],
        "subtitles": {
            "language": sub_bundle["language"],
            "font_family": sub_bundle["font_family"],
            "cue_count": sub_bundle["cue_count"],
            "cues": sub_bundle["cues"],
        },
        "mixed_audio_path": mix_result["output_wav"],
        "music_and_sound_events": mix_result["music_segments"],
        "frames": frames_out,
    }

    validate_master_timeline_schema(master_timeline, raise_on_error=True)
    audio_val = validate_audio_manifest_and_mix(
        audio_manifest=audio_manifest,
        mix_result=mix_result,
        expected_duration_s=timing["total_duration_seconds"],
        base_root=base_root,
    )
    tl_val = validate_master_timeline_integrity(master_timeline)
    return master_timeline, audio_val, tl_val


def main(argv: list[str] | None = None) -> int:
    """Generic CLI accepting a Phase 6 resolved_scene_plan.json (or script/blueprint) to generate Phase 7 outputs."""
    parser = argparse.ArgumentParser(
        prog="python -m storytoon.automation.master_timeline_builder",
        description="Build 30 FPS Master Timeline, mixed WAV, subtitles, & Gemini speech manifest.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    p_b = sub.add_parser("build", help="Generate Phase 7 timeline & audio outputs.")
    p_b.add_argument("--input", required=True, help="Path to resolved_scene_plan.json or script file.")
    p_b.add_argument(
        "--audio-mode",
        choices=["offline_fixture", "cached_only", "authorized_live", "production"],
        default="cached_only",
    )
    p_b.add_argument("--plan-mode", choices=["review", "production"], default="review")
    p_b.add_argument("--out-dir", default="output/automation_phase7/cli_run")
    p_b.add_argument("--cache-dir", default=None)
    p_b.add_argument("--approval-json", default=None)
    p_b.add_argument("--api-authorized", action="store_true")
    p_b.add_argument("--dry-run", action="store_true")

    args = parser.parse_args(argv)
    if args.command == "build":
        in_p = Path(args.input)
        src: dict[str, Any] | Path = (
            json.loads(in_p.read_text(encoding="utf-8")) if in_p.suffix.lower() == ".json" else in_p
        )
        app_rec = json.loads(Path(args.approval_json).read_text(encoding="utf-8")) if args.approval_json else None
        res = build_master_timeline_bundle(
            src,
            plan_mode=args.plan_mode,
            audio_mode=args.audio_mode,
            cache_dir=Path(args.cache_dir) if args.cache_dir else AUTOMATION_AUDIO_CACHE_DIR,
            out_dir=Path(args.out_dir),
            approval_record=app_rec,
            api_authorized=args.api_authorized,
            dry_run=args.dry_run,
        )
        print(
            json.dumps(
                {
                    "completed": res["completed"],
                    "story_id": res["resolved_scene_plan"]["story_id"],
                    "audio_mode": args.audio_mode,
                    "dry_run": args.dry_run,
                    "cache_hits": res["speech_cache_report"]["cache_hits"],
                    "cache_misses": res["speech_cache_report"]["cache_misses"],
                    "live_api_calls": res["speech_cache_report"]["live_api_calls"],
                    "mocked_api_calls": res["speech_cache_report"]["mocked_api_calls"],
                    "total_duration_seconds": (res["master_timeline"] or {}).get("total_duration_seconds"),
                    "total_frames": (res["master_timeline"] or {}).get("total_frames"),
                    "production_ready": ((res["master_timeline"] or {}).get("rendering_readiness") or {}).get("ready_for_production", False),
                },
                indent=2,
            )
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
