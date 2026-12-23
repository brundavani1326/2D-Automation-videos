"""Tests for Telugu title validation, language propagation, Markdown dialogue parsing, duplicate handling & job safety."""

from __future__ import annotations

import contextlib
import re
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT
from storytoon.automation.human_approval_workflow import DEFAULT_APPROVAL_LEDGER_PATH
from storytoon.automation.script_input import load_script_input
from storytoon.backend.app import create_app
from storytoon.backend.config import BackendSettings
from storytoon.backend.telugu_repair import repair_misregistered_telugu_story
from storytoon.story_repository import DuplicateStoryError, normalize_title

TE_RIVER_MD = ROOT / "stories" / "panchatantra_v3_drafts" / "the_river_that_never_complained_te.md"


class TestTeluguStoryWorkflow(unittest.TestCase):
    def test_unicode_telugu_title_normalized_and_preserved(self) -> None:
        te_title = "ఎన్నడూ ఫిర్యాదు చేయని నది!"
        norm = normalize_title(te_title)
        self.assertTrue(len(norm) > 0)
        self.assertIn("ఎన్నడూ", norm)
        self.assertIn("ఫిర్యాదు", norm)
        self.assertNotIn("!", norm)
        # Same words with punctuation/spaces normalize deterministically for duplicate detection
        self.assertEqual(norm, normalize_title("  ఎన్నడూ   ఫిర్యాదు   చేయని నది  "))
        self.assertEqual(normalize_title("The Elephant! "), "the elephant")

    def test_telugu_markdown_parses_exact_5_scenes_31_turns_preserving_dialogue(self) -> None:
        raw_md = TE_RIVER_MD.read_text(encoding="utf-8")
        # Extract verbatim speaker texts from the original Markdown to prove zero silent rewriting
        expected_lines: list[str] = []
        for raw_ln in raw_md.splitlines():
            s = raw_ln.strip()
            m = re.match(r"^(?:Narrator|Koko|Chikki|Gajju)(?:\s*\([^)]*\))?\s*:\s*(.+)$", s)
            if m:
                expected_lines.append(m.group(1).strip())
        self.assertEqual(len(expected_lines), 31)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            db_copy = tmp_dir / "te_parse.db"
            ledger_copy = tmp_dir / "ledger.json"
            shutil.copy2(DEFAULT_DB_PATH, db_copy)
            with contextlib.closing(sqlite3.connect(db_copy)) as conn:
                conn.execute("PRAGMA foreign_keys = ON;")
                conn.execute("DELETE FROM gemini_api_request_ledger WHERE story_id='river_never_complained_te_video02';")
                conn.execute("DELETE FROM generation_job_quota_state WHERE job_id IN (SELECT job_id FROM generation_jobs WHERE story_id='river_never_complained_te_video02');")
                conn.execute("DELETE FROM generation_job_events WHERE job_id IN (SELECT job_id FROM generation_jobs WHERE story_id='river_never_complained_te_video02');")
                conn.execute("DELETE FROM generation_jobs WHERE story_id='river_never_complained_te_video02';")
                conn.execute("DELETE FROM video_exports WHERE project_id IN (SELECT project_id FROM projects WHERE story_id='river_never_complained_te_video02');")
                conn.execute("DELETE FROM scenes WHERE project_id IN (SELECT project_id FROM projects WHERE story_id='river_never_complained_te_video02');")
                conn.execute("DELETE FROM projects WHERE story_id='river_never_complained_te_video02';")
                conn.execute("DELETE FROM story_blueprints WHERE story_id='river_never_complained_te_video02';")
                conn.execute("DELETE FROM stories WHERE story_id='river_never_complained_te_video02';")
                conn.commit()
            ledger_copy.write_text('{"schema_version":"1.0","updated_at":"","assets":{},"scripts":{}}', encoding="utf-8")

            settings = BackendSettings(
                db_path=db_copy,
                ledger_path=ledger_copy,
                base_root=ROOT,
            )
            app = create_app(settings, start_worker=False, create_migration_backup=False)
            with TestClient(app) as client:
                # 1. Pure Telugu display title accepted with separate ASCII story_id slug
                create_resp = client.post(
                    "/api/stories",
                    json={
                        "story_id": "te_river_custom_01",
                        "title": "ఎన్నడూ ఫిర్యాదు చేయని నది",
                        "story_text": raw_md,
                        "moral": "ప్రశాంత ఓపిక జీవితాన్ని అందంగా మారుస్తుంది.",
                        "language": "te",
                        "theme_id": "panchatantra_enchanted_forest_v1",
                        "target_duration_seconds": 230.0,
                        "auto_analyze": True,
                    },
                )
                self.assertEqual(create_resp.status_code, 201, create_resp.text)
                data = create_resp.json()
                self.assertEqual(data["story"]["language"], "te")
                self.assertEqual(data["story"]["title"], "ఎన్నడూ ఫిర్యాదు చేయని నది")

                # 2. Storyboard verifies 5 scenes, 31 verbatim turns, 232.54s, TE Gemini voices, 5 BGs
                sb = client.get("/api/stories/te_river_custom_01/storyboard").json()
                self.assertEqual(sb["language"], "te")
                self.assertEqual(len(sb["scenes"]), 5)
                actual_lines = [t["text"] for sc in sb["scenes"] for t in sc["turns"]]
                self.assertEqual(len(actual_lines), 31)
                self.assertEqual(actual_lines, expected_lines)
                self.assertAlmostEqual(sb["dialogue_profile_report"]["estimated_duration_seconds"], 232.54, places=1)
                self.assertAlmostEqual(sb["dialogue_profile_report"]["dialogue_ratio"], 0.935, places=2)
                self.assertEqual(
                    set(sb["selected_assets"]["characters"].keys()),
                    {"gajju_elephant", "chikki_squirrel", "koko_monkey"},
                )
                self.assertEqual(
                    set(sb["selected_assets"]["backgrounds"].keys()),
                    {
                        "forest_pathway_ai_v3",
                        "peaceful_riverbank_ai_v3",
                        "forest_waterfall_ai_v3",
                        "bamboo_forest_ai_v3",
                        "sunset_hill_ai_v3",
                    },
                )
                self.assertEqual(
                    set(sb["selected_assets"]["voices"].keys()),
                    {"narrator_gemini_te", "gajju_gemini_te", "chikki_gemini_te", "koko_gemini_te"},
                )

                # 3. Duplicate Telugu title OR duplicate script returns structured 409 for UI navigation
                dup_resp = client.post(
                    "/api/stories",
                    json={
                        "story_id": "te_river_custom_02",
                        "title": "  ఎన్నడూ ఫిర్యాదు చేయని నది! ",
                        "story_text": raw_md,
                        "language": "te",
                    },
                )
                self.assertEqual(dup_resp.status_code, 409)
                detail = dup_resp.json()["detail"]
                self.assertEqual(detail["existing_story_id"], "te_river_custom_01")
                self.assertEqual(detail["existing_title"], "ఎన్నడూ ఫిర్యాదు చేయని నది")

    def test_file_path_rejection_language_mismatch_and_blocked_job_recovery(self) -> None:
        raw_md = TE_RIVER_MD.read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            db_copy = tmp_dir / "te_repair_iso.db"
            ledger_copy = tmp_dir / "ledger.json"
            shutil.copy2(DEFAULT_DB_PATH, db_copy)
            # Ensure fixture job_4981f904a91f starts in blocked_missing_assets on isolated copy even if live DB was later cancelled
            with contextlib.closing(sqlite3.connect(db_copy)) as fix_conn:
                fix_conn.execute(
                    "UPDATE generation_jobs SET status='blocked_missing_assets', cancel_requested=0, completed_at=NULL WHERE job_id='job_4981f904a91f';"
                )
                fix_conn.commit()
            ledger_copy.write_text('{"schema_version":"1.0","updated_at":"","assets":{},"scripts":{}}', encoding="utf-8")

            jobs_tmp = ROOT / "output" / f"_unit_te_jobs_{tmp_dir.name}"
            empty_cache = tmp_dir / "empty_cache"
            empty_cache.mkdir(parents=True, exist_ok=True)
            settings = BackendSettings(
                db_path=db_copy,
                ledger_path=ledger_copy,
                base_root=ROOT,
                jobs_output_root=jobs_tmp,
                speech_cache_dir=empty_cache,
            )
            try:
                app = create_app(settings, start_worker=False, create_migration_backup=False)
                with TestClient(app) as client:
                    # 1. File path pasted as story_text is rejected cleanly
                    path_resp = client.post(
                        "/api/stories",
                        json={
                            "story_id": "path_reject_test",
                            "title": "Path Reject Test",
                            "story_text": "stories\\panchatantra_v3_drafts\\the_river_that_never_complained_te.md",
                            "language": "te",
                        },
                    )
                    self.assertEqual(path_resp.status_code, 400)

                    # 2. Telugu script submitted under English language is rejected cleanly
                    lang_bad = client.post(
                        "/api/stories",
                        json={
                            "story_id": "lang_mismatch_test",
                            "title": "Mismatch Story",
                            "story_text": raw_md,
                            "language": "en",
                        },
                    )
                    self.assertEqual(lang_bad.status_code, 400)

                    # 3. Repaired Telugu story rejects incompatible EN preflight & blocks misconfigured resume
                    pf_mismatch = client.post(
                        "/api/generation/preflight",
                        json={
                            "story_id": "river_never_complained_te_video02",
                            "language": "en",
                            "mode": "review",
                            "audio_mode": "cached_only",
                        },
                    )
                    self.assertEqual(pf_mismatch.status_code, 400)

                    # Resuming old EN blocked job_4981f904a91f is forbidden once story is TE -> must cancel
                    bad_resume = client.post("/api/generation/jobs/job_4981f904a91f/resume")
                    self.assertEqual(bad_resume.status_code, 409)

                    cancel_resp = client.post("/api/generation/jobs/job_4981f904a91f/cancel")
                    self.assertEqual(cancel_resp.status_code, 200)
                    self.assertEqual(cancel_resp.json()["status"], "cancelled")

                    # Cached-only TE job cleanly blocks as blocked_missing_assets without making live calls
                    te_cached_job = client.post(
                        "/api/generation/jobs",
                        json={
                            "story_id": "river_never_complained_te_video02",
                            "language": "te",
                            "mode": "review",
                            "audio_mode": "cached_only",
                            "api_authorized": False,
                        },
                    )
                    self.assertEqual(te_cached_job.status_code, 201, te_cached_job.text)
                    self.assertEqual(te_cached_job.json()["status"], "blocked_missing_assets")
                    self.assertIn("31 dialogue lines", te_cached_job.json()["error_details"])

                    # Production mode preserves all human approval gates
                    prod_pf = client.post(
                        "/api/generation/preflight",
                        json={
                            "story_id": "river_never_complained_te_video02",
                            "language": "te",
                            "mode": "production",
                            "audio_mode": "production",
                            "api_authorized": False,
                        },
                    ).json()
                    self.assertFalse(prod_pf["ready_to_generate"])
                    self.assertEqual(prod_pf["blocked_status"], "pending_human_approval")
                    self.assertEqual(prod_pf["recommended_per_job_api_budget"], 62)
            finally:
                shutil.rmtree(jobs_tmp, ignore_errors=True)

    def test_live_repaired_river_story_and_preservation_integrity(self) -> None:
        settings = BackendSettings(db_path=DEFAULT_DB_PATH, ledger_path=DEFAULT_APPROVAL_LEDGER_PATH, base_root=ROOT)
        app = create_app(settings, start_worker=False, create_migration_backup=False)
        with TestClient(app) as client:
            sb = client.get("/api/stories/river_never_complained_te_video02/storyboard").json()
            self.assertEqual(sb["language"], "te")
            self.assertGreaterEqual(sb["story_version"], 2)
            self.assertEqual(sb["review_status"], "script_draft")
            self.assertFalse(sb["script_approval"]["approved"])
            self.assertEqual(len(sb["scenes"]), 5)
            self.assertEqual(sum(len(s["turns"]) for s in sb["scenes"]), 31)
            old_job = client.get("/api/generation/jobs/job_4981f904a91f").json()
            self.assertEqual(old_job["job_id"], "job_4981f904a91f")
            self.assertEqual(old_job["language"], "en")

        with contextlib.closing(sqlite3.connect(DEFAULT_DB_PATH)) as conn:
            self.assertEqual(conn.execute("PRAGMA integrity_check;").fetchone()[0], "ok")
            self.assertEqual(conn.execute("PRAGMA foreign_key_check;").fetchall(), [])
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM characters WHERE approval_status='approved';").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
