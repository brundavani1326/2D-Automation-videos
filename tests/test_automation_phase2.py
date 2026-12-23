"""Automated tests for StoryToon Automation Phase 2: DB sync, reversibility, and config registry."""

from __future__ import annotations

import json
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path

from storytoon.asset_database import DEFAULT_DB_PATH, EXPECTED_TABLES, ROOT, list_database_tables
from storytoon.asset_repository import AssetRepository
from storytoon.automation import (
    ScriptApprovalGateError,
    ScriptApprovalRecord,
    apply_phase2_db_migration,
    create_sqlite_backup,
    inspect_database_snapshot,
    load_automation_config,
    rollback_phase2_db_migration,
    verify_script_approval,
)
from storytoon.automation.config_schemas import compute_script_sha256


class TestPhase2DatabaseMigration(unittest.TestCase):
    def test_backup_apply_idempotent_and_reversible_rollback_in_isolated_copy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            test_db = tmp_dir / "storytoon_copy.db"
            phase1_db = ROOT / "backups" / "phase1_checkpoint_20261208_105312" / "database" / "storytoon.db"
            shutil.copy2(phase1_db, test_db)

            # Verify isolated Phase 1 baseline counts strictly before/after Phase 2 migration & rollback
            rb0 = rollback_phase2_db_migration(test_db)
            self.assertTrue(rb0["rolled_back"])
            self.assertEqual(rb0["snapshot"]["tables"]["characters"], 2)
            self.assertEqual(rb0["snapshot"]["tables"]["props"], 10)
            self.assertEqual(rb0["snapshot"]["tables"]["voice_profiles"], 26)

            bk = create_sqlite_backup(test_db, backup_dir=tmp_dir / "db_backups")
            self.assertTrue(bk["verified"])
            self.assertTrue(bk["source_snapshot"]["integrity_ok"])

            m1 = apply_phase2_db_migration(test_db, base_root=ROOT)
            m2 = apply_phase2_db_migration(test_db, base_root=ROOT)
            self.assertEqual(m1["post_snapshot"]["tables"], m2["post_snapshot"]["tables"])
            self.assertEqual(m2["post_snapshot"]["tables"]["characters"], 3)
            self.assertEqual(m2["post_snapshot"]["tables"]["character_expressions"], 25)
            self.assertEqual(m2["post_snapshot"]["tables"]["character_animations"], 28)
            self.assertEqual(m2["post_snapshot"]["tables"]["props"], 11)
            self.assertEqual(m2["post_snapshot"]["tables"]["voice_profiles"], 34)

            rb = rollback_phase2_db_migration(test_db)
            self.assertTrue(rb["snapshot"]["integrity_ok"])
            self.assertTrue(rb["snapshot"]["foreign_key_ok"])
            self.assertEqual(rb["snapshot"]["tables"]["characters"], 2)
            self.assertEqual(rb["snapshot"]["tables"]["props"], 10)
            self.assertEqual(rb["snapshot"]["tables"]["voice_profiles"], 26)

    def test_live_database_registrations_koko_mango_tree_and_gemini_voices(self) -> None:
        tables = set(list_database_tables())
        self.assertTrue(set(EXPECTED_TABLES).issubset(tables))
        self.assertTrue(
            (tables - set(EXPECTED_TABLES)).issubset(
                {
                    "schema_migrations",
                    "story_blueprints",
                    "generation_jobs",
                    "generation_job_events",
                    "gemini_quota_limits",
                    "gemini_api_request_ledger",
                    "gemini_model_daily_state",
                    "generation_job_quota_state",
                }
            )
        )
        snap = inspect_database_snapshot(DEFAULT_DB_PATH)
        self.assertTrue(snap["integrity_ok"])
        self.assertTrue(snap["foreign_key_ok"])
        self.assertGreaterEqual(snap["tables"]["characters"], 4)
        self.assertGreaterEqual(snap["tables"]["character_expressions"], 34)
        self.assertGreaterEqual(snap["tables"]["character_animations"], 37)
        self.assertEqual(snap["tables"]["props"], 11)

        repo = AssetRepository(db_path=DEFAULT_DB_PATH, base_root=ROOT)
        self.assertTrue(repo.validate_asset_references()["valid"])
        self.assertEqual(repo.list_characters(ready_only=True), [])

        koko = repo.get_character("koko_monkey")
        self.assertEqual(koko["approval_status"], "pending_review")
        self.assertIn("selfish", koko["supported_emotions"])
        self.assertEqual(len(koko["supported_emotions"]), 9)
        self.assertNotIn("walking", koko["supported_animations"])
        incomplete = koko["file_references"]["incomplete_or_unimplemented_animations"]
        self.assertTrue(any(item["animation"] == "walking" and item["status"] == "needs_further_development" for item in incomplete))

        tree = repo.get_prop("mango_tree")
        self.assertEqual(tree["approval_status"], "pending_review")
        self.assertEqual(
            sorted(tree["supported_interactions"]["states"].keys()),
            ["few_left", "full_of_mangoes", "half_plucked"],
        )
        mango_fruit = repo.get_prop("mango_fruit")
        self.assertEqual(mango_fruit["approval_status"], "pending_review")

        with sqlite3.connect(DEFAULT_DB_PATH) as conn:
            conn.row_factory = sqlite3.Row
            active_gemini = conn.execute(
                "SELECT voice_profile_id, role, character_id, language, voice_id, voice_approval_status FROM voice_profiles WHERE voice_provider='google_gemini_tts' AND is_active=1;"
            ).fetchall()
            self.assertGreaterEqual(len(active_gemini), 8)
            self.assertTrue(all(r["voice_approval_status"] == "pending_review" for r in active_gemini))
            pairs = {(r["character_id"] or r["role"], r["language"]): r["voice_id"] for r in active_gemini}
            self.assertEqual(pairs[("narrator", "en")], "sulafat")
            self.assertEqual(pairs[("narrator", "te")], "sulafat")
            self.assertEqual(pairs[("gajju_elephant", "en")], "achird")
            self.assertEqual(pairs[("gajju_elephant", "te")], "achird")
            self.assertEqual(pairs[("chikki_squirrel", "en")], "leda")
            self.assertEqual(pairs[("chikki_squirrel", "te")], "leda")
            self.assertEqual(pairs[("koko_monkey", "en")], "puck")
            self.assertEqual(pairs[("koko_monkey", "te")], "puck")


