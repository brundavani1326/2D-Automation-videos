"""Original Panchatantra-inspired story concept & metadata repository."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from pathlib import Path
from typing import Any

from storytoon.asset_database import DEFAULT_DB_PATH, get_connection, utc_now_iso

INITIAL_PANCHATANTRA_CONCEPTS: tuple[dict[str, Any], ...] = (
    {
        "story_id": "panchatantra_001_elephant_strength",
        "title": "The Elephant Who Forgot His Strength",
        "moral": "True strength comes from kindness.",
        "estimated_duration_seconds": 225.0,
        "required_characters": ["gaja_elephant", "chiku_squirrel", "tara_sparrow"],
        "required_environments": ["banyan_grove", "forest_riverbank"],
        "required_props": ["fallen_branch", "water_gourd"],
    },
    {
        "story_id": "panchatantra_002_fox_golden_seed",
        "title": "The Fox and the Golden Seed",
        "moral": "Patience is more valuable than greed.",
        "estimated_duration_seconds": 215.0,
        "required_characters": ["lola_fox", "koko_monkey", "baba_tortoise"],
        "required_environments": ["banyan_grove", "sunlit_meadow"],
        "required_props": ["golden_seed", "clay_pot", "wooden_trowel"],
    },
    {
        "story_id": "panchatantra_003_monkey_moon",
        "title": "The Monkey Who Borrowed the Moon",
        "moral": "Appreciate what you already have.",
        "estimated_duration_seconds": 220.0,
        "required_characters": ["koko_monkey", "gaja_elephant", "baba_tortoise"],
        "required_environments": ["lotus_pond_twilight", "banyan_grove"],
        "required_props": ["clay_pot", "lotus_leaf_bowl", "lantern_firefly_jar"],
    },
    {
        "story_id": "panchatantra_004_sparrow_bridge",
        "title": "The Sparrow's Secret Bridge",
        "moral": "Small efforts can make a big difference.",
        "estimated_duration_seconds": 210.0,
        "required_characters": ["tara_sparrow", "chiku_squirrel", "baba_tortoise"],
        "required_environments": ["forest_riverbank", "bamboo_path"],
        "required_props": ["twigs_bundle", "woven_leaf_mat"],
    },
    {
        "story_id": "panchatantra_005_lion_roar",
        "title": "The Lion Without a Roar",
        "moral": "Respect is earned, not demanded.",
        "estimated_duration_seconds": 240.0,
        "required_characters": ["simha_lion", "tara_sparrow", "gaja_elephant"],
        "required_environments": ["banyan_grove", "rocky_den_clearing"],
        "required_props": ["honey_jar", "flower_garland"],
    },
    {
        "story_id": "panchatantra_006_tortoise_river",
        "title": "The Tortoise and the Magical River",
        "moral": "Think carefully before making decisions.",
        "estimated_duration_seconds": 230.0,
        "required_characters": ["baba_tortoise", "lola_fox", "tara_sparrow"],
        "required_environments": ["forest_riverbank", "lotus_pond_twilight"],
        "required_props": ["smooth_pebble", "banana_leaf_raft"],
    },
    {
        "story_id": "panchatantra_007_peacock_crown",
        "title": "The Peacock's Invisible Crown",
        "moral": "Character is more important than appearance.",
        "estimated_duration_seconds": 215.0,
        "required_characters": ["neel_peacock", "chiku_squirrel", "maya_deer"],
        "required_environments": ["sunlit_meadow", "banyan_grove"],
        "required_props": ["peacock_feather", "flower_garland"],
    },
    {
        "story_id": "panchatantra_008_rabbit_mountain",
        "title": "The Rabbit and the Sleeping Mountain",
        "moral": "Intelligence can overcome fear.",
        "estimated_duration_seconds": 235.0,
        "required_characters": ["bunny_rabbit", "simha_lion", "baba_tortoise"],
        "required_environments": ["rocky_den_clearing", "bamboo_path"],
        "required_props": ["hollow_drum_log", "echo_stone"],
    },
    {
        "story_id": "panchatantra_009_crow_promise",
        "title": "The Crow's Forgotten Promise",
        "moral": "Always keep your promises.",
        "estimated_duration_seconds": 210.0,
        "required_characters": ["kaka_crow", "tara_sparrow", "lola_fox"],
        "required_environments": ["banyan_grove", "sunlit_meadow"],
        "required_props": ["ripe_mango", "braided_cord"],
    },
    {
        "story_id": "panchatantra_010_deer_forest",
        "title": "The Deer and the Whispering Forest",
        "moral": "Listen before you judge.",
        "estimated_duration_seconds": 245.0,
        "required_characters": ["maya_deer", "gaja_elephant", "koko_monkey"],
        "required_environments": ["bamboo_path", "forest_riverbank"],
        "required_props": ["wind_chime_reed", "lantern_firefly_jar"],
    },
)


class StoryRepositoryError(ValueError):
    """Raised when story validation or duplicate checks fail."""


class DuplicateStoryError(StoryRepositoryError):
    """Raised when a duplicate title or script checksum is detected."""

    def __init__(
        self,
        message: str,
        *,
        existing_story_id: str | None = None,
        conflict_field: str | None = None,
        existing_title: str | None = None,
    ) -> None:
        super().__init__(message)
        self.existing_story_id = existing_story_id
        self.conflict_field = conflict_field
        self.existing_title = existing_title


def normalize_title(title: str) -> str:
    """Normalize a Unicode story title (English/Telugu) for deterministic duplicate checks."""
    text = unicodedata.normalize("NFKC", str(title or "")).strip().casefold()
    kept_chars: list[str] = []
    for ch in text:
        cat = unicodedata.category(ch)
        if cat[0] in ("L", "M", "N"):
            kept_chars.append(ch)
        else:
            kept_chars.append(" ")
    return " ".join("".join(kept_chars).split())


def compute_script_checksum(script_text: str) -> str | None:
    """Hash non-empty normalized script text using SHA-256."""
    cleaned = " ".join(script_text.strip().split())
    if not cleaned:
        return None
    return hashlib.sha256(cleaned.encode("utf-8")).hexdigest()


class StoryRepository:
    """Manage Panchatantra-inspired stories, duration constraints, and review status."""

    def __init__(self, db_path: Path | str = DEFAULT_DB_PATH) -> None:
        self.db_path = Path(db_path)

    def register_story(
        self,
        *,
        story_id: str,
        title: str,
        moral: str,
        theme_id: str,
        origin_type: str = "original_panchatantra_inspired_draft",
        original_script: str = "",
        language: str = "en",
        genre: str = "moral_fable",
        target_audience: str = "children_aged_4_to_12",
        minimum_age: int = 4,
        maximum_age: int = 12,
        target_duration_seconds: float = 225.0,
        maximum_duration_seconds: float = 300.0,
        estimated_duration_seconds: float | None = None,
        actual_duration_seconds: float | None = None,
        narrator_voice_id: str | None = None,
        character_voice_profiles: dict[str, Any] | None = None,
        required_characters: list[str] | None = None,
        required_environments: list[str] | None = None,
        required_props: list[str] | None = None,
        review_status: str = "concept_draft",
        upsert: bool = False,
    ) -> dict[str, Any]:
        norm_title = normalize_title(title)
        if not norm_title:
            raise StoryRepositoryError("Story title cannot be empty.")
        if maximum_duration_seconds > 300.0 or target_duration_seconds <= 0 or target_duration_seconds > maximum_duration_seconds:
            raise StoryRepositoryError("Durations must satisfy 0 < target_duration_seconds <= maximum_duration_seconds <= 300.")
        if estimated_duration_seconds is not None and (estimated_duration_seconds <= 0 or estimated_duration_seconds > maximum_duration_seconds):
            raise StoryRepositoryError(
                f"estimated_duration_seconds ({estimated_duration_seconds}) exceeds maximum {maximum_duration_seconds}s"
            )
        if actual_duration_seconds is not None and (actual_duration_seconds <= 0 or actual_duration_seconds > maximum_duration_seconds):
            raise StoryRepositoryError(
                f"actual_duration_seconds ({actual_duration_seconds}) exceeds maximum {maximum_duration_seconds}s"
            )
        if minimum_age < 1 or maximum_age < minimum_age:
            raise StoryRepositoryError("Invalid age bounds.")

        script_checksum = compute_script_checksum(original_script)
        now = utc_now_iso()

        with get_connection(self.db_path) as conn:
            dup_title = conn.execute(
                "SELECT story_id, title FROM stories WHERE normalized_title = ? AND story_id != ?;",
                (norm_title, story_id),
            ).fetchone()
            if dup_title:
                raise DuplicateStoryError(
                    f"Duplicate story title detected (matches existing {dup_title['story_id']!r}).",
                    existing_story_id=dup_title["story_id"],
                    conflict_field="title",
                    existing_title=dup_title["title"],
                )

            if script_checksum:
                dup_script = conn.execute(
                    "SELECT story_id, title FROM stories WHERE script_checksum_sha256 = ? AND story_id != ?;",
                    (script_checksum, story_id),
                ).fetchone()
                if dup_script:
                    raise DuplicateStoryError(
                        f"Duplicate script content detected (matches existing {dup_script['story_id']!r}).",
                        existing_story_id=dup_script["story_id"],
                        conflict_field="script",
                        existing_title=dup_script["title"],
                    )

            existing = conn.execute(
                "SELECT story_id, title, story_version FROM stories WHERE story_id = ?;",
                (story_id,),
            ).fetchone()
            if existing and not upsert:
                raise DuplicateStoryError(
                    f"Story {story_id!r} already exists.",
                    existing_story_id=existing["story_id"],
                    conflict_field="story_id",
                    existing_title=existing["title"],
                )

            if existing:
                next_ver = int(existing["story_version"]) + 1
                conn.execute(
                    """
                    UPDATE stories SET
                        title=?, normalized_title=?, origin_type=?, original_script=?, script_checksum_sha256=?,
                        language=?, moral=?, genre=?, target_audience=?, minimum_age=?, maximum_age=?,
                        theme_id=?, target_duration_seconds=?, maximum_duration_seconds=?,
                        estimated_duration_seconds=?, actual_duration_seconds=?,
                        narrator_voice_id=?, character_voice_profiles_json=?,
                        required_characters_json=?, required_environments_json=?, required_props_json=?,
                        story_version=?, review_status=?, updated_at=?
                    WHERE story_id=?;
                    """,
                    (
                        title, norm_title, origin_type, original_script, script_checksum,
                        language, moral, genre, target_audience, int(minimum_age), int(maximum_age),
                        theme_id, float(target_duration_seconds), float(maximum_duration_seconds),
                        estimated_duration_seconds, actual_duration_seconds,
                        narrator_voice_id, json.dumps(character_voice_profiles or {}),
                        json.dumps(required_characters or []), json.dumps(required_environments or []), json.dumps(required_props or []),
                        next_ver, review_status, now, story_id,
                    ),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO stories (
                        story_id, title, normalized_title, origin_type, original_script, script_checksum_sha256,
                        language, moral, genre, target_audience, minimum_age, maximum_age,
                        theme_id, target_duration_seconds, maximum_duration_seconds,
                        estimated_duration_seconds, actual_duration_seconds,
                        narrator_voice_id, character_voice_profiles_json,
                        required_characters_json, required_environments_json, required_props_json,
                        story_version, review_status, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?);
                    """,
                    (
                        story_id, title, norm_title, origin_type, original_script, script_checksum,
                        language, moral, genre, target_audience, int(minimum_age), int(maximum_age),
                        theme_id, float(target_duration_seconds), float(maximum_duration_seconds),
                        estimated_duration_seconds, actual_duration_seconds,
                        narrator_voice_id, json.dumps(character_voice_profiles or {}),
                        json.dumps(required_characters or []), json.dumps(required_environments or []), json.dumps(required_props or []),
                        review_status, now, now,
                    ),
                )
        return self.get_story(story_id)

    def _hydrate(self, row: Any) -> dict[str, Any]:
        item = dict(row)
        item["character_voice_profiles"] = json.loads(item.pop("character_voice_profiles_json"))
        item["required_characters"] = json.loads(item.pop("required_characters_json"))
        item["required_environments"] = json.loads(item.pop("required_environments_json"))
        item["required_props"] = json.loads(item.pop("required_props_json"))
        return item

    def get_story(self, story_id: str) -> dict[str, Any]:
        with get_connection(self.db_path) as conn:
            row = conn.execute("SELECT * FROM stories WHERE story_id = ?;", (story_id,)).fetchone()
            if not row:
                raise KeyError(f"Unknown story_id: {story_id!r}")
            return self._hydrate(row)

    def list_stories(
        self,
        *,
        theme_id: str | None = None,
        review_status: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if theme_id:
            clauses.append("theme_id = ?")
            params.append(theme_id)
        if review_status:
            clauses.append("review_status = ?")
            params.append(review_status)
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        with get_connection(self.db_path) as conn:
            rows = conn.execute(f"SELECT * FROM stories {where} ORDER BY story_id;", params).fetchall()
        return [self._hydrate(r) for r in rows]

    def seed_initial_concepts(
        self,
        *,
        theme_id: str = "panchatantra_enchanted_forest_v1",
        narrator_voice_id: str = "panchatantra_narrator_en_v1",
        upsert: bool = True,
    ) -> list[dict[str, Any]]:
        """Register the 10 original Panchatantra-inspired draft concepts (without full scripts)."""
        seeded: list[dict[str, Any]] = []
        for spec in INITIAL_PANCHATANTRA_CONCEPTS:
            row = self.register_story(
                story_id=spec["story_id"],
                title=spec["title"],
                moral=spec["moral"],
                theme_id=theme_id,
                origin_type="original_panchatantra_inspired_draft",
                original_script="",
                language="en",
                genre="moral_fable",
                target_audience="children_aged_4_to_12",
                minimum_age=4,
                maximum_age=12,
                target_duration_seconds=225.0,
                maximum_duration_seconds=300.0,
                estimated_duration_seconds=spec["estimated_duration_seconds"],
                narrator_voice_id=narrator_voice_id,
                required_characters=spec["required_characters"],
                required_environments=spec["required_environments"],
                required_props=spec["required_props"],
                review_status="concept_draft",
                upsert=upsert,
            )
            seeded.append(row)
        return seeded
