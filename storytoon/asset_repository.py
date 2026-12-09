"""Reusable SQLite asset repository for StoryToon themes, characters, BGs, props, and audio."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from storytoon.asset_database import (
    DEFAULT_DB_PATH,
    DEFAULT_SCHEMA_PATH,
    EXPECTED_TABLES,
    ROOT,
    compute_sha256,
    get_connection,
    initialize_database,
    utc_now_iso,
    validate_relative_asset_path,
)

VALID_RIG_CATEGORIES = ("humanoid", "quadruped", "bird", "reptile", "aquatic", "other")
VALID_APPROVAL_STATUSES = ("planned", "draft", "pending_review", "approved", "rejected", "deprecated")
VALID_VOICE_ROLES = ("narrator", "character")
VALID_VOICE_LANGUAGES = ("en", "te")


class AssetRepositoryError(ValueError):
    """Raised when asset registration, update, or validation violates repository rules."""


class DuplicateAssetError(AssetRepositoryError):
    """Raised when attempting to register a duplicate primary asset ID."""


class AssetRepository:
    """Parameterized repository over database/storytoon.db with strict readiness filtering."""

    def __init__(
        self,
        db_path: Path | str = DEFAULT_DB_PATH,
        base_root: Path = ROOT,
    ) -> None:
        self.db_path = Path(db_path)
        self.base_root = Path(base_root)

    def init_db(self, schema_path: Path | str = DEFAULT_SCHEMA_PATH) -> dict[str, object]:
        return initialize_database(self.db_path, schema_path)

    # ------------------------------------------------------------------
    # Tag helpers
    # ------------------------------------------------------------------
    def _set_tags(self, conn: Any, asset_type: str, asset_id: str, tags: list[str] | tuple[str, ...]) -> None:
        conn.execute(
            "DELETE FROM asset_tag_links WHERE asset_type = ? AND asset_id = ?;",
            (asset_type, asset_id),
        )
        for raw in tags:
            cleaned = str(raw).strip().lower()
            if not cleaned:
                continue
            conn.execute("INSERT OR IGNORE INTO asset_tags (tag_name) VALUES (?);", (cleaned,))
            row = conn.execute("SELECT tag_id FROM asset_tags WHERE tag_name = ?;", (cleaned,)).fetchone()
            conn.execute(
                "INSERT OR IGNORE INTO asset_tag_links (asset_type, asset_id, tag_id) VALUES (?, ?, ?);",
                (asset_type, asset_id, int(row["tag_id"])),
            )

    def _get_tags(self, conn: Any, asset_type: str, asset_id: str) -> list[str]:
        rows = conn.execute(
            """
            SELECT t.tag_name
            FROM asset_tags t
            JOIN asset_tag_links l ON l.tag_id = t.tag_id
            WHERE l.asset_type = ? AND l.asset_id = ?
            ORDER BY t.tag_name;
            """,
            (asset_type, asset_id),
        ).fetchall()
        return [r["tag_name"] for r in rows]

    # ------------------------------------------------------------------
    # Readiness / Disk validation helpers
    # ------------------------------------------------------------------
    def _asset_file_exists(self, rel_path: str | None) -> bool:
        if not rel_path:
            return False
        norm = validate_relative_asset_path(rel_path)
        return (self.base_root / norm).is_file()

    def _assert_approved_has_file(
        self,
        *,
        asset_id: str,
        approval_status: str,
        rel_path: str | None,
    ) -> str | None:
        if approval_status not in VALID_APPROVAL_STATUSES:
            raise AssetRepositoryError(f"Invalid approval_status: {approval_status!r}")
        normalized = validate_relative_asset_path(rel_path, allow_none=(approval_status != "approved"))
        if approval_status == "approved" and not self._asset_file_exists(normalized):
            raise AssetRepositoryError(
                f"Cannot mark {asset_id!r} as 'approved': asset file does not exist at {normalized!r}"
            )
        return normalized

    # ------------------------------------------------------------------
    # Themes
    # ------------------------------------------------------------------
    def register_theme(
        self,
        *,
        theme_id: str,
        theme_name: str,
        description: str = "",
        style_config: dict[str, Any] | None = None,
        target_audience: str = "children_aged_4_to_12",
        minimum_age: int = 4,
        maximum_age: int = 12,
        target_duration_seconds: float = 225.0,
        maximum_duration_seconds: float = 300.0,
        narrator_voice_id: str | None = None,
        character_voice_profiles: dict[str, Any] | None = None,
        config_path: str | None = None,
        version: str = "1.0",
        upsert: bool = True,
    ) -> dict[str, Any]:
        if maximum_duration_seconds > 300.0 or target_duration_seconds <= 0 or target_duration_seconds > maximum_duration_seconds:
            raise AssetRepositoryError("Theme durations must satisfy 0 < target <= maximum <= 300 seconds.")
        if minimum_age < 1 or maximum_age < minimum_age:
            raise AssetRepositoryError("Invalid theme age range.")

        norm_cfg = validate_relative_asset_path(config_path, allow_none=True)
        now = utc_now_iso()
        with get_connection(self.db_path) as conn:
            existing = conn.execute("SELECT theme_id FROM themes WHERE theme_id = ?;", (theme_id,)).fetchone()
            if existing and not upsert:
                raise DuplicateAssetError(f"Theme {theme_id!r} already exists.")
            if existing:
                conn.execute(
                    """
                    UPDATE themes SET
                        theme_name = ?, description = ?, style_config_json = ?,
                        target_audience = ?, minimum_age = ?, maximum_age = ?,
                        target_duration_seconds = ?, maximum_duration_seconds = ?,
                        narrator_voice_id = ?, character_voice_profiles_json = ?,
                        config_path = ?, version = ?, updated_at = ?
                    WHERE theme_id = ?;
                    """,
                    (
                        theme_name,
                        description,
                        json.dumps(style_config or {}),
                        target_audience,
                        int(minimum_age),
                        int(maximum_age),
                        float(target_duration_seconds),
                        float(maximum_duration_seconds),
                        narrator_voice_id,
                        json.dumps(character_voice_profiles or {}),
                        norm_cfg,
                        str(version),
                        now,
                        theme_id,
                    ),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO themes (
                        theme_id, theme_name, description, style_config_json,
                        target_audience, minimum_age, maximum_age,
                        target_duration_seconds, maximum_duration_seconds,
                        narrator_voice_id, character_voice_profiles_json,
                        config_path, version, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        theme_id,
                        theme_name,
                        description,
                        json.dumps(style_config or {}),
                        target_audience,
                        int(minimum_age),
                        int(maximum_age),
                        float(target_duration_seconds),
                        float(maximum_duration_seconds),
                        narrator_voice_id,
                        json.dumps(character_voice_profiles or {}),
                        norm_cfg,
                        str(version),
                        now,
                        now,
                    ),
                )
        return self.get_theme(theme_id)

    def get_theme(self, theme_id: str) -> dict[str, Any]:
        with get_connection(self.db_path) as conn:
            row = conn.execute("SELECT * FROM themes WHERE theme_id = ?;", (theme_id,)).fetchone()
            if not row:
                raise KeyError(f"Unknown theme_id: {theme_id!r}")
            item = dict(row)
            item["style_config"] = json.loads(item.pop("style_config_json"))
            item["character_voice_profiles"] = json.loads(item.pop("character_voice_profiles_json"))
            return item

    def list_themes(self) -> list[dict[str, Any]]:
        with get_connection(self.db_path) as conn:
            rows = conn.execute("SELECT theme_id FROM themes ORDER BY theme_id;").fetchall()
        return [self.get_theme(r["theme_id"]) for r in rows]

    def seed_theme_from_json(self, theme_json_path: Path | str) -> dict[str, Any]:
        cfg_file = Path(theme_json_path)
        data = json.loads(cfg_file.read_text(encoding="utf-8"))
        try:
            rel_cfg = cfg_file.resolve().relative_to(self.base_root.resolve()).as_posix()
        except ValueError:
            rel_cfg = None

        aud = data.get("audience_and_duration_standards", {})
        voices = data.get("voice_standards", {})
        theme_row = self.register_theme(
            theme_id=data["theme_id"],
            theme_name=data["theme_name"],
            description=data.get("art_direction", {}).get("style", ""),
            style_config=data,
            target_audience=aud.get("target_audience", "children_aged_4_to_12"),
            minimum_age=int(aud.get("minimum_age", 4)),
            maximum_age=int(aud.get("maximum_age", 12)),
            target_duration_seconds=float(aud.get("target_duration_seconds", 225.0)),
            maximum_duration_seconds=float(aud.get("maximum_duration_seconds", 300.0)),
            narrator_voice_id=voices.get("narrator_voice_id"),
            character_voice_profiles=voices.get("character_voice_profiles", {}),
            config_path=rel_cfg,
            version=str(data.get("schema_version", "1.0")),
            upsert=True,
        )

        # Register default narrator voice profiles configured in theme.json
        for lang, vspec in (voices.get("narrator_voice_profiles") or {}).items():
            if lang in VALID_VOICE_LANGUAGES:
                self.register_voice_profile(
                    voice_profile_id=vspec["voice_profile_id"],
                    theme_id=data["theme_id"],
                    character_id=None,
                    role="narrator",
                    language=lang,
                    voice_id=vspec["voice_id"],
                    voice_personality=vspec.get("voice_personality", ""),
                    supported_emotions=vspec.get("supported_emotions", []),
                    speaking_rate=vspec.get("speaking_rate", "+0%"),
                    pitch=vspec.get("pitch", "+0Hz"),
                    volume=vspec.get("volume", "+0%"),
                    pause_duration=float(vspec.get("pause_duration", 0.65)),
                    voice_approval_status=vspec.get("voice_approval_status", "configured_default"),
                    upsert=True,
                )
        return theme_row

    # ------------------------------------------------------------------
    # Characters
    # ------------------------------------------------------------------
    def register_character(
        self,
        *,
        character_id: str,
        display_name: str,
        species: str,
        character_category: str,
        rig_type: str,
        theme_id: str,
        personality: str = "",
        asset_path: str | None = None,
        file_references: dict[str, Any] | None = None,
        width: int | None = None,
        height: int | None = None,
        supported_emotions: list[str] | None = None,
        supported_animations: list[str] | None = None,
        en_voice_profile_id: str | None = None,
        te_voice_profile_id: str | None = None,
        character_voice_profiles: dict[str, Any] | None = None,
        approval_status: str = "planned",
        checksum_sha256: str | None = None,
        source_attribution: str = "",
        licensing_info: str = "",
        tags: list[str] | None = None,
        upsert: bool = False,
    ) -> dict[str, Any]:
        if character_category not in VALID_RIG_CATEGORIES:
            raise AssetRepositoryError(f"Unsupported character_category: {character_category!r}")
        norm_path = self._assert_approved_has_file(
            asset_id=character_id,
            approval_status=approval_status,
            rel_path=asset_path,
        )
        for ref_val in (file_references or {}).values():
            if isinstance(ref_val, str):
                validate_relative_asset_path(ref_val)

        if checksum_sha256 is None and norm_path and self._asset_file_exists(norm_path):
            checksum_sha256 = compute_sha256(self.base_root / norm_path)

        now = utc_now_iso()
        with get_connection(self.db_path) as conn:
            existing = conn.execute(
                "SELECT character_id, version FROM characters WHERE character_id = ?;",
                (character_id,),
            ).fetchone()
            if existing and not upsert:
                raise DuplicateAssetError(f"Character {character_id!r} already exists.")
            if existing:
                next_ver = int(existing["version"]) + 1
                conn.execute(
                    """
                    UPDATE characters SET
                        display_name=?, species=?, character_category=?, rig_type=?, personality=?,
                        theme_id=?, asset_path=?, file_references_json=?, width=?, height=?,
                        supported_emotions_json=?, supported_animations_json=?,
                        en_voice_profile_id=?, te_voice_profile_id=?, character_voice_profiles_json=?,
                        approval_status=?, version=?, checksum_sha256=?,
                        source_attribution=?, licensing_info=?, updated_at=?
                    WHERE character_id=?;
                    """,
                    (
                        display_name, species, character_category, rig_type, personality,
                        theme_id, norm_path, json.dumps(file_references or {}), width, height,
                        json.dumps(supported_emotions or []), json.dumps(supported_animations or []),
                        en_voice_profile_id, te_voice_profile_id, json.dumps(character_voice_profiles or {}),
                        approval_status, next_ver, checksum_sha256,
                        source_attribution, licensing_info, now, character_id,
                    ),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO characters (
                        character_id, display_name, species, character_category, rig_type, personality,
                        theme_id, asset_path, file_references_json, width, height,
                        supported_emotions_json, supported_animations_json,
                        en_voice_profile_id, te_voice_profile_id, character_voice_profiles_json,
                        approval_status, version, checksum_sha256, source_attribution, licensing_info,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?);
                    """,
                    (
                        character_id, display_name, species, character_category, rig_type, personality,
                        theme_id, norm_path, json.dumps(file_references or {}), width, height,
                        json.dumps(supported_emotions or []), json.dumps(supported_animations or []),
                        en_voice_profile_id, te_voice_profile_id, json.dumps(character_voice_profiles or {}),
                        approval_status, checksum_sha256, source_attribution, licensing_info,
                        now, now,
                    ),
                )
            if tags is not None:
                self._set_tags(conn, "character", character_id, tags)
        return self.get_character(character_id)

    def _hydrate_character(self, conn: Any, row: Any) -> dict[str, Any]:
        item = dict(row)
        item["file_references"] = json.loads(item.pop("file_references_json"))
        item["supported_emotions"] = json.loads(item.pop("supported_emotions_json"))
        item["supported_animations"] = json.loads(item.pop("supported_animations_json"))
        item["character_voice_profiles"] = json.loads(item.pop("character_voice_profiles_json"))
        item["tags"] = self._get_tags(conn, "character", item["character_id"])
        item["asset_exists"] = self._asset_file_exists(item["asset_path"])
        return item

    def get_character(self, character_id: str) -> dict[str, Any]:
        with get_connection(self.db_path) as conn:
            row = conn.execute("SELECT * FROM characters WHERE character_id = ?;", (character_id,)).fetchone()
            if not row:
                raise KeyError(f"Unknown character_id: {character_id!r}")
            return self._hydrate_character(conn, row)

    def list_characters(
        self,
        *,
        theme_id: str | None = None,
        species: str | None = None,
        approval_status: str | None = None,
        ready_only: bool = False,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if theme_id:
            clauses.append("theme_id = ?")
            params.append(theme_id)
        if species:
            clauses.append("LOWER(species) = LOWER(?)")
            params.append(species)
        if ready_only:
            clauses.append("approval_status = 'approved'")
        elif approval_status:
            clauses.append("approval_status = ?")
            params.append(approval_status)

        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        with get_connection(self.db_path) as conn:
            rows = conn.execute(f"SELECT * FROM characters {where} ORDER BY character_id;", params).fetchall()
            items = [self._hydrate_character(conn, r) for r in rows]
        if ready_only:
            items = [c for c in items if c["asset_exists"]]
        return items

    def update_character_status(self, character_id: str, approval_status: str) -> dict[str, Any]:
        current = self.get_character(character_id)
        self._assert_approved_has_file(
            asset_id=character_id,
            approval_status=approval_status,
            rel_path=current["asset_path"],
        )
        with get_connection(self.db_path) as conn:
            conn.execute(
                "UPDATE characters SET approval_status = ?, version = version + 1, updated_at = ? WHERE character_id = ?;",
                (approval_status, utc_now_iso(), character_id),
            )
        return self.get_character(character_id)

    # ------------------------------------------------------------------
    # Backgrounds
    # ------------------------------------------------------------------
    def register_background(
        self,
        *,
        background_id: str,
        theme_id: str,
        location_type: str,
        display_name: str = "",
        scene_description: str = "",
        time_of_day: str = "day",
        lighting: str = "soft_natural",
        weather: str = "clear",
        width: int = 1920,
        height: int = 1080,
        ground_alignment_y: int = 950,
        placement_zones: dict[str, Any] | None = None,
        foreground_layer_path: str | None = None,
        background_layer_path: str | None = None,
        asset_path: str | None = None,
        approval_status: str = "planned",
        checksum_sha256: str | None = None,
        source_attribution: str = "",
        licensing_info: str = "",
        tags: list[str] | None = None,
        upsert: bool = False,
    ) -> dict[str, Any]:
        norm_path = self._assert_approved_has_file(
            asset_id=background_id,
            approval_status=approval_status,
            rel_path=asset_path,
        )
        fg_norm = validate_relative_asset_path(foreground_layer_path, allow_none=True)
        bg_norm = validate_relative_asset_path(background_layer_path, allow_none=True)
        if checksum_sha256 is None and norm_path and self._asset_file_exists(norm_path):
            checksum_sha256 = compute_sha256(self.base_root / norm_path)

        now = utc_now_iso()
        with get_connection(self.db_path) as conn:
            existing = conn.execute(
                "SELECT background_id, version FROM backgrounds WHERE background_id = ?;",
                (background_id,),
            ).fetchone()
            if existing and not upsert:
                raise DuplicateAssetError(f"Background {background_id!r} already exists.")
            if existing:
                conn.execute(
                    """
                    UPDATE backgrounds SET
                        theme_id=?, display_name=?, location_type=?, scene_description=?,
                        time_of_day=?, lighting=?, weather=?, width=?, height=?,
                        ground_alignment_y=?, placement_zones_json=?,
                        foreground_layer_path=?, background_layer_path=?, asset_path=?,
                        approval_status=?, version=?, checksum_sha256=?,
                        source_attribution=?, licensing_info=?, updated_at=?
                    WHERE background_id=?;
                    """,
                    (
                        theme_id, display_name or background_id, location_type, scene_description,
                        time_of_day, lighting, weather, int(width), int(height),
                        int(ground_alignment_y), json.dumps(placement_zones or {}),
                        fg_norm, bg_norm, norm_path,
                        approval_status, int(existing["version"]) + 1, checksum_sha256,
                        source_attribution, licensing_info, now, background_id,
                    ),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO backgrounds (
                        background_id, theme_id, display_name, location_type, scene_description,
                        time_of_day, lighting, weather, width, height, ground_alignment_y,
                        placement_zones_json, foreground_layer_path, background_layer_path, asset_path,
                        approval_status, version, checksum_sha256, source_attribution, licensing_info,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?);
                    """,
                    (
                        background_id, theme_id, display_name or background_id, location_type, scene_description,
                        time_of_day, lighting, weather, int(width), int(height), int(ground_alignment_y),
                        json.dumps(placement_zones or {}), fg_norm, bg_norm, norm_path,
                        approval_status, checksum_sha256, source_attribution, licensing_info, now, now,
                    ),
                )
            if tags is not None:
                self._set_tags(conn, "background", background_id, tags)
        return self.get_background(background_id)

    def _hydrate_background(self, conn: Any, row: Any) -> dict[str, Any]:
        item = dict(row)
        item["placement_zones"] = json.loads(item.pop("placement_zones_json"))
        item["tags"] = self._get_tags(conn, "background", item["background_id"])
        item["asset_exists"] = self._asset_file_exists(item["asset_path"])
        return item

    def get_background(self, background_id: str) -> dict[str, Any]:
        with get_connection(self.db_path) as conn:
            row = conn.execute("SELECT * FROM backgrounds WHERE background_id = ?;", (background_id,)).fetchone()
            if not row:
                raise KeyError(f"Unknown background_id: {background_id!r}")
            return self._hydrate_background(conn, row)

    def list_backgrounds(
        self,
        *,
        theme_id: str | None = None,
        location_type: str | None = None,
        approval_status: str | None = None,
        ready_only: bool = False,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if theme_id:
            clauses.append("theme_id = ?")
            params.append(theme_id)
        if location_type:
            clauses.append("LOWER(location_type) = LOWER(?)")
            params.append(location_type)
        if ready_only:
            clauses.append("approval_status = 'approved'")
        elif approval_status:
            clauses.append("approval_status = ?")
            params.append(approval_status)
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        with get_connection(self.db_path) as conn:
            rows = conn.execute(f"SELECT * FROM backgrounds {where} ORDER BY background_id;", params).fetchall()
            items = [self._hydrate_background(conn, r) for r in rows]
        if ready_only:
            items = [b for b in items if b["asset_exists"]]
        return items

    # ------------------------------------------------------------------
    # Props
    # ------------------------------------------------------------------
    def register_prop(
        self,
        *,
        prop_id: str,
        theme_id: str,
        display_name: str,
        category: str,
        width: int | None = None,
        height: int | None = None,
        asset_path: str | None = None,
        is_animated: bool = False,
        supported_interactions: list[str] | None = None,
        approval_status: str = "planned",
        checksum_sha256: str | None = None,
        source_attribution: str = "",
        licensing_info: str = "",
        tags: list[str] | None = None,
        upsert: bool = False,
    ) -> dict[str, Any]:
        norm_path = self._assert_approved_has_file(
            asset_id=prop_id,
            approval_status=approval_status,
            rel_path=asset_path,
        )
        if checksum_sha256 is None and norm_path and self._asset_file_exists(norm_path):
            checksum_sha256 = compute_sha256(self.base_root / norm_path)

        now = utc_now_iso()
        with get_connection(self.db_path) as conn:
            existing = conn.execute("SELECT prop_id, version FROM props WHERE prop_id = ?;", (prop_id,)).fetchone()
            if existing and not upsert:
                raise DuplicateAssetError(f"Prop {prop_id!r} already exists.")
            if existing:
                conn.execute(
                    """
                    UPDATE props SET
                        theme_id=?, display_name=?, category=?, width=?, height=?,
                        asset_path=?, is_animated=?, supported_interactions_json=?,
                        approval_status=?, version=?, checksum_sha256=?,
                        source_attribution=?, licensing_info=?, updated_at=?
                    WHERE prop_id=?;
                    """,
                    (
                        theme_id, display_name, category, width, height,
                        norm_path, 1 if is_animated else 0, json.dumps(supported_interactions or []),
                        approval_status, int(existing["version"]) + 1, checksum_sha256,
                        source_attribution, licensing_info, now, prop_id,
                    ),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO props (
                        prop_id, theme_id, display_name, category, width, height,
                        asset_path, is_animated, supported_interactions_json,
                        approval_status, version, checksum_sha256, source_attribution, licensing_info,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?);
                    """,
                    (
                        prop_id, theme_id, display_name, category, width, height,
                        norm_path, 1 if is_animated else 0, json.dumps(supported_interactions or []),
                        approval_status, checksum_sha256, source_attribution, licensing_info, now, now,
                    ),
                )
            if tags is not None:
                self._set_tags(conn, "prop", prop_id, tags)
        return self.get_prop(prop_id)

    def _hydrate_prop(self, conn: Any, row: Any) -> dict[str, Any]:
        item = dict(row)
        item["is_animated"] = bool(item["is_animated"])
        item["supported_interactions"] = json.loads(item.pop("supported_interactions_json"))
        item["tags"] = self._get_tags(conn, "prop", item["prop_id"])
        item["asset_exists"] = self._asset_file_exists(item["asset_path"])
        return item

    def get_prop(self, prop_id: str) -> dict[str, Any]:
        with get_connection(self.db_path) as conn:
            row = conn.execute("SELECT * FROM props WHERE prop_id = ?;", (prop_id,)).fetchone()
            if not row:
                raise KeyError(f"Unknown prop_id: {prop_id!r}")
            return self._hydrate_prop(conn, row)

    def list_props(
        self,
        *,
        theme_id: str | None = None,
        approval_status: str | None = None,
        ready_only: bool = False,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if theme_id:
            clauses.append("theme_id = ?")
            params.append(theme_id)
        if ready_only:
            clauses.append("approval_status = 'approved'")
        elif approval_status:
            clauses.append("approval_status = ?")
            params.append(approval_status)
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        with get_connection(self.db_path) as conn:
            rows = conn.execute(f"SELECT * FROM props {where} ORDER BY prop_id;", params).fetchall()
            items = [self._hydrate_prop(conn, r) for r in rows]
        if ready_only:
            items = [p for p in items if p["asset_exists"]]
        return items

    # ------------------------------------------------------------------
    # Audio & Voice Profiles
    # ------------------------------------------------------------------
    def register_voice_profile(
        self,
        *,
        voice_profile_id: str,
        theme_id: str,
        role: str,
        language: str,
        voice_id: str,
        character_id: str | None = None,
        voice_personality: str = "",
        supported_emotions: list[str] | None = None,
        speaking_rate: str = "+0%",
        pitch: str = "+0Hz",
        volume: str = "+0%",
        pause_duration: float = 0.5,
        preview_audio_path: str | None = None,
        voice_approval_status: str = "configured_default",
        upsert: bool = True,
    ) -> dict[str, Any]:
        if role not in VALID_VOICE_ROLES:
            raise AssetRepositoryError(f"Invalid voice role: {role!r}")
        if language not in VALID_VOICE_LANGUAGES:
            raise AssetRepositoryError(f"Invalid voice language: {language!r}")
        if pause_duration < 0 or pause_duration > 5.0:
            raise AssetRepositoryError("pause_duration must be within [0.0, 5.0] seconds.")
        norm_preview = validate_relative_asset_path(preview_audio_path, allow_none=True)

        now = utc_now_iso()
        with get_connection(self.db_path) as conn:
            existing = conn.execute(
                "SELECT voice_profile_id, version FROM voice_profiles WHERE voice_profile_id = ?;",
                (voice_profile_id,),
            ).fetchone()
            if existing and not upsert:
                raise DuplicateAssetError(f"Voice profile {voice_profile_id!r} already exists.")
            if existing:
                conn.execute(
                    """
                    UPDATE voice_profiles SET
                        theme_id=?, character_id=?, role=?, language=?, voice_id=?,
                        voice_personality=?, supported_emotions_json=?,
                        speaking_rate=?, pitch=?, volume=?, pause_duration=?,
                        preview_audio_path=?, voice_approval_status=?,
                        version=?, updated_at=?
                    WHERE voice_profile_id=?;
                    """,
                    (
                        theme_id, character_id, role, language, voice_id,
                        voice_personality, json.dumps(supported_emotions or []),
                        speaking_rate, pitch, volume, float(pause_duration),
                        norm_preview, voice_approval_status,
                        int(existing["version"]) + 1, now, voice_profile_id,
                    ),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO voice_profiles (
                        voice_profile_id, theme_id, character_id, role, language, voice_id,
                        voice_personality, supported_emotions_json,
                        speaking_rate, pitch, volume, pause_duration,
                        preview_audio_path, voice_approval_status, version, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?);
                    """,
                    (
                        voice_profile_id, theme_id, character_id, role, language, voice_id,
                        voice_personality, json.dumps(supported_emotions or []),
                        speaking_rate, pitch, volume, float(pause_duration),
                        norm_preview, voice_approval_status, now, now,
                    ),
                )
        return self.get_voice_profile(voice_profile_id)

    def get_voice_profile(self, voice_profile_id: str) -> dict[str, Any]:
        with get_connection(self.db_path) as conn:
            row = conn.execute(
                "SELECT * FROM voice_profiles WHERE voice_profile_id = ?;",
                (voice_profile_id,),
            ).fetchone()
            if not row:
                raise KeyError(f"Unknown voice_profile_id: {voice_profile_id!r}")
            item = dict(row)
            item["supported_emotions"] = json.loads(item.pop("supported_emotions_json"))
            return item

    def list_voice_profiles(
        self,
        *,
        theme_id: str | None = None,
        language: str | None = None,
        role: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if theme_id:
            clauses.append("theme_id = ?")
            params.append(theme_id)
        if language:
            clauses.append("language = ?")
            params.append(language)
        if role:
            clauses.append("role = ?")
            params.append(role)
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        with get_connection(self.db_path) as conn:
            rows = conn.execute(f"SELECT voice_profile_id FROM voice_profiles {where} ORDER BY voice_profile_id;", params).fetchall()
        return [self.get_voice_profile(r["voice_profile_id"]) for r in rows]

    def register_music_track(
        self,
        *,
        track_id: str,
        theme_id: str,
        display_name: str,
        mood: str,
        duration_seconds: float | None = None,
        asset_path: str | None = None,
        loopable: bool = True,
        approval_status: str = "planned",
        source_attribution: str = "",
        licensing_info: str = "",
        tags: list[str] | None = None,
        upsert: bool = False,
    ) -> dict[str, Any]:
        norm_path = self._assert_approved_has_file(
            asset_id=track_id,
            approval_status=approval_status,
            rel_path=asset_path,
        )
        now = utc_now_iso()
        with get_connection(self.db_path) as conn:
            existing = conn.execute("SELECT track_id, version FROM music_tracks WHERE track_id = ?;", (track_id,)).fetchone()
            if existing and not upsert:
                raise DuplicateAssetError(f"Music track {track_id!r} already exists.")
            if existing:
                conn.execute(
                    """
                    UPDATE music_tracks SET
                        theme_id=?, display_name=?, mood=?, duration_seconds=?, asset_path=?,
                        loopable=?, approval_status=?, version=?, source_attribution=?,
                        licensing_info=?, updated_at=?
                    WHERE track_id=?;
                    """,
                    (
                        theme_id, display_name, mood, duration_seconds, norm_path,
                        1 if loopable else 0, approval_status, int(existing["version"]) + 1,
                        source_attribution, licensing_info, now, track_id,
                    ),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO music_tracks (
                        track_id, theme_id, display_name, mood, duration_seconds, asset_path,
                        loopable, approval_status, version, source_attribution, licensing_info,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?);
                    """,
                    (
                        track_id, theme_id, display_name, mood, duration_seconds, norm_path,
                        1 if loopable else 0, approval_status, source_attribution, licensing_info, now, now,
                    ),
                )
            if tags is not None:
                self._set_tags(conn, "music", track_id, tags)
        with get_connection(self.db_path) as conn:
            return dict(conn.execute("SELECT * FROM music_tracks WHERE track_id = ?;", (track_id,)).fetchone())

    def register_sound_effect(
        self,
        *,
        sfx_id: str,
        theme_id: str,
        display_name: str,
        category: str,
        duration_seconds: float | None = None,
        asset_path: str | None = None,
        approval_status: str = "planned",
        source_attribution: str = "",
        licensing_info: str = "",
        tags: list[str] | None = None,
        upsert: bool = False,
    ) -> dict[str, Any]:
        norm_path = self._assert_approved_has_file(
            asset_id=sfx_id,
            approval_status=approval_status,
            rel_path=asset_path,
        )
        now = utc_now_iso()
        with get_connection(self.db_path) as conn:
            existing = conn.execute("SELECT sfx_id, version FROM sound_effects WHERE sfx_id = ?;", (sfx_id,)).fetchone()
            if existing and not upsert:
                raise DuplicateAssetError(f"Sound effect {sfx_id!r} already exists.")
            if existing:
                conn.execute(
                    """
                    UPDATE sound_effects SET
                        theme_id=?, display_name=?, category=?, duration_seconds=?, asset_path=?,
                        approval_status=?, version=?, source_attribution=?, licensing_info=?, updated_at=?
                    WHERE sfx_id=?;
                    """,
                    (
                        theme_id, display_name, category, duration_seconds, norm_path,
                        approval_status, int(existing["version"]) + 1, source_attribution, licensing_info, now, sfx_id,
                    ),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO sound_effects (
                        sfx_id, theme_id, display_name, category, duration_seconds, asset_path,
                        approval_status, version, source_attribution, licensing_info, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?);
                    """,
                    (
                        sfx_id, theme_id, display_name, category, duration_seconds, norm_path,
                        approval_status, source_attribution, licensing_info, now, now,
                    ),
                )
            if tags is not None:
                self._set_tags(conn, "sound_effect", sfx_id, tags)
        with get_connection(self.db_path) as conn:
            return dict(conn.execute("SELECT * FROM sound_effects WHERE sfx_id = ?;", (sfx_id,)).fetchone())

    # ------------------------------------------------------------------
    # Cross-Asset Search, Reference Validation & Stats
    # ------------------------------------------------------------------
    def search_assets(
        self,
        *,
        query: str | None = None,
        tag: str | None = None,
        species: str | None = None,
        location_type: str | None = None,
        theme_id: str | None = None,
        approval_status: str | None = None,
        ready_only: bool = False,
    ) -> dict[str, list[dict[str, Any]]]:
        q_norm = query.strip().casefold() if query else None
        tag_norm = tag.strip().lower() if tag else None

        chars = self.list_characters(
            theme_id=theme_id,
            species=species,
            approval_status=approval_status,
            ready_only=ready_only,
        )
        bgs = self.list_backgrounds(
            theme_id=theme_id,
            location_type=location_type,
            approval_status=approval_status,
            ready_only=ready_only,
        ) if not species else []
        props = self.list_props(
            theme_id=theme_id,
            approval_status=approval_status,
            ready_only=ready_only,
        ) if (not species and not location_type) else []

        def _matches(item: dict[str, Any], name_keys: tuple[str, ...]) -> bool:
            if tag_norm and tag_norm not in item.get("tags", []):
                return False
            if q_norm:
                hay = " ".join(str(item.get(k, "")) for k in name_keys).casefold()
                if q_norm not in hay and not any(q_norm in t for t in item.get("tags", [])):
                    return False
            return True

        return {
            "characters": [c for c in chars if _matches(c, ("character_id", "display_name", "species", "personality"))],
            "backgrounds": [b for b in bgs if _matches(b, ("background_id", "display_name", "location_type", "scene_description"))],
            "props": [p for p in props if _matches(p, ("prop_id", "display_name", "category"))],
        }

    def validate_asset_references(self, *, theme_id: str | None = None) -> dict[str, Any]:
        """Verify relative path safety and disk existence across registered asset tables."""
        issues: list[dict[str, str]] = []
        counts = {"approved_ready": 0, "planned_uncreated": 0, "invalid_or_missing": 0}

        table_queries = [
            ("character", "characters", "character_id"),
            ("background", "backgrounds", "background_id"),
            ("prop", "props", "prop_id"),
            ("music", "music_tracks", "track_id"),
            ("sound_effect", "sound_effects", "sfx_id"),
        ]
        with get_connection(self.db_path) as conn:
            for asset_type, table, id_col in table_queries:
                sql = f"SELECT {id_col} AS id, asset_path, approval_status FROM {table}"
                params: list[Any] = []
                if theme_id:
                    sql += " WHERE theme_id = ?"
                    params.append(theme_id)
                for row in conn.execute(sql, params).fetchall():
                    status = row["approval_status"]
                    rel = row["asset_path"]
                    exists = self._asset_file_exists(rel)
                    if status == "planned" and not rel:
                        counts["planned_uncreated"] += 1
                    elif status == "approved" and exists:
                        counts["approved_ready"] += 1
                    elif rel and not exists:
                        counts["invalid_or_missing"] += 1
                        issues.append(
                            {
                                "asset_type": asset_type,
                                "asset_id": row["id"],
                                "approval_status": status,
                                "asset_path": str(rel),
                                "issue": "Referenced asset file missing on disk",
                            }
                        )
                    else:
                        counts["planned_uncreated"] += 1

        return {
            "valid": len(issues) == 0,
            "summary": counts,
            "issues": issues,
        }

    def get_database_stats(self) -> dict[str, Any]:
        """Return exact row counts for every table plus asset readiness totals."""
        table_counts: dict[str, int] = {}
        with get_connection(self.db_path) as conn:
            for tbl in EXPECTED_TABLES:
                row = conn.execute(f"SELECT COUNT(*) AS cnt FROM {tbl};").fetchone()
                table_counts[tbl] = int(row["cnt"])
        return {
            "db_path": str(self.db_path),
            "table_counts": table_counts,
            "asset_validation": self.validate_asset_references(),
        }