class TestGenericConfigurationAndApprovalGate(unittest.TestCase):
    def test_load_automation_config_and_enforces_script_approval_gate(self) -> None:
        cfg = load_automation_config()
        self.assertEqual(cfg.tts_policy["provider"], "google_gemini_tts")
        self.assertFalse(cfg.tts_policy["allow_edge_tts_fallback"])
        self.assertTrue(cfg.workflow_gates["require_script_approval_before_render"])
        self.assertEqual(
            cfg.gemini_voices,
            {
                "narrator": "sulafat",
                "gajju_elephant": "achird",
                "chikki_squirrel": "leda",
                "koko_monkey": "puck",
                "meenu_deer": "aoede",
            },
        )

        script = {"story_id": "demo_story", "scenes": [{"scene_id": "s1", "dialogue": [{"text": "Hello!"}]}]}
        with self.assertRaises(ScriptApprovalGateError):
            verify_script_approval(script_payload=script, approval_record=None, require_approval=True)

        sha = compute_script_sha256(script)
        bad_sha_rec = ScriptApprovalRecord(
            story_id="demo_story", language="en", approved=True, approved_by="director", approved_at="2026-12-08T11:15:00Z", script_sha256="0" * 64
        )
        with self.assertRaises(ScriptApprovalGateError):
            verify_script_approval(script_payload=script, approval_record=bad_sha_rec, require_approval=True)

        good_rec = ScriptApprovalRecord(
            story_id="demo_story", language="en", approved=True, approved_by="director", approved_at="2026-12-08T11:15:00Z", script_sha256=sha
        )
        ok = verify_script_approval(script_payload=script, approval_record=good_rec, require_approval=True)
        self.assertTrue(ok["approved"])
        self.assertEqual(ok["script_sha256"], sha)
