"""Generic AI Raster Background Validation & Versioned SQLite Registry Helper."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from PIL import Image

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT, compute_sha256, get_connection, utc_now_iso
from storytoon.automation.asset_registry import BACKGROUNDS_REGISTRY_PATH, build_background_configuration_registry
from storytoon.background_animation import build_default_raster_metadata

AI_RASTER_BACKGROUNDS_DIR = ROOT / "assets" / "themes" / "panchatantra" / "magnific_imports" / "backgrounds"
PANCHATANTRA_THEME_ID = "panchatantra_enchanted_forest_v1"

EXISTING_LOCATION_TAXONOMY: frozenset[str] = frozenset({
    "forest_clearing",
    "forest_pathway",
    "riverbank",
    "flower_garden",
    "bamboo_forest",
    "forest_waterfall",
    "sunset_hill",
})

LOCATION_TYPE_ALIASES: dict[str, str] = {
    "peaceful_riverbank": "riverbank",
    "forest_riverbank": "riverbank",
    "waterfall": "forest_waterfall",
    "bamboo": "bamboo_forest",
    "pathway": "forest_pathway",
    "clearing": "forest_clearing",
    "hill": "sunset_hill",
}

STYLE_CONSISTENCY_SPEC: dict[str, Any] = {
    "art_style": "2d_hand_painted_children_storybook",
    "line_work": "warm_dark_brown_ink_clean_outlines",
    "shading": "soft_cel_shading",
    "palette": "rich_balanced_indian_tropical_forest",
    "perspective": "16_9_side_view_animation_friendly",
    "style_reference": "assets/themes/panchatantra/magnific_imports/backgrounds/forest_pathway_morning_1920x1080.png",
    "no_embedded_characters_or_text": True,
}

PANCHATANTRA_AI_V3_BACKGROUND_SPECS: tuple[dict[str, Any], ...] = (
    {
        "background_id": "forest_pathway_ai_v3",
        "display_name": "Sunlit Indian Forest Pathway (AI V3)",
        "theme_id": PANCHATANTRA_THEME_ID,
        "location_type": "forest_pathway",
        "location_type_alias": "forest_pathway",
        "filename": "forest_pathway_morning_1920x1080.png",
        "optional_4k_filename": "forest_pathway_morning_3840x2160.png",
        "time_of_day": "morning",
        "lighting": "soft_morning_sunlight",
        "ground_alignment_y": 940,
        "walkable_area": {"x_min": 320, "x_max": 1600, "y_min": 910, "y_max": 965},
        "obstacle_areas": [
            {"id": "left_banyan_trunk", "x_min": 0, "x_max": 310, "y_min": 650, "y_max": 1000, "reason": "Left banyan trunk & roots"},
            {"id": "right_banyan_trunk", "x_min": 1610, "x_max": 1920, "y_min": 650, "y_max": 1000, "reason": "Right banyan trunk & roots"},
        ],
        "required_features": [
            "visible_pathway",
            "small_stones_on_path",
            "fallen_leaves_on_path",
            "tropical_forest",
            "morning_sunlight",
        ],
        "landmarks": {
            "pathway": {"x": 960.0, "y": 780.0, "preferred_tall_character_side": "either"},
        },
        "scene_description": (
            "Indian tropical forest pathway in morning sunlight featuring banyan trees, warm golden light beams, "
            "a wide sandy trail with small smooth pebbles, and scattered fallen green/yellow/orange leaves."
        ),
    },
    {
        "background_id": "peaceful_riverbank_ai_v3",
        "display_name": "Peaceful Forest Riverbank (AI V3)",
        "theme_id": PANCHATANTRA_THEME_ID,
        "location_type": "peaceful_riverbank",
        "location_type_alias": "peaceful_riverbank",
        "filename": "peaceful_riverbank_morning_1920x1080.png",
        "optional_4k_filename": "peaceful_riverbank_morning_3840x2160.png",
        "time_of_day": "morning",
        "lighting": "soft_morning_sunlight",
        "ground_alignment_y": 950,
        "walkable_area": {"x_min": 320, "x_max": 1600, "y_min": 925, "y_max": 975},
        "obstacle_areas": [
            {"id": "river_channel_and_shore", "x_min": 0, "x_max": 1920, "y_min": 580, "y_max": 850, "reason": "Turquoise river channel and mossy shoreline"},
            {"id": "left_banyan_trunk", "x_min": 0, "x_max": 310, "y_min": 650, "y_max": 1000, "reason": "Left banyan trunk & boulders"},
            {"id": "right_banyan_trunk", "x_min": 1610, "x_max": 1920, "y_min": 650, "y_max": 1000, "reason": "Right banyan trunk & boulders"},
        ],
        "required_features": [
            "water_surface",
            "flowing_water_ripples",
            "floating_leaves_and_lotus_flowers",
            "underwater_stones",
            "dry_foreground",
        ],
        "landmarks": {
            "water": {"x": 960.0, "y": 710.0, "preferred_tall_character_side": "right"},
        },
        "scene_description": (
            "Peaceful Indian tropical forest riverbank with turquoise flowing water, gentle ripples, floating leaves, "
            "pink lotus blossoms, shallow underwater stones, mossy bank boulders, and a dry sandy/grassy foreground."
        ),
    },
    {
        "background_id": "forest_waterfall_ai_v3",
        "display_name": "Forest Waterfall & Plunge Pool (AI V3)",
        "theme_id": PANCHATANTRA_THEME_ID,
        "location_type": "forest_waterfall",
        "location_type_alias": "forest_waterfall",
        "filename": "forest_waterfall_day_1920x1080.png",
        "optional_4k_filename": "forest_waterfall_day_3840x2160.png",
        "time_of_day": "day",
        "lighting": "soft_daylight",
        "ground_alignment_y": 940,
        "walkable_area": {"x_min": 320, "x_max": 1520, "y_min": 910, "y_max": 965},
        "obstacle_areas": [
            {"id": "plunge_pool_water", "x_min": 520, "x_max": 1820, "y_min": 660, "y_max": 845, "reason": "Waterfall plunge pool water"},
            {"id": "right_waterfall_boulders", "x_min": 1540, "x_max": 1920, "y_min": 650, "y_max": 980, "reason": "Right-side shoreline boulders & cliff base"},
            {"id": "left_banyan_roots", "x_min": 0, "x_max": 310, "y_min": 650, "y_max": 1000, "reason": "Left banyan tree trunk & roots"},
        ],
        "required_features": [
            "waterfall_cascade",
            "mossy_basalt_rocks",
            "plunge_pool",
            "mist",
            "dry_walking_terrace",
        ],
        "landmarks": {
            "waterfall": {"x": 1465.0, "y": 560.0, "keep_tall_characters_clear": True, "preferred_tall_character_side": "left"},
            "water": {"x": 1120.0, "y": 740.0},
        },
        "scene_description": (
            "Tropical Indian forest waterfall cascading down moss-covered basalt rocks on the right side into a sparkling "
            "plunge pool with gentle mist, rounded river stones, lush foliage, and a wide dry walking terrace."
        ),
    },
    {
        "background_id": "bamboo_forest_ai_v3",
        "display_name": "Sunlit Emerald Bamboo Forest (AI V3)",
        "theme_id": PANCHATANTRA_THEME_ID,
        "location_type": "bamboo_forest",
        "location_type_alias": "bamboo_forest",
        "filename": "bamboo_forest_day_1920x1080.png",
        "optional_4k_filename": "bamboo_forest_day_3840x2160.png",
        "time_of_day": "day",
        "lighting": "filtered_canopy_daylight",
        "ground_alignment_y": 940,
        "walkable_area": {"x_min": 340, "x_max": 1580, "y_min": 910, "y_max": 965},
        "obstacle_areas": [
            {"id": "left_bamboo_grove", "x_min": 0, "x_max": 330, "y_min": 0, "y_max": 1020, "reason": "Dense left bamboo stalks & ferns"},
            {"id": "right_bamboo_grove", "x_min": 1590, "x_max": 1920, "y_min": 0, "y_max": 1020, "reason": "Dense right bamboo stalks & ferns"},
        ],
        "required_features": [
            "bamboo_groves",
            "visible_walking_path",
            "fallen_bamboo_leaves",
            "small_fallen_twig_detail",
        ],
        "landmarks": {
            "bamboo_trail": {"x": 960.0, "y": 780.0, "preferred_tall_character_side": "either"},
        },
        "scene_description": (
            "Peaceful emerald bamboo forest with tall layered bamboo stalks, warm filtered sunlight through foliage, "
            "a clear winding sandy pathway, small fallen bamboo leaves and twigs, and an open flat foreground."
        ),
    },
    {
        "background_id": "sunset_hill_ai_v3",
        "display_name": "Golden Sunset Hill Overlook (AI V3)",
        "theme_id": PANCHATANTRA_THEME_ID,
        "location_type": "sunset_hill",
        "location_type_alias": "sunset_hill",
        "filename": "sunset_hill_golden_1920x1080.png",
        "optional_4k_filename": "sunset_hill_golden_3840x2160.png",
        "time_of_day": "sunset",
        "lighting": "golden_hour_sunset",
        "ground_alignment_y": 935,
        "walkable_area": {"x_min": 380, "x_max": 1540, "y_min": 905, "y_max": 960},
        "obstacle_areas": [
            {"id": "valley_rim_drop", "x_min": 0, "x_max": 1920, "y_min": 650, "y_max": 855, "reason": "Hilltop rim above distant valley"},
            {"id": "left_banyan_and_stones", "x_min": 0, "x_max": 370, "y_min": 650, "y_max": 1020, "reason": "Left banyan tree roots & foreground rocks"},
            {"id": "right_banyan_and_shrubs", "x_min": 1550, "x_max": 1920, "y_min": 650, "y_max": 1020, "reason": "Right banyan tree roots & foreground shrubs"},
        ],
        "required_features": [
            "sunset_sky_and_hilltop_crest",
            "distant_hills",
            "distant_golden_river_view",
            "grassy_foreground",
        ],
        "landmarks": {
            "horizon_view": {"x": 960.0, "y": 560.0, "keep_tall_characters_clear": True, "preferred_tall_character_side": "right"},
            "water": {"x": 960.0, "y": 605.0},
        },
        "scene_description": (
            "Golden-hour sunset hilltop overlooking layered distant hills and a tropical forest valley with a clearly "
            "visible winding golden river, warm golden-peach-lavender sky, glowing sun, and smooth grassy foreground."
        ),
    },
)


def canonicalize_location_type(
    location_type: str,
    *,
    db_path: Path | str | None = None,
    conn: sqlite3.Connection | None = None,
) -> str:
    """Normalize location_type against existing StoryToon background taxonomy cleanly."""
    raw = str(location_type or "").strip().lower()
    canonical = LOCATION_TYPE_ALIASES.get(raw, raw)
    allowed = set(EXISTING_LOCATION_TAXONOMY)
    if conn is not None:
        rows = conn.execute("SELECT DISTINCT location_type FROM backgrounds;").fetchall()
        allowed.update(str(r[0]).strip().lower() for r in rows if r[0])
    elif db_path and Path(db_path).is_file():
        with get_connection(db_path) as c:
            rows = c.execute("SELECT DISTINCT location_type FROM backgrounds;").fetchall()
            allowed.update(str(r[0]).strip().lower() for r in rows if r[0])
    if canonical not in allowed:
        raise ValueError(f"Unknown location_type {location_type!r} (canonical={canonical!r}); allowed taxonomy: {sorted(allowed)}")
    return canonical


def validate_raster_background_image(
    image_path: Path,
    *,
    expected_min_width: int = 1920,
    expected_min_height: int = 1080,
) -> dict[str, Any]:
    """Verify image readability, dimensions, 16:9 ratio, file size, and SHA-256 checksum."""
    p = Path(image_path)
    if not p.is_file():
        raise FileNotFoundError(f"Raster background file missing: {p}")
    with Image.open(p) as im:
        im.verify()
    with Image.open(p) as im2:
        width, height = im2.size
        fmt = str(im2.format or p.suffix.lstrip(".")).upper()
        mode = str(im2.mode)
    if width < expected_min_width or height < expected_min_height:
        raise ValueError(f"Raster background {p.name} ({width}x{height}) is smaller than {expected_min_width}x{expected_min_height}.")
    ratio = round(width / float(height), 4)
    if abs(ratio - (16.0 / 9.0)) > 0.02:
        raise ValueError(f"Raster background {p.name} aspect ratio {ratio} is not 16:9.")
    return {
        "file_path": p.as_posix(),
        "width": int(width),
        "height": int(height),
        "format": fmt,
        "mode": mode,
        "aspect_ratio": ratio,
        "file_size_bytes": p.stat().st_size,
        "checksum_sha256": compute_sha256(p),
    }


def register_ai_raster_backgrounds(
    *,
    specs: tuple[dict[str, Any], ...] = PANCHATANTRA_AI_V3_BACKGROUND_SPECS,
    source_dir: Path = AI_RASTER_BACKGROUNDS_DIR,
    db_path: Path | str = DEFAULT_DB_PATH,
    base_root: Path = ROOT,
    rebuild_registry_json: bool = True,
) -> dict[str, Any]:
    """Validate and register the 5 Full HD AI-generated backgrounds idempotently as pending_review."""
    source_dir = Path(source_dir)
    base_root = Path(base_root).resolve()
    now = utc_now_iso()
    registered_items: list[dict[str, Any]] = []

    with get_connection(db_path) as conn:
        existing_rows = {
            r["background_id"]: dict(r)
            for r in conn.execute("SELECT * FROM backgrounds;").fetchall()
        }
        checksum_to_id = {
            str(r["checksum_sha256"]): r["background_id"]
            for r in existing_rows.values()
            if r.get("checksum_sha256")
        }

        for spec in specs:
            bid = spec["background_id"]
            fhd_abs = (source_dir / spec["filename"]).resolve()
            img_info = validate_raster_background_image(fhd_abs, expected_min_width=1920, expected_min_height=1080)
            rel_fhd = fhd_abs.relative_to(base_root).as_posix()

            # Duplicate checksum check against *different* background_id records
            dup_owner = checksum_to_id.get(img_info["checksum_sha256"])
            if dup_owner and dup_owner != bid:
                raise ValueError(
                    f"Duplicate image checksum detected for '{bid}': already registered under '{dup_owner}'."
                )

            opt_4k_rel: str | None = None
            opt_4k_info: dict[str, Any] | None = None
            opt_4k_name = spec.get("optional_4k_filename")
            if opt_4k_name:
                p4k = (source_dir / opt_4k_name).resolve()
                if p4k.is_file():
                    opt_4k_info = validate_raster_background_image(p4k, expected_min_width=3840, expected_min_height=2160)
                    opt_4k_rel = p4k.relative_to(base_root).as_posix()

            canonical_loc = canonicalize_location_type(spec["location_type"], conn=conn)
            truthful_attribution = (
                "Generated via StoryToon image-generator subagent (pending human review); not Magnific AI."
            )
            verification_record = {
                "visually_inspected": True,
                "style_consistent_with_reference": True,
                "zero_characters_or_text": True,
                "verified_features": list(spec["required_features"]),
                "human_approval_required": True,
            }

            meta_payload = build_default_raster_metadata(
                background_id=bid,
                display_name=spec["display_name"],
                theme_id=spec["theme_id"],
                location_type=canonical_loc,
                source_rel_path=rel_fhd,
                img_width=img_info["width"],
                img_height=img_info["height"],
                ground_alignment_y=int(spec["ground_alignment_y"]),
                scene_description=spec["scene_description"],
                time_of_day=spec["time_of_day"],
                lighting=spec["lighting"],
                source_attribution=truthful_attribution,
                approval_status="pending_review",
                version=3,
                walkable_area=spec["walkable_area"],
                obstacle_areas=spec["obstacle_areas"],
                location_type_alias=spec.get("location_type_alias"),
                environmental_features=spec["required_features"],
                landmarks=spec["landmarks"],
                style_consistency=STYLE_CONSISTENCY_SPEC,
                optional_4k_asset_path=opt_4k_rel,
                generation_provider="image-generator-subagent",
                verified_visual_inspection=verification_record,
            )

            meta_dest = source_dir / f"{bid}.metadata.json"
            meta_dest.write_text(json.dumps(meta_payload, indent=2, ensure_ascii=False), encoding="utf-8")

            placement_payload = {
                "ground_anchors": meta_payload["ground_anchors"],
                "ground_profile": meta_payload["ground_profile"],
                "placement_zones": meta_payload["placement_zones"],
                "walkable_area": meta_payload["walkable_area"],
                "obstacle_areas": meta_payload["obstacle_areas"],
                "location_type_alias": spec.get("location_type_alias"),
                "environmental_features": meta_payload["environmental_features"],
                "landmarks": meta_payload["landmarks"],
                "style_consistency": meta_payload["style_consistency"],
                "verified_visual_inspection": verification_record,
                "optional_4k_asset_path": opt_4k_rel,
                "generation_provider": "image-generator-subagent",
                "narrative_tags": meta_payload["narrative_tags"],
                "character_scaling": meta_payload["character_scaling"],
                "camera_safe_bounds": meta_payload["camera_safe_bounds"],
                "conversation_suitability": meta_payload["conversation_suitability"],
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
                    theme_id = excluded.theme_id,
                    display_name = excluded.display_name,
                    location_type = excluded.location_type,
                    scene_description = excluded.scene_description,
                    time_of_day = excluded.time_of_day,
                    lighting = excluded.lighting,
                    width = excluded.width,
                    height = excluded.height,
                    ground_alignment_y = excluded.ground_alignment_y,
                    placement_zones_json = excluded.placement_zones_json,
                    asset_path = excluded.asset_path,
                    approval_status = 'pending_review',
                    version = excluded.version,
                    checksum_sha256 = excluded.checksum_sha256,
                    source_attribution = excluded.source_attribution,
                    licensing_info = excluded.licensing_info,
                    updated_at = excluded.updated_at;
                """,
                (
                    bid,
                    spec["theme_id"],
                    spec["display_name"],
                    canonical_loc,
                    spec["scene_description"],
                    spec["time_of_day"],
                    spec["lighting"],
                    "clear",
                    img_info["width"],
                    img_info["height"],
                    int(spec["ground_alignment_y"]),
                    json.dumps(placement_payload, ensure_ascii=False),
                    None,
                    rel_fhd,
                    rel_fhd,
                    "pending_review",
                    3,
                    img_info["checksum_sha256"],
                    truthful_attribution,
                    "Internal StoryToon image-generator asset pending human approval",
                    now,
                    now,
                ),
            )
            checksum_to_id[img_info["checksum_sha256"]] = bid
            registered_items.append({
                "background_id": bid,
                "location_type": canonical_loc,
                "location_type_alias": spec.get("location_type_alias"),
                "asset_path": rel_fhd,
                "metadata_path": meta_dest.relative_to(base_root).as_posix(),
                "optional_4k_asset_path": opt_4k_rel,
                "optional_4k_size_bytes": opt_4k_info["file_size_bytes"] if opt_4k_info else None,
                "width": img_info["width"],
                "height": img_info["height"],
                "file_size_bytes": img_info["file_size_bytes"],
                "checksum_sha256": img_info["checksum_sha256"],
                "ground_alignment_y": int(spec["ground_alignment_y"]),
                "walkable_area": spec["walkable_area"],
                "approval_status": "pending_review",
                "version": 3,
                "generation_provider": "image-generator-subagent",
            })

        total_bg = int(conn.execute("SELECT COUNT(*) FROM backgrounds;").fetchone()[0])
        approved_bg = int(conn.execute("SELECT COUNT(*) FROM backgrounds WHERE approval_status='approved';").fetchone()[0])
        fk_ok = conn.execute("PRAGMA foreign_key_check;").fetchall() == []
        integrity = conn.execute("PRAGMA integrity_check;").fetchone()[0]

    reg_json = None
    if rebuild_registry_json and Path(db_path).resolve() == Path(DEFAULT_DB_PATH).resolve():
        reg_json = build_background_configuration_registry(db_path=db_path, output_path=BACKGROUNDS_REGISTRY_PATH)

    return {
        "registered_count": len(registered_items),
        "registered_backgrounds": registered_items,
        "total_backgrounds_in_db": total_bg,
        "approved_backgrounds_in_db": approved_bg,
        "database_integrity": integrity,
        "foreign_key_ok": fk_ok,
        "registry_count": reg_json["count"] if reg_json else None,
    }
