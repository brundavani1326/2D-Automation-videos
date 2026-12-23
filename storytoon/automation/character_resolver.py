"""Generic character resolution against SQLite, character rigs, emotions, and EN/TE aliases."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from storytoon.animal_rig import validate_animal_rig_metadata
from storytoon.asset_database import DEFAULT_DB_PATH, ROOT, compute_sha256, get_connection
from storytoon.automation.asset_registry import ACTION_CAPABILITY_REGISTRY_PATH
from storytoon.automation.asset_scoring import score_character_candidate
from storytoon.automation.script_analyzer import resolve_speaker_identifier

_SPECIES_ALIASES: dict[str, str] = {
    "indian elephant": "gajju_elephant",
    "elephant": "gajju_elephant",
    "indian palm squirrel": "chikki_squirrel",
    "palm squirrel": "chikki_squirrel",
    "squirrel": "chikki_squirrel",
    "indian monkey": "koko_monkey",
    "rhesus macaque": "koko_monkey",
    "monkey": "koko_monkey",
    "indian spotted deer": "meenu_deer",
    "spotted deer": "meenu_deer",
    "chital": "meenu_deer",
    "deer": "meenu_deer",
}


def resolve_characters_for_blueprint(
    blueprint: dict[str, Any],
    *,
    theme_id: str = "panchatantra_enchanted_forest_v1",
    mode: str = "review",
    db_path: Path | str = DEFAULT_DB_PATH,
    base_root: Path = ROOT,
) -> dict[str, Any]:
    """Resolve every requested story character cleanly with zero silent species substitution."""
    act_list = (
        json.loads(ACTION_CAPABILITY_REGISTRY_PATH.read_text(encoding="utf-8")).get("actions", [])
        if ACTION_CAPABILITY_REGISTRY_PATH.is_file()
        else []
    )
    impl_actions_by_char: dict[str, set[str]] = {}
    for a in act_list:
        if a.get("implementation_status") == "implemented":
            impl_actions_by_char.setdefault(a["character_id"], set()).add(a["action"])

    with get_connection(db_path) as conn:
        char_rows = conn.execute("SELECT * FROM characters ORDER BY character_id;").fetchall()
        expr_rows = conn.execute("SELECT character_id, emotion_name, asset_path FROM character_expressions;").fetchall()

    expr_map: dict[str, dict[str, str]] = {}
    for er in expr_rows:
        expr_map.setdefault(er["character_id"], {})[er["emotion_name"]] = er["asset_path"] or ""

    candidates: dict[str, dict[str, Any]] = {}
    for r in char_rows:
        cid = r["character_id"]
        rel_svg = r["asset_path"] or ""
        svg_path = base_root / rel_svg if rel_svg else None
        rig_rel = Path(rel_svg).parent / "rig.json" if rel_svg else None
        rig_abs = (base_root / rig_rel) if rig_rel else None

        rig_meta = {}
        rig_valid = False
        rig_parts: list[str] = []
        if rig_abs and rig_abs.is_file():
            rig_meta = json.loads(rig_abs.read_text(encoding="utf-8"))
            rig_parts = list(rig_meta.get("body_part_groups", []))
            try:
                val = validate_animal_rig_metadata(rig_meta, check_svg_file=True, base_root=base_root, raise_on_error=False)
                rig_valid = bool(val["valid"])
            except Exception:
                rig_valid = False

        asset_exists = bool(svg_path and svg_path.is_file() and rig_abs and rig_abs.is_file())
        sha = compute_sha256(svg_path) if (svg_path and svg_path.is_file()) else None
        candidates[cid] = {
            "character_id": cid,
            "display_name": r["display_name"],
            "species": r["species"],
            "rig_type": r["rig_type"],
            "theme_id": r["theme_id"],
            "asset_path": rel_svg,
            "rig_json_path": rig_rel.as_posix() if rig_rel else "",
            "checksum_sha256": sha,
            "rig_valid": rig_valid,
            "rig_parts": rig_parts,
            "ground_alignment": rig_meta.get("ground_alignment", {}),
            "target_stage_height_px": rig_meta.get("target_stage_height_px"),
            "supported_emotions": json.loads(r["supported_emotions_json"] or "[]"),
            "expression_files": expr_map.get(cid, {}),
            "implemented_actions": sorted(impl_actions_by_char.get(cid, set())),
            "approval_status": r["approval_status"],
            "asset_exists": asset_exists,
        }

    # Gather required emotions & actions per character across all scenes
    req_emos_by_char: dict[str, set[str]] = {}
    req_acts_by_char: dict[str, set[str]] = {}
    for sc in blueprint.get("scenes", []):
        for t in sc.get("turns", []):
            cid = t["speaker_id"]
            if cid == "narrator":
                continue
            req_emos_by_char.setdefault(cid, set()).add(t.get("emotion", "neutral"))
            req_acts_by_char.setdefault(cid, set()).add(t.get("action", "talking"))

    requested_tokens = list(blueprint.get("cast", {}).get("character_ids") or blueprint.get("requirements", {}).get("characters") or [])
    resolved: dict[str, dict[str, Any]] = {}
    missing: list[dict[str, Any]] = []
    scoring_log: dict[str, Any] = {}

    for tok in requested_tokens:
        if tok == "narrator":
            continue
        low = str(tok).strip().lower()
        canonical_id = _SPECIES_ALIASES.get(low) or resolve_speaker_identifier(tok)

        cand = candidates.get(canonical_id)
        if cand is None:
            # Strict rule: never substitute an unrelated animal!
            missing.append({
                "requested_character": tok,
                "canonical_id": canonical_id,
                "classification": "mandatory_blocker",
                "reason": f"Character '{tok}' ({canonical_id}) is not registered in SQLite database.",
            })
            scoring_log[canonical_id] = {"eligible": False, "score": -1.0, "rejection_reasons": ["not_in_database"]}
            continue

        rank = score_character_candidate(
            cand,
            requested_id_or_alias=canonical_id,
            theme_id=theme_id,
            required_emotions=sorted(req_emos_by_char.get(canonical_id, {"neutral"})),
            required_actions=sorted(req_acts_by_char.get(canonical_id, {"talking"})),
            mode=mode,
        )
        scoring_log[canonical_id] = rank
        if not rank["eligible"]:
            missing.append({
                "requested_character": tok,
                "canonical_id": canonical_id,
                "classification": "mandatory_blocker",
                "reason": rank["selection_reason"],
            })
            continue

        resolved[canonical_id] = {
            **cand,
            "selection_score": rank["score"],
            "selection_reason": rank["selection_reason"],
            "score_breakdown": rank["score_breakdown"],
        }

    return {
        "resolved_characters": resolved,
        "missing_characters": missing,
        "scoring_log": scoring_log,
    }
