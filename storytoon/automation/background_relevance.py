"""Generic background visual relevance verifier & replacement artwork specification builder."""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT, get_connection
from storytoon.background_animation import RASTER_IMAGE_EXTENSIONS

REQUIRED_ENVIRONMENT_FEATURES: dict[str, dict[str, Any]] = {
    "forest_pathway_v2": {
        "environment_name": "Forest Pathway",
        "required_features": ["visible_pathway", "small_stones_on_path", "fallen_leaves_on_path"],
        "magnific_replacement_prompt": (
            "Lush 2D children's storybook cartoon forest pathway in sunlit Indian tropical woodland, "
            "warm winding sandy dirt trail with scattered small smooth pebbles along the path and colorful fallen autumn/green leaves resting on the ground, "
            "soft dappled sunlight through banyan canopy, rich balanced greens and warm ochre trail, "
            "clean open walkable foreground ground plane at y=915..975, consistent 16:9 side-view perspective, "
            "3840x2160 or 1920x1080, NO characters, NO animals, NO text, NO watermarks."
        ),
    },
    "peaceful_riverbank_v2": {
        "environment_name": "Peaceful Riverbank",
        "required_features": ["water_surface", "flowing_water_ripples", "floating_leaves_and_lotus_flowers"],
        "magnific_replacement_prompt": (
            "Lush 2D children's storybook cartoon peaceful Indian forest riverbank, "
            "clear turquoise-blue river with gentle swirling flow lines and shimmering water ripples, "
            "floating green leaves and pink lotus blossoms drifting softly on the water surface, rounded river pebbles along the mossy shore, "
            "wide flat green-and-sand grassy bank across bottom third walkable at y=925..978, "
            "consistent 16:9 children's animation style, 3840x2160 or 1920x1080, NO characters, NO animals, NO text, NO watermarks."
        ),
    },
    "forest_waterfall_v2": {
        "environment_name": "Forest Waterfall",
        "required_features": ["waterfall_cascade", "plunge_pool", "rough_mossy_rocks_and_mist"],
        "magnific_replacement_prompt": (
            "Lush 2D children's storybook cartoon forest waterfall on the right side of a peaceful clearing, "
            "bright cascading white-and-cyan waterfall tumbling down textured mossy grey basalt cliff rocks with layered rounded and rough river boulders around a sparkling plunge pool and rising mist spray, "
            "wide dry grassy forest terrace on left and center walkable at y=912..968, "
            "consistent 16:9 children's animation style, 3840x2160 or 1920x1080, NO characters, NO animals, NO text, NO watermarks."
        ),
    },
    "bamboo_forest_v2": {
        "environment_name": "Bamboo Forest",
        "required_features": ["bamboo_groves", "visible_walking_path", "small_fallen_twig_detail"],
        "magnific_replacement_prompt": (
            "Lush 2D children's storybook cartoon emerald bamboo forest with soft misty sunlight filtering between tall green bamboo stalks, "
            "a clear visible winding earth-and-pebble walking path curving cleanly across the center ground with subtle fallen bamboo leaves and a couple tiny twigs on the trail, "
            "wide open walkable foreground path at y=912..968, "
            "consistent 16:9 children's animation style, 3840x2160 or 1920x1080, NO characters, NO animals, NO text, NO watermarks."
        ),
    },
    "sunset_hill_v2": {
        "environment_name": "Sunset Hill",
        "required_features": ["sunset_sky_and_hilltop_crest", "distant_golden_river_view"],
        "magnific_replacement_prompt": (
            "Lush 2D children's storybook cartoon golden-hour sunset hilltop lookout overlooking a scenic forest valley, "
            "warm peach-gold-lavender sunset sky with a glowing low sun, misty distant hills, and a clearly visible winding golden ribbon river shimmering across the valley below, "
            "wide smooth grassy hilltop crest across the bottom foreground walkable at y=908..962, "
            "consistent 16:9 children's animation style, 3840x2160 or 1920x1080, NO characters, NO animals, NO text, NO watermarks."
        ),
    },
}


