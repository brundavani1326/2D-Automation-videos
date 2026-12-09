"""SQLite registration, asset_plan update, and enhanced conversation mixes for Phase 2C."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from storytoon.asset_database import DEFAULT_DB_PATH, compute_sha256, initialize_database
from storytoon.asset_repository import AssetRepository
from storytoon.panchatantra_audio_library import (
    AMBIENCE_DIR,
    AMBIENCE_SPECS,
    MUSIC_DIR,
    MUSIC_SPECS,
    SFX_DIR,
    SFX_SPECS,
)
from storytoon.panchatantra_audio_mixer import mix_audio_layers
from storytoon.panchatantra_conversation_engine import build_emotional_studio_html
from storytoon.panchatantra_env_assets import ENV_ASSET_SPECS, generate_all_env_assets
from storytoon.panchatantra_prop_assets import PROP_DEFINITIONS, PROPS_BASE_DIR, generate_all_props

ROOT_DIR = Path(__file__).resolve().parent.parent
ASSET_PLAN_PATH = ROOT_DIR / "assets" / "themes" / "panchatantra" / "metadata" / "asset_plan.json"
CONV_DIR = ROOT_DIR / "assets" / "themes" / "panchatantra" / "audio" / "conversations"
CONV_META_DIR = ROOT_DIR / "assets" / "themes" / "panchatantra" / "metadata" / "conversations"
THEME_ID = "panchatantra_enchanted_forest_v1"


def generate_enhanced_conversation_mixes() -> dict[str, Any]:
    """Mix EN and TE dialogue MP3s with ducked music, garden ambience, and turn SFX."""
    results: dict[str, Any] = {}
    for lang in ("en", "te"):
        tl_path = CONV_META_DIR / f"conversation_{lang}_timeline.json"
        dlg_path = CONV_DIR / f"conversation_{lang}.mp3"
        out_path = CONV_DIR / f"conversation_{lang}_enhanced.mp3"
        tl = json.loads(tl_path.read_text(encoding="utf-8"))
        turns = tl["turns"]
        total_dur = float(tl["total_duration_seconds"])

        music_map = {
            1: "curious_adventure",
            2: "happy_forest_morning",
            3: "gentle_sadness",
            4: "light_suspense",
            5: "friendship_happy_ending",
        }
        sfx_map = {
            1: "magical_discovery_chime",
            2: "squirrel_jumping",
            3: "elephant_footsteps",
            4: "water_pouring",
            5: "flower_restoration_chime",
        }
        music_segments = []
        sfx_events = []
        for idx, tr in enumerate(turns):
            tid = music_map.get(tr["turn"], "happy_forest_morning")
            seg_end = turns[idx + 1]["start_seconds"] if idx + 1 < len(turns) else total_dur
            music_segments.append({
                "path": MUSIC_DIR / f"{tid}.mp3",
                "start_seconds": float(tr["start_seconds"]),
                "end_seconds": float(seg_end),
            })
            sid = sfx_map.get(tr["turn"])
            if sid:
                sfx_events.append({
                    "path": SFX_DIR / f"{sid}.mp3",
                    "time_seconds": float(tr["start_seconds"]),
                    "gain": 0.72,
                })

        stats = mix_audio_layers(
            dialogue_path=dlg_path,
            music_segments=music_segments,
            ambience_path=AMBIENCE_DIR / "forest_garden_ambience.mp3",
            sfx_events=sfx_events,
            output_mp3=out_path,
            dialogue_volume=1.0,
            music_volume=0.14,
            ambience_volume=0.07,
            sfx_volume=0.22,
            total_duration_seconds=total_dur,
        )
        results[lang] = {
            "source_dialogue_path": str(dlg_path.relative_to(ROOT_DIR)).replace("\\", "/"),
            "enhanced_mix_path": str(out_path.relative_to(ROOT_DIR)).replace("\\", "/"),
            **stats,
        }
    return results


def register_phase2c_assets_in_db(db_path: Path | None = None) -> dict[str, Any]:
    """Register all 10 props, 5 music tracks, 12 SFX, and 4 ambience beds as pending_review."""
    target_db = db_path or DEFAULT_DB_PATH
    initialize_database(target_db)
    repo = AssetRepository(target_db)

    registered_props: list[str] = []
    for spec in PROP_DEFINITIONS:
        pid = spec["prop_id"]
        prop_svg = PROPS_BASE_DIR / pid / "prop.svg"
        rel = str(prop_svg.relative_to(ROOT_DIR)).replace("\\", "/")
        repo.register_prop(
            prop_id=pid,
            theme_id=THEME_ID,
            display_name=spec["display_name"],
            category=spec["category"],
            width=spec["width"],
            height=spec["height"],
            asset_path=rel,
            is_animated=bool(spec["is_animated"]),
            supported_interactions=list(spec["supported_interactions"]),
            approval_status="pending_review",
            checksum_sha256=compute_sha256(prop_svg),
            source_attribution="StoryToon Phase 2C Procedural Storybook SVG",
            licensing_info="Project Original Asset - Internal StoryToon License",
            tags=list(spec["tags"]),
            upsert=True,
        )
        registered_props.append(pid)

    registered_music: list[str] = []
    for spec in MUSIC_SPECS:
        tid = spec["track_id"]
        mp3_path = MUSIC_DIR / f"{tid}.mp3"
        meta = json.loads((MUSIC_DIR / f"{tid}.metadata.json").read_text(encoding="utf-8"))
        repo.register_music_track(
            track_id=tid,
            theme_id=THEME_ID,
            display_name=spec["display_name"],
            mood=spec["mood"],
            duration_seconds=float(meta["duration_seconds"]),
            asset_path=str(mp3_path.relative_to(ROOT_DIR)).replace("\\", "/"),
            loopable=True,
            approval_status="pending_review",
            source_attribution=meta["source_attribution"],
            licensing_info=meta["licensing_info"],
            tags=list(spec["tags"]),
            upsert=True,
        )
        registered_music.append(tid)

    registered_sfx: list[str] = []
    for spec in SFX_SPECS:
        sid = spec["sfx_id"]
        mp3_path = SFX_DIR / f"{sid}.mp3"
        meta = json.loads((SFX_DIR / f"{sid}.metadata.json").read_text(encoding="utf-8"))
        repo.register_sound_effect(
            sfx_id=sid,
            theme_id=THEME_ID,
            display_name=spec["display_name"],
            category=spec["category"],
            duration_seconds=float(meta["duration_seconds"]),
            asset_path=str(mp3_path.relative_to(ROOT_DIR)).replace("\\", "/"),
            approval_status="pending_review",
            source_attribution=meta["source_attribution"],
            licensing_info=meta["licensing_info"],
            tags=list(spec["tags"]),
            upsert=True,
        )
        registered_sfx.append(sid)

    registered_ambience: list[str] = []
    for spec in AMBIENCE_SPECS:
        aid = spec["ambience_id"]
        mp3_path = AMBIENCE_DIR / f"{aid}.mp3"
        meta = json.loads((AMBIENCE_DIR / f"{aid}.metadata.json").read_text(encoding="utf-8"))
        repo.register_sound_effect(
            sfx_id=aid,
            theme_id=THEME_ID,
            display_name=spec["display_name"],
            category="ambience",
            duration_seconds=float(meta["duration_seconds"]),
            asset_path=str(mp3_path.relative_to(ROOT_DIR)).replace("\\", "/"),
            approval_status="pending_review",
            source_attribution=meta["source_attribution"],
            licensing_info=meta["licensing_info"],
            tags=["ambience", "loopable", *spec["tags"]],
            upsert=True,
        )
        registered_ambience.append(aid)

    validation = repo.validate_asset_references(theme_id=THEME_ID)
    stats = repo.get_database_stats()
    return {
        "props": registered_props,
        "music": registered_music,
        "sfx": registered_sfx,
        "ambience": registered_ambience,
        "validation": validation,
        "db_stats": stats,
    }


def update_asset_plan_phase2c() -> Path:
    """Update `assets/themes/panchatantra/metadata/asset_plan.json` with Phase 2C assets."""
    plan = json.loads(ASSET_PLAN_PATH.read_text(encoding="utf-8"))
    plan["phase2c_status"] = "implemented_pending_review"
    plan["phase2c_props"] = [p["prop_id"] for p in PROP_DEFINITIONS]
    plan["phase2c_environmental_assets"] = list(ENV_ASSET_SPECS.keys())
    plan["phase2c_music_tracks"] = [m["track_id"] for m in MUSIC_SPECS]
    plan["phase2c_sound_effects"] = [s["sfx_id"] for s in SFX_SPECS]
    plan["phase2c_ambience_tracks"] = [a["ambience_id"] for a in AMBIENCE_SPECS]
    ASSET_PLAN_PATH.write_text(json.dumps(plan, indent=2, ensure_ascii=False), encoding="utf-8")
    return ASSET_PLAN_PATH


def run_phase2c_integration() -> dict[str, Any]:
    """Execute full Phase 2C audio mixing, HTML rebuild, DB registration, and plan update."""
    generate_all_props()
    generate_all_env_assets()
    mix_stats = generate_enhanced_conversation_mixes()
    studio_path = build_emotional_studio_html()
    db_res = register_phase2c_assets_in_db()
    plan_path = update_asset_plan_phase2c()
    return {
        "enhanced_mixes": mix_stats,
        "emotional_studio_html": str(studio_path),
        "db_registration": db_res,
        "asset_plan_path": str(plan_path),
    }


if __name__ == "__main__":
    print(json.dumps(run_phase2c_integration(), indent=2))
