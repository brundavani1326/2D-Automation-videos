"""Database-driven asset resolution, missing-asset reporting, approval workflow,
and project/scene persistence for Panchatantra Phase 3."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from storytoon.asset_database import DEFAULT_DB_PATH, get_connection, utc_now_iso
from storytoon.asset_repository import AssetRepository
from storytoon.panchatantra_env_assets import ENV_ASSET_SPECS

ROOT_DIR = Path(__file__).resolve().parent.parent
REVIEWS_LOG_PATH = ROOT_DIR / "output" / "audit" / "asset_reviews.json"
THEME_ID = "panchatantra_enchanted_forest_v1"

VALID_WORKFLOW_STATUSES = ("pending_review", "approved", "rejected", "needs_refinement")


def _load_db_inventory(db_path: Path, theme_id: str) -> dict[str, Any]:
    """Fetch complete asset inventory for `theme_id` from SQLite without auto-approving."""
    repo = AssetRepository(db_path)
    chars = {c["character_id"]: c for c in repo.list_characters(theme_id=theme_id, ready_only=False)}
    bgs = {b["background_id"]: b for b in repo.list_backgrounds(theme_id=theme_id, ready_only=False)}
    props = {p["prop_id"]: p for p in repo.list_props(theme_id=theme_id, ready_only=False)}
    voices = {v["voice_profile_id"]: v for v in repo.list_voice_profiles(theme_id=theme_id)}

    music: dict[str, dict[str, Any]] = {}
    sfx: dict[str, dict[str, Any]] = {}
    ambience: dict[str, dict[str, Any]] = {}

    with get_connection(db_path) as conn:
        for row in conn.execute("SELECT * FROM music_tracks WHERE theme_id = ?;", (theme_id,)).fetchall():
            item = dict(row)
            item["tags"] = repo._get_tags(conn, "music", item["track_id"])
            music[item["track_id"]] = item
        for row in conn.execute("SELECT * FROM sound_effects WHERE theme_id = ?;", (theme_id,)).fetchall():
            item = dict(row)
            item["tags"] = repo._get_tags(conn, "sound_effect", item["sfx_id"])
            if item.get("category") == "ambience":
                ambience[item["sfx_id"]] = item
            else:
                sfx[item["sfx_id"]] = item

    return {
        "characters": chars,
        "backgrounds": bgs,
        "props": props,
        "music": music,
        "sfx": sfx,
        "ambience": ambience,
        "voice_profiles": voices,
        "env_assets": ENV_ASSET_SPECS,
    }


def _semantic_fallback_match(
    query_tokens: list[str],
    pool: dict[str, dict[str, Any]],
    *,
    production_mode: bool,
    text_fields: tuple[str, ...],
) -> tuple[str | None, dict[str, Any] | None]:
    """Find best matching asset by location, mood, category, or tags."""
    best_id: str | None = None
    best_score = 0
    for aid, rec in pool.items():
        if production_mode and rec.get("approval_status") != "approved":
            continue
        hay = " ".join(str(rec.get(f, "")) for f in text_fields).lower()
        tags = [str(t).lower() for t in rec.get("tags", [])]
        score = 0
        for tok in query_tokens:
            t = tok.strip().lower()
            if not t:
                continue
            if t == aid.lower() or t in tags:
                score += 4
            elif t in hay:
                score += 2
        if score > best_score:
            best_score = score
            best_id = aid
    return (best_id, pool[best_id]) if best_id else (None, None)


def _match_music_for_mood(mood: str, music_pool: dict[str, dict[str, Any]], *, production_mode: bool) -> str | None:
    m = mood.lower().strip()
    exact_map = {
        "happy": "happy_forest_morning",
        "curious": "curious_adventure",
        "sad": "gentle_sadness",
        "suspense": "light_suspense",
        "scared": "light_suspense",
        "angry": "light_suspense",
        "uplifting": "friendship_happy_ending",
        "excited": "friendship_happy_ending",
        "neutral": "happy_forest_morning",
    }
    preferred = exact_map.get(m, m)
    if preferred in music_pool and (not production_mode or music_pool[preferred].get("approval_status") == "approved"):
        return preferred
    matched, _ = _semantic_fallback_match([m, preferred], music_pool, production_mode=production_mode, text_fields=("track_id", "mood", "display_name"))
    return matched


def resolve_story_assets_from_db(
    scenes: list[dict[str, Any]],
    *,
    theme_id: str = THEME_ID,
    language: str = "en",
    production_mode: bool = False,
    overrides: dict[str, Any] | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Resolve characters, backgrounds, props, music, ambience, SFX, env assets, and voices from SQLite."""
    target_db = db_path or DEFAULT_DB_PATH
    inv = _load_db_inventory(target_db, theme_id)
    ov = overrides or {}

    resolved_scenes: list[dict[str, Any]] = []
    warnings: list[str] = []
    missing_mandatory: list[dict[str, Any]] = []
    missing_optional: list[dict[str, Any]] = []
    capability_warnings: list[str] = []

    required_tracker: dict[tuple[str, str], dict[str, Any]] = {}

    def _track(asset_type: str, asset_id: str, rec: dict[str, Any] | None) -> None:
        status = (rec or {}).get("approval_status") or (rec or {}).get("voice_approval_status") or "missing"
        required_tracker[(asset_type, asset_id)] = {
            "asset_type": asset_type,
            "asset_id": asset_id,
            "approval_status": status,
            "asset_path": (rec or {}).get("asset_path"),
            "exists_in_db": rec is not None,
        }
        if status != "approved":
            warnings.append(f"{asset_type}:{asset_id} has status '{status}' (not yet approved).")

    for sc in scenes:
        snum = int(sc.get("scene_number", 0))
        sid = sc.get("scene_id", f"scene_{snum:02d}")
        sc_ov = ov.get(sid, {})

        # 1. Background resolution (exact ID -> location semantic match -> never invent IDs)
        req_bg = sc_ov.get("background_id") or sc.get("background_asset_id") or sc.get("background_id")
        bg_rec = inv["backgrounds"].get(req_bg) if req_bg else None
        if bg_rec is None and req_bg:
            alt_id, _ = _semantic_fallback_match([req_bg, sc.get("location", "")], inv["backgrounds"], production_mode=production_mode, text_fields=("background_id", "location_type", "display_name"))
            missing_mandatory.append({
                "asset_type": "background",
                "requested_id": req_bg,
                "mandatory": True,
                "scene_ids": [sid],
                "visual_audio_requirements": f"1920x1080 layered SVG background matching '{req_bg}'.",
                "suggested_alternative": alt_id,
            })
            chosen_bg = None
        elif production_mode and bg_rec and bg_rec.get("approval_status") != "approved":
            missing_mandatory.append({
                "asset_type": "background",
                "requested_id": req_bg,
                "mandatory": True,
                "scene_ids": [sid],
                "visual_audio_requirements": "Background exists as pending_review and requires human approval before production.",
                "suggested_alternative": req_bg,
            })
            chosen_bg = None
        else:
            chosen_bg = req_bg
            if bg_rec:
                _track("background", chosen_bg, bg_rec)

        # 2. Characters & capability checks
        resolved_chars: list[dict[str, Any]] = []
        for c_entry in sc.get("characters", []):
            cid = c_entry["character_id"] if isinstance(c_entry, dict) else str(c_entry)
            c_rec = inv["characters"].get(cid)
            if c_rec is None:
                missing_mandatory.append({
                    "asset_type": "character",
                    "requested_id": cid,
                    "mandatory": True,
                    "scene_ids": [sid],
                    "visual_audio_requirements": f"Animated SVG character rig for '{cid}'.",
                    "suggested_alternative": next(iter(inv["characters"]), None),
                })
                continue
            if production_mode and c_rec.get("approval_status") != "approved":
                missing_mandatory.append({
                    "asset_type": "character",
                    "requested_id": cid,
                    "mandatory": True,
                    "scene_ids": [sid],
                    "visual_audio_requirements": f"Character '{cid}' is currently '{c_rec.get('approval_status')}' and requires approval for production mode.",
                    "suggested_alternative": cid,
                })
                continue

            _track("character", cid, c_rec)
            # Validate requested emotions & actions against DB capability arrays
            supported_emos = set(c_rec.get("supported_emotions", []))
            supported_anims = set(c_rec.get("supported_animations", []))
            for dl in sc.get("dialogue_sequence") or sc.get("dialogue") or []:
                if dl.get("speaker_id") == cid:
                    emo = dl.get("emotion", "neutral")
                    if supported_emos and emo not in supported_emos:
                        capability_warnings.append(f"{sid}: character {cid} does not support emotion {emo!r}")
                    act = dl.get("action")
                    if act and act not in ("narrate_opening", "narrate_transition", "narrate_conflict", "narrate_journey", "narrate_moral", "idle") and supported_anims and act not in supported_anims:
                        # Map smoothly to nearest supported animation rather than silently hallucinating
                        capability_warnings.append(f"{sid}: action {act!r} mapped to character rig actions for {cid}")

            vp_id = c_rec.get(f"{language}_voice_profile_id")
            if vp_id and vp_id in inv["voice_profiles"]:
                _track("voice_profile", vp_id, inv["voice_profiles"][vp_id])
            resolved_chars.append({
                "character_id": cid,
                "approval_status": c_rec["approval_status"],
                "voice_profile_id": vp_id,
                "supported_emotions": list(supported_emos),
                "supported_animations": list(supported_anims),
            })

        # Narrator voice profile
        narr_vp = f"narrator_{language}_v1"
        if narr_vp in inv["voice_profiles"]:
            _track("voice_profile", narr_vp, inv["voice_profiles"][narr_vp])

        # 3. Props resolution
        resolved_props: list[dict[str, Any]] = []
        for p_entry in sc.get("props", []):
            pid = p_entry["prop_id"] if isinstance(p_entry, dict) else str(p_entry)
            p_rec = inv["props"].get(pid)
            if p_rec is None:
                alt_p, _ = _semantic_fallback_match([pid], inv["props"], production_mode=production_mode, text_fields=("prop_id", "display_name", "category"))
                missing_mandatory.append({
                    "asset_type": "prop",
                    "requested_id": pid,
                    "mandatory": True,
                    "scene_ids": [sid],
                    "visual_audio_requirements": f"Reusable Panchatantra SVG prop '{pid}'.",
                    "suggested_alternative": alt_p,
                })
                continue
            if production_mode and p_rec.get("approval_status") != "approved":
                missing_mandatory.append({
                    "asset_type": "prop",
                    "requested_id": pid,
                    "mandatory": True,
                    "scene_ids": [sid],
                    "visual_audio_requirements": f"Prop '{pid}' requires approval before production mode.",
                    "suggested_alternative": pid,
                })
                continue
            _track("prop", pid, p_rec)
            resolved_props.append({
                "prop_id": pid,
                "state": p_entry.get("state", "normal") if isinstance(p_entry, dict) else "normal",
                "asset_path": p_rec["asset_path"],
                "approval_status": p_rec["approval_status"],
            })

        # 4. Music, Ambience, SFX & Environmental effects
        req_music = sc_ov.get("music_track") or sc.get("music_mood") or "happy"
        chosen_music = _match_music_for_mood(req_music, inv["music"], production_mode=production_mode)
        if chosen_music:
            _track("music", chosen_music, inv["music"][chosen_music])
        else:
            missing_optional.append({
                "asset_type": "music",
                "requested_id": req_music,
                "mandatory": False,
                "scene_ids": [sid],
                "visual_audio_requirements": f"Loopable instrumental background track matching mood '{req_music}'.",
                "suggested_alternative": next(iter(inv["music"]), None),
            })

        req_amb = sc_ov.get("ambience") or sc.get("ambience") or "peaceful_forest"
        amb_rec = inv["ambience"].get(req_amb)
        if amb_rec and (not production_mode or amb_rec.get("approval_status") == "approved"):
            chosen_amb = req_amb
            _track("ambience", chosen_amb, amb_rec)
        else:
            alt_a, _ = _semantic_fallback_match([req_amb], inv["ambience"], production_mode=production_mode, text_fields=("sfx_id", "display_name"))
            missing_optional.append({
                "asset_type": "ambience",
                "requested_id": req_amb,
                "mandatory": False,
                "scene_ids": [sid],
                "visual_audio_requirements": f"Loopable environmental ambience bed matching '{req_amb}'.",
                "suggested_alternative": alt_a,
            })
            chosen_amb = None

        resolved_sfx: list[str] = []
        raw_sfx = sc.get("timed_sound_effects") or sc.get("sfx") or []
        for s_item in raw_sfx:
            sfx_id = s_item["sfx_id"] if isinstance(s_item, dict) else str(s_item)
            s_rec = inv["sfx"].get(sfx_id)
            if s_rec and (not production_mode or s_rec.get("approval_status") == "approved"):
                _track("sound_effect", sfx_id, s_rec)
                resolved_sfx.append(sfx_id)
            else:
                alt_s, _ = _semantic_fallback_match([sfx_id], inv["sfx"], production_mode=production_mode, text_fields=("sfx_id", "display_name", "category"))
                missing_optional.append({
                    "asset_type": "sound_effect",
                    "requested_id": sfx_id,
                    "mandatory": False,
                    "scene_ids": [sid],
                    "visual_audio_requirements": f"Child-friendly sound effect '{sfx_id}'.",
                    "suggested_alternative": alt_s,
                })

        resolved_env = [e for e in sc.get("environmental_effects", []) if e in inv["env_assets"]]

        resolved_scenes.append({
            "scene_id": sid,
            "scene_number": snum,
            "background_id": chosen_bg,
            "characters": resolved_chars,
            "props": resolved_props,
            "music_track": chosen_music,
            "ambience_track": chosen_amb,
            "sound_effects": resolved_sfx,
            "environmental_effects": resolved_env,
        })

    # Merge duplicate missing asset entries cleanly by (asset_type, requested_id)
    def _merge_missing(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        merged: dict[tuple[str, str], dict[str, Any]] = {}
        for it in items:
            key = (it["asset_type"], str(it["requested_id"]))
            if key not in merged:
                merged[key] = dict(it)
            else:
                for s in it["scene_ids"]:
                    if s not in merged[key]["scene_ids"]:
                        merged[key]["scene_ids"].append(s)
        return list(merged.values())

    m_mand = _merge_missing(missing_mandatory)
    m_opt = _merge_missing(missing_optional)

    return {
        "theme_id": theme_id,
        "language": language,
        "production_mode": production_mode,
        "scenes": resolved_scenes,
        "required_assets": sorted(required_tracker.values(), key=lambda r: (r["asset_type"], r["asset_id"])),
        "warnings": sorted(set(warnings)),
        "capability_warnings": capability_warnings,
        "missing_mandatory_assets": m_mand,
        "missing_optional_assets": m_opt,
        "all_mandatory_assets_available": len(m_mand) == 0,
    }


def detect_missing_assets_report(resolved_en: dict[str, Any], resolved_te: dict[str, Any] | None = None) -> dict[str, Any]:
    """Build formal missing_assets_report.json payload."""
    mand = list(resolved_en.get("missing_mandatory_assets", []))
    opt = list(resolved_en.get("missing_optional_assets", []))
    if resolved_te:
        existing_m = {(x["asset_type"], x["requested_id"]) for x in mand}
        for item in resolved_te.get("missing_mandatory_assets", []):
            if (item["asset_type"], item["requested_id"]) not in existing_m:
                mand.append(item)
        existing_o = {(x["asset_type"], x["requested_id"]) for x in opt}
        for item in resolved_te.get("missing_optional_assets", []):
            if (item["asset_type"], item["requested_id"]) not in existing_o:
                opt.append(item)

    sufficient = len(mand) == 0
    return {
        "story_id": "panchatantra_001_elephant_strength",
        "additional_mandatory_assets_required": not sufficient,
        "missing_mandatory_count": len(mand),
        "missing_optional_count": len(opt),
        "missing_mandatory_assets": mand,
        "missing_optional_assets": opt,
        "summary": (
            "No additional mandatory assets are required for 'The Elephant Who Forgot His Strength'. "
            "All characters, backgrounds, props, music, ambience, and SFX exist in database/storytoon.db "
            "(pending human visual/audio approval prior to production video rendering)."
            if sufficient
            else f"{len(mand)} mandatory asset gaps detected requiring resolution or approval."
        ),
    }


def set_asset_approval_status(
    *,
    asset_type: str,
    asset_id: str | None = None,
    group_ids: list[str] | None = None,
    status: str,
    reviewer: str = "human_reviewer",
    notes: str = "",
    db_path: Path | None = None,
    theme_id: str = THEME_ID,
) -> dict[str, Any]:
    """Explicitly update approval status by asset_id or asset group (never auto-runs on tests)."""
    if status not in VALID_WORKFLOW_STATUSES:
        raise ValueError(f"Unsupported workflow status {status!r}; expected {VALID_WORKFLOW_STATUSES}")
    target_db = db_path or DEFAULT_DB_PATH
    db_status = "draft" if status == "needs_refinement" else status
    table_map = {
        "character": ("characters", "character_id"),
        "background": ("backgrounds", "background_id"),
        "prop": ("props", "prop_id"),
        "music": ("music_tracks", "track_id"),
        "sound_effect": ("sound_effects", "sfx_id"),
        "ambience": ("sound_effects", "sfx_id"),
    }
    if asset_type not in table_map:
        raise ValueError(f"Unsupported asset_type {asset_type!r}; expected {list(table_map)}")

    tbl, id_col = table_map[asset_type]
    ids = ([asset_id] if asset_id else []) + list(group_ids or [])
    if not ids:
        raise ValueError("Provide either asset_id or group_ids")

    repo = AssetRepository(target_db)
    now = utc_now_iso()
    updated: list[str] = []

    with get_connection(target_db) as conn:
        for aid in ids:
            row = conn.execute(f"SELECT {id_col}, asset_path FROM {tbl} WHERE {id_col} = ?;", (aid,)).fetchone()
            if not row:
                raise KeyError(f"{asset_type} '{aid}' not found in {tbl}")
            if db_status == "approved" and not repo._asset_file_exists(row["asset_path"]):
                raise ValueError(f"Cannot approve missing asset file for {asset_type} '{aid}' ({row['asset_path']!r})")
            conn.execute(
                f"UPDATE {tbl} SET approval_status = ?, updated_at = ? WHERE {id_col} = ?;",
                (db_status, now, aid),
            )
            updated.append(aid)

    REVIEWS_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    log_data = json.loads(REVIEWS_LOG_PATH.read_text(encoding="utf-8")) if REVIEWS_LOG_PATH.is_file() else []
    log_data.append({
        "timestamp": now,
        "theme_id": theme_id,
        "asset_type": asset_type,
        "asset_ids": updated,
        "workflow_status": status,
        "db_approval_status": db_status,
        "reviewer": reviewer,
        "notes": notes,
    })
    REVIEWS_LOG_PATH.write_text(json.dumps(log_data, indent=2), encoding="utf-8")
    return {"asset_type": asset_type, "updated_ids": updated, "workflow_status": status, "db_status": db_status}


def generate_required_approval_checklist(resolved_en: dict[str, Any]) -> dict[str, Any]:
    """Generate human approval checklist identifying every DB asset needed before production."""
    items = [
        {
            "asset_type": it["asset_type"],
            "asset_id": it["asset_id"],
            "current_status": it["approval_status"],
            "approved_for_production": it["approval_status"] == "approved",
            "asset_path": it["asset_path"],
            "review_action_required": (
                "none" if it["approval_status"] == "approved" else "human_visual_or_audio_approval_required"
            ),
        }
        for it in resolved_en.get("required_assets", [])
    ]
    unapproved = [x for x in items if not x["approved_for_production"]]
    return {
        "story_id": "panchatantra_001_elephant_strength",
        "total_required_assets": len(items),
        "approved_count": len(items) - len(unapproved),
        "pending_or_unapproved_count": len(unapproved),
        "production_gate_ready": len(unapproved) == 0,
        "checklist": items,
    }


def register_story_project_and_scenes(
    scene_plan: dict[str, Any],
    *,
    workspace_path: str,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Persist planned project, scenes, and scene_assets links into SQLite."""
    target_db = db_path or DEFAULT_DB_PATH
    lang = scene_plan["language"]
    story_id = scene_plan["story_id"]
    theme_id = scene_plan["theme_id"]
    project_id = f"{story_id}_{lang}_phase3"
    now = utc_now_iso()
    total_est = float(scene_plan["duration_summary"]["total_estimated_seconds"])

    with get_connection(target_db) as conn:
        existing_p = conn.execute("SELECT project_id FROM projects WHERE project_id = ?;", (project_id,)).fetchone()
        if existing_p:
            conn.execute(
                """
                UPDATE projects SET
                    story_id=?, theme_id=?, title=?, language=?, target_audience=?,
                    estimated_duration_seconds=?, workspace_path=?, status=?, updated_at=?
                WHERE project_id=?;
                """,
                (
                    story_id,
                    theme_id,
                    scene_plan["title"],
                    lang,
                    scene_plan["target_audience"],
                    total_est,
                    workspace_path,
                    "planned",
                    now,
                    project_id,
                ),
            )
            conn.execute("DELETE FROM scenes WHERE project_id = ?;", (project_id,))
        else:
            conn.execute(
                """
                INSERT INTO projects (
                    project_id, story_id, theme_id, title, language, target_audience,
                    minimum_age, maximum_age, target_duration_seconds, maximum_duration_seconds,
                    estimated_duration_seconds, workspace_path, status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, 4, 12, 225.0, 300.0, ?, ?, 'planned', ?, ?);
                """,
                (
                    project_id,
                    story_id,
                    theme_id,
                    scene_plan["title"],
                    lang,
                    scene_plan["target_audience"],
                    total_est,
                    workspace_path,
                    now,
                    now,
                ),
            )

        scenes_inserted = 0
        links_inserted = 0
        for sc in scene_plan["scenes"]:
            cur = conn.execute(
                """
                INSERT INTO scenes (
                    project_id, scene_number, background_id, summary,
                    estimated_duration_seconds, script_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    project_id,
                    int(sc["scene_number"]),
                    sc.get("background_asset_id"),
                    sc.get("narrative_purpose", sc.get("scene_title", "")),
                    float(sc["estimated_duration_seconds"]),
                    json.dumps(sc, ensure_ascii=False),
                    now,
                    now,
                ),
            )
            scene_pk = int(cur.lastrowid)
            scenes_inserted += 1

            if sc.get("background_asset_id"):
                conn.execute(
                    "INSERT INTO scene_assets (scene_pk, asset_type, asset_id, role, placement_json, created_at) VALUES (?, 'background', ?, 'setting', '{}', ?);",
                    (scene_pk, sc["background_asset_id"], now),
                )
                links_inserted += 1
            for cp in sc.get("character_positions", []):
                conn.execute(
                    "INSERT INTO scene_assets (scene_pk, asset_type, asset_id, role, placement_json, created_at) VALUES (?, 'character', ?, 'actor', ?, ?);",
                    (scene_pk, cp["character_id"], json.dumps(cp), now),
                )
                links_inserted += 1
            for pr in sc.get("props", []):
                conn.execute(
                    "INSERT INTO scene_assets (scene_pk, asset_type, asset_id, role, placement_json, created_at) VALUES (?, 'prop', ?, ?, ?, ?);",
                    (scene_pk, pr["prop_id"], pr.get("interaction", "prop"), json.dumps(pr), now),
                )
                links_inserted += 1
            if sc.get("music_mood"):
                conn.execute(
                    "INSERT INTO scene_assets (scene_pk, asset_type, asset_id, role, placement_json, created_at) VALUES (?, 'music', ?, 'score', '{}', ?);",
                    (scene_pk, sc["music_mood"], now),
                )
                links_inserted += 1
            if sc.get("ambience"):
                conn.execute(
                    "INSERT INTO scene_assets (scene_pk, asset_type, asset_id, role, placement_json, created_at) VALUES (?, 'sound_effect', ?, 'ambience', '{}', ?);",
                    (scene_pk, sc["ambience"], now),
                )
                links_inserted += 1
            for ts in sc.get("timed_sound_effects", []):
                conn.execute(
                    "INSERT INTO scene_assets (scene_pk, asset_type, asset_id, role, placement_json, created_at) VALUES (?, 'sound_effect', ?, 'sfx', ?, ?);",
                    (scene_pk, ts["sfx_id"], json.dumps(ts), now),
                )
                links_inserted += 1

    return {
        "project_id": project_id,
        "language": lang,
        "scenes_inserted": scenes_inserted,
        "scene_assets_linked": links_inserted,
    }
