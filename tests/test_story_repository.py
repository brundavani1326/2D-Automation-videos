"""Unit tests for StoryRepository duplicate detection, duration caps, and 10 Panchatantra concepts."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from storytoon.asset_repository import AssetRepository
from storytoon.story_repository import (
    INITIAL_PANCHATANTRA_CONCEPTS,
    DuplicateStoryError,
    StoryRepository,
    StoryRepositoryError,
)


class StoryRepositoryTests(unittest.TestCase):
    def _setup_repos(self, tmp_path: Path) -> tuple[AssetRepository, StoryRepository]:
        db_path = tmp_path / "stories.db"
        arepo = AssetRepository(db_path=db_path, base_root=tmp_path)
        arepo.init_db()
        arepo.register_theme(
            theme_id="panchatantra_enchanted_forest_v1",
            theme_name="Panchatantra Forest",
            narrator_voice_id="panchatantra_narrator_en_v1",
        )
        return arepo, StoryRepository(db_path=db_path)

    def test_seeds_ten_original_concepts_within_duration_and_age_standards(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, srepo = self._setup_repos(Path(tmp))
            concepts = srepo.seed_initial_concepts()
            self.assertEqual(len(concepts), 10)
            self.assertEqual(len(INITIAL_PANCHATANTRA_CONCEPTS), 10)
            for st in concepts:
                self.assertEqual(st["origin_type"], "original_panchatantra_inspired_draft")
                self.assertEqual(st["review_status"], "concept_draft")
                self.assertEqual(st["original_script"], "")
                self.assertEqual(st["minimum_age"], 4)
                self.assertEqual(st["maximum_age"], 12)
                self.assertGreaterEqual(st["estimated_duration_seconds"], 180.0)
                self.assertLessEqual(st["estimated_duration_seconds"], 270.0)
                self.assertLessEqual(st["maximum_duration_seconds"], 300.0)

    def test_detects_duplicate_titles_checksums_and_rejects_over_300s_stories(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, srepo = self._setup_repos(Path(tmp))
            srepo.register_story(
                story_id="s1",
                title="The Wise River Pebble",
                moral="Kindness echoes.",
                theme_id="panchatantra_enchanted_forest_v1",
                original_script="Once upon a sunny morning in the forest, Gaja helped a sparrow.",
                estimated_duration_seconds=210.0,
            )

            # Normalized title collision even with punctuation/case differences
            with self.assertRaises(DuplicateStoryError):
                srepo.register_story(
                    story_id="s2",
                    title="  the wise   river pebble! ",
                    moral="Different moral",
                    theme_id="panchatantra_enchanted_forest_v1",
                )

            # Script checksum collision with whitespace differences
            with self.assertRaises(DuplicateStoryError):
                srepo.register_story(
                    story_id="s3",
                    title="Totally Different Title",
                    moral="Different moral",
                    theme_id="panchatantra_enchanted_forest_v1",
                    original_script="Once upon a sunny morning   in the forest, Gaja helped a sparrow.",
                )

            # Duration exceeding 300 seconds rejected
            with self.assertRaises(StoryRepositoryError):
                srepo.register_story(
                    story_id="s4",
                    title="Too Long Story",
                    moral="Conciseness matters.",
                    theme_id="panchatantra_enchanted_forest_v1",
                    estimated_duration_seconds=315.0,
                )


if __name__ == "__main__":
    unittest.main()
