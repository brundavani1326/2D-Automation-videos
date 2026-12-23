"""Intelligent generic background selection respecting V2 preference, continuity, and obstacles."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT, compute_sha256, get_connection
from storytoon.automation.asset_scoring import canonicalize_environment_type, score_background_candidate
from storytoon.automation.background_relevance import inspect_actual_background_features
from storytoon.background_animation import RASTER_IMAGE_EXTENSIONS, load_background

_V1_TO_V2_PREFERRED: dict[str, str] = {
    "enchanted_forest_clearing": "forest_clearing_v2",
    "forest_pathway": "forest_pathway_v2",
    "forest_riverbank": "peaceful_riverbank_v2",
}


def resolve_backgrounds_for_blueprint(
    blueprint: dict[str, Any],
    *,
    theme_id: str = "panchatantra_enchanted_forest_v1",
    mode: str = "review",
    prefer_v2_in_review: bool = True,
    db_path: Path | str = DEFAULT_DB_PATH,
    base_root: Path = ROOT,
) -> dict[str, Any]:
    """Select one coherent, walkable background per scene with narrative reasoning & continuity tracking."""
    with get_connection(db_path) as conn:
        bg_rows = conn.execute("SELECT * FROM backgrounds ORDER BY background_id;").fetchall()

    catalog: dict[str, dict[str, Any]] = {}
    for r in bg_rows:
        bid = r["background_id"]
        rel_svg = r["asset_path"] or ""
        svg_path = base_root / rel_svg if rel_svg else None
        meta = {}
        try:
            _, meta = load_background(bid, base_root=base_root, db_path=db_path)
        except Exception:
            meta = {}
        ext = Path(rel_svg).suffix.lower() if rel_svg else ""
        is_raster = ext in RASTER_IMAGE_EXTENSIONS
        rel_audit = inspect_actual_background_features(bid, base_root=base_root, db_path=db_path)
        env_type = canonicalize_environment_type(meta.get("environment_type", r["location_type"]))
        catalog[bid] = {
            "background_id": bid,
            "display_name": r["display_name"],
            "version": int(r["version"]),
            "theme_id": r["theme_id"],
            "environment_type": env_type,
            "time_of_day": r["time_of_day"],
            "lighting": r["lighting"],
            "asset_path": rel_svg,
            "asset_format": "raster" if is_raster else "svg",
            "is_raster": is_raster,
            "source_attribution": r["source_attribution"],
            "checksum_sha256": compute_sha256(svg_path) if (svg_path and svg_path.is_file()) else None,
            "asset_exists": bool(svg_path and svg_path.is_file()),
            "walkable": bool(meta.get("walkable", True)),
            "conversation_ready": bool(meta.get("conversation_suitability", {}).get("three_characters", True)),
            "ground_anchors": meta.get("ground_anchors", {"default_y": int(r["ground_alignment_y"])}),
            "ground_profile": meta.get("ground_profile", {"type": "flat_plane", "default_y": int(r["ground_alignment_y"])}),
            "walkable_area": meta.get("walkable_area", {"x_min": 280, "x_max": 1640, "y_min": int(r["ground_alignment_y"]) - 25, "y_max": int(r["ground_alignment_y"]) + 30}),
            "obstacle_areas": meta.get("obstacle_areas", []),
            "camera_limits": meta.get("camera_limits", {"min_zoom": 1.0, "max_zoom": 1.25, "max_pan_x": 100, "max_pan_y": 60}),
            "environmental_animations": meta.get("environmental_animations", {}),
            "style_consistency": meta.get("style_consistency", {}),
            "landmarks": meta.get("landmarks", {}),
            "environmental_features": meta.get("environmental_features", rel_audit.get("verified_present_features", [])),
            "verified_features_count": len(rel_audit.get("verified_present_features", [])),
            "missing_features_count": len(rel_audit.get("missing_visual_details", [])),
            "preview_path": meta.get("preview_path", ""),
            "approval_status": r["approval_status"],
        }

    scene_selections: dict[str, dict[str, Any]] = {}
    missing_backgrounds: list[dict[str, Any]] = []
    seen_missing: set[str] = set()
    prev_bg_id: str | None = None
    distinct_selected_ids: list[str] = []

    for sc in blueprint.get("scenes", []):
        sid = sc["scene_id"]
        req_bid = str(sc.get("background_id") or "")
        if prefer_v2_in_review and mode == "review" and req_bid in _V1_TO_V2_PREFERRED:
            target_bid = _V1_TO_V2_PREFERRED[req_bid]
        else:
            target_bid = req_bid

        requires_walk = any(t.get("action") == "walking" for t in sc.get("turns", []))

        # Do not silently substitute unknown/missing backgrounds!
        if target_bid not in catalog:
            if target_bid not in seen_missing:
                seen_missing.add(target_bid)
                missing_backgrounds.append({
                    "requested_background": req_bid,
                    "scene_id": sid,
                    "classification": "mandatory_blocker",
                    "reason": f"Requested background '{req_bid}' is missing from SQLite catalog.",
                })
            scene_selections[sid] = {
                "resolved": False,
                "background_id": target_bid,
                "missing": True,
                "selection_reason": f"Missing background '{req_bid}' — cannot auto-substitute.",
                "narrative_reason": f"Scene '{sc.get('scene_title')}' requires '{req_bid}', which is not registered.",
            }
            continue

        req_env = canonicalize_environment_type(catalog[target_bid]["environment_type"])
        req_tod = sc.get("lighting_preset") or catalog[target_bid].get("time_of_day")
        # Rank candidates sharing requested environment or ID deterministically
        ranked: list[tuple[dict[str, Any], dict[str, Any]]] = []
        for cand in catalog.values():
            if cand["background_id"] != target_bid and cand["environment_type"] != req_env:
                continue
            r_eval = score_background_candidate(
                cand,
                requested_bg_id=target_bid,
                requested_env_type=req_env,
                theme_id=theme_id,
                previous_bg_id=prev_bg_id,
                requested_time_of_day=req_tod,
                requires_walking=requires_walk,
                requires_conversation=True,
                mode=mode,
            )
            if r_eval["eligible"]:
                ranked.append((r_eval, cand))

        if not ranked:
            # All candidates blocked (e.g., production mode with pending_review assets)
            direct_eval = score_background_candidate(
                catalog[target_bid],
                requested_bg_id=target_bid,
                requested_env_type=req_env,
                theme_id=theme_id,
                previous_bg_id=prev_bg_id,
                requested_time_of_day=req_tod,
                requires_walking=requires_walk,
                mode=mode,
            )
            missing_backgrounds.append({
                "requested_background": target_bid,
                "scene_id": sid,
                "classification": "mandatory_blocker",
                "reason": direct_eval["selection_reason"],
            })
            scene_selections[sid] = {
                "resolved": False,
                "background_id": target_bid,
                "missing": False,
                "blocked": True,
                "approval_status": catalog[target_bid]["approval_status"],
                "selection_reason": direct_eval["selection_reason"],
                "narrative_reason": f"Scene '{sc.get('scene_title')}' requires approved {target_bid} in production mode.",
            }
            continue

        ranked.sort(key=lambda pair: (-pair[0]["score"], pair[1]["background_id"]))
        best_rank, best_cand = ranked[0]
        bid_chosen = best_cand["background_id"]
        if bid_chosen not in distinct_selected_ids:
            distinct_selected_ids.append(bid_chosen)

        continuity_note = (
            "Maintained location continuity with previous scene."
            if prev_bg_id == bid_chosen
            else f"Location transition set for narrative setting '{sc.get('scene_title')}'."
        )
        prev_bg_id = bid_chosen

        scene_selections[sid] = {
            "resolved": True,
            "background_id": bid_chosen,
            "version": best_cand["version"],
            "environment_type": best_cand["environment_type"],
            "lighting_preset": sc.get("lighting_preset") or best_cand["time_of_day"],
            "asset_path": best_cand["asset_path"],
            "asset_format": best_cand["asset_format"],
            "source_attribution": best_cand["source_attribution"],
            "preview_path": best_cand["preview_path"],
            "checksum_sha256": best_cand["checksum_sha256"],
            "approval_status": best_cand["approval_status"],
            "ground_anchors": best_cand["ground_anchors"],
            "ground_profile": best_cand["ground_profile"],
            "walkable_area": best_cand["walkable_area"],
            "obstacle_areas": best_cand["obstacle_areas"],
            "camera_limits": best_cand["camera_limits"],
            "environmental_animations": best_cand["environmental_animations"],
            "selection_score": best_rank["score"],
            "score_breakdown": best_rank["score_breakdown"],
            "selection_reason": best_rank["selection_reason"],
            "narrative_reason": f"Matched '{sc.get('scene_title')}' ({req_env}). {continuity_note}",
        }

    return {
        "scene_backgrounds": scene_selections,
        "selected_background_ids": distinct_selected_ids,
        "missing_or_blocked_backgrounds": missing_backgrounds,
    }