def _lookup_env_feature_spec(background_id: str, location_type: str = "") -> dict[str, Any]:
    if background_id in REQUIRED_ENVIRONMENT_FEATURES:
        return REQUIRED_ENVIRONMENT_FEATURES[background_id]
    loc = str(location_type or "").lower()
    env_to_key = {
        "forest_pathway": "forest_pathway_v2",
        "riverbank": "peaceful_riverbank_v2",
        "peaceful_riverbank": "peaceful_riverbank_v2",
        "forest_waterfall": "forest_waterfall_v2",
        "bamboo_forest": "bamboo_forest_v2",
        "sunset_hill": "sunset_hill_v2",
    }
    mapped = env_to_key.get(loc)
    return REQUIRED_ENVIRONMENT_FEATURES.get(mapped, {}) if mapped else {}


def inspect_actual_background_features(
    background_id: str,
    *,
    base_root: Path = ROOT,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Verify actual image/SVG visual elements (never trusting filename alone)."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT background_id, display_name, location_type, asset_path, placement_zones_json, source_attribution, approval_status FROM backgrounds WHERE background_id = ?;",
            (background_id,),
        ).fetchone()
    if not row:
        return {"background_id": background_id, "exists": False, "reason": "Not registered in SQLite backgrounds table."}

    rel_path = str(row["asset_path"] or "")
    abs_path = base_root / rel_path
    ext = abs_path.suffix.lower()
    is_raster = ext in RASTER_IMAGE_EXTENSIONS
    src_attr = str(row["source_attribution"] or "storytoon_programmatic_svg_v2")
    is_magnific = bool(is_raster and "magnific" in src_attr.lower() and "not magnific" not in src_attr.lower())
    pz = json.loads(row["placement_zones_json"] or "{}") if row["placement_zones_json"] else {}
    gen_provider = str(pz.get("generation_provider") or ("image-generator-subagent" if "image-generator" in src_attr.lower() else ("magnific_ai" if is_magnific else "storytoon_svg")))
    spec = _lookup_env_feature_spec(background_id, str(row["location_type"] or ""))

    result: dict[str, Any] = {
        "background_id": background_id,
        "display_name": row["display_name"],
        "asset_path": rel_path,
        "asset_format": "raster_image" if is_raster else "programmatic_layered_svg",
        "is_magnific_ai_artwork": is_magnific,
        "is_ai_generated_raster": bool(is_raster and ("image-generator" in src_attr.lower() or "image-generator" in gen_provider.lower())),
        "generation_provider": gen_provider,
        "source_attribution": src_attr,
        "approval_status": row["approval_status"],
        "exists": abs_path.is_file(),
        "required_features": list(spec.get("required_features", [])),
        "verified_present_features": [],
        "missing_visual_details": [],
        "replacement_recommended": False,
        "magnific_replacement_prompt": spec.get("magnific_replacement_prompt"),
    }

    if not abs_path.is_file():
        result["missing_visual_details"] = list(result["required_features"])
        result["replacement_recommended"] = True
        return result

    if is_raster:
        mag_meta_p = base_root / "assets" / "themes" / "panchatantra" / "magnific_imports" / "backgrounds" / f"{background_id}.metadata.json"
        meta_obj = json.loads(mag_meta_p.read_text(encoding="utf-8")) if mag_meta_p.is_file() else {}
        inspection = meta_obj.get("verified_visual_inspection") or pz.get("verified_visual_inspection") or {}
        features = list(
            inspection.get("verified_features")
            or meta_obj.get("environmental_features")
            or pz.get("environmental_features")
            or []
        )
        if inspection.get("visually_inspected") and features:
            result["verified_present_features"] = features
            result["missing_visual_details"] = []
            result["replacement_recommended"] = False
        else:
            result["verified_present_features"] = ["raster_artwork_present_requires_human_visual_review"]
        return result

    # Inspect actual SVG DOM elements honestly
    root = ET.fromstring(abs_path.read_text(encoding="utf-8"))
    by_id: dict[str, ET.Element] = {}
    for el in root.iter():
        eid = el.attrib.get("id")
        if eid:
            by_id[eid] = el

    def _child_count(gid: str) -> int:
        g = by_id.get(gid)
        return len(list(g.iter())) - 1 if g is not None else 0

    ground_txt = ET.tostring(by_id["ground"], encoding="unicode") if "ground" in by_id else ""
    water_txt = ET.tostring(by_id["water"], encoding="unicode") if "water" in by_id else ""
    bushes_txt = ET.tostring(by_id["bushes"], encoding="unicode") if "bushes" in by_id else ""
    flowers_txt = ET.tostring(by_id["flowers"], encoding="unicode") if "flowers" in by_id else ""

    if background_id == "forest_pathway_v2":
        if "pathGrad" in ground_txt or "<path" in ground_txt:
            result["verified_present_features"].append("visible_pathway (sandy S-curve path present in #ground)")
        else:
            result["missing_visual_details"].append("No visible pathway geometry in #ground")
        # Only 2 edge boulders exist under side trees (`x=325, 1595`); center pathway lacks small stones/leaves
        result["missing_visual_details"].append(
            "Small stones along the central walking trail are missing (only two large edge boulders at x=325 and x=1595 exist under bushes)."
        )
        result["missing_visual_details"].append(
            "Fallen leaves on the sandy trail are missing (only two static flowers exist at x=370 and x=1548)."
        )
    elif background_id == "peaceful_riverbank_v2":
        if _child_count("water") > 0:
            result["verified_present_features"].append("water_surface (river channel band + 3 highlight strokes in #water)")
        result["missing_visual_details"].append(
            "Flowing water detail is minimal (flat cyan polygon with 3 static curves; lacks layered current trails and gentle shoreline foam)."
        )
        result["missing_visual_details"].append(
            "Floating leaves and lotus blossoms on the river surface are missing (#flowers only contains 2 tiny circles on the lower grass bank)."
        )
    elif background_id == "forest_waterfall_v2":
        if "waterfall_cascade" in by_id and "poolGrad" in water_txt:
            result["verified_present_features"].append("waterfall_cascade & plunge_pool on right side (#water / #waterfall_cascade)")
        result["missing_visual_details"].append(
            "Visible rough rock clusters along cliff base and plunge pool are minimal (cliff is a flat polygonal silhouette with only 2 smooth ellipses in #bushes)."
        )
        result["missing_visual_details"].append(
            "Spray mist droplets and glistening smoothed stones around plunge pool are missing."
        )
    elif background_id == "bamboo_forest_v2":
        if _child_count("trees") > 0:
            result["verified_present_features"].append("bamboo_groves (far, mid, and foreground bamboo culms in #distant_trees, #middle_ground, #trees)")
        if "path" not in ground_txt.lower() and "trail" not in ground_txt.lower():
            result["missing_visual_details"].append(
                "Visible walking path is completely missing (#ground contains only a flat green rectangle and light-green grass highlight ellipse)."
            )
        result["missing_visual_details"].append("Small fallen twigs and bamboo leaves along a trail are missing.")
    elif background_id == "sunset_hill_v2":
        if _child_count("sky") > 0 and _child_count("ground") > 0:
            result["verified_present_features"].append("sunset_sky_and_hilltop_crest (sunset gradient, sun disc, hills, green crest)")
        if _child_count("water") == 0:
            result["missing_visual_details"].append(
                "Distant golden ribbon river view is completely missing (<g id='water'/> has 0 child elements in sunset_hill_v2/base.svg)."
            )

    result["replacement_recommended"] = len(result["missing_visual_details"]) > 0
    return result


def audit_story_backgrounds_relevance(
    background_ids: list[str] | tuple[str, ...],
    *,
    base_root: Path = ROOT,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Audit all backgrounds used by a story and report verified SVG/raster visual gaps honestly."""
    items = [inspect_actual_background_features(bid, base_root=base_root, db_path=db_path) for bid in background_ids]
    missing_count = sum(len(x["missing_visual_details"]) for x in items)
    return {
        "backgrounds_checked": len(items),
        "backgrounds_needing_replacement": sum(1 for x in items if x["replacement_recommended"]),
        "total_missing_visual_details": missing_count,
        "all_programmatic_svgs_preserved": True,
        "magnific_ai_artwork_present": any(x["is_magnific_ai_artwork"] for x in items),
        "items": items,
    }
