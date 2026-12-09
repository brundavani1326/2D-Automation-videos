"""Register Panchatantra Phase 2B 1920x1080 backgrounds in SQLite (pending_review) and update asset_plan.json."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT, compute_sha256
from storytoon.asset_repository import AssetRepository
from storytoon.background_animation import load_background
from storytoon.background_schema import validate_background_metadata

THEME_ID = "panchatantra_enchanted_forest_v1"
THEME_DIR = ROOT / "assets" / "themes" / "panchatantra"
ASSET_PLAN_PATH = THEME_DIR / "metadata" / "asset_plan.json"

BACKGROUND_IDS: tuple[str, ...] = (
    "enchanted_forest_clearing",
    "forest_riverbank",
    "forest_pathway",
    "chikki_flower_garden",
)

_BG_DESCRIPTIONS = {
    "enchanted_forest_clearing": "Sunlit Indian forest clearing with gnarled banyan trees, hanging aerial roots, distant emerald hills, and open central stage.",
    "forest_riverbank": "Winding blue Indian forest river with gentle ripples, floating lotus blooms, smooth shore rocks, far-bank tropical trees, and dry foreground bank.",
    "forest_pathway": "Winding sandstone forest walking trail lined with receding tropical trees, sunlit wildflowers, and diagonal light beams.",
    "chikki_flower_garden": "Cozy woodland flower garden featuring stone-bordered flower beds, bamboo edging, open central meadow, and swappable damaged/restored flower layers.",
}

_BG_STORIES = {
    "enchanted_forest_clearing": ["panchatantra_001_elephant_strength", "panchatantra_003_monkey_moon"],
    "forest_riverbank": ["panchatantra_001_elephant_strength"],
    "forest_pathway": ["panchatantra_001_elephant_strength", "panchatantra_002_fox_golden_seed"],
    "chikki_flower_garden": ["panchatantra_002_fox_golden_seed"],
}


def register_phase2b_database_assets(
    db_path: Path = DEFAULT_DB_PATH,
    base_root: Path = ROOT,
) -> dict[str, Any]:
    """Register all 4 Phase 2B backgrounds cleanly with approval_status='pending_review'."""
    repo = AssetRepository(db_path=db_path, base_root=base_root)
    repo.init_db()
    theme_json = base_root / "assets" / "themes" / "panchatantra" / "metadata" / "theme.json"
    if theme_json.is_file():
        repo.seed_theme_from_json(theme_json)

    registered: dict[str, Any] = {}
    for bid in BACKGROUND_IDS:
        _, meta = load_background(bid, base_root=base_root)
        validate_background_metadata(meta, check_svg_file=True, base_root=base_root, raise_on_error=True)

        base_rel = str(meta["source"])
        preview_rel = f"assets/themes/panchatantra/backgrounds/{bid}/preview.png"
        sha = compute_sha256(base_root / base_rel)

        placement_payload = {
            "ground_anchors": meta["ground_anchors"],
            "placement_zones": meta["placement_zones"],
            "walkable_area": meta["walkable_area"],
            "occlusion_areas": meta["occlusion_areas"],
            "layers": meta["layers"],
            "environmental_animations": list(meta["environmental_animations"].keys()),
            "lighting_presets": list(meta["lighting_presets"].keys()),
            "camera_limits": meta["camera_limits"],
            "customization_capabilities": [
                "time_of_day",
                "lighting_intensity",
                "environmental_animation_toggle_and_intensity",
                "camera_zoom_and_pan",
                "character_placement_and_scale",
                "foreground_visibility",
            ],
            "preview_path": preview_rel,
            "metadata_path": f"assets/themes/panchatantra/backgrounds/{bid}/metadata.json",
            "editable_assets": meta.get("editable_assets", {}),
        }

        row = repo.register_background(
            background_id=bid,
            theme_id=THEME_ID,
            location_type=str(meta["location_type"]),
            display_name=str(meta["display_name"]),
            scene_description=_BG_DESCRIPTIONS[bid],
            time_of_day="morning" if bid == "enchanted_forest_clearing" else "day",
            lighting="soft_natural",
            weather="clear",
            width=int(meta["resolution"]["width"]),
            height=int(meta["resolution"]["height"]),
            ground_alignment_y=int(meta["ground_anchors"]["default_y"]),
            placement_zones=placement_payload,
            foreground_layer_path=preview_rel if (base_root / preview_rel).is_file() else None,
            background_layer_path=None,
            asset_path=base_rel,
            approval_status="pending_review",
            checksum_sha256=sha,
            source_attribution="Original StoryToon Phase 2B custom 1920x1080 SVG environment",
            licensing_info="StoryToon internal original creative asset",
            tags=["panchatantra", "phase2b", str(meta["location_type"]), bid],
            upsert=True,
        )
        registered[bid] = {
            "approval_status": row["approval_status"],
            "ground_alignment_y": row["ground_alignment_y"],
            "checksum_sha256": row["checksum_sha256"],
        }

    return {
        "backgrounds": registered,
        "ready_backgrounds": repo.list_backgrounds(ready_only=True),
        "validation": repo.validate_asset_references(theme_id=THEME_ID),
    }


def update_asset_plan_phase2b(base_root: Path = ROOT) -> dict[str, Any]:
    """Update asset_plan.json marking ONLY Phase 2B created backgrounds as pending_visual_review."""
    plan_path = base_root / "assets" / "themes" / "panchatantra" / "metadata" / "asset_plan.json"
    plan = json.loads(plan_path.read_text(encoding="utf-8"))

    by_alias = {
        "banyan_grove": "enchanted_forest_clearing",
        "enchanted_forest_clearing": "enchanted_forest_clearing",
        "forest_riverbank": "forest_riverbank",
        "sunlit_meadow": "chikki_flower_garden",
        "chikki_flower_garden": "chikki_flower_garden",
        "forest_pathway": "forest_pathway",
    }

    updated_bgs: list[dict[str, Any]] = []
    seen: set[str] = set()
    for entry in plan.get("required_backgrounds", []):
        old_id = entry.get("background_id", "")
        mapped = by_alias.get(old_id)
        if mapped:
            _, meta = load_background(mapped, base_root=base_root)
            updated_bgs.append(
                {
                    "background_id": mapped,
                    "planned_alias": old_id if old_id != mapped else None,
                    "display_name": meta["display_name"],
                    "location_type": meta["location_type"],
                    "resolution": "1920x1080",
                    "used_in_stories": _BG_STORIES[mapped],
                    "asset_path": meta["source"],
                    "metadata_path": f"assets/themes/panchatantra/backgrounds/{mapped}/metadata.json",
                    "preview_path": f"assets/themes/panchatantra/backgrounds/{mapped}/preview.png",
                    "status": "pending_visual_review",
                    "exists_on_disk": True,
                }
            )
            seen.add(mapped)
        else:
            updated_bgs.append(entry)

    # Ensure forest_pathway is also present cleanly
    if "forest_pathway" not in seen:
        _, meta = load_background("forest_pathway", base_root=base_root)
        updated_bgs.insert(
            2,
            {
                "background_id": "forest_pathway",
                "display_name": meta["display_name"],
                "location_type": meta["location_type"],
                "resolution": "1920x1080",
                "used_in_stories": _BG_STORIES["forest_pathway"],
                "asset_path": meta["source"],
                "metadata_path": "assets/themes/panchatantra/backgrounds/forest_pathway/metadata.json",
                "preview_path": "assets/themes/panchatantra/backgrounds/forest_pathway/preview.png",
                "status": "pending_visual_review",
                "exists_on_disk": True,
            },
        )

    plan["required_backgrounds"] = updated_bgs
    plan_path.write_text(json.dumps(plan, indent=2), encoding="utf-8")
    return plan


if __name__ == "__main__":
    update_asset_plan_phase2b()
    print(json.dumps(register_phase2b_database_assets(), indent=2))
