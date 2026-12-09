"""Register Panchatantra Phase 2A assets in SQLite (pending_review) and update asset_plan.json."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from storytoon.animal_rig import AnimalCharacterRig
from storytoon.animal_rig_schema import STANDARD_ANIMAL_EMOTIONS
from storytoon.asset_database import DEFAULT_DB_PATH, ROOT, compute_sha256, get_connection, utc_now_iso
from storytoon.asset_repository import AssetRepository

THEME_ID = "panchatantra_enchanted_forest_v1"
THEME_DIR = ROOT / "assets" / "themes" / "panchatantra"
CHARS_DIR = THEME_DIR / "characters"
ASSET_PLAN_PATH = THEME_DIR / "metadata" / "asset_plan.json"
VOICE_CANDIDATES_PATH = THEME_DIR / "metadata" / "voice_candidates.json"

_DB_CATEGORY_MAP = {
    "quadruped": "quadruped",
    "small_mammal": "quadruped",
}

_CHARACTER_SPECS = {
    "gajju_elephant": {
        "personality": "Gentle, calm, kind-hearted young Indian elephant who helps friends thoughtfully.",
        "tags": ["panchatantra", "elephant", "gajju", "quadruped", "phase2a"],
        "en_voice_profile_id": "gajju_en_in_candidate",
        "te_voice_profile_id": "gajju_te_in_candidate",
        "used_in_stories": ["panchatantra_001_elephant_strength", "panchatantra_003_monkey_moon"],
    },
    "chikki_squirrel": {
        "personality": "Energetic, cheerful, quick-witted Indian palm squirrel who observes small details.",
        "tags": ["panchatantra", "squirrel", "chikki", "small_mammal", "phase2a"],
        "en_voice_profile_id": "chikki_en_in_candidate",
        "te_voice_profile_id": "chikki_te_in_candidate",
        "used_in_stories": ["panchatantra_001_elephant_strength"],
    },
}


def register_phase2a_database_assets(
    db_path: Path = DEFAULT_DB_PATH,
    base_root: Path = ROOT,
) -> dict[str, Any]:
    """Register Gajju, Chikki, expressions, animations, and candidate voices as pending_review."""
    repo = AssetRepository(db_path=db_path, base_root=base_root)
    repo.init_db()
    theme_json = base_root / "assets" / "themes" / "panchatantra" / "metadata" / "theme.json"
    if theme_json.is_file():
        repo.seed_theme_from_json(theme_json)

    registered_chars: dict[str, Any] = {}
    expression_count = 0
    animation_count = 0

    for cid, spec in _CHARACTER_SPECS.items():
        rig = AnimalCharacterRig(base_root / "assets" / "themes" / "panchatantra" / "characters" / cid, base_root=base_root)
        meta = rig.metadata
        base_rel = str(meta["source"])
        rig_rel = f"assets/themes/panchatantra/characters/{cid}/rig.json"
        sha = compute_sha256(base_root / base_rel)
        db_cat = _DB_CATEGORY_MAP[str(meta["character_category"])]

        expr_files = {
            emo: f"assets/themes/panchatantra/characters/{cid}/expressions/{emo}.svg"
            for emo in STANDARD_ANIMAL_EMOTIONS
        }
        file_refs = {
            "base_svg": base_rel,
            "rig_json": rig_rel,
            "expressions": expr_files,
            "design_preview": f"assets/themes/panchatantra/previews/{'gajju' if cid.startswith('gajju') else 'chikki'}_character_preview.png",
            "pose_sheet": f"assets/themes/panchatantra/previews/{'gajju' if cid.startswith('gajju') else 'chikki'}_pose_sheet.png",
        }

        char_row = repo.register_character(
            character_id=cid,
            display_name=str(meta["display_name"]),
            species=str(meta["species"]),
            character_category=db_cat,
            rig_type=str(meta["rig_type"]),
            theme_id=THEME_ID,
            personality=spec["personality"],
            asset_path=base_rel,
            file_references=file_refs,
            width=int(meta["canvas_size"]["width"]),
            height=int(meta["canvas_size"]["height"]),
            supported_emotions=list(meta["supported_emotions"]),
            supported_animations=list(meta["supported_movements"]),
            en_voice_profile_id=spec["en_voice_profile_id"],
            te_voice_profile_id=spec["te_voice_profile_id"],
            character_voice_profiles={"en": spec["en_voice_profile_id"], "te": spec["te_voice_profile_id"]},
            approval_status="pending_review",
            checksum_sha256=sha,
            source_attribution="Original StoryToon Phase 2A custom vector SVG artwork",
            licensing_info="StoryToon internal original creative asset",
            tags=spec["tags"],
            upsert=True,
        )
        registered_chars[cid] = {
            "approval_status": char_row["approval_status"],
            "checksum_sha256": char_row["checksum_sha256"],
            "width": char_row["width"],
            "height": char_row["height"],
        }

        now = utc_now_iso()
        with get_connection(db_path) as conn:
            for emo in STANDARD_ANIMAL_EMOTIONS:
                expr_id = f"{cid}_{emo}"
                expr_rel = f"assets/themes/panchatantra/characters/{cid}/expressions/{emo}.svg"
                meta_json = json.dumps({"visemes_supported": list(meta["mouth_shapes"])})
                existing_e = conn.execute(
                    "SELECT expression_id, version FROM character_expressions WHERE expression_id = ?;",
                    (expr_id,),
                ).fetchone()
                if existing_e:
                    conn.execute(
                        """
                        UPDATE character_expressions SET
                            character_id=?, emotion_name=?, asset_path=?, metadata_json=?,
                            approval_status=?, version=?, updated_at=?
                        WHERE expression_id=?;
                        """,
                        (cid, emo, expr_rel, meta_json, "pending_review", int(existing_e["version"]) + 1, now, expr_id),
                    )
                else:
                    conn.execute(
                        """
                        INSERT INTO character_expressions (
                            expression_id, character_id, emotion_name, asset_path, metadata_json,
                            approval_status, version, created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, 'pending_review', 1, ?, ?);
                        """,
                        (expr_id, cid, emo, expr_rel, meta_json, now, now),
                    )
                expression_count += 1

            for anim in meta["supported_movements"]:
                anim_id = f"{cid}_{anim}"
                cfg_json = json.dumps({"rig_category": meta["character_category"], "engine": "storytoon.animal_animation"})
                existing_a = conn.execute(
                    "SELECT animation_id, version FROM character_animations WHERE animation_id = ?;",
                    (anim_id,),
                ).fetchone()
                if existing_a:
                    conn.execute(
                        """
                        UPDATE character_animations SET
                            character_id=?, animation_name=?, rig_type_required=?, config_json=?,
                            approval_status=?, version=?, updated_at=?
                        WHERE animation_id=?;
                        """,
                        (cid, anim, meta["rig_type"], cfg_json, "pending_review", int(existing_a["version"]) + 1, now, anim_id),
                    )
                else:
                    conn.execute(
                        """
                        INSERT INTO character_animations (
                            animation_id, character_id, animation_name, rig_type_required, config_json,
                            approval_status, version, created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, 'pending_review', 1, ?, ?);
                        """,
                        (anim_id, cid, anim, meta["rig_type"], cfg_json, now, now),
                    )
                animation_count += 1

    # Register candidate voices with voice_approval_status='pending_review'
    voice_count = 0
    vpath = base_root / "assets" / "themes" / "panchatantra" / "metadata" / "voice_candidates.json"
    if vpath.is_file():
        vdata = json.loads(vpath.read_text(encoding="utf-8"))
        for vc in vdata.get("candidates", []):
            role_val = "narrator" if vc["role"] == "narrator" else "character"
            repo.register_voice_profile(
                voice_profile_id=vc["voice_profile_id"],
                theme_id=THEME_ID,
                character_id=vc.get("character_id"),
                role=role_val,
                language=vc["language"],
                voice_id=vc["voice_id"],
                voice_personality=vc.get("voice_personality", ""),
                supported_emotions=vc.get("supported_emotions", []),
                speaking_rate=vc.get("speaking_rate", "+0%"),
                pitch=vc.get("pitch", "+0Hz"),
                volume=vc.get("volume", "+0%"),
                pause_duration=float(vc.get("pause_duration", 0.5)),
                preview_audio_path=vc.get("preview_audio_path"),
                voice_approval_status="pending_review",
                upsert=True,
            )
            voice_count += 1

    return {
        "characters": registered_chars,
        "expressions_registered": expression_count,
        "animations_registered": animation_count,
        "voice_profiles_registered": voice_count,
        "ready_characters": repo.list_characters(ready_only=True),
        "validation": repo.validate_asset_references(theme_id=THEME_ID),
    }


def update_asset_plan_phase2a(base_root: Path = ROOT) -> dict[str, Any]:
    """Update asset_plan.json marking ONLY Gajju & Chikki as pending_visual_review."""
    plan_path = base_root / "assets" / "themes" / "panchatantra" / "metadata" / "asset_plan.json"
    plan = json.loads(plan_path.read_text(encoding="utf-8"))

    gajju_meta = json.loads(
        (base_root / "assets" / "themes" / "panchatantra" / "characters" / "gajju_elephant" / "rig.json").read_text(encoding="utf-8")
    )
    chikki_meta = json.loads(
        (base_root / "assets" / "themes" / "panchatantra" / "characters" / "chikki_squirrel" / "rig.json").read_text(encoding="utf-8")
    )

    new_chars: list[dict[str, Any]] = []
    for entry in plan.get("required_characters", []):
        cid = entry.get("character_id", "")
        if cid in ("gaja_elephant", "gajju_elephant"):
            new_chars.append(
                {
                    "character_id": "gajju_elephant",
                    "display_name": gajju_meta["display_name"],
                    "species": gajju_meta["species"],
                    "character_category": "quadruped",
                    "planned_rig_type": gajju_meta["rig_type"],
                    "used_in_stories": ["panchatantra_001_elephant_strength", "panchatantra_003_monkey_moon"],
                    "planned_target_height_px": gajju_meta["target_stage_height_px"],
                    "asset_path": "assets/themes/panchatantra/characters/gajju_elephant/base.svg",
                    "rig_path": "assets/themes/panchatantra/characters/gajju_elephant/rig.json",
                    "status": "pending_visual_review",
                    "exists_on_disk": True,
                }
            )
        elif cid in ("chiku_squirrel", "chikki_squirrel"):
            new_chars.append(
                {
                    "character_id": "chikki_squirrel",
                    "display_name": chikki_meta["display_name"],
                    "species": chikki_meta["species"],
                    "character_category": "small_mammal",
                    "planned_rig_type": chikki_meta["rig_type"],
                    "used_in_stories": ["panchatantra_001_elephant_strength"],
                    "planned_target_height_px": chikki_meta["target_stage_height_px"],
                    "asset_path": "assets/themes/panchatantra/characters/chikki_squirrel/base.svg",
                    "rig_path": "assets/themes/panchatantra/characters/chikki_squirrel/rig.json",
                    "status": "pending_visual_review",
                    "exists_on_disk": True,
                }
            )
        else:
            new_chars.append(entry)

    plan["required_characters"] = new_chars
    plan_path.write_text(json.dumps(plan, indent=2), encoding="utf-8")
    return plan


if __name__ == "__main__":
    update_asset_plan_phase2a()
    print(json.dumps(register_phase2a_database_assets(), indent=2))
