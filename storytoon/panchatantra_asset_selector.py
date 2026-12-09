"""Deterministic metadata-driven asset selection engine for Panchatantra Phase 2C.

Selects music, ambience, props (+ states), sound effects, and animated
environmental effects for a story turn/scene based on context, location,
character action, emotion, and object interaction, with manual override support
and strict optional `approved_only=True` gating backed by the SQLite registry.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from storytoon.asset_database import DEFAULT_DB_PATH
from storytoon.panchatantra_env_assets import ENV_ASSET_SPECS
from storytoon.panchatantra_prop_assets import PROP_CATALOG

ROOT_DIR = Path(__file__).resolve().parent.parent
THEME_ID = "panchatantra_enchanted_forest_v1"

EMOTION_TO_MUSIC: dict[str, str] = {
    "happy": "happy_forest_morning",
    "excited": "friendship_happy_ending",
    "curious": "curious_adventure",
    "neutral": "happy_forest_morning",
    "sad": "gentle_sadness",
    "scared": "light_suspense",
    "angry": "light_suspense",
    "surprised": "curious_adventure",
}

LOCATION_RULES: dict[str, dict[str, Any]] = {
    "chikki_flower_garden": {
        "background_id": "chikki_flower_garden",
        "ambience_track": "forest_garden_ambience",
        "default_props": [
            {"prop_id": "colorful_flower_plant", "state": "healthy"},
            {"prop_id": "watering_pot", "state": "standing"},
        ],
        "default_env_assets": ["butterfly", "flower_petals"],
        "keywords": ["garden", "flower", "bloom", "petal", "chikki"],
    },
    "forest_riverbank": {
        "background_id": "forest_riverbank",
        "ambience_track": "flowing_river",
        "default_props": [
            {"prop_id": "forest_stone", "state": "normal"},
            {"prop_id": "watering_pot", "state": "standing"},
        ],
        "default_env_assets": ["water_droplets", "butterfly"],
        "keywords": ["river", "riverbank", "stream", "bank", "water", "pond"],
    },
    "forest_pathway": {
        "background_id": "forest_pathway",
        "ambience_track": "gentle_wind_leaves",
        "default_props": [
            {"prop_id": "fallen_branch", "state": "normal"},
            {"prop_id": "wooden_basket", "state": "filled"},
        ],
        "default_env_assets": ["falling_leaves", "dust_particles"],
        "keywords": ["path", "pathway", "trail", "walk", "branch"],
    },
    "enchanted_forest_clearing": {
        "background_id": "enchanted_forest_clearing",
        "ambience_track": "peaceful_forest",
        "default_props": [
            {"prop_id": "large_green_leaf", "state": "normal"},
            {"prop_id": "mango_fruit", "state": "normal"},
        ],
        "default_env_assets": ["dust_particles", "falling_leaves"],
        "keywords": ["clearing", "forest", "woodland", "glade", "tree"],
    },
}


def _approved_asset_sets(db_path: Path) -> dict[str, set[str]]:
    """Read approved IDs from SQLite (`approval_status == 'approved'`)."""
    approved: dict[str, set[str]] = {
        "prop": set(),
        "music": set(),
        "sfx": set(),
        "ambience": set(),
        "background": set(),
    }
    if not db_path.exists():
        return approved
    conn = sqlite3.connect(db_path)
    try:
        rows = conn.execute(
            "SELECT prop_id, approval_status FROM props WHERE theme_id = ?", (THEME_ID,)
        ).fetchall()
        for pid, status in rows:
            if status == "approved":
                approved["prop"].add(pid)

        rows = conn.execute(
            "SELECT track_id, approval_status FROM music_tracks WHERE theme_id = ?", (THEME_ID,)
        ).fetchall()
        for tid, status in rows:
            if status == "approved":
                approved["music"].add(tid)

        rows = conn.execute(
            "SELECT sfx_id, category, approval_status FROM sound_effects WHERE theme_id = ?",
            (THEME_ID,),
        ).fetchall()
        for sid, cat, status in rows:
            if status == "approved":
                if cat == "ambience":
                    approved["ambience"].add(sid)
                else:
                    approved["sfx"].add(sid)

        rows = conn.execute(
            "SELECT background_id, approval_status FROM backgrounds WHERE theme_id = ?",
            (THEME_ID,),
        ).fetchall()
        for bid, status in rows:
            if status == "approved":
                approved["background"].add(bid)
    finally:
        conn.close()
    return approved


def select_assets_for_context(
    story_context: dict[str, Any] | str | None = None,
    *,
    location: str | None = None,
    action: str | None = None,
    emotion: str | None = None,
    object_interaction: str | None = None,
    overrides: dict[str, Any] | None = None,
    approved_only: bool = False,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Deterministically pick background, music, ambience, props, env assets, and SFX."""
    ctx_text = (
        story_context
        if isinstance(story_context, str)
        else json.dumps(story_context or {}, ensure_ascii=False)
    ).lower()
    loc_text = (location or "").lower()
    act_text = (action or "").lower()
    emo_text = (emotion or "neutral").lower().strip()
    obj_text = (object_interaction or "").lower()
    combined = " ".join([ctx_text, loc_text, act_text, emo_text, obj_text])

    # 1. Background & ambience selection from location or keywords
    chosen_loc = "chikki_flower_garden"
    if loc_text in LOCATION_RULES:
        chosen_loc = loc_text
    else:
        for rule_id, rule in LOCATION_RULES.items():
            if any(kw in (loc_text + " " + ctx_text) for kw in rule["keywords"]):
                chosen_loc = rule_id
                break
    loc_rule = LOCATION_RULES[chosen_loc]
    background_id = loc_rule["background_id"]
    ambience_track = loc_rule["ambience_track"]

    # 2. Music selection
    music_track = EMOTION_TO_MUSIC.get(emo_text, "happy_forest_morning")
    if any(w in combined for w in ("ending", "friendship", "moral", "restored", "happy ending")):
        music_track = "friendship_happy_ending"
    elif any(w in combined for w in ("mystery", "suspense", "sneak", "worry")):
        music_track = "light_suspense"

    # 3. Props, states, SFX & environmental animations
    props: list[dict[str, str]] = [dict(p) for p in loc_rule["default_props"]]
    sfx_events: list[str] = []
    env_assets: list[str] = list(loc_rule["default_env_assets"])

    def _set_or_add_prop(pid: str, state: str | None = None) -> None:
        st = state or PROP_CATALOG[pid]["default_state"]
        for item in props:
            if item["prop_id"] == pid:
                item["state"] = st
                return
        props.append({"prop_id": pid, "state": st})

    def _add_sfx(sid: str) -> None:
        if sid not in sfx_events:
            sfx_events.append(sid)

    def _add_env(eid: str) -> None:
        if eid in ENV_ASSET_SPECS and eid not in env_assets:
            env_assets.append(eid)

    if any(w in combined for w in ("damage", "trample", "crush", "stepped", "broken")):
        _set_or_add_prop("colorful_flower_plant", "damaged")
        _add_sfx("leaf_rustling")
        if "gajju" in combined or "elephant" in combined:
            _add_sfx("elephant_footsteps")
        music_track = "gentle_sadness" if emo_text == "sad" else "light_suspense"

    if any(w in combined for w in ("water", "pour", "splash", "thirst")):
        _set_or_add_prop("watering_pot", "pouring_water")
        _add_sfx("water_pouring")
        if "splash" in combined or "river" in combined:
            _add_sfx("water_splash")
        _add_env("water_droplets")

    if any(w in combined for w in ("restore", "bloom", "heal", "grow", "fix")):
        _set_or_add_prop("colorful_flower_plant", "restored")
        _set_or_add_prop("growing_plant", "fully_grown")
        _add_sfx("flower_restoration_chime")
        _add_env("magical_sparkles")
        _add_env("flower_petals")

    if any(w in combined for w in ("seed", "plant", "magic", "sparkle", "glow")):
        _set_or_add_prop("golden_seed", "planted" if "plant" in combined else "glowing")
        if "soil" in combined or "plant" in combined:
            _set_or_add_prop("soil_pile", "normal")
        _add_sfx("magical_discovery_chime")
        _add_env("magical_sparkles")

    if any(w in combined for w in ("mango", "fruit", "harvest", "basket", "share")):
        _set_or_add_prop("wooden_basket", "filled")
        _set_or_add_prop("mango_fruit", "normal")
        _add_sfx("soft_object_drop")

    if any(w in combined for w in ("branch", "wood", "clear path", "obstacle")):
        _set_or_add_prop("fallen_branch", "normal")
        _add_sfx("branch_movement")

    if any(w in combined for w in ("leaf", "leaves", "shade")):
        _set_or_add_prop("large_green_leaf", "normal")
        _add_sfx("leaf_rustling")
        _add_env("falling_leaves")

    if "gajju" in combined and any(w in combined for w in ("walk", "step", "move", "enter")):
        _add_sfx("elephant_footsteps")
    if "chikki" in combined and any(w in combined for w in ("jump", "hop", "leap")):
        _add_sfx("squirrel_jumping")
    elif "chikki" in combined and any(w in combined for w in ("walk", "run", "scamper", "step")):
        _add_sfx("squirrel_footsteps")
    if emo_text in ("surprised", "curious") and not sfx_events:
        _add_sfx("gentle_surprise_effect")
    if emo_text in ("happy", "excited") and any(w in combined for w in ("win", "friend", "together", "thank")):
        _add_sfx("happy_achievement_effect")

    # 4. Apply manual overrides if provided
    ov = overrides or {}
    if ov.get("background_id"):
        background_id = str(ov["background_id"])
    if ov.get("music_track"):
        music_track = str(ov["music_track"])
    if ov.get("ambience_track"):
        ambience_track = str(ov["ambience_track"])
    if "props" in ov and ov["props"] is not None:
        props = [dict(p) if isinstance(p, dict) else {"prop_id": str(p), "state": PROP_CATALOG[str(p)]["default_state"]} for p in ov["props"]]
    if "env_assets" in ov and ov["env_assets"] is not None:
        env_assets = [str(e) for e in ov["env_assets"]]
    if "sfx_events" in ov and ov["sfx_events"] is not None:
        sfx_events = [str(s) for s in ov["sfx_events"]]

    # 5. Respect approved_only filter strictly when requested
    filtered_out: list[str] = []
    if approved_only:
        approved = _approved_asset_sets(db_path or DEFAULT_DB_PATH)
        if background_id and background_id not in approved["background"]:
            filtered_out.append(f"background:{background_id}")
            background_id = None  # type: ignore[assignment]
        if music_track and music_track not in approved["music"]:
            filtered_out.append(f"music:{music_track}")
            music_track = None  # type: ignore[assignment]
        if ambience_track and ambience_track not in approved["ambience"]:
            filtered_out.append(f"ambience:{ambience_track}")
            ambience_track = None  # type: ignore[assignment]
        kept_props = []
        for p in props:
            if p["prop_id"] in approved["prop"]:
                kept_props.append(p)
            else:
                filtered_out.append(f"prop:{p['prop_id']}")
        props = kept_props
        kept_sfx = []
        for s in sfx_events:
            if s in approved["sfx"]:
                kept_sfx.append(s)
            else:
                filtered_out.append(f"sfx:{s}")
        sfx_events = kept_sfx

    return {
        "theme_id": THEME_ID,
        "approved_only": approved_only,
        "background_id": background_id,
        "music_track": music_track,
        "ambience_track": ambience_track,
        "props": props,
        "env_assets": env_assets,
        "sfx_events": sfx_events,
        "filtered_unapproved": filtered_out,
        "rule_location": chosen_loc,
    }
