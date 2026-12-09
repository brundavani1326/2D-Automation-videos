"""Transactional, repeatable, and reversible Phase 2 SQLite synchronization."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

from storytoon.animal_rig import AnimalCharacterRig
from storytoon.asset_database import (
    DEFAULT_DB_PATH,
    EXPECTED_TABLES,
    ROOT,
    compute_sha256,
    get_connection,
    utc_now_iso,
    validate_relative_asset_path,
)

THEME_ID = "panchatantra_enchanted_forest_v1"
DB_BACKUP_DIR = ROOT / "database" / "backups"

# Actually implemented acting capabilities for Koko (do NOT include 'walking' until implemented)
KOKO_IMPLEMENTED_ANIMATIONS: tuple[dict[str, Any], ...] = (
    {"name": "jumping", "module": "storytoon/koko_story_builder.py", "summary": "Two-arc joyful jump with tail counterbalance and limb tuck."},
    {"name": "climbing", "module": "storytoon/koko_story_builder.py", "summary": "Alternating arm/leg tree trunk climbing cycle with lean tilt."},
    {"name": "plucking_mangoes", "module": "storytoon/koko_story_builder.py", "summary": "Overhead arm/paw reach envelope for plucking branch fruit."},
    {"name": "looking_selfish", "module": "storytoon/koko_story_builder.py", "summary": "Defensive hunched posture with crossed arms paired with selfish.svg brows."},
    {"name": "looking_worried", "module": "storytoon/koko_story_builder.py", "summary": "Rapid balance wobble and raised arms when juggling too many mangoes."},
    {"name": "apologizing", "module": "storytoon/koko_story_builder.py", "summary": "Sincere forward bow, drooped ears/head, and lowered arms."},
    {"name": "sitting", "module": "storytoon/koko_story_builder.py", "summary": "Relaxed seated posture for forest shade sharing scenes."},
    {"name": "smiling", "module": "storytoon/koko_story_builder.py", "summary": "Light happy bounce and lively tail wag aligned with happy/excited expressions."},
)

VERIFIED_GEMINI_MODELS: tuple[str, ...] = (
    "gemini-3.8-flash-tts",
    "gemini-3.8-flash-lite-tts",
    "gemini-3.1-flash-tts-preview",
    "gemini-2.5-flash-preview-tts",
)

GEMINI_CACHE_CONFIG: dict[str, Any] = {
    "cache_key": "sha256(model, voice_name, language, emotion, intensity, style_direction, spoken_text)",
    "v2_cache_dir": "output/panchatantra_v2/audio_cache",
    "koko_batch_cache_dir": "output/koko_story/audio_cache",
    "audio_format": "48kHz_mono_pcm_wav_and_192k_mp3",
    "allow_edge_tts_fallback": False,
}

PHASE2_GEMINI_VOICE_SPECS: tuple[dict[str, Any], ...] = (
    {
        "voice_profile_id": "narrator_gemini_en",
        "character_id": None,
        "role": "narrator",
        "language": "en",
        "voice_id": "sulafat",
        "voice_personality": "Warm, soothing, expressive traditional Indian children's storybook narrator",
        "supported_emotions": ["neutral", "happy", "curious", "excited", "gentle"],
        "preview_audio_path": "output/panchatantra_v2/auditions/narrator_sulafat_en_warm.mp3",
        "verified_models": ["gemini-3.8-flash-tts", "gemini-2.5-flash-preview-tts"],
    },
    {
        "voice_profile_id": "narrator_gemini_te",
        "character_id": None,
        "role": "narrator",
        "language": "te",
        "voice_id": "sulafat",
        "voice_personality": "Warm, rhythmic traditional Telugu children's storybook narrator",
        "supported_emotions": ["neutral", "happy", "curious", "excited", "gentle"],
        "preview_audio_path": "output/panchatantra_v2/auditions/narrator_sulafat_te_warm.mp3",
        "verified_models": ["gemini-3.8-flash-lite-tts", "gemini-3.1-flash-tts-preview"],
    },
    {
        "voice_profile_id": "gajju_gemini_en",
        "character_id": "gajju_elephant",
        "role": "character",
        "language": "en",
        "voice_id": "achird",
        "voice_personality": "Calm, supportive, big-hearted gentle elephant friend for children",
        "supported_emotions": ["neutral", "happy", "excited", "curious", "sad", "apologetic", "encouraging"],
        "preview_audio_path": "output/panchatantra_v2/auditions/gajju_achird_en_happy.mp3",
        "verified_models": ["gemini-3.8-flash-tts", "gemini-2.5-flash-preview-tts"],
    },
    {
        "voice_profile_id": "gajju_gemini_te",
        "character_id": "gajju_elephant",
        "role": "character",
        "language": "te",
        "voice_id": "achird",
        "voice_personality": "Calm, supportive Telugu young elephant voice with warm friendliness",
        "supported_emotions": ["neutral", "happy", "excited", "curious", "sad", "apologetic", "encouraging"],
        "preview_audio_path": "output/panchatantra_v2/auditions/gajju_achird_te_happy.mp3",
        "verified_models": ["gemini-3.8-flash-tts", "gemini-3.1-flash-tts-preview", "gemini-2.5-flash-preview-tts"],
    },
    {
        "voice_profile_id": "chikki_gemini_en",
        "character_id": "chikki_squirrel",
        "role": "character",
        "language": "en",
        "voice_id": "leda",
        "voice_personality": "Cheerful, bright, kind and expressive young squirrel",
        "supported_emotions": ["neutral", "happy", "excited", "angry", "sad", "surprised", "curious"],
        "preview_audio_path": "output/panchatantra_v2/auditions/chikki_leda_en_excited.mp3",
        "verified_models": ["gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts", "gemini-2.5-flash-preview-tts"],
    },
    {
        "voice_profile_id": "chikki_gemini_te",
        "character_id": "chikki_squirrel",
        "role": "character",
        "language": "te",
        "voice_id": "leda",
        "voice_personality": "Cheerful, kind Telugu young squirrel with clear child appeal",
        "supported_emotions": ["neutral", "happy", "excited", "angry", "sad", "surprised", "curious"],
        "preview_audio_path": "output/panchatantra_v2/auditions/chikki_leda_te_excited.mp3",
        "verified_models": ["gemini-3.8-flash-lite-tts", "gemini-3.1-flash-tts-preview", "gemini-2.5-flash-preview-tts"],
    },
    {
        "voice_profile_id": "koko_gemini_en",
        "character_id": "koko_monkey",
        "role": "character",
        "language": "en",
        "voice_id": "puck",
        "voice_personality": "Playful, mischievous, animated young monkey capable of excited, selfish, worried, sorry, and happy tones",
        "supported_emotions": ["neutral", "happy", "excited", "selfish", "scared", "sad", "apologetic", "curious"],
        "preview_audio_path": "output/koko_story/audio/en/s2_l2.wav",
        "verified_models": ["gemini-2.5-flash-preview-tts"],
    },
    {
        "voice_profile_id": "koko_gemini_te",
        "character_id": "koko_monkey",
        "role": "character",
        "language": "te",
        "voice_id": "puck",
        "voice_personality": "Playful, expressive Telugu young monkey voice",
        "supported_emotions": ["neutral", "happy", "excited", "selfish", "scared", "sad", "apologetic", "curious"],
        "preview_audio_path": "output/koko_story/audio/te/s2_l2.wav",
        "verified_models": ["gemini-2.5-flash-preview-tts", "gemini-3.1-flash-tts-preview"],
    },
)

_VOICE_EXTENSION_COLUMNS: tuple[tuple[str, str], ...] = (
    ("voice_provider", "TEXT NOT NULL DEFAULT 'edge_tts'"),
    ("supported_models_json", "TEXT NOT NULL DEFAULT '[]'"),
    ("cache_config_json", "TEXT NOT NULL DEFAULT '{}'"),
    ("is_active", "INTEGER NOT NULL DEFAULT 1"),
)


def inspect_database_snapshot(db_path: Path | str = DEFAULT_DB_PATH) -> dict[str, Any]:
    """Read-only SQLite snapshot: pragmas, tables, row counts, integrity & FK checks."""
    p = Path(db_path).resolve()
    conn = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
    try:
        schema_ver = int(conn.execute("PRAGMA schema_version;").fetchone()[0])
        user_ver = int(conn.execute("PRAGMA user_version;").fetchone()[0])
        integrity = [r[0] for r in conn.execute("PRAGMA integrity_check;").fetchall()]
        fk_violations = [dict(zip(["table", "rowid", "parent", "fkid"], r)) for r in conn.execute("PRAGMA foreign_key_check;").fetchall()]
        tables = [
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name;"
            ).fetchall()
        ]
        counts = {t: int(conn.execute(f'SELECT COUNT(*) FROM "{t}";').fetchone()[0]) for t in tables}
        voice_cols = [r[1] for r in conn.execute("PRAGMA table_info(voice_profiles);").fetchall()]
    finally:
        conn.close()

    return {
        "db_path": str(Path(db_path)),
        "schema_version": schema_ver,
        "user_version": user_ver,
        "integrity_check": integrity,
        "integrity_ok": integrity == ["ok"],
        "foreign_key_violations": fk_violations,
        "foreign_key_ok": len(fk_violations) == 0,
        "table_count": len(tables),
        "tables": counts,
        "voice_profile_columns": voice_cols,
        "sha256": compute_sha256(p),
    }


def create_sqlite_backup(
    db_path: Path | str = DEFAULT_DB_PATH,
    *,
    backup_dir: Path | str = DB_BACKUP_DIR,
) -> dict[str, Any]:
    """Create a transactionally consistent SQLite backup using sqlite3.Connection.backup()."""
    src_path = Path(db_path)
    if not src_path.is_file():
        raise FileNotFoundError(f"SQLite database not found: {src_path}")

    pre_snapshot = inspect_database_snapshot(src_path)
    if not pre_snapshot["integrity_ok"]:
        raise RuntimeError(f"Source database failed integrity_check: {pre_snapshot['integrity_check']}")
    if not pre_snapshot["foreign_key_ok"]:
        raise RuntimeError(f"Source database has FK violations: {pre_snapshot['foreign_key_violations']}")

    bdir = Path(backup_dir)
    bdir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    dst_path = bdir / f"storytoon_pre_phase2_{stamp}.db"
    idx = 1
    while dst_path.exists():
        dst_path = bdir / f"storytoon_pre_phase2_{stamp}_{idx}.db"
        idx += 1

    src_conn = sqlite3.connect(str(src_path))
    dst_conn = sqlite3.connect(str(dst_path))
    try:
        src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
        src_conn.close()

    post_snapshot = inspect_database_snapshot(dst_path)
    if not post_snapshot["integrity_ok"] or post_snapshot["tables"] != pre_snapshot["tables"]:
        raise RuntimeError("Backup verification failed after sqlite3.backup()")

    return {
        "backup_path": str(dst_path.relative_to(ROOT)).replace("\\", "/") if dst_path.is_relative_to(ROOT) else str(dst_path),
        "backup_sha256": post_snapshot["sha256"],
        "source_snapshot": pre_snapshot,
        "verified": True,
    }


def _set_tags(conn: sqlite3.Connection, asset_type: str, asset_id: str, tags: list[str]) -> None:
    conn.execute("DELETE FROM asset_tag_links WHERE asset_type = ? AND asset_id = ?;", (asset_type, asset_id))
    for tag in tags:
        cleaned = str(tag).strip().lower()
        if not cleaned:
            continue
        conn.execute("INSERT OR IGNORE INTO asset_tags (tag_name) VALUES (?);", (cleaned,))
        row = conn.execute("SELECT tag_id FROM asset_tags WHERE tag_name = ?;", (cleaned,)).fetchone()
        conn.execute(
            "INSERT OR IGNORE INTO asset_tag_links (asset_type, asset_id, tag_id) VALUES (?, ?, ?);",
            (asset_type, asset_id, int(row["tag_id"])),
        )


def apply_phase2_db_migration(
    db_path: Path | str = DEFAULT_DB_PATH,
    *,
    base_root: Path = ROOT,
) -> dict[str, Any]:
    """Transactionally & idempotently sync Koko, mango_tree, and Gemini voice profiles into SQLite."""
    koko_dir = base_root / "assets" / "themes" / "panchatantra" / "characters" / "koko_monkey"
    rig = AnimalCharacterRig(koko_dir, base_root=base_root)
    koko_meta = rig.metadata
    koko_base_rel = validate_relative_asset_path(str(koko_meta["source"]))
    koko_rig_rel = "assets/themes/panchatantra/characters/koko_monkey/rig.json"
    if not (base_root / koko_base_rel).is_file() or not (base_root / koko_rig_rel).is_file():
        raise FileNotFoundError("Missing Koko base.svg or rig.json on disk.")

    expr_files: dict[str, str] = {}
    mouth_shape_files: dict[str, str] = {}
    for ep in sorted((koko_dir / "expressions").glob("*.svg")):
        rel_expr = validate_relative_asset_path(ep.relative_to(base_root).as_posix())
        if ep.stem.startswith("mouth_"):
            mouth_shape_files[ep.stem] = rel_expr
        else:
            expr_files[ep.stem] = rel_expr
    if len(expr_files) != 9 or "selfish" not in expr_files:
        raise RuntimeError(f"Expected 9 Koko facial expressions including selfish.svg, found: {sorted(expr_files)}")

    preview_files = {}
    for name, rel in (
        ("base_preview", "output/koko_story/previews/koko_base.png"),
        ("selfish_preview", "output/koko_story/previews/koko_selfish.png"),
    ):
        if (base_root / rel).is_file():
            preview_files[name] = rel

    tree_dir = base_root / "assets" / "themes" / "panchatantra" / "props" / "mango_tree"
    tree_meta_p = tree_dir / "prop.json"
    if not tree_meta_p.is_file():
        raise FileNotFoundError(f"Missing mango_tree prop.json: {tree_meta_p}")
    tree_meta = json.loads(tree_meta_p.read_text(encoding="utf-8"))
    tree_states_expected = ["full_of_mangoes", "half_plucked", "few_left"]
    if tree_meta.get("states") != tree_states_expected:
        raise ValueError(f"Unexpected mango_tree states: {tree_meta.get('states')}")
    tree_state_files = {}
    for st in tree_states_expected:
        rel = f"assets/themes/panchatantra/props/mango_tree/{st}.svg"
        if not (base_root / rel).is_file():
            raise FileNotFoundError(f"Missing mango_tree state SVG: {rel}")
        tree_state_files[st] = rel

    now = utc_now_iso()
    koko_sha = compute_sha256(base_root / koko_base_rel)
    tree_sha = compute_sha256(base_root / tree_state_files["full_of_mangoes"])

    with get_connection(db_path) as conn:
        existing_tables = {
            r["name"]
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%';").fetchall()
        }
        if not set(EXPECTED_TABLES).issubset(existing_tables):
            raise RuntimeError("Target SQLite database is not initialized with EXPECTED_TABLES.")

        # 1. Extend voice_profiles schema idempotently
        existing_vp_cols = {r["name"] for r in conn.execute("PRAGMA table_info(voice_profiles);").fetchall()}
        added_cols: list[str] = []
        for col_name, col_def in _VOICE_EXTENSION_COLUMNS:
            if col_name not in existing_vp_cols:
                conn.execute(f"ALTER TABLE voice_profiles ADD COLUMN {col_name} {col_def};")
                added_cols.append(col_name)

        # 2. Register Koko the Monkey (pending_review, preserving exact implemented capabilities)
        koko_file_refs = {
            "base_svg": koko_base_rel,
            "rig_json": koko_rig_rel,
            "rig_category": str(koko_meta.get("character_category", "small_mammal")),
            "mouth_shapes": list(koko_meta.get("mouth_shapes", [])),
            "mouth_shape_svgs": mouth_shape_files,
            "attachment_points": {
                "left_paw": koko_meta["joint_pivots"]["left_paw"],
                "right_paw": koko_meta["joint_pivots"]["right_paw"],
                "tail_tip": koko_meta["joint_pivots"]["tail_tip"],
            },
            "expressions": expr_files,
            "previews": preview_files,
            "incomplete_or_unimplemented_animations": [
                {
                    "animation": "walking",
                    "status": "needs_further_development",
                    "detail": "Declared in rig.json supported_movements; dedicated walking leg stride cycle not yet implemented in evaluate_koko_story_acting.",
                }
            ],
        }
        impl_anim_names = [a["name"] for a in KOKO_IMPLEMENTED_ANIMATIONS]
        koko_voices_json = json.dumps({"en": "koko_gemini_en", "te": "koko_gemini_te", "voice_id": "puck", "provider": "google_gemini_tts"})

        conn.execute(
            """
            INSERT INTO characters (
                character_id, display_name, species, character_category, rig_type,
                personality, theme_id, asset_path, file_references_json, width, height,
                supported_emotions_json, supported_animations_json,
                en_voice_profile_id, te_voice_profile_id, character_voice_profiles_json,
                approval_status, version, checksum_sha256, source_attribution, licensing_info,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending_review', 1, ?, 'StoryToon Original Vector Art', 'Project Internal', ?, ?)
            ON CONFLICT(character_id) DO UPDATE SET
                display_name = excluded.display_name,
                species = excluded.species,
                character_category = excluded.character_category,
                rig_type = excluded.rig_type,
                personality = excluded.personality,
                asset_path = excluded.asset_path,
                file_references_json = excluded.file_references_json,
                width = excluded.width,
                height = excluded.height,
                supported_emotions_json = excluded.supported_emotions_json,
                supported_animations_json = excluded.supported_animations_json,
                en_voice_profile_id = excluded.en_voice_profile_id,
                te_voice_profile_id = excluded.te_voice_profile_id,
                character_voice_profiles_json = excluded.character_voice_profiles_json,
                approval_status = 'pending_review',
                checksum_sha256 = excluded.checksum_sha256,
                updated_at = excluded.updated_at;
            """,
            (
                "koko_monkey",
                str(koko_meta["display_name"]),
                str(koko_meta["species"]),
                "quadruped",  # Schema CHECK constraint accepts ('humanoid','quadruped','bird','reptile','aquatic','other'); rig_category preserved in file_references_json
                str(koko_meta["rig_type"]),
                "Playful, energetic young Indian monkey who learns that sharing brings true happiness.",
                THEME_ID,
                koko_base_rel,
                json.dumps(koko_file_refs),
                int(koko_meta["canvas_size"]["width"]),
                int(koko_meta["canvas_size"]["height"]),
                json.dumps(sorted(expr_files.keys())),
                json.dumps(impl_anim_names),
                "koko_gemini_en",
                "koko_gemini_te",
                koko_voices_json,
                koko_sha,
                now,
                now,
            ),
        )
        _set_tags(conn, "character", "koko_monkey", ["panchatantra", "monkey", "koko", "small_mammal", "gemini_tts"])

        # Register all 9 facial expressions for Koko (pending_review)
        for emotion_name, expr_rel in expr_files.items():
            expr_id = f"koko_monkey_{emotion_name}"
            meta_json = json.dumps({"checksum_sha256": compute_sha256(base_root / expr_rel)})
            conn.execute(
                """
                INSERT INTO character_expressions (
                    expression_id, character_id, emotion_name, asset_path, metadata_json,
                    approval_status, version, created_at, updated_at
                ) VALUES (?, 'koko_monkey', ?, ?, ?, 'pending_review', 1, ?, ?)
                ON CONFLICT(character_id, emotion_name) DO UPDATE SET
                    asset_path = excluded.asset_path,
                    metadata_json = excluded.metadata_json,
                    approval_status = 'pending_review',
                    updated_at = excluded.updated_at;
                """,
                (expr_id, emotion_name, expr_rel, meta_json, now, now),
            )

        # Register ONLY Koko's 8 actually implemented animations (pending_review)
        for anim in KOKO_IMPLEMENTED_ANIMATIONS:
            anim_id = f"koko_monkey_{anim['name']}"
            cfg_json = json.dumps({"implemented": True, "module": anim["module"], "summary": anim["summary"]})
            conn.execute(
                """
                INSERT INTO character_animations (
                    animation_id, character_id, animation_name, rig_type_required,
                    config_json, approval_status, version, created_at, updated_at
                ) VALUES (?, 'koko_monkey', ?, ?, ?, 'pending_review', 1, ?, ?)
                ON CONFLICT(character_id, animation_name) DO UPDATE SET
                    rig_type_required = excluded.rig_type_required,
                    config_json = excluded.config_json,
                    approval_status = 'pending_review',
                    updated_at = excluded.updated_at;
                """,
                (anim_id, anim["name"], str(koko_meta["rig_type"]), cfg_json, now, now),
            )

        # 3. Register mango_tree prop cleanly without touching mango_fruit
        tree_interactions = {
            "states": tree_state_files,
            "default_state": "full_of_mangoes",
            "ground_anchor": tree_meta.get("ground_anchor"),
            "perch_point": tree_meta.get("perch_point"),
            "capabilities": ["climbable_trunk_and_bough", "progressive_fruit_depletion", "forest_shade_gathering"],
            "prop_json_path": "assets/themes/panchatantra/props/mango_tree/prop.json",
        }
        conn.execute(
            """
            INSERT INTO props (
                prop_id, theme_id, display_name, category, width, height,
                asset_path, is_animated, supported_interactions_json,
                approval_status, version, checksum_sha256, source_attribution, licensing_info,
                created_at, updated_at
            ) VALUES (?, ?, ?, 'natural_tree', ?, ?, ?, 0, ?, 'pending_review', 1, ?, 'StoryToon Original Vector Art', 'Project Internal', ?, ?)
            ON CONFLICT(prop_id) DO UPDATE SET
                display_name = excluded.display_name,
                width = excluded.width,
                height = excluded.height,
                asset_path = excluded.asset_path,
                supported_interactions_json = excluded.supported_interactions_json,
                approval_status = 'pending_review',
                checksum_sha256 = excluded.checksum_sha256,
                updated_at = excluded.updated_at;
            """,
            (
                "mango_tree",
                THEME_ID,
                str(tree_meta.get("display_name", "Indian Mango Tree")),
                int(tree_meta["canvas_size"]["width"]),
                int(tree_meta["canvas_size"]["height"]),
                tree_state_files["full_of_mangoes"],
                json.dumps(tree_interactions),
                tree_sha,
                now,
                now,
            ),
        )
        _set_tags(conn, "prop", "mango_tree", ["panchatantra", "mango_tree", "forest", "koko_story", "climbable"])

        # 4. Deactivate legacy Edge-TTS rows safely (without breaking FK/phase tests) and register active Gemini voices
        conn.execute(
            "UPDATE voice_profiles SET is_active = 0, updated_at = ? WHERE voice_provider = 'edge_tts';",
            (now,),
        )
        for vspec in PHASE2_GEMINI_VOICE_SPECS:
            prev_rel = validate_relative_asset_path(vspec["preview_audio_path"])
            if not (base_root / prev_rel).is_file():
                prev_rel = None
            cache_cfg = {**GEMINI_CACHE_CONFIG, "verified_preview_exists": prev_rel is not None}
            conn.execute(
                """
                INSERT INTO voice_profiles (
                    voice_profile_id, theme_id, character_id, role, language, voice_id,
                    voice_personality, supported_emotions_json, speaking_rate, pitch, volume,
                    pause_duration, preview_audio_path, voice_approval_status, version,
                    created_at, updated_at, voice_provider, supported_models_json, cache_config_json, is_active
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, '+0%', '+0Hz', '+0%', 0.45, ?, 'pending_review', 1, ?, ?, 'google_gemini_tts', ?, ?, 1)
                ON CONFLICT(voice_profile_id) DO UPDATE SET
                    character_id = excluded.character_id,
                    role = excluded.role,
                    language = excluded.language,
                    voice_id = excluded.voice_id,
                    voice_personality = excluded.voice_personality,
                    supported_emotions_json = excluded.supported_emotions_json,
                    preview_audio_path = excluded.preview_audio_path,
                    voice_approval_status = 'pending_review',
                    updated_at = excluded.updated_at,
                    voice_provider = 'google_gemini_tts',
                    supported_models_json = excluded.supported_models_json,
                    cache_config_json = excluded.cache_config_json,
                    is_active = 1;
                """,
                (
                    vspec["voice_profile_id"],
                    THEME_ID,
                    vspec["character_id"],
                    vspec["role"],
                    vspec["language"],
                    vspec["voice_id"],
                    vspec["voice_personality"],
                    json.dumps(vspec["supported_emotions"]),
                    prev_rel,
                    now,
                    now,
                    json.dumps(vspec["verified_models"]),
                    json.dumps(cache_cfg),
                ),
            )
            _set_tags(
                conn,
                "voice_profile",
                vspec["voice_profile_id"],
                ["google_gemini_tts", vspec["language"], vspec["voice_id"], vspec["role"]],
            )

        # Link active Gemini voice references inside character_voice_profiles_json on Gajju & Chikki too
        for cid, g_en, g_te, vid in (
            ("gajju_elephant", "gajju_gemini_en", "gajju_gemini_te", "achird"),
            ("chikki_squirrel", "chikki_gemini_en", "chikki_gemini_te", "leda"),
        ):
            row = conn.execute("SELECT character_voice_profiles_json FROM characters WHERE character_id = ?;", (cid,)).fetchone()
            if row:
                cur = json.loads(row["character_voice_profiles_json"] or "{}")
                cur["gemini_tts"] = {"provider": "google_gemini_tts", "en": g_en, "te": g_te, "voice_id": vid}
                conn.execute(
                    "UPDATE characters SET character_voice_profiles_json = ?, updated_at = ? WHERE character_id = ?;",
                    (json.dumps(cur), now, cid),
                )

        archive_summary = _register_existing_stories_and_exports_in_tx(conn, now, base_root=base_root)

    post = inspect_database_snapshot(db_path)
    if not post["integrity_ok"] or not post["foreign_key_ok"]:
        raise RuntimeError(f"Post-migration DB check failed: {post}")

    return {
        "migration": "phase2_db_sync_v1",
        "added_voice_columns": added_cols,
        "koko_expressions_registered": len(expr_files),
        "koko_animations_registered": len(impl_anim_names),
        "mango_tree_registered": True,
        "gemini_voices_registered": len(PHASE2_GEMINI_VOICE_SPECS),
        "archive_stories_registered": archive_summary["stories_registered"],
        "archive_exports_registered": archive_summary["exports_registered"],
        "post_snapshot": post,
    }


ARCHIVE_THEME_ID = "panchatantra_v2_automation"

_ARCHIVE_STORIES_SPEC: tuple[dict[str, Any], ...] = (
    {
        "story_id": "koko_and_the_mango_promise",
        "title": "Koko and the Mango Promise",
        "normalized_title": "koko and the mango promise",
        "origin_type": "user_prompt_panchatantra_v2",
        "moral": "True happiness comes from sharing with friends rather than keeping everything for yourself.",
        "language": "bilingual",
        "required_characters": ["gajju_elephant", "chikki_squirrel", "koko_monkey"],
        "required_environments": ["enchanted_forest_clearing", "sunny_riverbank", "banyan_grove"],
        "required_props": ["mango_tree", "mango_fruit"],
        "workspace_path": "output/koko_story",
        "manifest_title": "Koko and the Mango Promise",
    },
    {
        "story_id": "gajju_and_the_little_seed_v2",
        "title": "Gajju and the Little Seed",
        "normalized_title": "gajju and the little seed",
        "origin_type": "user_prompt_panchatantra_v2_demo",
        "moral": "Patience, care, and friendship help small beginnings grow into great gifts.",
        "language": "bilingual",
        "required_characters": ["gajju_elephant", "chikki_squirrel"],
        "required_environments": ["enchanted_forest_clearing", "sunny_riverbank"],
        "required_props": ["golden_seed", "brass_water_pot"],
        "workspace_path": "output/panchatantra_v2/quality_demo",
        "manifest_title": "Gajju and the Little Seed (Version 2 Quality Demo)",
    },
    {
        "story_id": "the_mysterious_compass",
        "title": "The Mysterious Compass",
        "normalized_title": "the mysterious compass",
        "origin_type": "storytoon_mvp_demo",
        "moral": "Curiosity and teamwork illuminate every adventure.",
        "language": "bilingual",
        "required_characters": [],
        "required_environments": [],
        "required_props": [],
        "workspace_path": "output/video",
        "manifest_title_prefix": "The Mysterious Compass",
    },
    {
        "story_id": "raju_character_demo",
        "title": "Raju Character Demonstration",
        "normalized_title": "raju character demonstration",
        "origin_type": "custom_character_demo",
        "moral": "Consistent character rigging brings expressive storytelling to life.",
        "language": "bilingual",
        "required_characters": [],
        "required_environments": [],
        "required_props": [],
        "workspace_path": "output/custom_character_demo/raju",
        "manifest_title": "Raju Character Demonstration",
    },
)


def _register_existing_stories_and_exports_in_tx(
    conn: sqlite3.Connection,
    now: str,
    *,
    base_root: Path = ROOT,
) -> dict[str, int]:
    """Idempotently register completed/demo stories & all preserved video exports under review_status='pending_review'."""
    conn.execute(
        """
        INSERT INTO themes (
            theme_id, theme_name, description, style_config_json, target_audience,
            minimum_age, maximum_age, target_duration_seconds, maximum_duration_seconds,
            narrator_voice_id, character_voice_profiles_json, config_path, version, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(theme_id) DO UPDATE SET updated_at = excluded.updated_at;
        """,
        (
            ARCHIVE_THEME_ID,
            "StoryToon Automation & Completed Exports Archive",
            "Registry theme for completed V1/V2/MVP stories, quality demos, and exports outside the 10-story Phase 2 blueprint set.",
            json.dumps({"schema_version": "1.0", "archive_theme": True, "inherit_from": THEME_ID}),
            "children_aged_4_to_12",
            4,
            12,
            225.0,
            300.0,
            "narrator_gemini_en",
            json.dumps({"en": "narrator_gemini_en", "te": "narrator_gemini_te"}),
            "assets/themes/panchatantra/metadata/automation_config.json",
            1,
            now,
            now,
        ),
    )

    manifest_path = base_root / "output" / "audit" / "video_preservation_manifest.json"
    manifest_videos = json.loads(manifest_path.read_text(encoding="utf-8")).get("videos", []) if manifest_path.is_file() else []

    stories_count = 0
    exports_count = 0
    for spec in _ARCHIVE_STORIES_SPEC:
        sid = spec["story_id"]
        conn.execute(
            """
            INSERT INTO stories (
                story_id, title, normalized_title, origin_type, original_script,
                language, moral, genre, target_audience, minimum_age, maximum_age, theme_id,
                target_duration_seconds, maximum_duration_seconds, narrator_voice_id,
                character_voice_profiles_json, required_characters_json,
                required_environments_json, required_props_json, story_version,
                review_status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(story_id) DO UPDATE SET
                theme_id = excluded.theme_id,
                required_characters_json = excluded.required_characters_json,
                required_environments_json = excluded.required_environments_json,
                required_props_json = excluded.required_props_json,
                updated_at = excluded.updated_at;
            """,
            (
                sid,
                spec["title"],
                spec["normalized_title"],
                spec["origin_type"],
                "",
                spec["language"],
                spec["moral"],
                "moral_fable",
                "children_aged_4_to_12",
                4,
                12,
                ARCHIVE_THEME_ID,
                225.0,
                300.0,
                "narrator_gemini_en",
                json.dumps({"provider": "google_gemini_tts"}),
                json.dumps(spec["required_characters"]),
                json.dumps(spec["required_environments"]),
                json.dumps(spec["required_props"]),
                1,
                "pending_review",
                now,
                now,
            ),
        )
        stories_count += 1

        for lang in ("en", "te"):
            pid = f"{sid}_{lang}"
            conn.execute(
                """
                INSERT INTO projects (
                    project_id, story_id, theme_id, title, language, target_audience,
                    minimum_age, maximum_age, target_duration_seconds, maximum_duration_seconds,
                    narrator_voice_id, character_voice_profiles_json, workspace_path, status,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(project_id) DO UPDATE SET
                    workspace_path = excluded.workspace_path,
                    status = excluded.status,
                    updated_at = excluded.updated_at;
                """,
                (
                    pid,
                    sid,
                    ARCHIVE_THEME_ID,
                    spec["title"],
                    lang,
                    "children_aged_4_to_12",
                    4,
                    12,
                    225.0,
                    300.0,
                    f"narrator_gemini_{lang}",
                    json.dumps({}),
                    spec["workspace_path"],
                    "validated",
                    now,
                    now,
                ),
            )

            prefix = spec.get("manifest_title_prefix")
            exact = spec.get("manifest_title")
            matched = [
                v
                for v in manifest_videos
                if v["language"] == lang
                and (
                    (exact and v.get("story_title") == exact)
                    or (prefix and str(v.get("story_title", "")).startswith(prefix))
                )
            ]
            for idx, mv in enumerate(matched, start=1):
                rel_out = mv["path"]
                dur = float(mv["duration_seconds"])
                sha = mv["sha256"]
                eid = f"archive_{sid}_{lang}_{idx:02d}"
                conn.execute(
                    """
                    INSERT INTO video_exports (
                        export_id, project_id, language, resolution, fps, output_path,
                        actual_duration_seconds, maximum_duration_seconds, duration_validated,
                        checksum_sha256, export_status, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(export_id) DO UPDATE SET
                        output_path = excluded.output_path,
                        actual_duration_seconds = excluded.actual_duration_seconds,
                        checksum_sha256 = excluded.checksum_sha256,
                        export_status = excluded.export_status,
                        updated_at = excluded.updated_at;
                    """,
                    (
                        eid,
                        pid,
                        lang,
                        mv.get("resolution", "1920x1080"),
                        int(round(float(mv.get("fps", 30)))),
                        rel_out,
                        dur,
                        300.0,
                        1 if dur <= 300.0 else 0,
                        sha,
                        "validated",
                        now,
                        now,
                    ),
                )
                exports_count += 1

    return {"stories_registered": stories_count, "exports_registered": exports_count}


def rollback_phase2_db_migration(db_path: Path | str = DEFAULT_DB_PATH) -> dict[str, Any]:
    """Reversibly undo Phase 2 DB sync additions cleanly inside a single transaction."""
    with get_connection(db_path) as conn:
        for spec in _ARCHIVE_STORIES_SPEC:
            sid = spec["story_id"]
            for lang in ("en", "te"):
                pid = f"{sid}_{lang}"
                conn.execute("DELETE FROM video_exports WHERE project_id = ?;", (pid,))
                conn.execute("DELETE FROM projects WHERE project_id = ?;", (pid,))
            conn.execute("DELETE FROM stories WHERE story_id = ?;", (sid,))
        conn.execute("DELETE FROM themes WHERE theme_id = ?;", (ARCHIVE_THEME_ID,))

        for vspec in PHASE2_GEMINI_VOICE_SPECS:
            vid = vspec["voice_profile_id"]
            conn.execute("DELETE FROM asset_tag_links WHERE asset_type = 'voice_profile' AND asset_id = ?;", (vid,))
            conn.execute("DELETE FROM voice_profiles WHERE voice_profile_id = ?;", (vid,))

        conn.execute("DELETE FROM asset_tag_links WHERE asset_type = 'prop' AND asset_id = 'mango_tree';")
        conn.execute("DELETE FROM props WHERE prop_id = 'mango_tree';")

        conn.execute("DELETE FROM asset_tag_links WHERE asset_type = 'character' AND asset_id = 'koko_monkey';")
        conn.execute("DELETE FROM characters WHERE character_id = 'koko_monkey';")

        for cid in ("gajju_elephant", "chikki_squirrel"):
            row = conn.execute("SELECT character_voice_profiles_json FROM characters WHERE character_id = ?;", (cid,)).fetchone()
            if row:
                cur = json.loads(row["character_voice_profiles_json"] or "{}")
                cur.pop("gemini_tts", None)
                conn.execute(
                    "UPDATE characters SET character_voice_profiles_json = ? WHERE character_id = ?;",
                    (json.dumps(cur), cid),
                )

        existing_vp_cols = {r["name"] for r in conn.execute("PRAGMA table_info(voice_profiles);").fetchall()}
        if "is_active" in existing_vp_cols:
            conn.execute("UPDATE voice_profiles SET is_active = 1;")
        for col_name, _ in reversed(_VOICE_EXTENSION_COLUMNS):
            if col_name in existing_vp_cols:
                conn.execute(f"ALTER TABLE voice_profiles DROP COLUMN {col_name};")

    snap = inspect_database_snapshot(db_path)
    return {"rolled_back": True, "snapshot": snap}
