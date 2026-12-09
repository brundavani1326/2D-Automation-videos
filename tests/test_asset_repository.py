"""Unit tests for reusable StoryToon SQLite AssetRepository operations."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from storytoon.asset_repository import (
    AssetRepository,
    AssetRepositoryError,
    DuplicateAssetError,
)


class AssetRepositoryTests(unittest.TestCase):
    def _setup_repo(self, tmp_path: Path) -> AssetRepository:
        repo = AssetRepository(db_path=tmp_path / "repo.db", base_root=tmp_path)
        repo.init_db()
        repo.register_theme(
            theme_id="panchatantra_enchanted_forest_v1",
            theme_name="Panchatantra Forest",
            narrator_voice_id="narr_en",
        )
        return repo

    def test_registers_searches_and_filters_assets_by_species_tag_location_and_status(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            repo = self._setup_repo(tmp_path)

            # Create real dummy SVG files inside tmp base_root for approved assets
            char_svg = tmp_path / "assets" / "themes" / "panchatantra" / "characters" / "lola_fox.svg"
            char_svg.parent.mkdir(parents=True, exist_ok=True)
            char_svg.write_text("<svg xmlns='http://www.w3.org/2000/svg' width='400' height='600'></svg>", encoding="utf-8")

            bg_svg = tmp_path / "assets" / "themes" / "panchatantra" / "backgrounds" / "banyan_grove.svg"
            bg_svg.parent.mkdir(parents=True, exist_ok=True)
            bg_svg.write_text("<svg xmlns='http://www.w3.org/2000/svg' width='1920' height='1080'></svg>", encoding="utf-8")

            repo.register_character(
                character_id="lola_fox",
                display_name="Lola the Fox",
                species="Indian Fox",
                character_category="quadruped",
                rig_type="quadruped_svg",
                theme_id="panchatantra_enchanted_forest_v1",
                asset_path="assets/themes/panchatantra/characters/lola_fox.svg",
                approval_status="approved",
                tags=["clever", "forest", "hero"],
            )
            repo.register_character(
                character_id="gaja_elephant",
                display_name="Gaja the Elephant",
                species="Indian Elephant",
                character_category="quadruped",
                rig_type="quadruped_with_trunk_svg",
                theme_id="panchatantra_enchanted_forest_v1",
                asset_path=None,
                approval_status="planned",
                tags=["kind", "forest"],
            )
            repo.register_background(
                background_id="banyan_grove",
                theme_id="panchatantra_enchanted_forest_v1",
                location_type="forest_grove",
                display_name="Ancient Banyan Grove",
                asset_path="assets/themes/panchatantra/backgrounds/banyan_grove.svg",
                approval_status="approved",
                tags=["forest", "daylight"],
            )
            repo.register_prop(
                prop_id="golden_seed",
                theme_id="panchatantra_enchanted_forest_v1",
                display_name="Golden Seed",
                category="magical_item",
                approval_status="planned",
                tags=["seed", "patient"],
            )

            # Ready-only excludes 'planned' assets
            ready_chars = repo.list_characters(ready_only=True)
            self.assertEqual([c["character_id"] for c in ready_chars], ["lola_fox"])

            # Tag, query, species, and location searches
            by_tag = repo.search_assets(tag="forest")
            self.assertEqual(len(by_tag["characters"]), 2)
            self.assertEqual(len(by_tag["backgrounds"]), 1)

            by_species = repo.search_assets(species="Indian Elephant")
            self.assertEqual([c["character_id"] for c in by_species["characters"]], ["gaja_elephant"])

            by_loc = repo.search_assets(location_type="forest_grove")
            self.assertEqual([b["background_id"] for b in by_loc["backgrounds"]], ["banyan_grove"])

            # Safe status version bump
            updated = repo.update_character_status("lola_fox", "pending_review")
            self.assertEqual(updated["version"], 2)
            self.assertEqual(repo.list_characters(ready_only=True), [])

            # Duplicate character ID blocked without upsert=True
            with self.assertRaises(DuplicateAssetError):
                repo.register_character(
                    character_id="lola_fox",
                    display_name="Dup",
                    species="Fox",
                    character_category="quadruped",
                    rig_type="svg",
                    theme_id="panchatantra_enchanted_forest_v1",
                )

    def test_blocks_approving_missing_assets_and_detects_deleted_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            repo = self._setup_repo(tmp_path)

            # Approving nonexistent file fails immediately
            with self.assertRaises(AssetRepositoryError):
                repo.register_character(
                    character_id="phantom_bird",
                    display_name="Phantom",
                    species="Sparrow",
                    character_category="bird",
                    rig_type="bird_svg",
                    theme_id="panchatantra_enchanted_forest_v1",
                    asset_path="assets/themes/panchatantra/characters/missing.svg",
                    approval_status="approved",
                )

            # If a previously approved file is removed from disk, validate_asset_references catches it and ready_only excludes it
            prop_svg = tmp_path / "assets" / "themes" / "panchatantra" / "props" / "pot.svg"
            prop_svg.parent.mkdir(parents=True, exist_ok=True)
            prop_svg.write_text("<svg xmlns='http://www.w3.org/2000/svg'></svg>", encoding="utf-8")
            repo.register_prop(
                prop_id="clay_pot",
                theme_id="panchatantra_enchanted_forest_v1",
                display_name="Clay Pot",
                category="vessel",
                asset_path="assets/themes/panchatantra/props/pot.svg",
                approval_status="approved",
            )
            self.assertEqual(len(repo.list_props(ready_only=True)), 1)
            prop_svg.unlink()
            self.assertEqual(repo.list_props(ready_only=True), [])
            val = repo.validate_asset_references()
            self.assertFalse(val["valid"])
            self.assertEqual(val["summary"]["invalid_or_missing"], 1)


if __name__ == "__main__":
    unittest.main()
