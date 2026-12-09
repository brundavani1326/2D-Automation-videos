"""Regression tests for Phase 2A DB registration, asset_plan alignment, and preservation."""

from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from storytoon.asset_database import ROOT, compute_sha256
from storytoon.asset_repository import AssetRepository
from storytoon.panchatantra_db_phase2a import register_phase2a_database_assets

THEME_DIR = ROOT / "assets" / "themes" / "panchatantra"
ASSET_PLAN_PATH = THEME_DIR / "metadata" / "asset_plan.json"
PRESERVATION_PATH = ROOT / "output" / "audit" / "preservation_checkpoint.json"


class PanchatantraPhase2AAssetsTests(unittest.TestCase):
    def test_phase2a_database_registration_in_temp_db_keeps_ready_only_empty(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "test_storytoon.db"
            summary = register_phase2a_database_assets(db_path=db_path, base_root=ROOT)
            self.assertEqual(summary["ready_characters"], [])
            self.assertEqual(summary["expressions_registered"], 16)
            self.assertEqual(summary["animations_registered"], 20)
            self.assertGreaterEqual(summary["voice_profiles_registered"], 6)
            self.assertTrue(summary["validation"]["valid"])

            repo = AssetRepository(db_path=db_path, base_root=ROOT)
            for cid in ("gajju_elephant", "chikki_squirrel"):
                row = repo.get_character(cid)
                self.assertEqual(row["approval_status"], "pending_review")
                self.assertTrue(row["asset_exists"])

    def test_live_database_has_no_auto_approved_characters_or_voices(self) -> None:
        db_path = ROOT / "database" / "storytoon.db"
        self.assertTrue(db_path.is_file())
        repo = AssetRepository(db_path=db_path, base_root=ROOT)
        self.assertEqual(repo.list_characters(ready_only=True), [])
        for cid in ("gajju_elephant", "chikki_squirrel"):
            row = repo.get_character(cid)
            self.assertEqual(row["approval_status"], "pending_review")
        with sqlite3.connect(db_path) as conn:
            approved_voices = conn.execute(
                "SELECT COUNT(*) FROM voice_profiles WHERE voice_approval_status = 'approved';"
            ).fetchone()[0]
            self.assertEqual(approved_voices, 0)

    def test_asset_plan_only_marks_gajju_and_chikki_created(self) -> None:
        plan = json.loads(ASSET_PLAN_PATH.read_text(encoding="utf-8"))
        created_chars = [c["character_id"] for c in plan["required_characters"] if c.get("exists_on_disk")]
        self.assertEqual(sorted(created_chars), ["chikki_squirrel", "gajju_elephant"])
        for c in plan["required_characters"]:
            if c["character_id"] in ("gajju_elephant", "chikki_squirrel"):
                self.assertEqual(c["status"], "pending_visual_review")
            else:
                self.assertEqual(c["status"], "planned")
                self.assertFalse(c["exists_on_disk"])
        for section in ("required_props", "required_music", "required_sound_effects"):
            for item in plan[section]:
                self.assertEqual(item["status"], "planned")
                self.assertFalse(item["exists_on_disk"])

    def test_existing_production_assets_preserved_by_sha256(self) -> None:
        checkpoint = json.loads(PRESERVATION_PATH.read_text(encoding="utf-8"))
        entries: list[dict[str, object]] = []
        entries.extend(checkpoint["characters"].values())
        entries.extend(checkpoint["backgrounds"].values())
        entries.extend(checkpoint["mysterious_compass_videos"])
        entries.extend(checkpoint["raju_videos"])
        entries.extend(checkpoint["raju_rig_assets"])
        self.assertGreaterEqual(len(entries), 30)
        for item in entries:
            p = ROOT / str(item["path"])
            self.assertTrue(p.is_file(), f"Preserved file missing: {item['path']}")
            self.assertEqual(
                compute_sha256(p),
                item["sha256"],
                f"Preserved file checksum changed: {item['path']}",
            )


if __name__ == "__main__":
    unittest.main()
