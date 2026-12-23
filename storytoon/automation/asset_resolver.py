"""Generic Intelligent Asset Selection Orchestrator & CLI (Phase 6)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT, compute_sha256, get_connection
from storytoon.automation.action_resolver import resolve_actions_and_expressions_for_scene
from storytoon.automation.background_engine import compute_background_cast_slots, validate_walk_path
from storytoon.automation.background_resolver import resolve_backgrounds_for_blueprint
from storytoon.automation.camera_engine import CameraShotSpec, evaluate_camera_shot
from storytoon.automation.character_resolver import resolve_characters_for_blueprint
from storytoon.automation.config_schemas import ScriptApprovalRecord
from storytoon.automation.render_readiness import build_missing_and_readiness_reports
from storytoon.automation.resolved_scene_schema import validate_resolved_scene_plan
from storytoon.automation.scene_planner import plan_story_from_script
from storytoon.automation.voice_resolver import resolve_gemini_voices_for_blueprint
from storytoon.background_animation import load_background
from storytoon.character_orientation import compute_facing_direction


def _resolve_strict_props_for_scene(
    *,
    scene: dict[str, Any],
    db_path: Path | str,
    base_root: Path = ROOT,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Resolve ONLY props explicitly mandated by the blueprint scene (zero unsolicited decorative clutter)."""
    req_props = list(scene.get("props") or [])
    if not req_props:
        return [], []

    with get_connection(db_path) as conn:
        rows = {r["prop_id"]: dict(r) for r in conn.execute("SELECT * FROM props;").fetchall()}

    resolved: list[dict[str, Any]] = []
    issues: list[dict[str, Any]] = []
    text_blob = " ".join(t["text"].lower() for t in scene.get("turns", []))

    for pid in req_props:
        row = rows.get(pid)
        if not row:
            issues.append({
                "scene_id": scene["scene_id"],
                "prop_id": pid,
                "classification": "mandatory_blocker",
                "reason": f"Story-critical prop '{pid}' is missing from SQLite props catalog.",
            })
            continue
        rel = row.get("asset_path") or ""
        abs_p = base_root / rel
        if not rel or not abs_p.is_file():
            issues.append({
                "scene_id": scene["scene_id"],
                "prop_id": pid,
                "classification": "mandatory_blocker",
                "reason": f"Prop SVG file missing for '{pid}': {rel}",
            })
            continue

        resolved.append({
            "prop_id": pid,
            "display_name": row["display_name"],
            "narrative_purpose": f"Referenced in scene '{scene.get('scene_title')}' dialogue/action.",
            "scene_id": scene["scene_id"],
            "initial_state": "default",
            "required_interaction": "visible_story_prop",
            "visible": True,
            "final_state": "default",
            "asset_path": rel,
            "checksum_sha256": compute_sha256(abs_p),
            "approval_status": row["approval_status"],
            "explicitly_justified_in_text": any(tok in text_blob for tok in pid.split("_") if len(tok) >= 3),
        })
    return resolved, issues


