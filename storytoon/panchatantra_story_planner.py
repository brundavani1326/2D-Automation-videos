"""Intelligent Story-to-Scene Planning Engine for Panchatantra Phase 3.

Supports both:
  1. AI-assisted story analysis via StoryToon's configured Gemini integration
     (with strict secret protection and honest error/fallback tracking).
  2. Deterministic structured planning from local bilingual story JSON fixtures.

Produces validated 1920x1080 scene composition plans, resolves assets against
SQLite without inventing nonexistent IDs, enforces character rig capability and
placement bounds, and computes separate EN/TE duration estimates <= 300.0s.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from storytoon.asset_database import DEFAULT_DB_PATH
from storytoon.background_animation import load_background
from storytoon.character_placement import (
    compute_character_placement,
    load_character_rig_meta,
    validate_multi_character_placement,
)
from storytoon.emotion_engine import (
    resolve_emotional_voice_params,
    validate_emotion_and_intensity,
)
from storytoon.panchatantra_db_resolver import (
    detect_missing_assets_report,
    generate_required_approval_checklist,
    register_story_project_and_scenes,
    resolve_story_assets_from_db,
)
from storytoon.panchatantra_duration_estimator import (
    estimate_line_duration_seconds,
    estimate_scene_duration_seconds,
    estimate_story_durations,
)
from storytoon.panchatantra_prop_interaction import compute_attached_prop_placement
from storytoon.panchatantra_scene_schema import validate_panchatantra_scene_plan

ROOT_DIR = Path(__file__).resolve().parent.parent
STORY_DIR = ROOT_DIR / "stories" / "panchatantra" / "the_elephant_who_forgot_his_strength"
OUTPUT_PLAN_DIR = ROOT_DIR / "output" / "panchatantra" / "the_elephant_who_forgot_his_strength"
THEME_ID = "panchatantra_enchanted_forest_v1"

# Map narrative action aliases cleanly onto verified SVG rig animation primitives
ACTION_TO_RIG_CAPABILITY: dict[str, str] = {
    "idle": "idle",
    "talking": "talking",
    "walk_in": "walking",
    "walk_in_proud": "walking",
    "rush_in": "walking",
    "hop_in": "jumping",
    "scamper_in": "walking",
    "step_closer": "walking",
    "trunk_movement": "trunk_movement",
    "paw_gestures": "paw_gestures",
    "happy_reaction": "happy_reaction",
    "head_nodding": "head_nodding",
    "sad_droop": "head_nodding",
    "listening_reaction": "listening_reaction",
    "surprised_reaction": "surprised_reaction",
    "narrate_opening": "idle",
    "narrate_transition": "idle",
    "narrate_conflict": "idle",
    "narrate_journey": "idle",
    "narrate_moral": "idle",
}


def attempt_gemini_story_outline(
    story_text: str,
    *,
    enable_live_ai: bool = False,
) -> dict[str, Any]:
    """Attempt optional AI-assisted outline using configured Gemini model; never expose keys."""
    if not enable_live_ai:
        return {
            "mode": "deterministic_local_fallback",
            "reason": "Live Gemini API call disabled (using deterministic local structured planner in offline sandbox).",
            "ai_payload": None,
        }
    try:
        from storytoon.config import load_settings
        from storytoon.gemini_client import GeminiScriptClient

        settings = load_settings()
        client = GeminiScriptClient(settings)
        sys_prompt = (
            "Analyze the Panchatantra story into JSON using only catalog characters and "
            "locations without inventing asset IDs."
        )
        # Never log or inspect settings.gemini_api_key
        raw = client.analyze_story(sys_prompt, story_text[:3500])
        return {
            "mode": "gemini_live",
            "model": settings.gemini_model,
            "reason": "Gemini API returned structured analysis.",
            "ai_payload": raw,
        }
    except Exception as exc:
        # GeminiScriptClient._redact_secret already removes keys; avoid echoing raw key strings
        msg = str(exc)
        secret = os.getenv("GEMINI_API_KEY", "").strip()
        if secret and secret in msg:
            msg = msg.replace(secret, "[REDACTED]")
        return {
            "mode": "deterministic_local_fallback",
            "reason": f"Gemini connectivity unavailable ({type(exc).__name__}: {msg}); deterministic local fixture planner used.",
            "ai_payload": None,
        }


def _compute_prop_scene_placement(
    prop_entry: dict[str, Any],
    char_placements: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Place a prop either attached to Gajju trunk / Chikki paw or cleanly on walkable ground."""
    pid = prop_entry["prop_id"]
    place_tag = prop_entry.get("placement", "center_ground")
    state = prop_entry.get("state", "normal")

    if place_tag == "gajju_trunk" and "gajju_elephant" in char_placements:
        g = char_placements["gajju_elephant"]
        att = compute_attached_prop_placement(
            "gajju_elephant",
            "trunk_tip",
            pid,
            char_scene_x=g["ground_x"],
            char_ground_y=g["ground_y"],
            char_scale=g["svg_scale"],
        )
        return {
            "prop_id": pid,
            "state": state,
            "interaction": prop_entry.get("interaction", "carry"),
            "mode": "attached_to_joint",
            "attached_to": {"character_id": "gajju_elephant", "joint": "trunk_tip"},
            "x": att["scene_x"],
            "y": att["scene_y"],
            "scale": round(att["scale"], 3),
            "depth": "foreground",
        }
    if place_tag == "chikki_paw" and "chikki_squirrel" in char_placements:
        c = char_placements["chikki_squirrel"]
        att = compute_attached_prop_placement(
            "chikki_squirrel",
            "right_paw",
            pid,
            char_scene_x=c["ground_x"],
            char_ground_y=c["ground_y"],
            char_scale=c["svg_scale"],
        )
        return {
            "prop_id": pid,
            "state": state,
            "interaction": prop_entry.get("interaction", "carry"),
            "mode": "attached_to_joint",
            "attached_to": {"character_id": "chikki_squirrel", "joint": "right_paw"},
            "x": att["scene_x"],
            "y": att["scene_y"],
            "scale": round(att["scale"], 3),
            "depth": "foreground",
        }

    # Walkable safe ground zones staying strictly clear of bottom subtitle strip (y <= 920)
    zone_coords: dict[str, tuple[float, float, float, str]] = {
        "mid_left": (360.0, 860.0, 0.85, "midground"),
        "garden_center": (940.0, 845.0, 0.78, "foreground"),
        "center_ground": (950.0, 865.0, 0.82, "foreground"),
        "center_path": (960.0, 860.0, 0.92, "foreground"),
        "garden_right": (1560.0, 840.0, 0.88, "foreground"),
        "near_chikki": (1360.0, 880.0, 0.72, "foreground"),
        "foreground_right": (1620.0, 895.0, 0.8, "foreground"),
        "riverbank_stone": (1110.0, 855.0, 0.82, "midground"),
    }
    px, py, sc, depth = zone_coords.get(place_tag, (960.0, 865.0, 0.8, "foreground"))
    return {
        "prop_id": pid,
        "state": state,
        "interaction": prop_entry.get("interaction", "place"),
        "mode": "ground_placed",
        "attached_to": None,
        "x": px,
        "y": py,
        "scale": sc,
        "depth": depth,
    }


