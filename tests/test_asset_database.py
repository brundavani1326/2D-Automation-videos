"""Unit tests for StoryToon centralized SQLite database schema and safety constraints."""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from storytoon.asset_database import (
    EXPECTED_TABLES,
    DatabasePathError,
    check_foreign_keys_enabled,
    get_connection,
    initialize_database,
    validate_relative_asset_path,
)


class AssetDatabaseTests(unittest.TestCase):
    def test_idempotent_initialization_creates_all_sixteen_tables_with_foreign_keys(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "test_storytoon.db"
            first = initialize_database(db_path)
            second = initialize_database(db_path)
            self.assertEqual(first["tables"], second["tables"])
            self.assertEqual(set(EXPECTED_TABLES), set(first["tables"]))
            self.assertEqual(len(first["tables"]), 16)
            self.assertTrue(check_foreign_keys_enabled(db_path))

    def test_enforces_foreign_key_unique_and_duration_constraints(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "fk_test.db"
            initialize_database(db_path)

            with get_connection(db_path) as conn:
                # Foreign key rejects orphan character referencing missing theme
                with self.assertRaises(sqlite3.IntegrityError):
                    conn.execute(
                        """
                        INSERT INTO characters (
                            character_id, display_name, species, character_category, rig_type,
                            theme_id, created_at, updated_at
                        ) VALUES ('bad_char', 'Bad', 'Fox', 'quadruped', 'svg', 'missing_theme', 't', 't');
                        """
                    )

                # Duration cap > 300s rejected on themes
                with self.assertRaises(sqlite3.IntegrityError):
                    conn.execute(
                        """
                        INSERT INTO themes (
                            theme_id, theme_name, target_duration_seconds, maximum_duration_seconds,
                            created_at, updated_at
                        ) VALUES ('bad_dur', 'Bad Dur', 225, 360, 't', 't');
                        """
                    )

                # Unique constraint rejects duplicate theme_name
                conn.execute(
                    """
                    INSERT INTO themes (theme_id, theme_name, created_at, updated_at)
                    VALUES ('t1', 'Forest Theme', 't', 't');
                    """
                )
                with self.assertRaises(sqlite3.IntegrityError):
                    conn.execute(
                        """
                        INSERT INTO themes (theme_id, theme_name, created_at, updated_at)
                        VALUES ('t2', 'Forest Theme', 't', 't');
                        """
                    )

    def test_rejects_unsafe_absolute_and_traversal_asset_paths(self) -> None:
        self.assertEqual(
            validate_relative_asset_path("assets\\themes\\panchatantra\\props\\seed.svg"),
            "assets/themes/panchatantra/props/seed.svg",
        )
        for bad in ("/etc/passwd", "C:\\temp\\hero.png", "../outside.svg", "assets/../../secret.png", ""):
            with self.assertRaises(DatabasePathError, msg=f"Should reject {bad!r}"):
                validate_relative_asset_path(bad)


if __name__ == "__main__":
    unittest.main()