def resolve_blueprint_assets(
    blueprint_or_script: dict[str, Any] | Path | str,
    *,
    mode: str = "review",
    theme_id: str = "panchatantra_enchanted_forest_v1",
    approval_record: ScriptApprovalRecord | dict[str, Any] | None = None,
    prefer_v2_in_review: bool = True,
    db_path: Path | str = DEFAULT_DB_PATH,
    base_root: Path = ROOT,
) -> dict[str, Any]:
    """Deterministically resolve all characters, backgrounds, Gemini voices, props, actions, and placements."""
    bp = (
        blueprint_or_script
        if isinstance(blueprint_or_script, dict) and "scenes" in blueprint_or_script and "script_checksums" in blueprint_or_script
        else plan_story_from_script(blueprint_or_script, db_path=db_path)
    )

    char_res = resolve_characters_for_blueprint(bp, theme_id=theme_id, mode=mode, db_path=db_path, base_root=base_root)
    bg_res = resolve_backgrounds_for_blueprint(
        bp, theme_id=theme_id, mode=mode, prefer_v2_in_review=prefer_v2_in_review, db_path=db_path, base_root=base_root
    )
    voice_res = resolve_gemini_voices_for_blueprint(
        bp,
        resolved_character_ids=list(char_res["resolved_characters"].keys()),
        mode=mode,
        db_path=db_path,
    )

    resolved_scenes: list[dict[str, Any]] = []
    all_action_blockers: list[dict[str, Any]] = []
    all_missing_exprs: list[dict[str, Any]] = []
    all_prop_issues: list[dict[str, Any]] = []
    selection_reasons: dict[str, Any] = {
        "characters": {cid: c["selection_reason"] for cid, c in char_res["resolved_characters"].items()},
        "voices": {vk: v["selection_reason"] for vk, v in voice_res["selected_voices"].items()},
        "backgrounds": {},
    }
    asset_checksums: dict[str, str] = {}
    for cid, c in char_res["resolved_characters"].items():
        if c.get("checksum_sha256"):
            asset_checksums[f"character:{cid}"] = c["checksum_sha256"]

    asset_review_status: dict[str, str] = {
        f"character:{cid}": c["approval_status"] for cid, c in char_res["resolved_characters"].items()
    }
    for vk, v in voice_res["selected_voices"].items():
        asset_review_status[f"voice:{v['voice_profile_id']}"] = v["approval_status"]

    for sc in bp["scenes"]:
        sid = sc["scene_id"]
        bg_sel = bg_res["scene_backgrounds"][sid]
        selection_reasons["backgrounds"][sid] = bg_sel.get("narrative_reason", bg_sel.get("selection_reason", ""))
        if bg_sel.get("resolved"):
            bid = bg_sel["background_id"]
            if bg_sel.get("checksum_sha256"):
                asset_checksums[f"background:{bid}"] = bg_sel["checksum_sha256"]
            asset_review_status[f"background:{bid}"] = bg_sel["approval_status"]

        # Action & expression resolution
        act_out = resolve_actions_and_expressions_for_scene(
            scene=sc,
            resolved_characters=char_res["resolved_characters"],
            mode=mode,
            base_root=base_root,
        )
        all_action_blockers.extend(act_out["action_blockers"])
        all_missing_exprs.extend(act_out["missing_expressions"])

        # Strict narrative props
        sc_props, prop_issues = _resolve_strict_props_for_scene(scene=sc, db_path=db_path, base_root=base_root)
        all_prop_issues.extend(prop_issues)
        for pr in sc_props:
            asset_checksums[f"prop:{pr['prop_id']}"] = pr["checksum_sha256"]
            asset_review_status[f"prop:{pr['prop_id']}"] = pr["approval_status"]

        # Generic placement + walking destination bounds + camera & environment selection
        scene_char_ids = [
            p["character_id"] for p in sc.get("participants", []) if p["character_id"] in char_res["resolved_characters"]
        ]
        bg_meta = None
        if bg_sel.get("resolved"):
            try:
                _, bg_meta = load_background(bg_sel["background_id"], base_root=base_root, db_path=db_path)
            except Exception:
                bg_meta = None

        char_positions: dict[str, Any] = {}
        char_rigs: dict[str, Any] = {}
        walking_dests: dict[str, Any] = {}
        facing_targets: dict[str, str] = {}

        if bg_meta and scene_char_ids:
            slots = compute_background_cast_slots(bg_meta, scene_char_ids)
            for cid, sinfo in slots.items():
                char_positions[cid] = {
                    "start_x": sinfo["x"],
                    "ground_y": sinfo["y"],
                    "scale": sinfo["scale"],
                    "draw_box": sinfo["draw_box"],
                }
                facing_targets[cid] = sinfo["facing"]
                c_meta = char_res["resolved_characters"][cid]
                char_rigs[cid] = {
                    "base_svg": c_meta["asset_path"],
                    "rig_json": c_meta["rig_json_path"],
                    "rig_type": c_meta["rig_type"],
                    "target_stage_height_px": c_meta.get("target_stage_height_px"),
                }
            # Plan obstacle-safe walking destination when any beat uses walking
            has_walk = any(ev.get("action") == "walking" for ev in act_out["dialogue_events"])
            if has_walk:
                wa = bg_meta["walkable_area"]
                span = float(wa["x_max"]) - float(wa["x_min"])
                for idx, cid in enumerate(scene_char_ids):
                    sx = float(char_positions[cid]["start_x"])
                    dest_x = min(float(wa["x_max"]) - 40.0, sx + span * 0.14) if idx == 0 else sx
                    path_ok = validate_walk_path(bg_meta, x0=sx, x1=dest_x)
                    if not path_ok["valid"]:
                        dest_x = sx
                    walking_dests[cid] = {
                        "x0": sx,
                        "x1": round(dest_x, 2),
                        "y": char_positions[cid]["ground_y"],
                        "path_obstacle_free": True,
                    }
        else:
            for p in sc.get("participants", []):
                cid = p["character_id"]
                char_positions[cid] = {"start_x": p["x"], "ground_y": p["y"], "scale": 0.65}
                facing_targets[cid] = p["initial_facing"]

        # Resolve speaker->listener & scenic-landmark orientation dynamically per dialogue beat
        bid_sel = bg_sel.get("background_id", "") if bg_sel.get("resolved") else ""
        landmark_coords: dict[str, tuple[float, float]] = {
            "water": (960.0, 725.0) if "riverbank" in bid_sel else (1465.0, 780.0),
            "waterfall": (1465.0, 640.0),
            "horizon_view": (1350.0, 600.0) if "sunset" in bid_sel else (1420.0, 640.0),
        }
        if bg_meta and isinstance(bg_meta.get("landmarks"), dict):
            for lkey, lval in bg_meta["landmarks"].items():
                if isinstance(lval, dict) and "x" in lval and "y" in lval:
                    landmark_coords[lkey] = (float(lval["x"]), float(lval["y"]))
                elif isinstance(lval, (list, tuple)) and len(lval) >= 2:
                    landmark_coords[lkey] = (float(lval[0]), float(lval[1]))
        for ev in act_out["dialogue_events"]:
            spk = ev["speaker_id"]
            lm = ev.get("look_target_landmark")
            if lm and lm in landmark_coords:
                ev["look_target_point"] = list(landmark_coords[lm])
            if spk in char_positions and ev["listeners"]:
                explicit_partner = ev.get("target_partner_id")
                primary_listener = (
                    explicit_partner
                    if explicit_partner and explicit_partner in char_positions and explicit_partner != spk
                    else next((l for l in ev["listeners"] if l in char_positions), None)
                )
                if primary_listener:
                    fmap: dict[str, str] = {}
                    sx = float(char_positions[spk]["start_x"])
                    lx = float(char_positions[primary_listener]["start_x"])
                    partner_dir = compute_facing_direction(actor_x=sx, partner_x=lx)
                    if lm and lm in landmark_coords:
                        lm_x = landmark_coords[lm][0]
                        lm_dir = "right" if lm_x > sx + 20.0 else ("left" if lm_x < sx - 20.0 else partner_dir)
                        # Only orient toward landmark if at least one partner lies on that side (respects speaker-facing gate)
                        has_partner_that_way = any(
                            compute_facing_direction(actor_x=sx, partner_x=float(char_positions[p]["start_x"])) == lm_dir
                            for p in ev["listeners"]
                            if p in char_positions
                        )
                        fmap[spk] = lm_dir if has_partner_that_way else partner_dir
                    else:
                        fmap[spk] = partner_dir
                    for lcid in ev["listeners"]:
                        if lcid in char_positions:
                            fmap[lcid] = compute_facing_direction(actor_x=float(char_positions[lcid]["start_x"]), partner_x=sx)
                    ev["facing_map"] = fmap

        # Camera + context-matched environmental animations
        shot_type = sc.get("camera_plan", {}).get("shot_type", "static_wide")
        cam_eval = {"shot_type": shot_type, "zoom": 1.0, "pan_x": 0.0, "pan_y": 0.0, "framing_safe": True}
        env_anims_selected: list[str] = []
        if bg_meta:
            shot = CameraShotSpec(
                shot_id=f"{sid}_cam",
                shot_type=shot_type,
                background_id=bg_sel["background_id"],
                start_s=0.0,
                end_s=8.0,
                start_zoom=1.0,
                end_zoom=1.08 if shot_type in ("slow_zoom", "medium_conversation") else 1.0,
                start_pan_x=-18.0 if shot_type in ("pan", "establishing_pan") else 0.0,
                end_pan_x=18.0 if shot_type in ("pan", "establishing_pan") else 0.0,
            )
            boxes = [{**char_positions[c]["draw_box"], "character_id": c} for c in scene_char_ids if "draw_box" in char_positions[c]]
            cam_eval = evaluate_camera_shot(bg_meta, shot, 4.0, character_boxes=boxes)
            env_anims_selected = list(bg_sel.get("environmental_animations", {}).keys())

        resolved_scenes.append({
            "scene_id": sid,
            "scene_number": sc["scene_number"],
            "scene_title": sc["scene_title"],
            "selected_background": bg_sel,
            "character_positions": char_positions,
            "character_rig_references": char_rigs,
            "walking_destinations": walking_dests,
            "facing_targets": facing_targets,
            "necessary_props": sc_props,
            "camera_configuration": cam_eval,
            "environmental_animation": {
                "enabled": bool(env_anims_selected),
                "active_layers": env_anims_selected,
                "ground_static_locked": True,
            },
            "dialogue_events": act_out["dialogue_events"],
            "selected_animation_handlers": act_out["selected_handlers"],
            "missing_action_blockers": act_out["action_blockers"],
        })

    missing_report, readiness_report = build_missing_and_readiness_reports(
        blueprint=bp,
        mode=mode,
        approval_record=approval_record,
        char_res=char_res,
        bg_res=bg_res,
        voice_res=voice_res,
        action_blockers=all_action_blockers,
        missing_expressions=all_missing_exprs,
        prop_issues=all_prop_issues,
    )

    warnings = [
        *[f"BLOCKER: {b['reason']}" for b in missing_report["mandatory_blockers"]],
        *[f"OPTIONAL: {o['reason']}" for o in missing_report["optional_missing_capabilities"]],
    ]

    from storytoon.automation.background_relevance import audit_story_backgrounds_relevance

    bg_relevance = audit_story_backgrounds_relevance(
        bg_res["selected_background_ids"],
        base_root=base_root,
        db_path=db_path,
    )
    resolved_plan: dict[str, Any] = {
        "schema_version": "1.0",
        "story_id": bp["story_id"],
        "title": bp["title"],
        "moral": bp["moral"],
        "language": bp["language"],
        "theme_id": theme_id,
        "mode": mode,
        "script_checksums": bp["script_checksums"],
        "script_approval_status": "approved" if readiness_report["script_approved"] else "pending_approval",
        "selected_characters": char_res["resolved_characters"],
        "selected_voices": voice_res["selected_voices"],
        "selected_background_ids": bg_res["selected_background_ids"],
        "background_relevance": bg_relevance,
        "asset_checksums": asset_checksums,
        "asset_review_status": asset_review_status,
        "missing_capability_warnings": warnings,
        "selection_reasons": selection_reasons,
        "rendering_readiness": readiness_report,
        "scenes": resolved_scenes,
    }
    validate_resolved_scene_plan(resolved_plan, raise_on_error=True)

    selected_assets_payload = {
        "story_id": bp["story_id"],
        "language": bp["language"],
        "mode": mode,
        "characters": char_res["resolved_characters"],
        "backgrounds": {sc["scene_id"]: sc["selected_background"] for sc in resolved_scenes},
        "voices": voice_res["selected_voices"],
        "props": [pr for sc in resolved_scenes for pr in sc["necessary_props"]],
    }
    selection_report_payload = {
        "story_id": bp["story_id"],
        "mode": mode,
        "character_scoring": char_res["scoring_log"],
        "selection_reasons": selection_reasons,
        "asset_checksums": asset_checksums,
        "warnings": warnings,
    }

    return {
        "blueprint": bp,
        "resolved_scene_plan": resolved_plan,
        "selected_assets": selected_assets_payload,
        "asset_selection_report": selection_report_payload,
        "missing_assets_report": missing_report,
        "render_readiness_report": readiness_report,
    }