def compile_story_scene_plan(
    story_doc: dict[str, Any],
    *,
    db_path: Path | None = None,
    production_mode: bool = False,
    overrides: dict[str, Any] | None = None,
    enable_live_ai: bool = False,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build complete scene plan & resolved asset report for any structured story document."""
    target_db = db_path or DEFAULT_DB_PATH
    lang = story_doc["language"]
    raw_scenes = story_doc["scenes"]

    # Optional Gemini attempt (transparent fallback when offline)
    plain_excerpt = " ".join(ln.get("text", "") for s in raw_scenes for ln in s.get("dialogue", []))
    ai_info = attempt_gemini_story_outline(plain_excerpt, enable_live_ai=enable_live_ai)

    resolved_bundle = resolve_story_assets_from_db(
        raw_scenes,
        theme_id=story_doc.get("theme_id", THEME_ID),
        language=lang,
        production_mode=production_mode,
        overrides=overrides,
        db_path=target_db,
    )
    resolved_by_sid = {r["scene_id"]: r for r in resolved_bundle["scenes"]}

    dur_summary = estimate_story_durations(raw_scenes, language=lang)
    dur_by_sid = {d["scene_id"]: d for d in dur_summary["per_scene"]}

    rig_cache = {
        cid: load_character_rig_meta(cid, base_root=ROOT_DIR)
        for cid in ("gajju_elephant", "chikki_squirrel")
    }

    planned_scenes: list[dict[str, Any]] = []
    placement_validation_issues: list[str] = []

    for sc in raw_scenes:
        sid = sc["scene_id"]
        snum = int(sc["scene_number"])
        res_sc = resolved_by_sid[sid]
        bg_id = res_sc["background_id"] or sc["background_id"]
        _, bg_meta = load_background(bg_id)

        # Ground-aligned character positions + dynamic walking paths
        char_positions: list[dict[str, Any]] = []
        char_scale_map: dict[str, float] = {}
        entry_exit: list[dict[str, Any]] = []
        placed_map: dict[str, dict[str, Any]] = {}

        for c_entry in sc.get("characters", []):
            cid = c_entry["character_id"]
            slot = c_entry.get("slot", "center")
            pl = compute_character_placement(bg_meta, cid, slot=slot, scale_multiplier=1.0)
            char_scale_map[cid] = pl["effective_scale_multiplier"]
            placed_map[cid] = pl

            entry_act = c_entry.get("entry_action", "stay")
            exit_act = c_entry.get("exit_action", "stay")
            start_x = (
                max(bg_meta["walkable_area"]["x_min"], pl["ground_x"] - 170.0)
                if "walk" in entry_act or "rush" in entry_act or "hop" in entry_act or "scamper" in entry_act
                else pl["ground_x"]
            )
            end_x = (
                min(bg_meta["walkable_area"]["x_max"], pl["ground_x"] + 160.0)
                if "out" in exit_act
                else pl["ground_x"]
            )
            char_positions.append({
                **pl,
                "start_ground_x": round(start_x, 2),
                "target_ground_x": pl["ground_x"],
                "end_ground_x": round(end_x, 2),
                "has_movement_path": abs(start_x - pl["ground_x"]) > 1.0 or abs(end_x - pl["ground_x"]) > 1.0,
            })
            entry_exit.append({
                "character_id": cid,
                "entry_action": entry_act,
                "rig_entry_animation": ACTION_TO_RIG_CAPABILITY.get(entry_act, "idle"),
                "exit_action": exit_act,
            })

        issues = validate_multi_character_placement(char_positions, bg_meta)
        placement_validation_issues.extend(f"{sid}: {i}" for i in issues)

        # Props & interactions positioned cleanly relative to ground/character joints
        props_placed = [
            _compute_prop_scene_placement(p, placed_map)
            for p in sc.get("props", [])
        ]
        object_interactions = [
            {
                "prop_id": pr["prop_id"],
                "interaction": pr["interaction"],
                "target_state": pr["state"],
                "actor_character_id": (pr["attached_to"] or {}).get("character_id") or "gajju_elephant",
            }
            for pr in props_placed
            if pr["interaction"] != "place"
        ]

        # Build dialogue sequence with voice params & rig-verified capability checks
        dialogue_seq: list[dict[str, Any]] = []
        timeline_events: list[dict[str, Any]] = []
        t_cursor = 1.4

        for idx, cp in enumerate(char_positions):
            if cp["has_movement_path"]:
                timeline_events.append({
                    "event_type": "movement",
                    "time_seconds": round(0.15 + idx * 0.25, 2),
                    "character_id": cp["character_id"],
                    "action": ACTION_TO_RIG_CAPABILITY.get(entry_exit[idx]["entry_action"], "walking"),
                    "from_x": cp["start_ground_x"],
                    "to_x": cp["target_ground_x"],
                })

        for obj_idx, oi in enumerate(object_interactions):
            timeline_events.append({
                "event_type": "object_interaction",
                "time_seconds": round(0.8 + obj_idx * 1.1, 2),
                "prop_id": oi["prop_id"],
                "interaction": oi["interaction"],
                "state": oi["target_state"],
                "actor": oi["actor_character_id"],
            })

        emotions_seen: list[str] = []
        for dl in sc.get("dialogue", []):
            spk = dl["speaker_id"]
            emo, intens = validate_emotion_and_intensity(dl["emotion"], dl.get("intensity", 0.8))
            emotions_seen.append(emo)
            raw_action = dl.get("action", "talking")
            rig_action = ACTION_TO_RIG_CAPABILITY.get(raw_action, "talking")
            if spk in rig_cache:
                sup = set(rig_cache[spk].get("supported_animations", []))
                if rig_action not in sup:
                    rig_action = "talking" if "talking" in sup else "idle"

            voice_cfg = resolve_emotional_voice_params(spk, lang, emo, intens)
            l_est = estimate_line_duration_seconds(
                dl["text"],
                speaker_id=spk,
                language=lang,
                emotion=emo,
                pause_after_s=float(dl.get("pause_after_s", 0.6)),
            )
            dialogue_seq.append({
                "line_id": dl["line_id"],
                "speaker_id": spk,
                "language": lang,
                "text": dl["text"],
                "emotion": emo,
                "emotion_intensity": intens,
                "action": raw_action,
                "rig_animation": rig_action,
                "listener_reaction": dl.get("listener_reaction", "idle"),
                "pause_after_s": float(dl.get("pause_after_s", 0.6)),
                "voice_profile_id": voice_cfg["voice_profile_id"],
                "voice_approval_status": voice_cfg["voice_approval_status"],
                "estimated_speech_seconds": l_est["estimated_speech_seconds"],
                "start_offset_seconds": round(t_cursor, 2),
            })
            timeline_events.append({
                "event_type": "speech",
                "time_seconds": round(t_cursor, 2),
                "line_id": dl["line_id"],
                "speaker_id": spk,
                "emotion": emo,
                "duration_estimate_seconds": l_est["estimated_speech_seconds"],
            })
            for cp in char_positions:
                if cp["character_id"] != spk:
                    timeline_events.append({
                        "event_type": "reaction",
                        "time_seconds": round(t_cursor + 0.35, 2),
                        "character_id": cp["character_id"],
                        "emotion": emo,
                        "action": dl.get("listener_reaction", "head_nodding"),
                    })
            t_cursor += l_est["estimated_line_total_seconds"]

        sfx_timed = [
            {"sfx_id": sfx_id, "time_seconds": round(0.4 + idx * 1.4, 2)}
            for idx, sfx_id in enumerate(res_sc["sound_effects"])
        ]
        for ts in sfx_timed:
            timeline_events.append({
                "event_type": "sfx",
                "time_seconds": ts["time_seconds"],
                "sfx_id": ts["sfx_id"],
            })

        timeline_events.sort(key=lambda e: float(e["time_seconds"]))
        cam = sc.get("camera", {"shot": "wide", "zoom": 1.0, "pan": "none"})
        planned_scenes.append({
            "scene_id": sid,
            "scene_number": snum,
            "scene_title": sc["scene_title"],
            "narrative_purpose": sc["narrative_purpose"],
            "background_requirements": {
                "location": sc.get("location", bg_id),
                "time_of_day": sc.get("lighting_preset", "day"),
                "resolution": "1920x1080",
                "safe_subtitle_y_min": 940,
            },
            "background_asset_id": res_sc["background_id"],
            "lighting_preset": sc.get("lighting_preset", "day"),
            "characters": [c["character_id"] for c in sc.get("characters", [])],
            "character_positions": char_positions,
            "character_scale": char_scale_map,
            "entry_exit_actions": entry_exit,
            "dialogue_sequence": dialogue_seq,
            "emotion_metadata": {
                "dominant_emotion": emotions_seen[0] if emotions_seen else "neutral",
                "emotions_present": sorted(set(emotions_seen)),
            },
            "props": props_placed,
            "object_interactions": object_interactions,
            "environmental_effects": res_sc["environmental_effects"],
            "music_mood": res_sc["music_track"],
            "ambience": res_sc["ambience_track"],
            "timed_sound_effects": sfx_timed,
            "camera_instructions": {
                **cam,
                "safe_subtitle_zone": {"y_start": 945, "y_end": 1075, "protected": True},
            },
            "scene_transition": {
                "in": sc.get("transition_in", "crossfade"),
                "out": sc.get("transition_out", "crossfade"),
                "duration_seconds": 0.45,
            },
            "timeline_events": timeline_events,
            "estimated_duration_seconds": dur_by_sid[sid]["estimated_duration_seconds"],
        })

    scene_plan = {
        "schema_version": "3.0",
        "story_id": story_doc["story_id"],
        "title": story_doc["title"],
        "moral": story_doc["moral"],
        "language": lang,
        "theme_id": story_doc.get("theme_id", THEME_ID),
        "target_audience": story_doc.get("target_audience", "children_aged_4_to_12"),
        "ai_planning_mode": ai_info["mode"],
        "ai_status_reason": ai_info["reason"],
        "duration_summary": {
            "total_estimated_seconds": dur_summary["total_estimated_seconds"],
            "total_word_count": dur_summary["total_word_count"],
            "maximum_duration_seconds": dur_summary["maximum_duration_seconds"],
            "within_target_range": dur_summary["within_target_range"],
            "within_hard_limit": dur_summary["within_hard_limit"],
            "duration_basis": dur_summary["duration_basis"],
            "post_synthesis_check_required": True,
        },
        "placement_validation_issues": placement_validation_issues,
        "scenes": planned_scenes,
    }

    validate_panchatantra_scene_plan(scene_plan)
    return scene_plan, resolved_bundle


def generate_phase3_plans_and_persist(
    *,
    story_dir: Path | None = None,
    output_dir: Path | None = None,
    db_path: Path | None = None,
    enable_live_ai: bool = False,
) -> dict[str, Any]:
    """Generate EN & TE scene plans, DB resolutions, missing/approval reports, and persist to SQLite."""
    s_dir = story_dir or STORY_DIR
    o_dir = output_dir or OUTPUT_PLAN_DIR
    o_dir.mkdir(parents=True, exist_ok=True)
    target_db = db_path or DEFAULT_DB_PATH

    en_doc = json.loads((s_dir / "story_en.json").read_text(encoding="utf-8"))
    te_doc = json.loads((s_dir / "story_te.json").read_text(encoding="utf-8"))

    plan_en, res_en = compile_story_scene_plan(en_doc, db_path=target_db, production_mode=False, enable_live_ai=enable_live_ai)
    plan_te, res_te = compile_story_scene_plan(te_doc, db_path=target_db, production_mode=False, enable_live_ai=enable_live_ai)

    missing_report = detect_missing_assets_report(res_en, res_te)
    approval_checklist = generate_required_approval_checklist(res_en)
    duration_estimates = {
        "story_id": en_doc["story_id"],
        "duration_basis": "pre_synthesis_estimated_not_actual_tts",
        "post_synthesis_check_required": True,
        "en": plan_en["duration_summary"],
        "te": plan_te["duration_summary"],
        "per_scene_en": [
            {"scene_id": s["scene_id"], "scene_number": s["scene_number"], "estimated_duration_seconds": s["estimated_duration_seconds"]}
            for s in plan_en["scenes"]
        ],
        "per_scene_te": [
            {"scene_id": s["scene_id"], "scene_number": s["scene_number"], "estimated_duration_seconds": s["estimated_duration_seconds"]}
            for s in plan_te["scenes"]
        ],
    }

    (o_dir / "scene_plan_en.json").write_text(json.dumps(plan_en, indent=2, ensure_ascii=False), encoding="utf-8")
    (o_dir / "scene_plan_te.json").write_text(json.dumps(plan_te, indent=2, ensure_ascii=False), encoding="utf-8")
    (o_dir / "resolved_assets_en.json").write_text(json.dumps(res_en, indent=2, ensure_ascii=False), encoding="utf-8")
    (o_dir / "resolved_assets_te.json").write_text(json.dumps(res_te, indent=2, ensure_ascii=False), encoding="utf-8")
    (o_dir / "missing_assets_report.json").write_text(json.dumps(missing_report, indent=2, ensure_ascii=False), encoding="utf-8")
    (o_dir / "required_asset_approval_checklist.json").write_text(json.dumps(approval_checklist, indent=2, ensure_ascii=False), encoding="utf-8")
    (o_dir / "duration_estimates.json").write_text(json.dumps(duration_estimates, indent=2, ensure_ascii=False), encoding="utf-8")

    rel_ws = str(o_dir.relative_to(ROOT_DIR)).replace("\\", "/")
    db_en = register_story_project_and_scenes(plan_en, workspace_path=rel_ws, db_path=target_db)
    db_te = register_story_project_and_scenes(plan_te, workspace_path=rel_ws, db_path=target_db)

    return {
        "output_dir": str(o_dir),
        "plan_en_duration": plan_en["duration_summary"]["total_estimated_seconds"],
        "plan_te_duration": plan_te["duration_summary"]["total_estimated_seconds"],
        "ai_planning_mode": plan_en["ai_planning_mode"],
        "ai_status_reason": plan_en["ai_status_reason"],
        "placement_issues_en": plan_en["placement_validation_issues"],
        "placement_issues_te": plan_te["placement_validation_issues"],
        "missing_mandatory_count": missing_report["missing_mandatory_count"],
        "missing_optional_count": missing_report["missing_optional_count"],
        "approval_required_count": approval_checklist["pending_or_unapproved_count"],
        "db_projects": {"en": db_en, "te": db_te},
    }


if __name__ == "__main__":
    print(json.dumps(generate_phase3_plans_and_persist(enable_live_ai=False), indent=2))
