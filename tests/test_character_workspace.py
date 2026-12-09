"""Unit tests for generalized custom character workspace management."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from storytoon.character_workspace import (
    CUSTOM_SUBFOLDERS,
    compute_file_sha256,
    create_character_workspace,
    generate_character_id,
    read_manifest,
    resolve_workspace_path,
    validate_character_id,
    validate_character_name,
    write_manifest_atomic,
)


class CharacterWorkspaceTests(unittest.TestCase):
    def test_creates_isolated_ten_folder_workspace(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            custom_root = Path(tmp) / "custom"
            ws = create_character_workspace("hero_alpha", custom_root=custom_root)
            self.assertTrue(ws.is_dir())
            for sub in CUSTOM_SUBFOLDERS:
                self.assertTrue((ws / sub).is_dir(), f"Missing subfolder: {sub}")

    def test_prevents_duplicate_workspace_overwrite_by_default(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            custom_root = Path(tmp) / "custom"
            create_character_workspace("hero_beta", custom_root=custom_root)
            with self.assertRaises(FileExistsError):
                create_character_workspace("hero_beta", custom_root=custom_root, allow_existing=False)

    def test_rejects_invalid_and_production_ids(self) -> None:
        for bad in ("", "A", "Hero", "123hero", "../escape", "leo", "maya", "pip", "professor_oakley", "all"):
            with self.assertRaises(ValueError, msg=f"Should reject {bad!r}"):
                validate_character_id(bad, allow_production_check=True)

        # Existing experimental character ID 'raju' remains valid in custom space
        self.assertEqual(validate_character_id("raju"), "raju")

    def test_rejects_path_traversal_on_resolution(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            custom_root = Path(tmp) / "custom"
            for bad_rel in ("../outside.txt", "processed/../../secret", "/abs/path"):
                with self.assertRaises(ValueError):
                    resolve_workspace_path("hero_safe", bad_rel, custom_root=custom_root)

    def test_name_validation_and_unique_id_generation(self) -> None:
        self.assertEqual(validate_character_name("  Kiran  Kumar "), "Kiran Kumar")
        with self.assertRaises(ValueError):
            validate_character_name("!")
        with self.assertRaises(ValueError):
            validate_character_name("bad/name")

        existing = {"kiran_kumar"}
        generated = generate_character_id("Kiran Kumar!", existing_ids=existing)
        self.assertEqual(generated, "kiran_kumar_002")

    def test_atomic_manifest_roundtrip_and_sha256(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            custom_root = Path(tmp) / "custom"
            ws = create_character_workspace("hero_gamma", custom_root=custom_root)
            sample = ws / "original" / "sample.bin"
            sample.write_bytes(b"storytoon-checksum-data")
            digest = compute_file_sha256(sample)
            self.assertEqual(len(digest), 64)

            write_manifest_atomic(
                "hero_gamma",
                {"character_id": "hero_gamma", "sha256": digest, "lifecycle_status": "imported"},
                custom_root=custom_root,
            )
            loaded = read_manifest("hero_gamma", custom_root=custom_root)
            self.assertEqual(loaded["sha256"], digest)
            self.assertEqual(loaded["lifecycle_status"], "imported")


if __name__ == "__main__":
    unittest.main()
