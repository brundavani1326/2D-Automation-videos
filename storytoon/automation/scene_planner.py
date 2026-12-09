"""Generic Scene Planner & CLI converting any EN/TE script into a validated StoryBlueprint."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT
from storytoon.automation.background_engine import compute_background_cast_slots
from storytoon.automation.capability_validator import validate_story_capabilities
from storytoon.automation.config_schemas import ScriptApprovalRecord
from storytoon.automation.script_analyzer import analyze_script_to_outline
from storytoon.automation.script_input import ParsedScriptInput, load_script_input
from storytoon.automation.story_blueprint_schema import (
    enforce_blueprint_approval_gate,
    validate_story_blueprint,
)
from storytoon.automation.story_complexity import evaluate_story_complexity
from storytoon.background_animation import load_background
from storytoon.character_orientation import compute_facing_direction
from storytoon.gemini_client import GeminiScriptClient


def _fallback_slots(character_ids: list[str]) -> dict[str, dict[str, Any]]:
    xs = [460.0, 880.0, 1300.0]
    out: dict[str, dict[str, Any]] = {}
    for i, cid in enumerate(character_ids):
        x = xs[i % len(xs)] if len(character_ids) > 1 else 960.0
        out[cid] = {
            "character_id": cid,
            "x": x,
            "y": 935.0,
            "facing": "right" if i < len(character_ids) - 1 else "left",
        }
    return out


def plan_story_from_script(
    source: ParsedScriptInput | Path | str | dict[str, Any],
    *,
    language: str | None = None,
    analysis_mode: str = "deterministic",
    gemini_client: GeminiScriptClient | None = None,
    db_path: Path | str = DEFAULT_DB_PATH,
    consolidate_backgrounds: bool = True,
    prune_unnecessary_props: bool = True,
) -> dict[str, Any]:
    """End-to-end generic script analyzer, capability resolver, complexity checker, & scene planner."""
    analyzed = analyze_script_to_outline(
        source,
        language=language,
        mode=analysis_mode,
        gemini_client=gemini_client,
        consolidate_backgrounds=consolidate_backgrounds,
        prune_unnecessary_props=prune_unnecessary_props,
    )
    cap_report = validate_story_capabilities(analyzed, db_path=db_path)
    complexity = evaluate_story_complexity(analyzed)

    planned_scenes: list[dict[str, Any]] = []
    total_est = 0.0

    for sc in analyzed["scenes"]:
        bid = sc["background_id"]
        known_chars_in_scene = [
            cid for cid in sc["characters"] if cid in cap_report["resolved_characters"]
        ]
        all_chars_in_scene = list(sc["characters"])

        slots: dict[str, dict[str, Any]] = {}
        if bid in cap_report["resolved_backgrounds"] and known_chars_in_scene:
            try:
                _, bg_meta = load_background(bid)
                slots.update(compute_background_cast_slots(bg_meta, known_chars_in_scene))
            except Exception:
                slots.update(_fallback_slots(known_chars_in_scene))
        else:
            slots.update(_fallback_slots(known_chars_in_scene))

        # Populate fallback slot coordinates for missing/unknown characters too so planner diagnostics stay complete
        missing_in_sc = [c for c in all_chars_in_scene if c not in slots]
        if missing_in_sc:
            fb = _fallback_slots(missing_in_sc)
            slots.update(fb)

        planned_turns: list[dict[str, Any]] = []
        sc_dur = 0.0
        for turn in sc["turns"]:
            spk = turn["speaker_id"]
            listeners = [c for c in all_chars_in_scene if c != spk]
            facing_map: dict[str, str] = {}
            if spk == "narrator":
                for cid in all_chars_in_scene:
                    facing_map[cid] = slots[cid]["facing"]
            else:
                spk_x = float(slots[spk]["x"])
                target_cid = listeners[0] if listeners else None
                facing_map[spk] = (
                    compute_facing_direction(actor_x=spk_x, partner_x=float(slots[target_cid]["x"]))
                    if target_cid
                    else slots[spk]["facing"]
                )
                for lcid in listeners:
                    facing_map[lcid] = compute_facing_direction(
                        actor_x=float(slots[lcid]["x"]), partner_x=spk_x
                    )

            tdur = float(turn["estimated_duration_seconds"])
            sc_dur += tdur
            planned_turns.append({
                "turn_id": turn["turn_id"],
                "speaker_id": spk,
                "listeners": listeners,
                "narration_or_dialogue": turn["narration_or_dialogue"],
                "text": turn["text"],
                "emotion": turn["emotion"],
                "action": turn["action"],
                "facing_map": facing_map,
                "camera_shot": sc["camera_requirement"],
                "estimated_duration_seconds": tdur,
            })

        sc_total = round(sc_dur + 0.8, 2)
        total_est += sc_total
        planned_scenes.append({
            "scene_id": sc["scene_id"],
            "scene_number": sc["scene_number"],
            "scene_title": sc["scene_title"],
            "background_id": bid,
            "background_status": "registered" if bid in cap_report["resolved_backgrounds"] else "missing",
            "lighting_preset": sc["lighting_preset"],
            "camera_plan": {"shot_type": sc["camera_requirement"], "screen_direction": "left_to_right"},
            "participants": [
                {"character_id": cid, "x": slots[cid]["x"], "y": slots[cid]["y"], "initial_facing": slots[cid]["facing"]}
                for cid in all_chars_in_scene
            ],
            "props": sc["props"],
            "turns": planned_turns,
            "estimated_duration_seconds": sc_total,
        })

    total_est = round(total_est, 2)
    blueprint: dict[str, Any] = {
        "schema_version": "1.0",
        "story_id": analyzed["story_id"],
        "title": analyzed["title"],
        "moral": analyzed["moral"],
        "language": analyzed["language"],
        "source_format": analyzed["source_format"],
        "script_checksums": analyzed["script_checksums"],
        "analysis_mode": analyzed["analysis_mode"],
        "model_compatibility": analyzed["model_compatibility"],
        "approval": {
            "required": True,
            "approved": False,
            "status": "pending_approval",
            "script_sha256": analyzed["script_checksums"]["normalized_sha256"],
        },
        "cast": {
            "character_ids": analyzed["cast_character_ids"],
            "gemini_voices": cap_report["resolved_voices"],
        },
        "requirements": {
            "characters": analyzed["cast_character_ids"],
            "backgrounds": analyzed["background_ids"],
            "props": analyzed["prop_ids"],
            "pruned_unnecessary_props": analyzed["pruned_unnecessary_props"],
            "consolidated_background_hops": analyzed["consolidated_background_hops"],
        },
        "capability_report": cap_report,
        "complexity_report": complexity,
        "duration_summary": {
            "total_estimated_seconds": total_est,
            "maximum_duration_seconds": 300.0,
            "within_hard_limit": total_est <= 300.0,
        },
        "scenes": planned_scenes,
    }
    validate_story_blueprint(blueprint, raise_on_error=True)
    return blueprint


def main(argv: list[str] | None = None) -> int:
    """Generic CLI for StoryToon automatic script analysis, capability check, & approval gate check."""
    parser = argparse.ArgumentParser(
        prog="python -m storytoon.automation.scene_planner",
        description="Analyze English/Telugu TXT/Markdown/JSON scripts into validated StoryToon blueprints.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_an = sub.add_parser("analyze", help="Analyze a script and generate a StoryBlueprint JSON.")
    p_an.add_argument("--input", required=True, help="Path to TXT, MD, or JSON script file.")
    p_an.add_argument("--language", choices=["en", "te"], default=None, help="Optional explicit language override.")
    p_an.add_argument(
        "--mode",
        choices=["deterministic", "gemini_live"],
        default="deterministic",
        help="Analysis backend (default: deterministic offline parser, zero paid API calls).",
    )
    p_an.add_argument("--output", default=None, help="Optional output path for generated blueprint JSON.")
    p_an.add_argument("--approval-json", default=None, help="Optional approval record JSON to verify against script SHA-256.")

    args = parser.parse_args(argv)
    if args.command == "analyze":
        bp = plan_story_from_script(Path(args.input), language=args.language, analysis_mode=args.mode)
        if args.output:
            out_p = Path(args.output)
            out_p.parent.mkdir(parents=True, exist_ok=True)
            out_p.write_text(json.dumps(bp, indent=2, ensure_ascii=False), encoding="utf-8")

        approval_res = None
        if args.approval_json:
            rec = json.loads(Path(args.approval_json).read_text(encoding="utf-8"))
            approval_res = enforce_blueprint_approval_gate(bp, ScriptApprovalRecord(**rec))

        summary = {
            "story_id": bp["story_id"],
            "title": bp["title"],
            "language": bp["language"],
            "analysis_mode": bp["analysis_mode"],
            "scenes_count": len(bp["scenes"]),
            "estimated_duration_seconds": bp["duration_summary"]["total_estimated_seconds"],
            "all_capabilities_available": bp["capability_report"]["all_capabilities_available"],
            "missing_characters": bp["capability_report"]["missing_characters"],
            "missing_backgrounds": bp["capability_report"]["missing_backgrounds"],
            "unsupported_actions": bp["capability_report"]["unsupported_actions"],
            "complexity_tier": bp["complexity_report"]["complexity_tier"],
            "approval_status": bp["approval"]["status"],
            "script_sha256": bp["script_checksums"]["normalized_sha256"],
            "approval_verification": approval_res,
        }
        print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