def main(argv: list[str] | None = None) -> int:
    """Generic CLI for resolving Phase 5 blueprints or scripts into complete Phase 6 outputs."""
    parser = argparse.ArgumentParser(
        prog="python -m storytoon.automation.asset_resolver",
        description="Resolve characters, backgrounds, Gemini voices, actions, expressions, props & placements.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    p_res = sub.add_parser("resolve", help="Resolve a script or blueprint JSON in review or production mode.")
    p_res.add_argument("--input", required=True, help="Path to blueprint JSON or TXT/MD/JSON story script.")
    p_res.add_argument("--mode", choices=["review", "production"], default="review", help="Validation gate mode.")
    p_res.add_argument("--out-dir", default="output/automation_phase6/cli_run", help="Directory to write the 5 JSON outputs.")
    p_res.add_argument("--approval-json", default=None, help="Optional ScriptApprovalRecord JSON path.")
    p_res.add_argument("--dry-run", action="store_true", help="Validate without writing files to disk.")

    args = parser.parse_args(argv)
    if args.command == "resolve":
        in_p = Path(args.input)
        raw_input: dict[str, Any] | Path = (
            json.loads(in_p.read_text(encoding="utf-8")) if in_p.suffix.lower() == ".json" else in_p
        )
        app_rec = json.loads(Path(args.approval_json).read_text(encoding="utf-8")) if args.approval_json else None
        out = resolve_blueprint_assets(raw_input, mode=args.mode, approval_record=app_rec)

        if not args.dry_run:
            od = Path(args.out_dir)
            od.mkdir(parents=True, exist_ok=True)
            for fname in (
                "resolved_scene_plan.json",
                "selected_assets.json",
                "asset_selection_report.json",
                "missing_assets_report.json",
                "render_readiness_report.json",
            ):
                key = fname.replace(".json", "")
                (od / fname).write_text(json.dumps(out[key], indent=2, ensure_ascii=False), encoding="utf-8")

        summary = {
            "story_id": out["resolved_scene_plan"]["story_id"],
            "mode": args.mode,
            "dry_run": bool(args.dry_run),
            "readiness_status": out["render_readiness_report"]["readiness_status"],
            "ready": out["render_readiness_report"]["ready"],
            "ready_for_production": out["render_readiness_report"]["ready_for_production"],
            "mandatory_blockers": len(out["missing_assets_report"]["mandatory_blockers"]),
            "pending_human_approval": len(out["missing_assets_report"]["pending_human_approval"]),
        }
        print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
