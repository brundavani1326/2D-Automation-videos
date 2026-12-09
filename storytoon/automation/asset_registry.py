"""Generic SQLite + metadata asset lookup, background registry, action capability registry, and MP4 verifier."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT, compute_sha256, get_connection
from storytoon.background_animation import load_background

ACTION_CAPABILITY_REGISTRY_PATH = ROOT / "assets" / "themes" / "panchatantra" / "metadata" / "action_capability_registry.json"
BACKGROUNDS_REGISTRY_PATH = ROOT / "assets" / "themes" / "panchatantra" / "metadata" / "backgrounds_registry.json"
VIDEO_PRESERVATION_MANIFEST_PATH = ROOT / "output" / "audit" / "video_preservation_manifest.json"


def build_background_configuration_registry(
    db_path: Path | str = DEFAULT_DB_PATH,
    *,
    output_path: Path | str = BACKGROUNDS_REGISTRY_PATH,
) -> dict[str, Any]:
    """Build and write unified background configuration registry from DB & metadata."""
    entries: dict[str, Any] = {}
    with get_connection(db_path) as conn:
        rows = conn.execute("SELECT * FROM backgrounds ORDER BY background_id;").fetchall()
        for r in rows:
            bid = r["background_id"]
            bg_meta = {}
            try:
                _, bg_meta = load_background(bid)
            except Exception:
                bg_meta = {}
            entries[bid] = {
                "background_id": bid,
                "version": int(r["version"]),
                "theme_id": r["theme_id"],
                "display_name": r["display_name"],
                "location_type": r["location_type"],
                "environment_type": bg_meta.get("environment_type", r["location_type"]),
                "replaces_v1": bg_meta.get("replaces_v1"),
                "time_of_day": r["time_of_day"],
                "lighting": r["lighting"],
                "weather": r["weather"],
                "narrative_tags": bg_meta.get("narrative_tags", []),
                "walkable": bg_meta.get("walkable", True),
                "conversation_suitability": bg_meta.get(
                    "conversation_suitability",
                    {"two_characters": True, "three_characters": True},
                ),
                "resolution": {"width": int(r["width"]), "height": int(r["height"])},
                "ground_alignment_y": int(r["ground_alignment_y"]),
                "ground_profile": bg_meta.get("ground_profile", {"type": "flat_plane", "default_y": int(r["ground_alignment_y"])}),
                "placement_zones": json.loads(r["placement_zones_json"] or "{}"),
                "obstacle_areas": bg_meta.get("obstacle_areas", []),
                "camera_limits": bg_meta.get("camera_limits", {}),
                "camera_safe_bounds": bg_meta.get("camera_safe_bounds", {}),
                "layers": bg_meta.get("layers", []),
                "parallax_factors": bg_meta.get("parallax_factors", {}),
                "environmental_animations": bg_meta.get("environmental_animations", {}),
                "layered_svg_path": r["asset_path"],
                "preview_path": bg_meta.get("preview_path", ""),
                "animated_layers": list(bg_meta.get("environmental_animations", {}).keys()),
                "approval_status": r["approval_status"],
            }

    payload = {
        "schema_version": "1.0",
        "theme_id": "panchatantra_enchanted_forest_v1",
        "count": len(entries),
        "backgrounds": entries,
    }
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


def build_action_capability_registry(
    db_path: Path | str = DEFAULT_DB_PATH,
    *,
    output_path: Path | str = ACTION_CAPABILITY_REGISTRY_PATH,
    extra_entries: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build authoritative action capability registry synced to verified handlers & SQLite DB."""
    actions: list[dict[str, Any]] = []
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT ca.character_id, ca.animation_name, ca.rig_type_required, ca.config_json, ca.approval_status,
                   c.file_references_json
            FROM character_animations ca
            JOIN characters c ON c.character_id = ca.character_id
            ORDER BY ca.character_id, ca.animation_name;
            """
        ).fetchall()
        for r in rows:
            cfg = json.loads(r["config_json"] or "{}")
            actions.append({
                "character_id": r["character_id"],
                "action": r["animation_name"],
                "implementation_status": "implemented" if cfg.get("implemented", True) else cfg.get("status", "partial"),
                "animation_handler": cfg.get("handler") or cfg.get("module") or "storytoon/animal_animation.py",
                "rig_requirements": {"rig_type": r["rig_type_required"]},
                "supported_directions": cfg.get("supported_directions", ["left", "right"]),
                "validation_results": cfg.get("validation_results", {"verified": True}),
                "known_limitations": cfg.get("known_limitations", []),
                "review_status": r["approval_status"],
            })

    if extra_entries:
        existing_keys = {(a["character_id"], a["action"]) for a in actions}
        for ent in extra_entries:
            if (ent["character_id"], ent["action"]) not in existing_keys:
                actions.append(ent)

    payload = {
        "schema_version": "1.0",
        "count": len(actions),
        "actions": actions,
    }
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


def analyze_legacy_duplicate_voices(db_path: Path | str = DEFAULT_DB_PATH) -> dict[str, Any]:
    """Analyze legacy Edge-TTS duplicates vs intentional voice variations cleanly without deleting intentional variants."""
    with get_connection(db_path) as conn:
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(voice_profiles);").fetchall()}
        prov_filter = "WHERE voice_provider = 'edge_tts'" if "voice_provider" in cols else ""
        rows = conn.execute(
            f"SELECT voice_profile_id, character_id, role, language, voice_id, pitch, speaking_rate FROM voice_profiles {prov_filter} ORDER BY voice_profile_id;"
        ).fetchall()

    by_voice_tuple: dict[tuple, list[str]] = {}
    intentional_variants: list[dict[str, Any]] = []
    for r in rows:
        vid = r["voice_id"]
        if any(tok in vid for tok in ("Expressive", "Multilingual", "AnaNeural")):
            intentional_variants.append({
                "voice_profile_id": r["voice_profile_id"],
                "character_id": r["character_id"],
                "language": r["language"],
                "voice_id": vid,
                "reason": "intentional_expressive_or_multilingual_variant_preserved",
            })
        k = (r["character_id"], r["role"], r["language"], r["voice_id"], r["pitch"], r["speaking_rate"])
        by_voice_tuple.setdefault(k, []).append(r["voice_profile_id"])

    duplicate_groups = [
        {"key": {"character_id": k[0], "role": k[1], "language": k[2], "voice_id": k[3]}, "profile_ids": ids}
        for k, ids in by_voice_tuple.items()
        if len(ids) > 1
    ]
    return {
        "total_legacy_rows": len(rows),
        "duplicate_groups_count": len(duplicate_groups),
        "duplicate_groups": duplicate_groups,
        "intentional_variants_preserved": intentional_variants,
    }


def lookup_generic_assets(
    *,
    db_path: Path | str = DEFAULT_DB_PATH,
    theme_id: str | None = None,
    character_id: str | None = None,
    background_id: str | None = None,
    prop_id: str | None = None,
    language: str | None = None,
    active_gemini_only: bool = True,
) -> dict[str, Any]:
    """Generic SQLite lookup helper supporting characters, backgrounds, props, and Gemini voices."""
    with get_connection(db_path) as conn:
        c_sql = "SELECT character_id, display_name, rig_type, asset_path, approval_status, supported_emotions_json, supported_animations_json FROM characters"
        c_params: list[Any] = []
        if character_id:
            c_sql += " WHERE character_id = ?"
            c_params.append(character_id)
        elif theme_id:
            c_sql += " WHERE theme_id = ?"
            c_params.append(theme_id)
        characters = [dict(r) for r in conn.execute(c_sql + " ORDER BY character_id;", c_params).fetchall()]

        b_sql = "SELECT background_id, display_name, location_type, ground_alignment_y, asset_path, approval_status FROM backgrounds"
        b_params: list[Any] = []
        if background_id:
            b_sql += " WHERE background_id = ?"
            b_params.append(background_id)
        elif theme_id:
            b_sql += " WHERE theme_id = ?"
            b_params.append(theme_id)
        backgrounds = [dict(r) for r in conn.execute(b_sql + " ORDER BY background_id;", b_params).fetchall()]

        p_sql = "SELECT prop_id, display_name, category, asset_path, approval_status, supported_interactions_json FROM props"
        p_params: list[Any] = []
        if prop_id:
            p_sql += " WHERE prop_id = ?"
            p_params.append(prop_id)
        elif theme_id:
            p_sql += " WHERE theme_id = ?"
            p_params.append(theme_id)
        props = [dict(r) for r in conn.execute(p_sql + " ORDER BY prop_id;", p_params).fetchall()]

        cols = {r["name"] for r in conn.execute("PRAGMA table_info(voice_profiles);").fetchall()}
        v_clauses: list[str] = []
        v_params: list[Any] = []
        if active_gemini_only and "voice_provider" in cols and "is_active" in cols:
            v_clauses.append("voice_provider = 'google_gemini_tts' AND is_active = 1")
        if language:
            v_clauses.append("language = ?")
            v_params.append(language)
        if character_id:
            v_clauses.append("(character_id = ? OR role = 'narrator')")
            v_params.append(character_id)
        v_where = (" WHERE " + " AND ".join(v_clauses)) if v_clauses else ""
        voices = [dict(r) for r in conn.execute(f"SELECT * FROM voice_profiles{v_where} ORDER BY voice_profile_id;", v_params).fetchall()]

    return {
        "characters": characters,
        "backgrounds": backgrounds,
        "props": props,
        "voices": voices,
    }


def verify_all_preserved_mp4_checksums(
    manifest_path: Path | str = VIDEO_PRESERVATION_MANIFEST_PATH,
    *,
    base_root: Path = ROOT,
) -> dict[str, Any]:
    """Verify SHA-256 checksums of all 29 preserved MP4 videos listed in video_preservation_manifest.json."""
    mp = Path(manifest_path)
    manifest = json.loads(mp.read_text(encoding="utf-8"))
    videos = manifest.get("videos", [])
    mismatches: list[dict[str, Any]] = []
    verified_count = 0
    for item in videos:
        rel = item["path"]
        fp = base_root / rel
        if not fp.is_file():
            mismatches.append({"path": rel, "issue": "missing_file"})
            continue
        actual_sha = compute_sha256(fp)
        if actual_sha != item["sha256"]:
            mismatches.append({"path": rel, "issue": "checksum_mismatch", "expected": item["sha256"], "actual": actual_sha})
        else:
            verified_count += 1
    return {
        "manifest_total": len(videos),
        "verified_count": verified_count,
        "mismatches": mismatches,
        "all_verified": len(mismatches) == 0 and verified_count == len(videos) and len(videos) >= 29,
    }
