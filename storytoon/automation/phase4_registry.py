"""Phase 4 SQLite v2 background registration & audit snapshot helper."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT, compute_sha256, get_connection, utc_now_iso
from storytoon.automation.asset_registry import BACKGROUNDS_REGISTRY_PATH, build_background_configuration_registry
from storytoon.automation.background_assets_v2 import V2_BACKGROUND_SPECS
from storytoon.background_animation import load_background

V2_BG_IDS: tuple[str, ...] = tuple(s["background_id"] for s in V2_BACKGROUND_SPECS)


def register_v2_backgrounds_in_db(
    *,
    db_path: Path | str = DEFAULT_DB_PATH,
    base_root: Path = ROOT,
    rebuild_registry_json: bool = True,
) -> dict[str, Any]:
    """Idempotently register all 6 v2 backgrounds in SQLite keeping approval_status='pending_review'."""
    now = utc_now_iso()
    registered: list[str] = []

    with get_connection(db_path) as conn:
        for bid in V2_BG_IDS:
            _, meta = load_background(bid, base_root=base_root)
            rel_svg = meta["source"]
            svg_abs = base_root / rel_svg
            sha = compute_sha256(svg_abs)
            placement_payload = {
                "ground_anchors": meta["ground_anchors"],
                "ground_profile": meta["ground_profile"],
                "placement_zones": meta["placement_zones"],
                "walkable_area": meta["walkable_area"],
                "obstacle_areas": meta["obstacle_areas"],
                "occlusion_areas": meta["occlusion_areas"],
                "character_scaling": meta["character_scaling"],
                "camera_safe_bounds": meta["camera_safe_bounds"],
                "conversation_suitability": meta["conversation_suitability"],
                "layers": meta["layers"],
                "parallax_factors": meta["parallax_factors"],
                "preview_path": meta["preview_path"],
            }
            conn.execute(
                """
                INSERT INTO backgrounds (
                    background_id, theme_id, display_name, location_type, scene_description,
                    time_of_day, lighting, weather, width, height, ground_alignment_y,
                    placement_zones_json, foreground_layer_path, background_layer_path,
                    asset_path, approval_status, version, checksum_sha256,
                    source_attribution, licensing_info, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(background_id) DO UPDATE SET
                    display_name = excluded.display_name,
                    location_type = excluded.location_type,
                    scene_description = excluded.scene_description,
                    time_of_day = excluded.time_of_day,
                    lighting = excluded.lighting,
                    ground_alignment_y = excluded.ground_alignment_y,
                    placement_zones_json = excluded.placement_zones_json,
                    asset_path = excluded.asset_path,
                    approval_status = 'pending_review',
                    version = excluded.version,
                    checksum_sha256 = excluded.checksum_sha256,
                    updated_at = excluded.updated_at;
                """,
                (
                    bid,
                    meta["theme_id"],
                    meta["display_name"],
                    meta["location_type"],
                    f"Handcrafted Panchatantra V2 layered SVG background ({meta['environment_type']}).",
                    meta["time_of_day"],
                    meta["lighting"],
                    "clear",
                    1920,
                    1080,
                    int(round(meta["ground_anchors"]["default_y"])),
                    json.dumps(placement_payload),
                    rel_svg,
                    rel_svg,
                    rel_svg,
                    "pending_review",
                    int(meta.get("version", 2)),
                    sha,
                    "StoryToon Programmatic Vector Storybook Generator (Phase 4)",
                    "Internal Project Original Asset",
                    now,
                    now,
                ),
            )
            registered.append(bid)

        fk_ok = conn.execute("PRAGMA foreign_key_check;").fetchall() == []
        total_bg = conn.execute("SELECT COUNT(*) FROM backgrounds;").fetchone()[0]
        approved_bg = conn.execute("SELECT COUNT(*) FROM backgrounds WHERE approval_status = 'approved';").fetchone()[0]

    registry = None
    if rebuild_registry_json and Path(db_path).resolve() == Path(DEFAULT_DB_PATH).resolve():
        registry = build_background_configuration_registry(db_path=db_path, output_path=BACKGROUNDS_REGISTRY_PATH)

    return {
        "registered_v2": registered,
        "total_backgrounds_in_db": total_bg,
        "approved_backgrounds": approved_bg,
        "foreign_key_ok": fk_ok,
        "registry_count": registry["count"] if registry else None,
    }
